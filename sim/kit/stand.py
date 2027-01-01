"""Try a synthetic site on one machine, a month in minutes: real pieces, the simulator, and a clock that runs faster.

    sigint/.venv/bin/python relay/sim/kit/stand.py relay/sim/toy                       # four weeks, an upset in each
    sigint/.venv/bin/python relay/sim/kit/stand.py relay/sim/toy --seed 7 --start 2026-11-29 --only 2    # one of them again

It starts every piece from nothing, as a drill does (``drill/kit``), with a stand-in for the historian, and onboards
the site. The site then lives through its weeks. Around each upset, everything runs at ``--rate`` times real time
(60). Between upsets the pieces are stopped, the clock is put forward, and they start again: the world catches up on
the days between and writes them to the historian, and Sigint reads them all. So a quiet week is judged too, but only
once it is over.

Nothing here can reach a real site or a phone: every address is this machine's, and the phones are the simulator's. A
page to anyone who isn't in the crew rings the drill kit's stand-in pager, and fails the run.

It needs what a drill needs (see ``drill/README.md``), and a C compiler for the clock. Exit 0 when every upset passed.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "drill" / "kit")]
import drillkit  # noqa: E402
from drillkit import RELAY, Stack, section, step  # noqa: E402
from score import by_the_clock  # noqa: E402
from upsets import WEEK, Upsets  # noqa: E402
from world import RATE, clock, keeps_up  # noqa: E402

from packs import beside  # noqa: E402

REAL = ("nats", "nats-leaf", "historian", "node-historian")  # these keep real time: Go doesn't use the C library's clock
BEFORE = 2.5 * 3600  # simulated seconds from when the pieces start to an upset, to read the days between
SKIPPED = 20 * 60  # and more for each week that --only passes over, which Sigint also has to read first


class Stand(Stack):
    """The drill kit's stack, on a clock of its own."""

    def __init__(self, folder: Path, args: argparse.Namespace, at: float) -> None:
        super().__init__(folder, args)
        self.measured = args.rate is None
        if self.measured:
            args.rate = RATE
        self.at(at)
        self.lib = self.state / "fastclock.so"
        source = RELAY / "sim" / "lake" / "fastclock.c"
        subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-o", str(self.lib), str(source), "-ldl"], check=True)
        self.secrets = {"SIM_TOKEN": "stand", "HELM_TOKEN": drillkit.TOKEN, "SIGINT_API_KEY": drillkit.TOKEN}
        self.secrets["SIMS_PRACTICE_TOKEN"] = "stand"
        crew = yaml.safe_load((folder / "crew.yaml").read_text())["people"]
        self.secrets |= {f"CREW_{p.upper()}": f"stand-{p}" for p in crew}  # what each of them comes to Conn with
        self.simulator = [sys.executable, str(HERE / "simulate.py"), str(folder), "--state", str(self.state / "sim")]
        self.simulator += ["--seed", args.seed]

    def at(self, sim: float) -> None:
        """What the clock says from now on, for whatever starts from now on."""
        self.fast = {"FASTCLOCK_RATE": f"{self.args.rate:g}", "FASTCLOCK_REAL": str(int(time.time()))}
        self.fast["FASTCLOCK_SIM"] = str(int(sim))

    def _run(self, name: str, cmd: list[str], env: dict[str, str] | None = None) -> None:
        more = {"PYTHONUNBUFFERED": "1"}
        if name == "helm":
            more["PYTHONPATH"] = str(HERE / "plugins")
        elif name == "seer" and (found := beside(self.spec.get("packs") or [], self.state / "packs")):
            more["PYTHONPATH"] = found
        if name not in REAL:
            more |= self.fast | {"LD_PRELOAD": str(self.lib)}
        super()._run(name, cmd, self.secrets | (env or {}) | more)

    def __enter__(self) -> Stand:
        try:
            self.start()
        except BaseException:  # a run that doesn't start leaves nothing behind for the next one to talk to
            self.stop()
            raise
        return self

    def start(self) -> None:
        port = self.spec["historian"]
        for name in ("historian", "node_historian"):
            if name in self.spec:
                run = name.replace("_", "-")
                self._run(run, [sys.executable, str(HERE / "historian.py"), "--port", str(self.spec[name])])
                self._wait(run, f"http://127.0.0.1:{self.spec[name]}/health")
        began = time.monotonic()
        self._run("simulator", [*self.simulator, "--history-only"])
        self._ends("simulator", 120)
        said = self.http.get(f"http://127.0.0.1:{port}/health").json()
        step(f"the world has a past: {said['readings']:,} readings of {said['series']} instruments")
        if self.measured and (rate := keeps_up(time.monotonic() - began, said["readings"])) < RATE:
            self.args.rate = rate  # from the next jump on, which comes before anything is onboarded
            step(f"this machine is slow, so its clock runs at {rate:g} simulated seconds in a real one, not {RATE:g}")
        super().start()

    def _serve_sigint(self, *more: str) -> None:
        site, source = self.onboarding.site, "influx+http://127.0.0.1:{}?org=home&bucket=readings"
        if own := self.onboarding.spec["sigint"].get("historian"):  # the site's readings are in one of its own
            file = self.state / "historians.yaml"
            file.write_text(json.dumps({"historians": {own: {"url": source.format(self.spec["historian"])}}}))
            more = ("--historians", str(file), *more)
        super()._serve_sigint(
            *("--source", source.format(self.spec["node_historian" if own else "historian"]), "--every", "1min"),
            *("--first-lookback", "30D", "--max-lookback", "40D", "--max-window", "2D"),
            *("--sink", f"relay+nats://127.0.0.1:{self.ports['nats']}?site={site}"),
            *more,
        )

    def onboard(self) -> None:
        super().onboard()
        assert self.sigint  # the drill's own runner; here Sigint's service reads the historian itself
        self.sigint.close()
        self.sigint = None

    def _ends(self, name: str, within: float) -> None:
        try:
            code = self.procs[name].wait(within)
        except subprocess.TimeoutExpired:
            raise SystemExit(f"  ✗ {name} was still running after {within:.0f} s: see {self.state / (name + '.log')}") from None
        if code:
            raise SystemExit(f"  ✗ {name} ended with {code}: see {self.state / (name + '.log')}")

    def jump(self, sim: float) -> None:
        """Stop every piece, put the clock forward, and start them again. NATS and the historian go on."""
        pieces = [n for n in self.procs if n not in REAL and n != "simulator"]
        for name in reversed(pieces):
            os.killpg(self.procs[name].pid, signal.SIGTERM)
        for name in pieces:
            try:
                self.procs[name].wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(self.procs[name].pid, signal.SIGKILL)
                self.procs[name].wait(5)
        self.at(sim)
        for name in pieces:
            log = (self.state / f"{name}.log").open("ab")
            self.envs[name] |= self.fast
            args = self.procs[name].args
            self.procs[name] = subprocess.Popen(
                args, stdout=log, stderr=subprocess.STDOUT, env=self.envs[name], start_new_session=True
            )
            leaf = self.spec["leaf"]
            url = f"http://127.0.0.1:{leaf['relay']}" if name == "relay-leaf" else self.url(name)
            self._wait(name, f"{url}/{'health' if name == 'sigint' else 'healthz'}")

    def live(self, sim_seconds: float) -> None:
        """Run the simulator until its next upset is scored."""
        log = self.state / "simulator.log"
        kept = log.read_bytes()
        self._run("simulator", [*self.simulator, "--scores", "1"])
        self._ends("simulator", sim_seconds / self.args.rate + 60)
        log.write_bytes(kept + log.read_bytes())


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("folder", type=Path, help="the site's folder, with its scenario.yaml and simulator.yaml")
    p.add_argument("--seed", default="1", help="what the whole exercise follows from")
    p.add_argument("--start", help="the day the site begins, as 2026-11-29; default so that the weeks end by today")
    p.add_argument("--weeks", type=int, default=4)
    p.add_argument("--only", type=int, help="only the upset of this week, counted from 0")
    p.add_argument("--rate", type=float, help="simulated seconds in a real one; default 60, or fewer on a slow machine")
    p.add_argument("--keep", action="store_true", help="leave it running at the end, to look at in Conn")
    p.add_argument("--state", help="the state folder; default a temporary one, removed at the end")
    p.add_argument("--report", help="also write the scores to this JSON file")
    a = p.parse_args()
    weeks = [a.only] if a.only is not None else list(range(a.weeks))
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    begins = datetime.fromisoformat(a.start).replace(tzinfo=UTC) if a.start else today - timedelta(weeks=max(weeks) + 1)
    start = begins.timestamp()
    if start + (max(weeks) + 1) * WEEK > time.time():
        p.error("the last of those weeks isn't over yet, and the clock here must not pass the present: choose an earlier --start")
    folder = a.folder.resolve()
    upsets = Upsets.read(folder, a.seed, start)
    report, a.report = a.report, None
    began = time.time()
    with Stand(folder, a, start) as s:
        lead = 2 * BEFORE + weeks[0] * SKIPPED
        s.jump(upsets[weeks[0]].at - lead)
        s.onboard()
        scores = []
        for n in weeks:
            u = upsets[n]
            section(f"Week {n + 1} of the exercise")
            if n != weeks[0]:
                s.jump(u.at - BEFORE)
            s.live(u.deadline - u.at + lead)
            [file] = [f for f in (s.state / "sim" / "scores").glob(f"{n:03d}-*.json") if not f.name.endswith(".seen.json")]
            scores.append(json.loads(file.read_text()))
            print((s.state / "sim" / "report.md").read_text().strip().split("\n\n")[-1], flush=True)
        strays = judged_quiet(s, scores)
        section(f"The exercise is over, after {(time.time() - began) / 60:.0f} minutes")
        passed = sum(x["passed"] for x in scores)
        slipped = sum(x["passed"] and not all(c["ok"] for c in x["checks"]) for x in scores)
        mark, but = "✓" if passed == len(scores) else "✗", f", {slipped} of them but for a slip of the crew's" if slipped else ""
        print(f"  {mark} {passed} of {len(scores)} upsets went as their keys have it{but}", flush=True)
        for text in strays:
            print(f"  ✗ {text}", flush=True)
        if report:
            body = {"seed": a.seed, "start": clock(start), "scores": scores, "strays": strays}
            Path(report).write_text(json.dumps(body, indent=1))
        print(f"  Any of them again: --seed {a.seed} --start {begins:%Y-%m-%d} --only <week, from 0>", flush=True)
    return 0 if passed == len(scores) and not strays else 1


def judged_quiet(s: Stand, scores: list[dict[str, Any]]) -> list[str]:
    """What happened that belongs to no upset: an alarm in a quiet week, or a page to somebody who isn't in the crew."""
    mine = {c for x in scores for c in x["cases"]}
    others = [c for c in s.cases() if c["id"] not in mine and not by_the_clock(c)]
    strays = [f"a case that belongs to no upset: '{c['title']}', {c['opened']}" for c in others]
    if port := s.spec.get("node_historian"):
        said = s.http.get(f"http://127.0.0.1:{port}/health").json()
        if said["readings"]:
            strays.append(f"{said['readings']:,} of the site's readings were written to the node's own historian")
    return strays + [f"somebody outside the crew was paged: '{x['title']}'" for x in s.pager.pages]


if __name__ == "__main__":
    sys.exit(main())
