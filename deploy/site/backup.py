# /// script
# requires-python = ">=3.11"
# dependencies = ["pynacl>=1.5", "tzdata"]
# ///
"""Back up everything of Ops OS on a machine, and put it back on an empty one.

    uv run deploy/site/backup.py key                                 # once: makes the key, and shows the half that you keep
    uv run deploy/site/backup.py make --project ops-os --to /mnt/nas # every night
    uv run deploy/site/backup.py look /mnt/nas/ops-os-....backup     # when it was made, and of what
    uv run deploy/site/backup.py restore /mnt/nas/ops-os-....backup  # on an empty machine

A backup has the stores, the settings with their secrets, and which images ran, of each Compose project that is named. It is
encrypted, and the machine that makes it can't read it. The pieces stand still while their stores are copied, all at the same
moment, so that they agree with each other afterwards. See https://areed145.github.io/relay/how-to/rebuild-from-a-backup/.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import getpass
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sealed  # noqa: E402

PROJECT, SERVICE = "com.docker.compose.project", "com.docker.compose.service"
STILL = 300  # seconds that the pieces may stand still. A copy that takes longer is given up
NO_NAME = re.compile(r"[0-9a-f]{64}")
UNNAMED = {"/etc/influxdb2"}  # a volume without a name that holds nothing: the signing in of InfluxDB's own command line
NEVER = ("/var/run/docker.sock", "/run/docker.sock", "/proc", "/sys", "/dev", "/etc/localtime", "/etc/timezone")
ONCE = ("run", "--rm", "-i", "--network", "none", "--user", "0", "--log-driver", "none")  # no store ends up in Docker's log
# Sets containers going again when the tool that paused them is gone, or after so many seconds. It runs as a container, which
# outlives whatever stops the tool
GUARD = """
import http.client, os, select, socket, sys, time
print("ready", flush=True)
until = time.monotonic() + int(sys.argv[1])
while (left := until - time.monotonic()) > 0:
    if select.select([0], [], [], left)[0]:
        if os.read(0, 64):
            sys.exit()  # the tool has done it
        break
for again in range(3):  # a pause may still be on its way
    for name in sys.argv[2:]:
        c = http.client.HTTPConnection("docker", timeout=30)
        c.sock = socket.socket(socket.AF_UNIX)
        c.sock.connect("/docker.sock")
        c.request("POST", f"/containers/{name}/unpause")
        c.getresponse().read()
    time.sleep(2)
"""


class Failed(Exception):
    """Something a person has to put right."""


def home() -> Path:
    return Path(os.environ.get("OPS_OS_HOME") or Path.home() / ".ops-os")


def docker(*args: str, check: bool = True, **kw: Any) -> subprocess.CompletedProcess[str]:
    got = subprocess.run(["docker", *args], capture_output=True, text=True, **kw)
    if check and got.returncode:
        raise Failed(f"docker {shlex.join(args[:8])} didn't work:\n{got.stderr.strip()[-1500:]}")
    return got


def private(file: Path, text: str) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(text)


def said(t: dt.datetime) -> str:
    return t.astimezone().strftime("%b %d, %Y, %H:%M %Z")


def ago(t: dt.datetime) -> str:
    minutes = int((dt.datetime.now(dt.UTC) - t).total_seconds() // 60)
    if minutes < 120:
        return f"{minutes} minutes"
    return f"{minutes // 60} hours" if minutes < 72 * 60 else f"{minutes // 1440} days"


def size(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


# What there is


@dataclass
class Here:
    """The projects as they run now."""

    containers: list[dict[str, Any]] = field(default_factory=list)
    compose: dict[str, dict[str, Any]] = field(default_factory=dict)
    volumes: dict[str, bool] = field(default_factory=dict)  # by name: whether it is the historian's, which is copied last
    paths: list[str] = field(default_factory=list)
    links: dict[str, str] = field(default_factory=dict)  # on the way to those: where each points
    images: dict[str, bool] = field(default_factory=dict)  # by the name it is started by: whether a registry has it


def labels(c: dict[str, Any]) -> dict[str, str]:
    return dict(c["Config"]["Labels"] or {})


def runs(c: dict[str, Any], piece: str) -> bool:
    """Whether a container is that piece, by the command it was started with."""
    words = [*(c["Config"]["Entrypoint"] or []), *(c["Config"]["Cmd"] or [])]
    return piece in words and "serve" in words


def containers(project: str) -> list[dict[str, Any]]:
    ids = docker("ps", "-aq", "--filter", f"label={PROJECT}={project}").stdout.split()
    if not ids:
        raise Failed(f"Nothing of the Compose project {project} is on this machine. `docker compose ls -a` lists them.")
    every = json.loads(docker("inspect", *ids).stdout)
    return [c for c in every if labels(c).get("com.docker.compose.oneoff") != "True"]


def unset(warned: str, files: str) -> str:
    """What to do about the variables that Compose warns of: whoever starts the project sets them in a shell or a script. Only
    those that the Compose files have as ``${NAME}``: Compose takes a part of a password with a $ in it for one, too."""
    lacking = {*re.findall(r'The \\?"(\w+)\\?" variable is not set', warned)}
    if not (names := sorted(lacking & {*re.findall(r"\$\{(\w+)", files)})):
        return ""
    return (f"\nIts Compose file takes {', '.join(names)} from the shell that starts it, which isn't set here. Put the same in "
            f"front of this command: {' '.join(f'{x}=...' for x in names)}")  # fmt: skip


def resolved(project: str, of: list[dict[str, Any]], leave: list[str]) -> tuple[dict[str, Any], set[str], set[str]]:
    """A project's Compose file with everything filled in, the secrets too, and only the services that are there. And the files
    it was made from, and the services without a container."""
    at = labels(of[0])
    files = [x for x in at.get("com.docker.compose.project.config_files", "").split(",") if x]
    envs = [x for x in at.get("com.docker.compose.project.environment_file", "").split(",") if x]
    if gone := [x for x in (*files, *envs) if not Path(x).exists()]:
        raise Failed(f"{project} was started from {', '.join(gone)}, which isn't there any more. Start it again from its file.")
    how = ["-p", project, "--project-directory", at["com.docker.compose.project.working_dir"]]
    how += [x for f in files for x in ("-f", f)] + [x for e in envs for x in ("--env-file", e)]
    there = {labels(c)[SERVICE]: c for c in of}
    asked = docker("compose", *how, "config", "--services", check=False)
    hint = unset(asked.stderr, "\n".join(Path(f).read_text() for f in files))
    if asked.returncode:
        raise Failed(f"The Compose file of {project} can't be read:\n{asked.stderr.strip()[-1500:]}{hint}")
    lacking = {*asked.stdout.split()} - {*there}
    if lacks := sorted(lacking - {*leave}):
        raise Failed(f"{project} has no container now for {', '.join(lacks)}. Start it, or say `--leave {lacks[0]}`.")
    full = ["--profile", "*", "config", "--format", "json"]
    got = docker("compose", *how, *full, check=False)
    if got.returncode:
        raise Failed(f"The Compose file of {project} can't be filled in:\n{got.stderr.strip()[-1500:]}{hint}")
    conf = dict(json.loads(got.stdout))
    plain = json.loads(docker("compose", *how, *full, "--no-env-resolution").stdout)["services"]
    own = {e["path"] for k, s in plain.items() if k in there for e in s.get("env_file") or [] if Path(e["path"]).exists()}
    if more := [f for f in files if re.search(r"^\s*(include|extends)\s*:", Path(f).read_text(), re.M)]:
        print(f"{', '.join(more)} takes in other files. What they say is backed up, and the files themselves only with --also.")
    if x := [k for what in ("secrets", "configs") for k, v in (conf.get(what) or {}).items() if "environment" in v]:
        raise Failed(f"{project} takes {', '.join(x)} from the shell that starts it, where a backup can't find it. Use a file.")
    conf["services"] = {k: v for k, v in conf["services"].items() if k in there}
    for name, s in conf["services"].items():
        s.pop("build", None)
        s.pop("profiles", None)
        s.pop("pull_policy", None)  # a rebuild goes by what the backup has
        after = s.get("depends_on") or {}
        s["depends_on"] = {k: v for k, v in after.items() if k in there}
        s["image"] = started_by(there[name])
        if other := as_it_runs(s, there[name], conf):
            raise Failed(f"{name} of {project} runs with other {' and '.join(other)} than its files say now. Make its container "
                         f"again with `docker compose up -d`, the way you do, then back up.{hint and ' Or:'}{hint}")  # fmt: skip
    return conf, {*files, *envs, *own}, lacking


def as_it_runs(s: dict[str, Any], c: dict[str, Any], conf: dict[str, Any]) -> list[str]:
    """Give a service the environment its container has, which may have come from a shell. What else differs from its file?"""
    of_image = json.loads(docker("image", "inspect", c["Image"]).stdout)[0]["Config"].get("Env") or []
    has = dict(x.partition("=")[::2] for x in c["Config"]["Env"] or [])
    named = {*(s.get("environment") or {}), *(x.partition("=")[0] for x in (c["Config"]["Env"] or []) if x not in of_image)}
    s["environment"] = {k: has[k].replace("$", "$$") for k in sorted(named) if k in has}
    out = []
    for key, k in (("command", "Cmd"), ("entrypoint", "Entrypoint")):
        if s.get(key) is not None and [x.replace("$$", "$") for x in s[key]] != (c["Config"][k] or []):
            out.append(key)
    volumes = {k: v["name"] for k, v in (conf.get("volumes") or {}).items()}
    says = {(volumes[v["source"]] if v["type"] == "volume" else os.path.normpath(v["source"]), v["target"])
            for v in s.get("volumes") or [] if v["type"] in ("volume", "bind") and v.get("source")}  # fmt: skip
    files = {os.path.normpath(v["file"]) for k in ("secrets", "configs") for v in (conf.get(k) or {}).values() if "file" in v}
    got = {(m["Name"] if m["Type"] == "volume" else os.path.normpath(m["Source"]), m["Destination"])
           for m in c["Mounts"] if m["Type"] in ("volume", "bind")}  # fmt: skip
    if says - got or {x for x in got - says if x[0] not in files and not NO_NAME.fullmatch(x[0])}:
        out.append("volumes")
    ports = {(re.sub(r"^0\.0\.0\.0$", "", p.get("host_ip") or ""), str(p["published"]), f"{p['target']}/{p['protocol']}")
             for p in s.get("ports") or [] if str(p.get("published") or "-").isdigit()}  # fmt: skip
    bound = {(re.sub(r"^0\.0\.0\.0$", "", b["HostIp"]), b["HostPort"], k)
             for k, v in (c["HostConfig"]["PortBindings"] or {}).items() for b in v or [] if b["HostPort"].isdigit()}  # fmt: skip
    return [*out, "ports"] if ports != bound else out


def started_by(c: dict[str, Any]) -> str:
    """The image a container runs, by its digest where a registry has it. One built here goes by the name it has."""
    name, image = str(c["Config"]["Image"]), json.loads(docker("image", "inspect", c["Image"]).stdout)[0]
    repo = re.sub(r"(@sha256:\w+|:[^:/]+)$", "", name)
    short = {re.sub(r"^docker\.io/(library/)?", "", d): d for d in image.get("RepoDigests") or []}
    digest = next((d for k, d in short.items() if k.startswith(f"{repo}@")), None)
    if digest and docker("manifest", "inspect", digest, check=False).returncode == 0:
        return str(digest)
    if docker("image", "inspect", "-f", "{{.Id}}", name, check=False).stdout.strip() != image["Id"] or name.startswith("sha256:"):
        raise Failed(f"{c['Name'].strip('/')} runs an image that has no name any more. Make its container again, then back up.")
    return with_tag(name)


def with_tag(name: str) -> str:
    """Without a tag, Docker runs ``latest``, and would save every version that this machine has."""
    return name if ":" in name.rpartition("/")[2] else f"{name}:latest"


def own_name(image: str) -> str:
    """The name that a registry's image has in a backup. One saved by its digest has no name at all where it is loaded."""
    repo, _, digest = image.partition("@sha256:")
    return f"ops-os-backup/{re.sub('[^a-z0-9]+', '-', repo.lower()).strip('-')}:{digest[:12]}"


def holds_something(c: dict[str, Any], volume: str) -> bool:
    return bool(docker(*ONCE, "-v", f"{volume}:/v:ro", "--entrypoint", "ls", c["Image"], "-A", "/v").stdout.strip())


def under(path: str, *folders: str) -> bool:
    return any(path == x or path.startswith(x.rstrip("/") + "/") for x in folders)


def follow(path: str) -> tuple[dict[str, str], str]:
    """Each link on the way to a path, with where it points, and the place where it ends."""
    links: dict[str, str] = {}
    steps = 0
    at, rest = Path("/"), list(Path(os.path.abspath(path)).parts[1:])
    while rest:
        step = rest.pop(0)
        if step == "..":
            at = at.parent
        elif not (at / step).is_symlink():
            at = at / step
        else:
            if (steps := steps + 1) > 40:
                raise Failed(f"{path} goes around in circles.")
            to = links[str(at / step)] = os.readlink(at / step)
            at = Path("/") if to.startswith("/") else at
            rest = [x for x in Path(to).parts if x != "/"] + rest
    if not at.exists():
        raise Failed(f"{path} isn't there, or ends at {at}, which isn't there.")
    return links, str(at)


def look_around(projects: list[str], also: list[str], leave: list[str]) -> Here:
    here, paths, lacking = Here(), {*also}, set[str]()
    for p in projects:
        of = containers(p)
        here.containers += of
        here.compose[p], files, lacks = resolved(p, of, leave)
        lacking |= lacks
        paths |= files
        here.images |= {s["image"]: "@sha256:" in s["image"] for s in here.compose[p]["services"].values()}
        if (own := home() / p.removeprefix("ops-os-")).is_dir():  # a site that the wizard installed
            paths.add(str(own))
    for c in here.containers:
        for m in c["Mounts"]:
            if m["Type"] == "bind":
                paths.add(m["Source"])
            elif m["Type"] == "volume" and NO_NAME.fullmatch(m["Name"]):
                if m["Destination"] not in UNNAMED and holds_something(c, m["Name"]):
                    who = f"{c['Name'].strip('/')} keeps {m['Destination']}"
                    raise Failed(f"{who} in a volume without a name, which can't be put back. Name it in its Compose file.")
            elif m["Type"] == "volume" and m["Name"] not in leave:
                here.volumes[m["Name"]] = here.volumes.get(m["Name"], False) or "influxdb" in c["Config"]["Image"]
    volumes: set[str] = set()
    for p in projects:
        every = docker("volume", "ls", "-q", "--filter", f"label={PROJECT}={p}").stdout.split()
        volumes |= {*every}
        if loose := sorted(x for x in {*every} - {*here.volumes} - {*leave} if not NO_NAME.fullmatch(x)):
            raise Failed(f"No container of {p} uses its volume {', '.join(loose)} now. Start the piece it is of, or say "
                         f"`--leave {loose[0]}` if nobody needs it.")  # fmt: skip
    there, used = {labels(c)[SERVICE] for c in here.containers}, {m.get("Name") for c in here.containers for m in c["Mounts"]}
    for x in leave:
        if x in there and x not in {*used, *lacking}:
            raise Failed(f"{x} has a container, so it is backed up. To leave out its store, name its volume.")
        if not os.path.lexists(x) if "/" in x else x not in {*used, *lacking, *volumes}:
            raise Failed(f"There is no service, volume or folder {x} to leave out.")
    out = [os.path.abspath(x) for x in leave if "/" in x]
    keep = set()
    for x in paths:
        if not under(x, *NEVER, *out):
            links, real = follow(x)
            if not under(real, *NEVER, *out):
                here.links |= links
                keep.add(real)
    here.paths = sorted(x for x in keep if not under(x, *(keep - {x})))
    return here


# Make one


def key(a: argparse.Namespace) -> None:
    file = home() / "backup.key"
    if file.exists():
        raise Failed(f"{file} is there already. Its other half was shown when it was made. If that is lost, no backup made "
                     "with it can be read: move the file away and make a new key.")  # fmt: skip
    machine, person = sealed.new_key()
    private(file, machine + "\n")
    print("Keep this somewhere that isn't on this machine, such as your password manager. Without it, no backup can be read.\n"
          f"It isn't shown again.\n\n{person}\n")


def states(ids: list[str]) -> dict[str, dict[str, Any]]:
    return {c["Id"]: c["State"] for c in json.loads(docker("inspect", *ids).stdout)}


def moves(state: dict[str, Any]) -> bool:
    return bool(state["Running"]) and not state["Paused"] and not state["Restarting"]


@contextlib.contextmanager
def still(tool: str, ids: list[str]) -> Iterator[None]:
    """Those containers stand still, and go on afterwards, whatever becomes of this command and of the copy."""
    where = os.environ.get("DOCKER_HOST") or docker("context", "inspect", "-f", "{{.Endpoints.docker.Host}}").stdout.strip()
    if not where.startswith("unix://"):
        raise Failed(f"Docker is at {where}. Run this on the machine itself.")
    going = [x for x, s in states(ids).items() if moves(s)]
    guard = subprocess.Popen(
        ["docker", *ONCE, "-v", f"{where.removeprefix('unix://')}:/docker.sock", "--entrypoint", "python", tool, "-c", GUARD,
         str(STILL), *going],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)  # fmt: skip
    ready(guard)
    assert guard.stdin
    try:
        if going:
            wrong = docker("pause", *going, check=False).stderr.strip()
            if any(moves(s) for s in states(ids).values()):  # one that had just stopped by itself is still, too
                raise Failed(f"Not all of it can stand still: {wrong}")
        yield
        if any(moves(s) for s in states(ids).values()):
            raise Failed("Something went on, or was started, before the copy was done, so its stores may not agree. "
                         f"It wasn't kept. The pieces never stand still for more than {STILL // 60} minutes.")  # fmt: skip
    finally:
        if left := [x for x in going if docker("inspect", "-f", "{{.State.Paused}}", x, check=False).stdout.strip() == "true"]:
            docker("unpause", *left)
        with contextlib.suppress(OSError):
            guard.stdin.write(b"done")
            guard.stdin.close()
        guard.wait()


def tar(image: str, mounts: list[str], where: str, what: list[str]) -> subprocess.Popen[bytes]:
    """Something of this machine as a tar, which starts when it is told ``go``."""
    words = shlex.join(["tar", "--numeric-owner", "-C", where, "-cf", "-", *what])
    return subprocess.Popen(
        ["docker", *ONCE, *mounts, "--entrypoint", "sh", image, "-c",
         f"echo ready; read go; {words} 2>/tmp/wrong || {{ tail -c 1000 /tmp/wrong >&2; exit 1; }}"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)  # fmt: skip


def read(p: subprocess.Popen[bytes], until: float) -> Iterator[bytes]:
    assert p.stdin and p.stdout and p.stderr
    p.stdin.write(b"go\n")
    p.stdin.close()
    try:
        while data := p.stdout.read(sealed.CHUNK):
            if time.monotonic() > until:
                raise Failed(f"The copy took more than {STILL // 60} minutes, and the pieces can't stand still for longer. "
                             "Nothing was kept of it.")
            yield data
        if p.wait():
            raise Failed(f"The copy didn't work: {p.stderr.read().decode(errors='replace')[-1000:]}")
    finally:
        if p.poll() is None:
            p.kill()


def ready(p: subprocess.Popen[bytes]) -> None:
    assert p.stdout and p.stderr
    if p.stdout.readline() != b"ready\n":
        raise Failed(f"The copy didn't start: {p.stderr.read().decode(errors='replace')[-1000:]}")


def tool_image(here: Here) -> str:
    """An image that has a shell and GNU's tar: Relay's, which any machine with Ops OS has, or another piece's."""
    for piece in ("relay", "dispatch", "lattice", "helm"):
        for c in here.containers:
            if runs(c, piece):
                return str(here.compose[labels(c)[PROJECT]]["services"][labels(c)[SERVICE]]["image"])
    raise Failed("None of these projects runs Relay, Dispatch, Lattice or Helm.")


def release_of(projects: list[str]) -> str | None:
    """The release a site that the wizard installed is on. Others go by their images alone."""
    for p in projects:
        with contextlib.suppress(OSError, ValueError, KeyError):
            return str(json.loads((home() / p.removeprefix("ops-os-") / "release.json").read_text())["release"])
    return None


def make(a: argparse.Namespace) -> Path:
    file = home() / "backup.key"
    if not file.exists():
        raise Failed("There is no key yet. Make it with `backup.py key`, and keep the half it shows.")
    to = Path(a.to)
    if not to.is_dir():
        raise Failed(f"{to} isn't a folder, or what it is on isn't mounted.")
    projects = list(dict.fromkeys(a.project))
    name = a.name or re.sub(r"[^A-Za-z0-9_-]", "-", f"{socket.gethostname()}-{projects[0]}")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise Failed("A backup's name has letters, digits, - and _ only.")
    lock = os.open(home() / "backup.lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Failed("Another backup is still being made. If it hangs, see whether the disk it goes to still answers.") from None
    here = look_around(projects, [*a.also, str(file)], a.leave)
    began = dt.datetime.now(dt.UTC)
    tool = tool_image(here)
    first, last = ([v for v, late in here.volumes.items() if late is x] for x in (False, True))
    going = [c for c in here.containers if c["State"]["Running"]]
    manifest = {
        "projects": projects, "compose": here.compose, "paths": here.paths, "links": here.links, "left": a.leave,
        "stages": [x for x in (first, last) if x],
        "run": {p: [labels(c)[SERVICE] for c in going if labels(c)[PROJECT] == p] for p in projects},
        "pieces": {x: [[labels(c)[PROJECT], labels(c)[SERVICE]] for c in here.containers if runs(c, x)]
                   for x in ("helm", "dispatch")},
        "tool": tool, "saved_as": {x: own_name(x) for x, far in here.images.items() if far and a.all_images},
    }  # fmt: skip
    head = {"made": began.isoformat(timespec="seconds"), "machine": socket.gethostname(), "projects": projects,
            "release": release_of(projects), "images": sorted(here.images)}  # fmt: skip
    stem = f"{name}-{began:%Y%m%dT%H%M%SZ}"
    work = Path(a.work or to) / f".{stem}.part"
    stood: list[float] = []
    try:
        with open(os.open(work, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            into = sealed.Sealing(out, file.read_text(), head)
            into.part(iter([json.dumps(manifest).encode()]))
            files = tar(tool, ["-v", "/:/host:ro"], "/host", [x.lstrip("/") for x in here.paths])
            copies = [tar(tool, [x for i, v in enumerate(stage) for x in ("-v", f"{v}:/v/{i}:ro")], "/v", ["."])
                      for stage in manifest["stages"]]  # fmt: skip
            for p in (files, *copies):
                ready(p)
            # The files go with the stores, since some of them may be stores too. The historian's store is copied after the
            # others: NATS keeps what it is sent, and sends it again after a rebuild
            late = copies[len(copies) - bool(last) :]
            every = [c["Id"] for c in here.containers]
            its = [c["Id"] for c in here.containers if {m.get("Name") for m in c["Mounts"]} & set(last)]
            total = 0
            for group, ids in (([files, *copies[: len(copies) - len(late)]], every), (late, its)):
                if not group:
                    continue
                t = time.monotonic()
                with still(tool, ids):
                    for p in group:
                        total += into.part(read(p, t + STILL))
                stood.append(time.monotonic() - t)
            into.close()
        local = [] if a.no_images else [x for x, far in here.images.items() if not far or a.all_images]
        if local:
            saved_as: dict[str, str] = {} if a.no_images else manifest["saved_as"]
            try:
                for image, own in saved_as.items():
                    docker("tag", image, own)
                docker("save", "-o", str(to / f".{stem}.images"), *(saved_as.get(x, x) for x in local))
            finally:
                if saved_as:
                    docker("rmi", *saved_as.values(), check=False)
            (to / f".{stem}.images").replace(to / f"{stem}.images.tar")
        done = to / f"{stem}.backup"
        half = to / f".{stem}.copy"
        shutil.move(work, half)
        half.replace(done)
    finally:
        for x in (work, to / f".{stem}.images", to / f".{stem}.copy"):
            x.unlink(missing_ok=True)
    rest = f"The pieces stood still for {max(stood, default=0):.1f} seconds."
    print(f"{done}: {size(done.stat().st_size)}, from {size(total)}. {rest}")
    if a.no_images and (gone := [x for x, far in here.images.items() if not far]):
        print(f"Not in it, and no registry has them: {', '.join(gone)}")
    if a.keep:
        of_this = re.compile(rf"{re.escape(name)}-\d{{8}}T\d{{6}}Z\.backup")
        for old in sorted(x for x in to.iterdir() if of_this.fullmatch(x.name))[: -a.keep]:
            old.with_suffix(".images.tar").unlink(missing_ok=True)
            old.unlink()
    return done


# Put it back


def look(a: argparse.Namespace) -> None:
    with open(a.file, "rb") as f:
        head = sealed.head_of(f)
    made = dt.datetime.fromisoformat(head["made"])
    print(f"Made {said(made)}, {ago(made)} ago, on {head['machine']}, of {', '.join(head['projects'])}"
          + (f", at release {head['release']}" if head["release"] else "") + ".")
    for x in head["images"]:
        print(f"  {x}")


def moment(text: str, made: dt.datetime) -> dt.datetime:
    """When the old machine stopped, as a person says it: in this machine's time zone unless it names one."""
    try:
        t = dt.datetime.fromisoformat(text.strip())
    except ValueError:
        raise Failed(f"{text!r} isn't a time. Write it as 2027-01-31 14:05.") from None
    t = t.astimezone()
    now = dt.datetime.now(dt.UTC)
    if not made <= t <= now:
        raise Failed(f"It can't have stopped at {said(t)}: the backup was made {said(made)}, and it is {said(now)} now.")
    return t


def in_the_way(manifest: dict[str, Any]) -> list[str]:
    """What is on this machine already that the backup would have to overwrite."""
    out = [f"the project {p} has containers" for p in manifest["projects"]
           if docker("ps", "-aq", "--filter", f"label={PROJECT}={p}").stdout.strip()]
    for x in (*manifest["paths"], *manifest["links"], *(str(x) for x in kept(manifest).values())):
        try:
            os.lstat(x)
        except FileNotFoundError:
            continue
        except PermissionError:
            raise Failed(f"You can't see whether there is a {x} here. Run this as root.") from None
        if not (os.path.islink(x) and os.readlink(x) == manifest["links"].get(x)):
            out.append(f"there is a {x}")
    have = set(docker("volume", "ls", "-q").stdout.split())
    return out + [f"there is a volume {v}" for stage in manifest["stages"] for v in stage if v in have]


def kept(manifest: dict[str, Any]) -> dict[str, Path]:
    """Where the Compose file of each project goes: with its secrets filled in, and the images it was backed up with."""
    return {p: home() / "rebuilt" / f"{p}.json" for p in manifest["projects"]}


def untar(image: str, mounts: list[str], where: str, data: Iterator[bytes], *more: str) -> None:
    p = subprocess.Popen(
        ["docker", *ONCE, *mounts, "--entrypoint", "tar", image, "--numeric-owner", "-C", where, *more, "-xpf", "-"],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)  # fmt: skip
    assert p.stdin and p.stderr
    with contextlib.suppress(BrokenPipeError):
        for x in data:
            p.stdin.write(x)
        p.stdin.close()
    if p.wait():
        raise Failed(f"It couldn't be put back: {p.stderr.read().decode(errors='replace')[-1000:]}")


@contextlib.contextmanager
def opened(file: Path, person: str) -> Iterator[tuple[sealed.Opened, dict[str, Any]]]:
    with open(file, "rb") as f:
        got = sealed.Opened(f, person)
        yield got, json.loads(b"".join(got.part()))


def owners_first(compose: dict[str, dict[str, Any]]) -> list[str]:
    """The projects, each after those whose networks it uses."""
    owns = {p: {n["name"] for n in (c.get("networks") or {}).values() if not n.get("external")} for p, c in compose.items()}
    uses = {p: {n["name"] for n in (c.get("networks") or {}).values() if n.get("external")} for p, c in compose.items()}
    out: list[str] = []
    while left := [p for p in compose if p not in out]:
        out.append(next((p for p in left if not any(uses[p] & owns[q] for q in left if q != p)), left[0]))
    return out


class Rebuild:
    """One backup on its way back to a machine."""

    def __init__(self, file: Path, person: str) -> None:
        self.file, self.person = file, person
        with opened(file, person) as (got, manifest):
            for _ in range(1 + len(manifest["stages"])):
                for _data in got.part():
                    pass
            got.end()
        self.manifest, self.made = manifest, dt.datetime.fromisoformat(got.head["made"])
        self.files = kept(manifest)
        self.order = owners_first(manifest["compose"])
        self.held_back: list[list[str]] = []  # what isn't started, since it could do harm
        self.notes: list[str] = []

    def compose(self, project: str, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return docker("compose", "-p", project, "-f", str(self.files[project]), *args, check=check)

    def put_back(self) -> None:
        """Every file and store in its place, and a container for each service. Nothing runs yet."""
        images = self.file.with_suffix(".images.tar")
        if images.exists():
            docker("load", "-i", str(images))
        tool, confs = self.manifest["tool"], self.manifest["compose"]
        here = {x: name for x, name in self.manifest.get("saved_as", {}).items()
                if docker("image", "inspect", x, check=False).returncode
                and not docker("image", "inspect", name, check=False).returncode}  # fmt: skip
        tool = here.get(tool, tool)
        for conf in confs.values():
            for s in conf["services"].values():
                s["image"] = here.get(s["image"], s["image"])
        (home() / "rebuilt").mkdir(parents=True, exist_ok=True)  # before the next line makes its folder as root
        with opened(self.file, self.person) as (got, _):
            untar(tool, ["-v", "/:/host"], "/host", got.part(), "--keep-old-files")
            for link, to in self.manifest["links"].items():
                if not os.path.lexists(link):
                    make_it = 'mkdir -p "$(dirname "$2")" && ln -s "$1" "$2"'
                    docker(*ONCE, "-v", "/:/host", "--entrypoint", "sh", tool, "-c", make_it, "sh", to, f"/host{link}")
            for p, conf in confs.items():
                private(self.files[p], json.dumps(conf, indent=1))
            nets = [n for conf in confs.values() for n in (conf.get("networks") or {}).values()]
            own = {n["name"] for n in nets if not n.get("external")}
            for n in {n["name"] for n in nets} - own:
                if docker("network", "inspect", n, check=False).returncode:
                    docker("network", "create", n)
            for v in {v["name"] for conf in confs.values() for v in (conf.get("volumes") or {}).values() if v.get("external")}:
                docker("volume", "create", v)  # one that is there stays as it is
            for p in self.order:
                print(f"Making the containers of {p} ...", flush=True)
                self.compose(p, "create")
            for stage in self.manifest["stages"]:
                untar(tool, [x for i, v in enumerate(stage) for x in ("-v", f"{v}:/v/{i}")], "/v", got.part())
            got.end()

    def say(self, project: str, service: str, *words: str) -> tuple[dict[str, Any], str]:
        """What a piece's own command answers, asked on its store before the piece is started, or what was wrong."""
        ask = ["-f", str(self.files[project]), "run", "--rm", "-T", "--no-deps", service, *words]
        try:
            got = docker("compose", "-p", project, *ask, check=False, timeout=300)
        except subprocess.TimeoutExpired:
            return {}, "it didn't answer within five minutes"
        if got.returncode:
            return {}, got.stderr.strip()[-400:] or "no reason given"
        try:
            return dict(json.loads(got.stdout[got.stdout.index("{") :])), ""
        except ValueError:
            return {}, f"it answered {got.stdout.strip()[-400:]!r}"

    def leave_off(self, project: str, service: str, why: str, wrong: str) -> None:
        self.held_back.append([project, service])
        self.notes.append(f"{service} of {project} is NOT started, since {why}: {wrong}\nTo start it all the same: "
                          f"docker compose -p {project} -f {self.files[project]} up -d {service}")  # fmt: skip

    def hold(self, project: str, service: str, by: str) -> None:
        """Helm runs nothing until a person has looked."""
        why = f"Put back from the backup of {said(self.made)}. Helm doesn't know what ran since"
        told, wrong = self.say(project, service, "helm", "hold-all", "--by", by, "--reason", why)
        if wrong:
            return self.leave_off(project, service, "its commands couldn't be held, so some might run by themselves", wrong)
        self.notes.append(f"Helm holds every command, in {by}'s name. Lift the hold once you have looked at the equipment.\n"
                          "Nothing runs by itself then: what was asked for before still needs its approval.")  # fmt: skip
        for c in told["waiting"]:
            self.notes.append(f"  was waiting for approval: {c['action']} on {c['target']}, by {c['requested_by']}")

    def quiet(self, project: str, service: str, stopped: dt.datetime) -> None:
        """Dispatch pages nobody about what they may have answered, for an hour."""
        told, wrong = self.say(project, service, "dispatch", "rebuilt", "--stopped", stopped.isoformat())
        if wrong:
            return self.leave_off(project, service, "it might page people again about what they have answered", wrong)
        until = said(dt.datetime.fromisoformat(told["until"]))
        self.notes.append(f"{len(told['cases'])} case(s) were open in the backup. Go through them, and close what is done.\n"
                          f"What is still open at {until} pages again:")  # fmt: skip
        for c in told["cases"]:
            steps = ", ".join(f"{x['title']} ({x['assignee'] or x['queue'] or 'nobody'})" for x in c["steps"])
            since = said(dt.datetime.fromisoformat(c["opened"]))
            self.notes.append(f"  {c['title']}, at {c['site']}, opened {since}: {steps or 'no open step'}")

    def start(self) -> list[str]:
        """What doesn't run."""
        slow = []
        for p in self.order:
            print(f"Starting {p} ...", flush=True)
            off = {s for q, s in self.held_back if q == p}
            go = [s for s in self.manifest["run"][p] if s not in off]
            conf = json.loads(self.files[p].read_text())
            for s in conf["services"].values():  # Compose starts what a service depends on, named or not
                s["depends_on"] = {k: v for k, v in s["depends_on"].items() if k in go}
            conf["services"] = {k: v for k, v in conf["services"].items() if k not in off}
            first = self.files[p].with_suffix(".start.json")
            private(first, json.dumps(conf))
            try:
                up = ["up", "-d", "--no-recreate", "--wait", "--wait-timeout", "300", *go]
                got = docker("compose", "-p", p, "-f", str(first), *up, check=False)
            finally:
                first.unlink()
            if got.returncode:
                slow.append(f"Not all of {p} runs: {got.stderr.strip()[-600:]}")
        return slow


def restore(a: argparse.Namespace) -> None:
    look(a)
    person = Path(a.key_file).read_text() if a.key_file else getpass.getpass("Your half of the key (it isn't shown): ")
    print("Reading all of it once, before anything is changed ...", flush=True)
    it = Rebuild(Path(a.file), person)
    made, manifest = it.made, it.manifest
    if there := in_the_way(manifest):
        raise Failed("This machine isn't empty: " + "; ".join(there) + ".\nNothing was changed. A backup only goes on a machine "
                     "without these, so that it never replaces something newer.")  # fmt: skip
    helm, dispatch = manifest["pieces"]["helm"], manifest["pieces"]["dispatch"]
    stopped, by = None, ""
    if dispatch:
        print("\nWhen did the old one stop? Nobody is paged for an hour about what began before then, since they may\n"
              "have answered it. If you don't know, say the latest time at which it may still have run.")  # fmt: skip
        stopped = moment(a.stopped or input("It stopped at, such as 2027-01-31 14:05: "), made)
    if helm and not (by := a.by or input("Who are you, as Helm knows you? It holds every command in your name: ").strip()):
        raise Failed("Helm takes a hold from a person only.")
    stores = sum(len(x) for x in manifest["stages"])
    print(f"\nThis puts back {', '.join(manifest['projects'])} as of {said(made)}: {stores} stores, "
          f"and {len(manifest['paths'])} files and folders in their old places.")  # fmt: skip
    if not a.yes and input("Go on? (yes/no): ").strip().lower() != "yes":
        raise Failed("Nothing was changed.")
    began = time.monotonic()
    try:
        it.put_back()
    except (Failed, sealed.Unreadable, OSError) as e:
        raise Failed(f"{e}\n\nIt stopped halfway, and nothing was started. To begin again, empty the machine first: "
                     "`docker compose -p <project> down -v`,\nand take away what it has put back of: "
                     + ", ".join([*manifest["paths"], *(str(x) for x in kept(manifest).values())])) from None  # fmt: skip
    for p, s in helm:
        it.hold(p, s, by)
    for p, s in dispatch:
        assert stopped
        it.quiet(p, s, stopped)
    slow = it.start()
    took = int(time.monotonic() - began)
    gap = f"between {said(made)} and {said(stopped)}" if stopped else f"after {said(made)}"
    print(f"\nIt is back, as of {said(made)}, which is {ago(made)} ago. That took {took // 60} min {took % 60} s.\n\n"
          f"What people did {gap} is lost: cases, answers, shelved alarms, approvals\nand changed settings. "
          "What other sites sent in that time comes again by itself, for as long as they keep it.\n")  # fmt: skip
    if manifest["left"]:
        it.notes.append(f"Left out of the backup on purpose, so it isn't here, or is empty: {', '.join(manifest['left'])}")
    print("\n".join([*slow, *it.notes]))
    if slow or it.held_back:
        raise Failed("\nNot everything runs yet. `docker compose -p <project> ps -a` and `logs` say more.")


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = p.add_subparsers(dest="step", required=True)
    sub.add_parser("key", help="make the key of this machine's backups, and show the half to keep elsewhere")
    m = sub.add_parser("make", help="make a backup")
    m.add_argument("--project", action="append", required=True,
                   help="a Compose project, such as ops-os-shed. More than once for all that belongs together")  # fmt: skip
    m.add_argument("--to", required=True, help="the folder it goes in, on another machine's disk")
    m.add_argument("--also", action="append", default=[], help="a file or folder besides what the containers are started from")
    m.add_argument("--leave", action="append", default=[], help="a mounted folder, a volume, or a service without a container")
    m.add_argument("--keep", type=int, help="how many to keep in that folder (default: all)")
    m.add_argument("--name", help="what its file is called (default: the machine and the first project)")
    m.add_argument("--work", help="a folder on this machine to write it in first, when --to is slow")
    m.add_argument("--all-images", action="store_true", help="with every image, for a place without internet")
    m.add_argument("--no-images", action="store_true", help="without the images that only this machine has")
    for name, what in (("look", "say when a backup was made, and of what"), ("restore", "put it back, on an empty machine")):
        s = sub.add_parser(name, help=what)
        s.add_argument("file")
    s.add_argument("--key-file", help="a file with your half of the key (default: it is asked for)")
    s.add_argument("--stopped", help="when the old machine stopped, such as '2027-01-31 14:05'")
    s.add_argument("--by", help="who you are, for the hold on Helm's commands")
    s.add_argument("--yes", action="store_true", help="don't ask")
    a = p.parse_args()
    step: dict[str, Callable[[argparse.Namespace], Any]] = {"key": key, "make": make, "look": look, "restore": restore}
    try:
        step[a.step](a)
    except (Failed, sealed.Unreadable, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
