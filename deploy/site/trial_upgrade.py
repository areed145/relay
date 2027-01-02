"""Take a site that works alone to a new release and back, and to one with a piece that doesn't start (#824).

    python deploy/site/trial_upgrade.py --relay relay:trial --sigint sigint:trial --dispatch dispatch:trial

With ``--lattice``, ``--helm``, ``--seer`` and ``--conn`` too, the site is a hub, whose Helm has to hold its commands then.

It is for a throwaway machine, like ``trial.py``. Its releases are made up, and served from here: each has the images that are
given, under a name of its own. The site has no hub, and doesn't need one for this.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import yaml
from trial import TOOL, must, run

HOLDS = """
import os, urllib.request as u
ask = u.Request("http://127.0.0.1:8102/holds", headers={"Authorization": "Bearer " + os.environ["HELM_TOKEN"]})
print(u.urlopen(ask, timeout=10).read().decode())
"""
OLD, NEW, BAD = "2027.01.01", "2027.01.02", "2027.01.02.2"


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    for piece in ("relay", "sigint", "dispatch"):
        p.add_argument(f"--{piece}", required=True, help=f"the image of {piece.capitalize()} to try")
    for piece in ("lattice", "helm", "seer", "conn"):
        p.add_argument(f"--{piece}", help=f"the image of {piece.capitalize()}, for a hub")
    p.add_argument("--nats", default="nats:2.14.11-alpine")
    p.add_argument("--influxdb", default="influxdb:2.7.12")
    a = p.parse_args()
    hub = bool(a.helm)
    all_of = ("relay", "sigint", "dispatch", *(("lattice", "helm", "seer", "conn") if hub else ()))
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    site, home, web = top / "sites/shed", top / "machine", top / "web"
    site.mkdir(parents=True)
    web.mkdir()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(web)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    env, tool = {"OPS_OS_HOME": str(home), "OPS_OS_RELEASES": f"http://127.0.0.1:{srv.server_address[1]}"}, [
        sys.executable, str(TOOL)]  # fmt: skip
    at = ["docker", "compose", "-f", str(home / "shed/compose.yaml"), "--env-file", str(home / "shed/secrets.env")]
    made: list[str] = []

    def release(name: str, **others: str) -> None:
        pieces = {}
        for x in all_of:
            image = others.get(x) or f"ops-os-trial-{x}:{name}"
            if x not in others:
                assert run("docker", "tag", getattr(a, x), image).returncode == 0
            made.append(image)
            pieces[x] = {"image": image, "commit": "0", "version": "0"}
        got = {"release": name, "nats": {"image": a.nats}, "influxdb": {"image": a.influxdb}, "pieces": pieces}
        for where in (f"download/ops-os-{name}", "latest/download"):
            (web / where).mkdir(parents=True, exist_ok=True)
            (web / where / "release.json").write_text(json.dumps(got))

    def dispatch(path: str, body: dict[str, Any] | None = None) -> Any:
        token = re.search(r"(?m)^DISPATCH_TOKEN='(.+)'$", (home / "shed/secrets.env").read_text())[1]  # type: ignore[index]
        ask = urllib.request.Request(f"http://127.0.0.1:8100{path}", json.dumps(body).encode() if body else None,
                                     {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})  # fmt: skip
        return json.loads(urllib.request.urlopen(ask, timeout=30).read())

    def notes() -> list[str]:
        return sorted(x["text"] for x in dispatch("/notes"))

    def copies() -> list[str]:
        return [x for x in run("docker", "volume", "ls", "-q").stdout.split() if x.startswith("ops-os-shed_") and "-before" in x]

    def runs_on() -> dict[str, str]:
        got = run(*at, "ps", "--format", "json").stdout.splitlines()
        return {x["Service"]: x["Image"] for x in map(json.loads, got)}

    try:
        release(OLD)
        (site / "bundle.yaml").write_text("# kept\n" + yaml.safe_dump({
            "site": "shed", "project": "field", **({"size": "hub", "address": "http://127.0.0.1:8110"} if hub else {
                "size": "alone", "hub": {"site": "lake", "address": "127.0.0.1:1"}, "lattice": "http://127.0.0.1:1"}),
            "reads": {"opcua": {"address": "opc.tcp://scada.invalid:4840", "under": "x"}},
            "historian": "own", "pager": {"ntfy": "http://127.0.0.1:1"}, "people": {"jo": "x"}, "timezone": "America/Chicago",
            "store": "1GB", "release": OLD,
        }))  # fmt: skip
        got = run(*tool, "up", str(site), env=env)
        must(got.returncode == 0, "a site runs on a release", got.stdout + got.stderr)
        dispatch("/notes", {"text": "before", "by": "jo"})
        got = run(*tool, "upgrade", str(site), "--yes", env=env)
        must("is on 2027.01.01 already" in got.stdout, "there is nothing newer", got.stdout + got.stderr)
        must(run(*tool, "rollback", str(site), "--yes", env=env).returncode, "and nothing to undo")

        release(NEW)
        was = (site / "bundle.yaml").read_text()
        got = run(*tool, "upgrade", str(site), said="no\n", env=env)
        must("Nothing was changed" in got.stderr and not copies(), "without a yes it stays", got.stdout + got.stderr)
        got = run(*tool, "upgrade", str(site), "--yes", env=env)
        must(got.returncode == 0, "it goes to the new release", got.stdout + got.stderr)
        must(runs_on()["dispatch"].endswith(NEW) and notes() == ["before"], "with what it had", str(runs_on()) + str(notes()))
        must((site / "bundle.yaml").read_text() == was.replace(OLD, NEW), "and its bundle says so, and is otherwise as it was")
        dispatch("/notes", {"text": "after", "by": "jo"})
        got = run(*tool, "upgrade", str(site), "--to", OLD, "--yes", env=env)
        must(got.returncode and "is older than" in got.stderr, "an upgrade doesn't go back", got.stderr)
        kept = json.loads((home / "shed/before.json").read_text())
        (home / "shed/before.json").write_text(json.dumps(kept | {"state": "rollback"}))  # as when one is cut off
        got = run(*tool, "up", str(site), env=env)
        must("rollback didn't finish" in got.stderr, "up leaves a rollback that was cut off alone", got.stdout + got.stderr)
        got = run(*tool, "rollback", str(site), "--yes", env=env)
        must(got.returncode == 0, "a rollback does", got.stdout + got.stderr)
        if hub:
            held = run(*at, "exec", "-T", "helm", "python", "-c", HOLDS).stdout
            must("Went back to" in held, "and Helm holds every command", held)
        must("Dispatch pages nobody for an hour" in got.stdout, "without paging again", got.stdout)
        must(runs_on()["dispatch"].endswith(OLD) and notes() == ["before"], "to what it was", str(runs_on()) + str(notes()))

        bad = subprocess.run(["docker", "build", "-q", "-t", "ops-os-trial-broken:1", "-"], text=True, capture_output=True,
                             input=f'FROM {a.dispatch}\nCMD ["false"]\n')  # fmt: skip
        assert bad.returncode == 0, bad.stderr
        release(BAD, dispatch="ops-os-trial-broken:1")
        got = run(*tool, "upgrade", str(site), "--yes", env=env)
        must(got.returncode and "dispatch isn't ready" in got.stderr and "rollback" in got.stderr,
             "a piece that doesn't start stops the upgrade", got.stdout + got.stderr)  # fmt: skip
        must("sigint" not in runs_on(), "before the pieces after it")
        got = run(*tool, "upgrade", str(site), "--to", NEW, "--yes", env=env)
        must("didn't finish" in got.stderr, "the next one waits until that is settled", got.stdout + got.stderr)
        got = run(*tool, "rollback", str(site), "--yes", env=env)
        must(got.returncode == 0 and notes() == ["before"], "and it can be undone", got.stdout + got.stderr)
        (home / "shed/before.json").write_text(json.dumps(kept | {"state": "done"}))
        run("docker", "volume", "rm", *copies())
        got = run(*tool, "rollback", str(site), "--yes", env=env)
        must("aren't all there" in got.stderr and notes() == ["before"] and not copies(), "without its copies it does nothing",
             got.stdout + got.stderr)  # fmt: skip
        print("everything passed")
    except (SystemExit, AssertionError, OSError):
        print(run(*at, "logs", "--tail", "15").stdout[-8000:], file=sys.stderr)
        raise
    finally:
        srv.shutdown()
        if not os.environ.get("KEEP"):
            run(*at, "down", "-v", "--timeout", "3")
            run("docker", "volume", "rm", *copies())
            run("docker", "rmi", *set(made), "ops-os-trial-broken:1")
            shutil.rmtree(top, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
