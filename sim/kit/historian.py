"""The site's historian: what the simulator writes to one, and a stand-in for one on a test setup.

``write`` puts readings into any InfluxDB 2, as points that look like those of Relay's ``influxdb`` bridge. The
simulator uses it for the time nobody was watching: the month before the site begins, and any stretch while it was
off. Everything since goes the way a real reading goes, through the control system and Relay.

    python sim/kit/historian.py --port 8086        # the stand-in

The stand-in keeps readings in memory. It takes InfluxDB's writes, and answers only the one question Sigint asks of
it. It has no clock, so it serves a simulated site at any time and speed. What ``write`` sends in several goes shows there all
at once, when the last is in. Else Sigint, which reads every second on a fast clock, could find a pump that stood still for an
hour last week as the newest thing there is, and say that it still does. That is also why an InfluxDB gets the newest day first.
"""

from __future__ import annotations

import argparse
import gzip
import re
import tempfile
import time
import uuid
from bisect import bisect_left, insort
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path
from typing import IO, Any

import httpx
from fastapi import FastAPI, Request, Response

BATCH = 5000  # points in one write
LOAD, MORE = "X-Sim-Load", "X-Sim-More"  # which writes belong together, and that this isn't the last of them
DAY = 86400
ROOM = 50e6  # bytes that an InfluxDB may hold in memory and not on its disk because of us. The program needs five times that
PAUSE = 5.0  # seconds between two looks at whether it has room again
_HELD = re.compile(r"^storage_cache_inuse_bytes\{.*\} (\S+)$", re.M)
Row = tuple[float, dict[str, float | bool]]


def _escape(text: str) -> str:
    return re.sub(r"([,= ])", r"\\\1", text)


def lines(site: str, units: dict[str, str], rows: Iterable[Row]) -> Iterable[str]:
    for at, readings in rows:
        for tag, value in readings.items():
            if isinstance(value, str):
                continue  # a word, such as a mode: Relay keeps those, and a historian of numbers doesn't
            what = _escape(tag.rpartition(".")[2])
            unit = f",unit={_escape(units[tag])}" if units.get(tag) else ""
            yield f"{what},site={_escape(site)},ref={_escape(tag)}{unit},quality=good value={float(value)!r} {int(at * 1e9)}"


class Patience:
    """Waits until an InfluxDB has room for more.

    It keeps what is written to a day in memory until that is 25 MB, or until nothing was written to that day for ten minutes.
    No day of a site is that much, so a month that is written at once is all in its memory at once. It says how much that is."""

    def __init__(self, http: httpx.Client) -> None:
        self.http = http
        self.least = self.held()

    def held(self) -> float | None:
        """Bytes that are in its memory and not yet on its disk, or None when it doesn't say, as the stand-in doesn't."""
        r = self.http.get("/metrics")
        found = _HELD.findall(r.text) if r.is_success else []
        return sum(map(float, found)) if found else None

    def wait(self) -> None:
        while self.least is not None and (now := self.held()) is not None:
            self.least = min(self.least, now)
            if now <= self.least + ROOM:
                return
            time.sleep(PAUSE)


def by_day(site: str, units: dict[str, str], rows: Iterable[Row], folder: Path) -> list[Path]:
    """Put what is to be written in a file for each day; returns them, newest first."""
    files: dict[str, IO[str]] = {}
    try:
        for row in rows:
            day = f"{int(row[0] // DAY):06d}"
            if day not in files:
                for f in files.values():
                    f.close()
                files[day] = gzip.open(folder / day, "at", compresslevel=1)
            files[day].writelines(line + "\n" for line in lines(site, units, [row]))
    finally:
        for f in files.values():
            f.close()
    return [folder / day for day in sorted(files, reverse=True)]


def batches(of: Iterable[str]) -> Iterator[list[str]]:
    rest = iter(of)
    while batch := list(islice(rest, BATCH)):
        yield batch


def write(url: str, site: str, units: dict[str, str], rows: Iterable[Row], org: str, bucket: str, token: str = "") -> int:
    """Send readings; returns how many. An InfluxDB gets the newest day first, no faster than it has room for. The stand-in gets
    them oldest first, with headers that say what belongs together."""
    n = 0
    headers = {"Authorization": f"Token {token}"} if token else {}
    params = {"org": org, "bucket": bucket, "precision": "ns"}
    with httpx.Client(base_url=url, headers=headers, timeout=60) as http:

        def send(batch: list[str], headers: dict[str, str]) -> int:
            http.post("/api/v2/write", params=params, content="\n".join(batch), headers=headers).raise_for_status()
            return len(batch)

        patience = Patience(http)
        if patience.least is not None:
            with tempfile.TemporaryDirectory() as folder:
                for day in by_day(site, units, rows, Path(folder)):
                    with gzip.open(day, "rt") as f:
                        for batch in batches(line.rstrip("\n") for line in f):
                            patience.wait()
                            n += send(batch, {})
                    day.unlink()
            return n
        load, before = {LOAD: uuid.uuid4().hex}, None
        for batch in batches(lines(site, units, rows)):
            if before:
                n += send(before, load | {MORE: "yes"})
            before = batch
        if before:
            n += send(before, load)
    return n


# -- the stand-in ------------------------------------------------------------------------------------------------------
_TAG = re.compile(r"(?<!\\),")
_RANGE = re.compile(r"range\(start: (\S+), stop: (\S+)\)")
_SERIES = re.compile(r'r\.ref == "([^"]+)"(?: and r\.site == "([^"]+)")?')


class Kept:
    """Every series, by site and ref, in order of time."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], list[tuple[float, float]]] = {}

    def take(self, body: str) -> int:
        n = 0
        for line in filter(None, body.splitlines()):
            series, value, at = re.split(r"(?<!\\) ", line)
            tags = {k: re.sub(r"\\(.)", r"\1", v) for k, v in (t.split("=", 1) for t in _TAG.split(series)[1:])}
            row = (int(at) / 1e9, float(dict(f.split("=", 1) for f in value.split(","))["value"].rstrip("i")))
            self._put((tags["site"], tags["ref"]), row)
            n += 1
        return n

    def add(self, other: Kept) -> None:
        """Take in all that another has."""
        for series, rows in other.rows.items():
            kept = self.rows.setdefault(series, [])
            if not kept or rows[0][0] > kept[-1][0]:  # a month at once: on a stand's fast clock the sender won't wait
                kept += rows
                continue
            for row in rows:
                self._put(series, row)

    def _put(self, series: tuple[str, str], row: tuple[float, float]) -> None:
        kept = self.rows.setdefault(series, [])
        if not kept or row[0] > kept[-1][0]:
            kept.append(row)
            return
        i = bisect_left(kept, (row[0],))
        if i < len(kept) and kept[i][0] == row[0]:
            kept[i] = row  # the same moment again: the last one counts
        else:
            insort(kept, row)

    def answer(self, flux: str) -> str:
        found = _RANGE.search(flux)
        assert found, f"not a question this stand-in knows: {flux}"
        start, stop = (0.0 if t == "0" else datetime.fromisoformat(t).timestamp() for t in found.groups())
        last = "|> last()" in flux
        out = []
        for ref, want in dict.fromkeys(_SERIES.findall(flux)):
            for (site, name), rows in self.rows.items():
                if name != ref or (want and site != want):
                    continue
                part = rows[bisect_left(rows, (start,)) : bisect_left(rows, (stop,))]
                if part:
                    out.append(",result,table,_time,_value,ref,site\r\n")
                    out += [f",,0,{_iso(at)},{v!r},{ref},{site}\r\n" for at, v in (part[-1:] if last else part)]
                    out.append("\r\n")
        return "".join(out)


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat().replace("+00:00", "Z")


def app() -> FastAPI:
    api, kept = FastAPI(), Kept()
    coming: dict[str, Kept] = {}  # what is still being sent, by its load

    @api.get("/health")
    async def health() -> dict[str, Any]:
        return {"status": "pass", "series": len(kept.rows), "readings": sum(map(len, kept.rows.values()))}

    @api.post("/api/v2/write")
    async def written(request: Request) -> Response:
        body, load = (await request.body()).decode(), request.headers.get(LOAD)
        if load is None:
            kept.take(body)
            return Response(status_code=204)
        part = coming.setdefault(load, Kept())
        part.take(body)
        if MORE not in request.headers:
            kept.add(coming.pop(load))
        return Response(status_code=204)

    @api.post("/api/v2/query")
    async def asked(request: Request) -> Response:
        return Response(kept.answer((await request.json())["query"]), media_type="text/csv")

    return api


if __name__ == "__main__":
    import uvicorn

    p = argparse.ArgumentParser(description="A stand-in for InfluxDB on a test setup.")
    p.add_argument("--port", type=int, default=8086)
    uvicorn.run(app(), host="127.0.0.1", port=p.parse_args().port, log_level="warning")
