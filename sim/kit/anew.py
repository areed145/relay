"""Begin a synthetic site anew, and keep what it was: its readings and its simulator's state.

    python sim/kit/anew.py sim/northfield --state /var/lib/relay --keep oilfield     # what it is now, under that name
    python sim/kit/anew.py sim/northfield --state /var/lib/relay --back oilfield --keep gasfield     # that one again

Run it while the site's simulator is stopped. ``--keep`` copies every reading of the site to a bucket of its own in the same
historian, called after the site and the name, where nothing expires. It compares both day by day, and only when none is
missing are the readings taken out of the live bucket, and the state moved to ``old/<name>`` in the state folder. The next
start of the simulator then writes a new month. ``--back`` brings the older one back, in place of whatever the live bucket has of
the site, such as half a month that a simulator was stopped in.

It goes a few hours of readings at a time, and waits when the historian holds too much in memory, so ten million readings take
ten minutes or so, and three with the settings of deploy/sims. If it stops halfway, run it again: what is there already isn't
copied again. Other sites' readings are only looked at, never changed. The historian has to be an InfluxDB 2, and its token one
that may make a bucket.
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sys
import time
from datetime import UTC, datetime
from math import isclose
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from historian import Patience  # noqa: E402
from simulate import settings  # noqa: E402

DAY = 86400
SLICE = DAY // 4  # copied at once
OLDEST = 400  # days back that readings are looked for. The live bucket forgets sooner
STATE = ("state.json", "scores", "report.md", "cameras.jsonl")  # what a simulator writes down
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


class Trouble(Exception):
    """Why it stopped, for whoever runs it."""


def moment(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Readings:
    """One site's readings in an InfluxDB 2."""

    def __init__(self, http: httpx.Client, org: str, site: str) -> None:
        self.http, self.org, self.site = http, org, site
        self.patience = Patience(http)

    def _ask(self, method: str, path: str, **kw: Any) -> httpx.Response:
        r = self.http.request(method, f"/api/v2/{path}", **kw)
        if r.is_error:
            raise Trouble(f"the historian refused {method} {path} ({r.status_code}): {r.text[:300]}")
        return r

    def _flux(self, text: str) -> str:
        r = self._ask(
            "POST", "query", params={"org": self.org}, json={"query": text, "type": "flux"}, headers={"Accept": "text/csv"}
        )
        if re.search(r"^,?error,", r.text, re.M):  # one that comes after the answer began has status 200
            raise Trouble(f"the historian stopped in the middle: {r.text[-300:]}")
        return r.text

    def _part(self, bucket: str, start: float, stop: float) -> str:
        between = f"range(start: {moment(start)}, stop: {moment(stop)})"
        return f'from(bucket: "{bucket}") |> {between} |> filter(fn: (r) => r.site == "{self.site}")'

    def has(self, bucket: str) -> bool:
        r = self.http.get("/api/v2/buckets", params={"org": self.org, "name": bucket})
        if r.status_code == 404:
            return False
        if r.is_error:
            raise Trouble(f"the historian can't say whether it has {bucket} ({r.status_code}): {r.text[:300]}")
        return bool(r.json()["buckets"])

    def make(self, bucket: str) -> None:
        orgs = self._ask("GET", "orgs", params={"org": self.org}).json()["orgs"]
        self._ask("POST", "buckets", json={"orgID": orgs[0]["id"], "name": bucket, "retentionRules": []})

    def _one(self, text: str) -> float:
        rows = [r for r in csv.DictReader(x for x in self._flux(text).splitlines() if x and not x.startswith("#"))]
        return sum(float(r["_value"]) for r in rows if r.get("_value"))

    def count(self, bucket: str, start: float, stop: float) -> int:
        return int(self._one(f"{self._part(bucket, start, stop)} |> count() |> group() |> sum()"))

    def adds_up(self, bucket: str, start: float, stop: float) -> float:
        return self._one(f"{self._part(bucket, start, stop)} |> sum() |> group() |> sum()")

    def same(self, one: str, other: str, start: float, stop: float) -> bool:
        a, b = (self.adds_up(bucket, start, stop) for bucket in (one, other))
        return isclose(a, b, rel_tol=1e-9, abs_tol=1e-6)

    def copy(self, source: str, to: str, start: float, stop: float) -> None:
        for n in range(int(start), int(stop), SLICE):
            self.patience.wait()
            part = self._part(source, n, min(n + SLICE, stop))
            self._flux(f'{part} |> to(bucket: "{to}", org: "{self.org}") |> count() |> group() |> sum()')  # not all of it again

    def clear(self, bucket: str, start: float, stop: float) -> None:
        # InfluxDB deletes the moment it stops at too, and a query leaves it out
        until = moment(stop - 1).replace("Z", ".999999999Z")
        body = {"start": moment(start), "stop": until, "predicate": f'site="{self.site}"'}
        self._ask("POST", "delete", params={"org": self.org, "bucket": bucket}, json=body)


def days(now: float) -> list[tuple[float, float]]:
    first = now - now % DAY - OLDEST * DAY
    return [(first + n * DAY, first + (n + 1) * DAY) for n in range(OLDEST + 2)]


def bring(readings: Readings, source: str, to: str, now: float, instead: bool = False) -> int:
    """Copy every reading, and make sure of it. Returns how many. The newest day goes first, so that nobody who reads meanwhile
    takes the end of an older one for how things are. ``instead`` first takes away what ``to`` has of a day that differs. Once all
    are in, every day is compared again, since what is done to one could reach into another (#711)."""
    for start, stop in reversed(days(now)):
        had, got = readings.count(source, start, stop), readings.count(to, start, stop)
        if instead and got and (got != had or not readings.same(source, to, start, stop)):
            readings.clear(to, start, stop)
            got = 0
        if had and (got < had or (got == had and not readings.same(source, to, start, stop))):
            readings.copy(source, to, start, stop)
            got = readings.count(to, start, stop)
            if got < had or (got == had and not readings.same(source, to, start, stop)):
                says = f"{to} has {got:,} readings of {moment(start)[:10]}, and {source} has {had:,}, or they aren't the same"
                raise Trouble(f"{says}. Nothing was taken out of {source}")
    total = 0
    for start, stop in reversed(days(now)):
        had, got = readings.count(source, start, stop), readings.count(to, start, stop)
        if got < had or (instead and got > had) or (got == had and had and not readings.same(source, to, start, stop)):
            says = f"in the end {to} has {got:,} readings of {moment(start)[:10]}, and {source} has {had:,}"
            raise Trouble(f"{says}, or they aren't the same. Nothing was taken out of {source}. Run it again")
        total += had
    return total


def empty(readings: Readings, bucket: str, now: float) -> None:
    """Take a site's readings out of a bucket, the oldest day first, for the same reason."""
    for start, stop in days(now):
        if readings.count(bucket, start, stop):
            readings.clear(bucket, start, stop)


def keep(readings: Readings, live: str, name: str, state: Path, now: float) -> int:
    """Put what the site is now aside, under ``name``."""
    aside, to = state / "old" / name, f"{readings.site}-{name}"
    if not (state / "state.json").exists():
        raise Trouble(f"{state} has no state.json, so there is nothing here to keep")
    if aside.exists():
        raise Trouble(f"{aside} is there already: choose another name")
    if not readings.has(to):
        readings.make(to)
    n = bring(readings, live, to, now)
    empty(readings, live, now)
    aside.mkdir(parents=True)
    for part in (*STATE[1:], STATE[0]):  # state.json last: until it is gone, this can be run again
        if (state / part).exists():
            (state / part).rename(aside / part)
    return n


def back(readings: Readings, live: str, name: str, state: Path, now: float) -> int:
    """Bring back what was put aside under ``name``. It stays there too."""
    aside, source = state / "old" / name, f"{readings.site}-{name}"
    if not (aside / "state.json").exists() or not readings.has(source):
        raise Trouble(f"nothing was kept as {name}")
    if (state / "state.json").exists():
        raise Trouble(f"{state} has a state.json: keep that one first")
    n = bring(readings, source, live, now, instead=True)
    for part in (*STATE[1:], STATE[0]):
        if (aside / part).is_dir():
            shutil.copytree(aside / part, state / part, dirs_exist_ok=True)
        elif (aside / part).exists():
            shutil.copy2(aside / part, state / part)
    return n


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("folder", type=Path, help="the site's folder, with its simulator.yaml")
    p.add_argument("--state", type=Path, required=True, help="where its simulator keeps the world, the crew and the scores")
    p.add_argument("--keep", metavar="NAME", help="put what the site is now aside under this name, such as oilfield")
    p.add_argument("--back", metavar="NAME", help="then bring back what was put aside under this one")
    a = p.parse_args(argv)
    if not (a.keep or a.back) or a.keep == a.back:
        p.error("say what to --keep, what to bring --back, or both under two names")
    if wrong := [n for n in (a.keep, a.back) if n and not NAME.fullmatch(n)]:
        p.error(f"{wrong[0]!r} isn't a name: small letters, digits and hyphens")
    cfg = settings(a.folder)
    h = cfg["historian"]
    with httpx.Client(base_url=h["url"], headers={"Authorization": f"Token {h.get('token', '')}"}, timeout=600) as http:
        readings = Readings(http, h["org"], cfg["site"])
        try:
            if a.keep:
                n = keep(readings, h["bucket"], a.keep, a.state, time.time())
                print(f"{cfg['site']}: {n:,} readings are in {cfg['site']}-{a.keep}, and the state in {a.state / 'old' / a.keep}")
            if a.back:
                n = back(readings, h["bucket"], a.back, a.state, time.time())
                print(f"{cfg['site']}: {a.back} is back, with {n:,} readings")
        except (Trouble, httpx.HTTPError) as e:
            print(f"error: {e or type(e).__name__}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
