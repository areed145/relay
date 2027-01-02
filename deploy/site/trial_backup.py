"""Tries what a backup must not miss or do, with small containers that stand in for the pieces (#744).

    python deploy/site/trial_backup.py --relay relay:trial

``trial_rebuild.py`` rebuilds a real hub. This one has what goes wrong: settings that came from a shell, links, a volume made
by hand, an image without a tag, a piece that is missing, a copy that hangs, a tool that is killed, and a Helm that can't
hold its commands.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import backup  # noqa: E402
import sealed  # noqa: E402
from trial import must, run  # noqa: E402

TOOL = [sys.executable, str(HERE / "backup.py")]
NAME, MINE, MANY = "ops-os-trial-small", "ops-os-trial-made-by-hand", "ops-os-trial-many"
WAIT = "import sys, time; time.sleep(1e6 if 'serve' in sys.argv else sys.exit('I don\\'t know that'))"
HANG = f"""
import sys, time
sys.path.insert(0, {str(HERE)!r})
import backup
with backup.still(sys.argv[1], sys.argv[2:]):
    print("still", flush=True)
    time.sleep(1e6)
"""


def paused(name: str) -> bool:
    return run("docker", "inspect", "-f", "{{.State.Paused}}", name).stdout.strip() == "true"


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--relay", required=True, help="an image of Relay, which has Python")
    p.add_argument("--nats", default="nats:2.14.11-alpine", help="an image that a registry has")
    a = p.parse_args()
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    site, far, nas = top / "site", top / "far", top / "nas"
    for x in (site, far, nas):
        x.mkdir()
    env = {"OPS_OS_HOME": str(top / "machine"), "PLACE": str(far)}
    (far / "settings.yaml").write_text("where: far\n")
    (site / "link.yaml").symlink_to("../far/settings.yaml")
    (top / "way").symlink_to(far)
    (site / "own.env").write_text("FROM_FILE=file\n")

    def piece(name: str, **more: Any) -> dict[str, Any]:
        return {"image": a.relay, "entrypoint": ["python", "-c", WAIT], "command": [name, "serve"], "init": True,
                "healthcheck": {"disable": True}, **more}  # fmt: skip

    conf: dict[str, Any] = {
        "name": NAME,
        "services": {
            "relay": piece("relay", env_file=["own.env"], environment={"PW": "${FROM_SHELL}", "PRICE": "5$$"},
                           volumes=["by-hand:/v", "./link.yaml:/etc/link.yaml:ro", f"{top}/way/settings.yaml:/etc/way.yaml:ro",
                                    "${PLACE}/settings.yaml:/etc/place.yaml:ro"],
                           depends_on=["helm"]),
            "helm": piece("helm", volumes=["helm-data:/v"]) | {"image": MANY},
            "nats": {"image": a.nats},
        },
        "volumes": {"by-hand": {"external": True, "name": MINE}, "helm-data": {}},
    }  # fmt: skip
    file = site / "compose.yaml"

    def up(shell: str = "hunter2") -> None:
        file.write_text(json.dumps(conf))
        got = run("docker", "compose", "-f", str(file), "up", "-d", "-t", "1", env={"FROM_SHELL": shell, "PLACE": str(far)})
        assert got.returncode == 0, got.stderr

    def make(*more: str) -> subprocess.CompletedProcess[str]:
        return run(*TOOL, "make", "--project", NAME, "--to", str(nas), "--name", "small", *more, env=env)

    def inside(service: str, code: str) -> str:
        return run("docker", "exec", "-u", "0", f"{NAME}-{service}-1", "python", "-c", code).stdout.strip()

    relay, helm = f"{NAME}-relay-1", f"{NAME}-helm-1"
    try:
        run("docker", "volume", "create", MINE)
        run("docker", "pull", "-q", a.nats)
        run("docker", "tag", a.relay, MANY)
        run("docker", "tag", a.nats, f"{MANY}:older")
        up()
        inside("relay", "open('/v/x','w').write('kept')")
        key = run(*TOOL, "key", env=env).stdout
        away = top / "away"
        away.write_text(next(x for x in key.splitlines() if x.startswith(sealed.PERSON)))

        run("docker", "rm", "-f", helm)
        got = make()
        must(got.returncode and "no container now for helm" in got.stderr, "a piece that is missing is noticed", got.stderr)
        got = make("--leave", "helm")
        must(got.returncode and "helm-data" in got.stderr, "and so is its store", got.stderr)
        up()
        got = make("--leave", "helm")
        must(got.returncode and "name its volume" in got.stderr, "what is there isn't said to be left out", got.stderr)
        got = make("--leave", "hlem")
        must(got.returncode and "no service, volume or folder hlem" in got.stderr, "nor is a name that is nothing", got.stderr)
        place = env.pop("PLACE")
        got = make()
        must(got.returncode and "PLACE=..." in got.stderr, "a path that only the starting shell knows is named", got.stderr)
        env["PLACE"] = place
        conf["services"]["relay"]["command"] = ["relay", "serve", "--other"]
        file.write_text(json.dumps(conf))
        got = make()
        must(got.returncode and "other command" in got.stderr, "a file that was changed since is noticed", got.stderr)
        must(not list(nas.iterdir()), "and none of those leaves anything behind", str(list(nas.iterdir())))
        up()

        ids = [run("docker", "inspect", "-f", "{{.Id}}", x).stdout.strip() for x in (relay, helm)]
        limit, backup.STILL = backup.STILL, 3
        try:
            with backup.still(a.relay, ids):
                must(paused(relay) and paused(helm), "both stand still")
                time.sleep(8)
                must(not paused(relay) and not paused(helm), "a copy that hangs doesn't keep them from going on")
            must(False, "and is refused")
        except backup.Failed:
            must(True, "and is refused")
        backup.STILL = limit
        hang = subprocess.Popen([sys.executable, "-c", HANG, a.relay, *ids], stdout=subprocess.PIPE, text=True)
        assert hang.stdout
        must(hang.stdout.readline() == "still\n" and paused(relay), "they stand still for a command")
        of_it = run("ps", "-eo", "pid,ppid").stdout.split("\n")[1:]
        for pid in [hang.pid, *(int(x.split()[0]) for x in of_it if x and int(x.split()[1]) == hang.pid)]:
            os.kill(pid, signal.SIGKILL)
        hang.wait()
        time.sleep(8)
        must(not paused(relay) and not paused(helm), "which is killed with all it started, and they go on")

        got = make("--all-images")
        must(got.returncode == 0, "a backup is made", got.stdout + got.stderr)
        assert run("docker", "compose", "-f", str(file), "down", "-v", "-t", "1").returncode == 0
        run("docker", "volume", "rm", MINE)
        for x in (site, far, top / "machine"):
            shutil.rmtree(x)
        (top / "way").unlink()
        [one] = nas.glob("*.backup")
        with tarfile.open(one.with_suffix(".images.tar")) as t:
            saved = json.load(t.extractfile("manifest.json") or sys.exit("no list of images"))
        tags = sorted(x for s in saved for x in s["RepoTags"] or [] if x.startswith(MANY))
        must(tags == [f"{MANY}:latest"], "with the image that ran, and no other version of it", str(tags))
        run("docker", "rmi", f"{MANY}:latest", f"{MANY}:older")
        digest = json.loads(run("docker", "image", "inspect", a.nats).stdout)[0]["RepoDigests"][0]
        for x in (a.nats, digest):
            run("docker", "rmi", "-f", x)
        must(run("docker", "image", "inspect", digest).returncode, "an image of a registry isn't on the machine any more")
        back = [*TOOL, "restore", str(one), "--key-file", str(away), "--by", "adam", "--yes"]
        got = run(*back, env=env)
        must(got.returncode and "helm of ops-os-trial-small is NOT started" in got.stdout,
             "it is put back, and says that Helm couldn't hold its commands", got.stdout + got.stderr)  # fmt: skip
        states = [run("docker", "inspect", "-f", "{{.State.Running}}", x).stdout.strip() for x in (relay, helm)]
        nats = run("docker", "inspect", "-f", "{{.State.Running}} {{.Config.Image}}", f"{NAME}-nats-1").stdout.split()
        must(nats[:1] == ["true"] and nats[1].startswith("ops-os-backup/"), "that image came from the backup, not the registry",
             str(nats))  # fmt: skip
        must(states == ["true", "false"], "Helm doesn't run, though Relay needs it", str(states))
        must(inside("relay", "print(open('/v/x').read())") == "kept", "the volume that was made by hand is there")
        says = inside("relay", "import os; print(*(os.environ[x] for x in ('PW','PRICE','FROM_FILE')))")
        must(says == "hunter2 5$ file", "and what came from the shell", says)
        says = inside("relay", "print(open('/etc/link.yaml').read(), open('/etc/way.yaml').read())")
        must(says.count("far") == 2, "and what the links point to", says)
        must((site / "link.yaml").is_symlink() and (top / "way").is_symlink(), "with the links themselves")
        must((site / "own.env").exists(), "and the file of a service's environment")
        print("everything passed")
    finally:
        run("docker", "compose", "-p", NAME, "down", "-v", "-t", "1")
        run("docker", "volume", "rm", "-f", MINE)
        run("docker", "rmi", f"{MANY}:latest", f"{MANY}:older")
        run("docker", "run", "--rm", "-v", f"{top}:/t", "--entrypoint", "sh", a.relay, "-c", "rm -rf /t/*")
        shutil.rmtree(top, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
