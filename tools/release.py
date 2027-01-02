"""Make a release of Ops OS: every piece at one commit, tested together, with an image of each.

    python tools/release.py plan                    # release.json: a name, and each piece's commit on main now
    python tools/release.py fetch ..                # those commits beside this repo, each with Relay's client at Relay's commit
    python tools/release.py libraries ..            # note the libraries in each piece's .venv, which the drills ran with
    python tools/release.py build ..                # an image of each, from what was fetched, with those libraries
    python tools/release.py try ..                  # start each image, and wait until it answers
    python tools/release.py publish                 # push the images, and write their digests into release.json
    python tools/release.py notes                   # what is in it, as Markdown

``.github/workflows/release.yml`` runs these in order, with the drills between ``libraries`` and ``build``. ``release.json`` is
the release: a site needs nothing else to run what was tested. This needs only Python, git, uv and docker. See
https://areed145.github.io/relay/how-to/make-a-release/.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import time
import tomllib
from collections.abc import Iterable
from pathlib import Path
from typing import Any

PIECES = ("lattice", "relay", "sigint", "dispatch", "helm", "seer", "dossier", "badge", "conn")
OWNER = "areed145"
NATS = "2.14.11"  # what a site gets. sync_devkit.py writes it to where every repo's tests, drills and dev container get NATS
INFLUXDB = "2.7.12"  # the place for readings at a site that works alone. deploy/site/trial.py runs it, and no drill does
POCKET_ID = "3.5.0"  # signs people in at a hub that has nothing for it. deploy/site/trial_passkeys.py runs it, and no drill does
TAG = "ops-os-"  # a release's tag in this repo is this and its name
CLIENT = re.compile(rf"(relay-bus(?:\[[\w,]+\])? @ git\+https://github\.com/{OWNER}/relay)(?:\.git)?(?:@[\w./-]+)?(?=[\"'\s;])")
COMMIT = re.compile(r"[0-9a-f]{40}")
LIBRARIES = "libraries"  # the folder of a file for each piece: name==version, a line for each library
IN_IMAGE = "ops-os-libraries.txt"

Release = dict[str, Any]


class Failed(Exception):
    """This step didn't work; the message is for a person."""


def run(*cmd: str, cwd: Path | None = None) -> str:
    try:
        done = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    except OSError as e:  # no such folder, or no docker
        raise Failed(str(e)) from None
    if done.returncode:
        last = (done.stderr.strip() or done.stdout.strip())[-1500:]
        raise Failed(f"{' '.join(cmd[:3])}: {last}")
    return done.stdout.strip()


def url(piece: str) -> str:
    return f"https://github.com/{OWNER}/{piece}"


def next_name(today: dt.date, tags: Iterable[str]) -> str:
    """The day, and a number from the second of that day on: 2027.01.05, then 2027.01.05.2."""
    day = f"{today:%Y.%m.%d}"
    taken = {t.removeprefix(TAG) for t in tags}
    names = (day if n == 1 else f"{day}.{n}" for n in range(1, len(taken) + 2))
    return next(n for n in names if n not in taken)


def plan(use: dict[str, str]) -> Release:
    """Each piece at its main branch, or at the commit that ``use`` names."""
    for piece, commit in use.items():
        if piece not in PIECES:
            raise Failed(f"there is no piece {piece}: {', '.join(PIECES)}")
        if not COMMIT.fullmatch(commit):
            raise Failed(f"{piece}: give the whole commit, not {commit!r}")
    tags = [line.split("refs/tags/")[1] for line in run("git", "ls-remote", "--tags", url("relay"), f"{TAG}*").splitlines()]
    pieces = {}
    for piece in PIECES:
        commit = use.get(piece) or run("git", "ls-remote", url(piece), "refs/heads/main").split("\t")[0]
        if not commit:
            raise Failed(f"{piece} has no main branch")
        pieces[piece] = {"commit": commit}
    name = next_name(dt.datetime.now(dt.UTC).date(), tags)
    others = {"nats": {"version": NATS}, "influxdb": {"version": INFLUXDB}, "pocket-id": {"version": POCKET_ID}}
    return {"release": name, "takes": ["joins"], **others, "pieces": pieces}  # what a bundle can have that older ones can't


def pin(text: str, commit: str) -> str:
    """Relay's client at one commit: without it, each build takes whatever Relay's main is at that moment."""
    pinned = CLIENT.sub(rf"\1@{commit}", text)
    if pinned.count(f"{OWNER}/relay") != pinned.count(f"{OWNER}/relay@{commit}"):
        raise Failed("Relay's client is named in a way that tools/release.py doesn't know")
    return pinned


def fetch(release: Release, root: Path) -> None:
    relay = release["pieces"]["relay"]["commit"]
    for piece, one in release["pieces"].items():
        folder = root / piece
        if not folder.exists():
            run("git", "init", "-q", str(folder))
            run("git", "fetch", "-q", "--depth", "1", url(piece), one["commit"], cwd=folder)
            run("git", "checkout", "-q", "--detach", "FETCH_HEAD", cwd=folder)
        at(piece, one["commit"], folder)
        if piece != "relay":  # Relay's own file names itself only by its package name
            project = folder / "pyproject.toml"
            project.write_text(pin(project.read_text(), relay))
        one["version"] = tomllib.loads((folder / "pyproject.toml").read_text())["project"]["version"]


def at(piece: str, commit: str, folder: Path) -> None:
    """Stops when the folder isn't what the release names, or holds a change that is in no commit."""
    head = run("git", "rev-parse", "HEAD", cwd=folder)
    if head != commit:
        raise Failed(f"{folder} is at {head[:7]}, and the release has {piece} at {commit[:7]}")
    changed = [f for f in run("git", "diff", "--name-only", "HEAD", cwd=folder).splitlines() if f != "pyproject.toml"]
    if changed:
        raise Failed(f"{folder} has changes of its own: {', '.join(changed)}")


def image(piece: str, release: Release) -> str:
    """The release's own name for a piece's image: ``ghcr.io/areed145/lattice`` could be anything."""
    return f"ghcr.io/{OWNER}/ops-os-{piece}:{release['release']}"


def libraries(release: Release, root: Path) -> None:
    (root / LIBRARIES).mkdir(exist_ok=True)
    for piece in release["pieces"]:
        found = run("uv", "pip", "freeze", "-p", str(root / piece / ".venv" / "bin" / "python"))
        lines = [line for line in found.splitlines() if re.fullmatch(r"[\w.-]+==\S+", line)]  # not the pieces' own code
        if not lines:
            raise Failed(f"{piece} has nothing installed: run make install in it first")
        (root / LIBRARIES / f"{piece}.txt").write_text("\n".join(lines) + "\n")


def dockerfile(text: str) -> str:
    """The piece's own, with pip held to the versions that the drills ran with, also for what is added to the image later."""
    lines = text.splitlines()
    first = [i for i, line in enumerate(lines) if line.upper().startswith("FROM ")]
    if len(first) != 1:
        raise Failed("a Dockerfile with more than one FROM: tools/release.py doesn't know where pip runs")
    lines[first[0] + 1 : first[0] + 1] = [f"COPY {IN_IMAGE} /etc/{IN_IMAGE}", f"ENV PIP_CONSTRAINT=/etc/{IN_IMAGE}"]
    return "\n".join(lines) + "\n"


def build(release: Release, root: Path) -> None:
    relay = release["pieces"]["relay"]["commit"]
    for piece, one in release["pieces"].items():
        folder = root / piece
        at(piece, one["commit"], folder)
        project = (folder / "pyproject.toml").read_text()
        if piece != "relay" and project != pin(project, relay):
            raise Failed(f"{piece} isn't at this release's Relay client: run fetch first")
        tested = root / LIBRARIES / f"{piece}.txt"
        if not tested.exists():
            raise Failed(f"nothing says which libraries {piece} was tested with: run libraries first")
        (folder / IN_IMAGE).write_text(tested.read_text())
        made = folder / "Dockerfile.ops-os"
        made.write_text(dockerfile((folder / "Dockerfile").read_text()))
        labels = {
            "org.opencontainers.image.source": url("relay"),  # the repo whose workflow may push it
            "org.opencontainers.image.url": f"{url(piece)}/tree/{one['commit']}",
            "org.opencontainers.image.revision": one["commit"],
            "org.opencontainers.image.version": release["release"],
        }
        args = [a for k, v in labels.items() for a in ("--label", f"{k}={v}")]
        # COMMIT: for a piece that shows its version (Conn's menu). Docker only warns when a Dockerfile doesn't take it.
        commit = f"COMMIT={one['commit']}"
        run(
            "docker",
            "build",
            "-q",
            "--pull",
            "-f",
            str(made),
            "--build-arg",
            commit,
            *args,
            "-t",
            image(piece, release),
            str(folder),
        )
        print(f"built {image(piece, release)}", flush=True)


def try_out(release: Release, root: Path, wait: float = 90) -> None:
    """Starts each image beside the release's NATS, and waits until its own health check gets an answer.

    None has any settings but Relay, which has those of its example.
    """
    nats = f"ops-os-try-{release['release']}"
    run("docker", "run", "-d", "--rm", "--name", nats, f"nats:{release['nats']['version']}-alpine", "-js")
    names = {piece: f"{nats}-{piece}" for piece in release["pieces"]}
    try:
        for piece, name in names.items():
            # Each in NATS's network, where localhost:4222 is NATS and no two pieces have the same port. An empty setting
            # for the config file starts a piece without one.
            own = ["-e", f"{piece.upper()}_CONFIG=", "--health-interval", "2s", "--network", f"container:{nats}"]
            if piece == "relay":  # it doesn't start without a list of domains; the example's paths count from where it starts
                home, examples = "/var/lib/relay", (root / "relay" / "examples").resolve()
                own += ["-w", home, "-v", f"{examples}:{home}/examples:ro", "-e", "RELAY_CONFIG=examples/relay.local.yaml"]
            run("docker", "run", "-d", "--name", name, *own, image(piece, release))
        end = time.monotonic() + wait
        left = dict(names)
        while left:
            for piece, name in list(left.items()):
                state = json.loads(run("docker", "inspect", "-f", "{{json .State}}", name))
                if state["Running"] and state["Health"]["Status"] == "healthy":
                    del left[piece]
                    print(f"{piece} answers", flush=True)
                elif not state["Running"] or time.monotonic() > end:
                    log = subprocess.run(["docker", "logs", "--tail", "20", name], capture_output=True, text=True)
                    raise Failed(f"{piece} {'does not answer' if state['Running'] else 'stopped'}:\n{log.stdout}{log.stderr}")
            time.sleep(1)
    finally:
        subprocess.run(["docker", "rm", "-f", *names.values(), nats], capture_output=True)


def publish(release: Release) -> None:
    """Every image is built and tried before the first is pushed, and nothing names them until release.json does."""
    for piece, one in release["pieces"].items():
        name = image(piece, release)
        push(name)
        one["image"] = digest(name)
        print(f"pushed {one['image']}", flush=True)
    nats = f"nats:{release['nats']['version']}-alpine"
    release["nats"]["image"] = digest(nats)  # the one that ``try`` pulled: the tag may have moved since
    for other, name in (("influxdb", "influxdb:{}"), ("pocket-id", "pocketid/pocket-id:v{}")):
        name = name.format(release[other]["version"])
        run("docker", "pull", "-q", name)
        release[other]["image"] = digest(name)


def push(name: str, wait: float = 15) -> None:
    """GitHub makes the package on the first push of a new name, and refuses that push. The next one works."""
    try:
        run("docker", "push", "-q", name)
    except Failed as e:
        if "denied" not in str(e):
            raise
        print(f"{name} was refused, as the first push of a new image is. Once more in {wait:.0f} s.", flush=True)
        time.sleep(wait)
        run("docker", "push", "-q", name)


def digest(name: str) -> str:
    repo = name.rpartition(":")[0]
    found = json.loads(run("docker", "image", "inspect", "-f", "{{json .RepoDigests}}", name))
    one = next((d for d in found if d.startswith(f"{repo}@sha256:")), None)
    if not one:
        raise Failed(f"no digest for {name}")
    return str(one)


def notes(release: Release, last: Release | None) -> str:
    lines = [
        f"Every piece at one commit. All the drills passed on these together, with NATS {release['nats']['version']}.",
        "",
        "| Piece | Version | Commit | Since the last release |",
        "|---|---|---|---|",
    ]
    for piece, one in release["pieces"].items():
        commit = one["commit"]
        was = ((last or {}).get("pieces", {}).get(piece) or {}).get("commit")
        since = "the first" if not was else "unchanged" if was == commit else f"[changes]({url(piece)}/compare/{was}...{commit})"
        link = f"[{commit[:7]}]({url(piece)}/tree/{commit})"
        lines.append(f"| {piece.capitalize()} | {one.get('version', '')} | {link} | {since} |")
    return "\n".join([*lines, "", "`release.json` has each image by its digest."])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=["plan", "fetch", "libraries", "build", "try", "publish", "notes"])
    p.add_argument("root", nargs="?", type=Path, help="fetch, libraries, build, try: the folder that holds the pieces' repos")
    p.add_argument("--file", type=Path, default=Path("release.json"), help="the release (default: release.json)")
    p.add_argument("--use", action="append", default=[], metavar="PIECE=COMMIT", help="plan: a piece at this commit, not at main")
    p.add_argument("--last", type=Path, help="notes: the release before, if there is one")
    a = p.parse_args(argv)
    if a.step in ("fetch", "libraries", "build", "try") and not a.root:
        p.error(f"{a.step} needs the folder that holds the pieces' repos")
    try:
        if a.step == "plan":
            release = plan(dict(u.partition("=")[::2] for u in a.use))
        else:
            release = json.loads(a.file.read_text())
        if a.step == "fetch":
            fetch(release, a.root)
        elif a.step == "libraries":
            libraries(release, a.root)
        elif a.step == "build":
            build(release, a.root)
        elif a.step == "try":
            try_out(release, a.root)
        elif a.step == "publish":
            publish(release)
        elif a.step == "notes":
            last = json.loads(a.last.read_text()) if a.last and a.last.exists() else None
            print(notes(release, last))
    except Failed as e:
        print(f"{a.step}: {e}", file=sys.stderr)
        return 1
    if a.step in ("plan", "fetch", "publish"):
        a.file.write_text(json.dumps(release, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
