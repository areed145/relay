"""Made-up sensors that see what moves in a world: an ADS-B receiver and a radar. They speak what real ones speak, so Relay reads
them with the bridges it would read real ones with (``adsb`` and ``asterix``), and neither knows that nothing is there.

A world that has something moving says so in ``moving(at)``. Then ``simulator.yaml`` has, under ``sensors``::

    adsb: {at: [-96.031, 28.612], range: 150}         # served by the simulator's door, at /adsb/data/aircraft.json
    radar: {at: [-96.031, 28.612], range: 60, turn: 5s, to: "127.0.0.1:8932", source: 1/2}    # sent there over UDP

Each sees only what a real one would. The receiver hears whatever says where it is, on the ground too. The radar sees what flies
above its horizon, says nothing of what stands or taxis, and measures from where it stands, not quite exactly. ``range`` is in
nautical miles.
"""

from __future__ import annotations

import asyncio
import math
import socket
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

DAY = 86400
FEET, RADIUS = 6076.12, 3440.065  # feet in a nautical mile; the Earth's radius in nautical miles
LETTERS = (
    {c: i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ", 1)} | {c: 48 + i for i, c in enumerate("0123456789")} | {" ": 32}
)
FULL = 1400  # bytes of targets in a datagram, so that it fits in one packet


@dataclass(frozen=True)
class Craft:
    """Something that moves, as it truly is at one moment."""

    address: str  # 24 bits, as six hex digits
    label: str
    lon: float
    lat: float
    altitude_ft: float
    speed_kt: float
    heading_deg: float
    climb_fpm: float = 0.0
    squawk: str = "2000"
    on_ground: bool = False
    transponder: bool = True  # it answers a radar with its address, code and height
    says_where: bool = True  # it has ADS-B


class Sky(Protocol):
    seed: str

    def moving(self, at: float) -> list[Craft]: ...


def away(at: tuple[float, float], lon: float, lat: float) -> tuple[float, float]:
    """How far something is from ``at``, in nautical miles, and in which direction."""
    a, b, d = math.radians(at[1]), math.radians(lat), math.radians(lon - at[0])
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(d / 2) ** 2
    bearing = math.degrees(
        math.atan2(math.sin(d) * math.cos(b), math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(d))
    )
    return 2 * RADIUS * math.asin(min(1.0, math.sqrt(h))), bearing % 360


def chance(seed: str, *what: object) -> float:
    """From 0 to 1: always the same for the same things."""
    return zlib.crc32("/".join(map(str, (seed, *what))).encode()) / 2**32


# -- an ADS-B receiver ---------------------------------------------------------------------------------------------------
def aircraft_json(world: Sky, cfg: dict[str, Any], at: float) -> dict[str, Any]:
    """What a receiver's decoder serves (readsb's and dump1090's ``aircraft.json``)."""
    out = []
    for c in world.moving(at):
        miles, _ = away(tuple(cfg["at"]), c.lon, c.lat)
        if miles > cfg.get("range", 150) or not c.transponder:
            continue
        row: dict[str, Any] = {"hex": c.address, "type": "adsb_icao" if c.says_where else "mode_s", "flight": f"{c.label:<8}"}
        row |= {"alt_baro": "ground" if c.on_ground else round(c.altitude_ft / 25) * 25, "squawk": c.squawk}
        old = round(chance(world.seed, "adsb", c.address, int(at)), 1)
        row |= {"seen": old, "messages": 100, "rssi": round(-3 - miles / 6, 1)}
        if c.says_where:
            row |= {"lat": round(c.lat, 6), "lon": round(c.lon, 6), "seen_pos": old, "gs": round(c.speed_kt, 1)}
            row["true_heading" if c.on_ground else "track"] = round(c.heading_deg, 1)
            if not c.on_ground:
                row["baro_rate"] = round(c.climb_fpm / 64) * 64
        out.append(row)
    return {"now": round(at, 1), "messages": int(at) % 10**7, "aircraft": out}


# -- a radar ---------------------------------------------------------------------------------------------------------------
def _record(items: list[tuple[int, bytes]]) -> bytes:
    """A record of ASTERIX: which items there are, by their field reference numbers, and then the items."""
    spec = bytearray((max(frn for frn, _ in items) + 6) // 7)
    for frn, _ in items:
        spec[(frn - 1) // 7] |= 0x80 >> (frn - 1) % 7
    for i in range(len(spec) - 1):
        spec[i] |= 1  # another one follows
    return bytes(spec) + b"".join(data for _, data in items)


def _block(category: int, body: bytes) -> bytes:
    return bytes((category,)) + (len(body) + 3).to_bytes(2, "big") + body


def _circle(degrees: float) -> bytes:
    return (round(degrees * 65536 / 360) % 65536).to_bytes(2, "big")


def _clock(at: float) -> bytes:
    return (int(at % DAY * 128) % (DAY * 128)).to_bytes(3, "big")


@dataclass
class Radar:
    """An approach radar, which turns once in ``turn`` seconds."""

    world: Sky
    at: tuple[float, float]
    range: float = 60
    turn: float = 5.0
    source: str = "1/2"

    def __post_init__(self) -> None:
        self.me = bytes(int(x) for x in self.source.split("/"))
        self.numbers: dict[str, int] = {}

    def _number(self, address: str) -> int:
        """Its own number for what it follows. The one it gave longest ago is given again when it runs out of them."""
        if address not in self.numbers:
            used = set(self.numbers.values())
            if len(used) >= 999:
                used.discard(self.numbers.pop(next(iter(self.numbers))))
            self.numbers[address] = next(n for n in range(1, 1000) if n not in used)
        return self.numbers[address]

    def report(self, c: Craft, at: float) -> bytes | None:
        """What it says of one aircraft, or None when it doesn't see it."""
        miles, bearing = away(self.at, c.lon, c.lat)
        horizon = (miles / 1.23) ** 2  # feet below which the Earth is in the way
        if c.on_ground or miles > self.range or c.altitude_ft < max(200.0, horizon):
            return None
        off = [2 * chance(self.world.seed, x, c.address, int(at)) - 1 for x in ("rho", "theta")]
        slant = math.hypot(miles, c.altitude_ft / FEET) + 0.03 * off[0]
        kind = 7 if c.transponder else 1  # Mode S and an echo; an echo alone
        items = [(1, self.me), (2, _clock(at)), (3, bytes((kind << 5,)))]
        items.append((4, max(0, round(slant * 256)).to_bytes(2, "big") + _circle(bearing + 0.08 * off[1])))
        if c.transponder:
            letters = 0
            for x in f"{c.label:<8}"[:8]:
                letters = letters << 6 | LETTERS[x]
            items += [(5, int(c.squawk, 8).to_bytes(2, "big")), (6, (round(c.altitude_ft / 25) & 0x3FFF).to_bytes(2, "big"))]
            items += [(8, bytes.fromhex(c.address)), (9, letters.to_bytes(6, "big"))]
        items.append((11, self._number(c.address).to_bytes(2, "big")))
        items.append((13, round(c.speed_kt / 3600 * 2**14).to_bytes(2, "big") + _circle(c.heading_deg)))
        return _record(items)

    def scan(self, north: float) -> list[bytes]:
        """The datagrams of the turn that ends at ``north``: each aircraft as the beam passed it, then the north marker."""
        began, out, body = north - self.turn, [], b""
        beam = {c.address: began + self.turn * away(self.at, c.lon, c.lat)[1] / 360 for c in self.world.moving(began)}
        for address, at in sorted(beam.items(), key=lambda x: x[1]):
            c = next((c for c in self.world.moving(at) if c.address == address), None)
            said = self.report(c, at) if c else None
            if said:
                if len(body) + len(said) > FULL:
                    out.append(_block(48, body))
                    body = b""
                body += said
        if body:
            out.append(_block(48, body))
        marker = [(1, self.me), (2, b"\x01"), (3, _clock(north)), (5, round(self.turn * 128).to_bytes(2, "big"))]
        return [*out, _block(34, _record(marker))]


async def turning(radar: Radar, to: str, now: Callable[[], float]) -> None:
    """Send each turn of a radar, until cancelled."""
    host, _, port = to.rpartition(":")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
        out.setblocking(False)
        while True:
            at = now()
            await asyncio.sleep(radar.turn - at % radar.turn)
            for datagram in radar.scan(now()):
                try:
                    out.sendto(datagram, (host, int(port)))
                except OSError:
                    break  # nobody listens, or not yet. A radar doesn't mind
