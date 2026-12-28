"""The bridges for sensors that follow moving things: an ADS-B receiver's file and a radar's ASTERIX, into one kind of message."""

from __future__ import annotations

import asyncio
import json
import socket
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import KINDS, Server, eventually, free_port

from relay import Registry
from relay.app import Runtime
from relay.bridges import available
from relay.bridges.adsb import AdsbBridge, track_of
from relay.bridges.asterix import AsterixBridge, place, records, seen, time_of
from relay.bridges.tracks import KIND, TracksBridge
from relay.config import BridgeConfig, Config
from relay.envelope import Envelope, Source, utcnow

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sim" / "kit"))
from sensors import Craft, Radar, aircraft_json, away  # noqa: E402

HERE = (-96.031, 28.6118)
# A record that the kit's own radar didn't write. It is a widely used sample, quoted from memory: its source
# wasn't found again to check.
SAMPLE = bytes.fromhex("300030fdf70219c9356d4da0c5aff1e0020005283c660c10c236d4182001c0780031bc0000400deb07b9582e410020f5")


class Wire:
    """A Relay that only remembers what is published, and checks it against the registered kind."""

    def __init__(self, tmp: Path) -> None:
        self.source, self.sent = Source(service="relay", site="harbor"), list[Envelope]()
        self.registry = Registry.from_paths([str(KINDS)])
        self.broken = False

    async def publish_envelope(self, env: Envelope) -> Envelope:
        if self.broken:
            raise ConnectionError("no NATS")
        self.registry.check(env)
        self.sent.append(env)
        return env


def bridge(kind: type[TracksBridge], wire: Wire, **options: Any) -> Any:
    b = kind(wire, BridgeConfig.model_validate({"name": "it", "type": kind.type, "sensor": "S", **options}))  # type: ignore[arg-type]
    b.said = []

    async def heard(service: str, status: str, why: str | None) -> None:
        b.said.append(status)

    b.liveness = heard
    return b


@pytest.fixture
def wire(tmp_path: Path) -> Wire:
    return Wire(tmp_path)


def plane(**more: Any) -> Craft:
    return Craft(**{"address": "f80001", "label": "HARB101", "lon": -96.3, "lat": 28.9, "altitude_ft": 9000.0, "speed_kt": 240.0,
                    "heading_deg": 135.0, "squawk": "4312"} | more)  # fmt: skip


class Sky:
    seed = "1"

    def __init__(self, *craft: Craft) -> None:
        self.craft = list(craft)

    def moving(self, at: float) -> list[Craft]:
        return self.craft


def props(env: Envelope) -> list[dict[str, Any]]:
    return [f["properties"] for f in env.data["picture"]["features"]]


# -- ADS-B ---------------------------------------------------------------------------------------------------------------
def test_an_aircraft_is_read_as_the_decoders_write_it() -> None:
    air = {"hex": "A1B2C3", "flight": "HARB12  ", "alt_baro": 3500, "gs": 141.2, "track": 280.4, "baro_rate": -704,
           "squawk": "1234", "lat": 28.6, "lon": -96.0, "seen_pos": 0.44, "seen": 0.1}  # fmt: skip
    assert track_of(air, 30) == {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [-96.0, 28.6]},
        "properties": {"track": "a1b2c3", "address": "a1b2c3", "label": "HARB12", "altitude_ft": 3500, "on_ground": False,
                       "speed_kt": 141.2, "heading_deg": 280.4, "climb_fpm": -704, "squawk": "1234", "seen_s": 0.4},
    }  # fmt: skip
    ground = track_of({"hex": "~2f0001", "alt_baro": "ground", "true_heading": 90, "lat": 28.6, "lon": -96.0}, 30)
    assert ground and ground["properties"] == {"track": "~2f0001", "on_ground": True, "heading_deg": 90, "seen_s": 0.0}


@pytest.mark.parametrize(
    "a",
    [{"lat": None}, {"seen_pos": 31}, {"lat": 91}, {"lon": "x"}, {"hex": None}, {"hex": ""}, {"lat": float("nan")}],
)
def test_an_aircraft_without_a_place_of_now_is_left_out(a: dict[str, Any]) -> None:
    assert track_of({"hex": "a1b2c3", "lat": 28.6, "lon": -96.0, "seen_pos": 1} | a, 30) is None
    assert track_of("a1b2c3", 30) is None


async def test_a_receiver_whose_file_stands_still_is_offline(wire: Wire) -> None:
    b = bridge(AdsbBridge, wire, url="http://r/data/aircraft.json", silent_after="1s")
    now = utcnow().timestamp()
    body: dict[str, Any] = {"now": now, "aircraft": [{"hex": "a1b2c3", "lat": 28.6, "lon": -96.0}, {"hex": "a1b2c4"}]}
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))) as http:
        assert await b.look(http)
        assert not await b.look(http) and len(wire.sent) == 1 and b.said == ["online"]
        b.heard -= 2
        await b.silent("it stands still")
        assert b.said == ["online", "offline"]
        body |= {"now": now + 5, "aircraft": []}
        assert await b.look(http) and b.said[-1] == "online"
        body.clear()
        with pytest.raises(ValueError, match="isn't an aircraft.json"):
            await b.look(http)
    first, second = wire.sent
    assert first.kind == KIND and first.data["count"] == 1 and first.time.timestamp() == pytest.approx(now)
    assert second.data == {"sensor": "S", "count": 0, "picture": {"type": "FeatureCollection", "features": []}}


async def test_a_scan_that_cant_go_out_is_dropped_and_the_next_one_goes(wire: Wire) -> None:
    b = bridge(AdsbBridge, wire, url="http://r/data/aircraft.json")
    wire.broken = True
    await b.say(utcnow(), [])
    wire.broken = False
    await b.say(utcnow() + timedelta(days=1), [])
    [env] = wire.sent
    assert env.time <= utcnow()  # a receiver whose clock is wrong doesn't get ahead of what is newer


# -- ASTERIX -------------------------------------------------------------------------------------------------------------
def test_a_record_that_our_own_radar_didnt_write_makes_sense() -> None:
    [(category, r)] = records(SAMPLE)
    assert category == 48 and r["010"] == bytes((25, 201))
    noon = datetime(2026, 12, 28, 12, tzinfo=UTC)
    one = seen(r, HERE, noon)
    assert one and one.time == datetime(2026, 12, 28, tzinfo=UTC) + timedelta(seconds=27354.6015625)
    known = {"address": "3c660c", "label": "DLH65A"}
    known |= {"altitude_ft": 33000, "squawk": "1000", "speed_kt": 434, "heading_deg": 124.0}
    assert one.track == "3563" and one.known == known
    miles, bearing = away(HERE, one.lon, one.lat)
    assert (miles, bearing) == (pytest.approx(197.61, abs=0.05), pytest.approx(340.137, abs=0.01))


def test_items_that_arent_read_are_passed_over() -> None:
    every = [bytes([1, 2]), bytes(3), b"\x21\x01\x00", b"\x0a\x00\x40\x00", b"\x02\x01", b"\x00\x28", b"\xfe" + bytes(7)]
    every += [b"\xf8\x00\x01", bytes(6), b"\x02" + bytes(16), b"\x00\x07", bytes(4), bytes(4), b"\x01\x00"]
    every += [bytes(4), b"\x03\x00", bytes(2), bytes(4), bytes(2), b"\xc0\x00\x00\x01" + bytes(6), bytes(2)]
    every += [bytes(7), b"\0", bytes(2), b"\0", bytes(2), b"\x03ab", b"\x01"]
    one = b"\xff\xff\xff\xfe" + b"".join(every)
    block = b"\x30" + (len(one) * 2 + 3).to_bytes(2, "big") + one * 2
    other = b"\x08\x00\x05\xff\xff"  # a category that nobody here reads
    got = list(records(other + block))
    assert [c for c, _ in got] == [48, 48] and got[0] == got[1] and len(got[0][1]) == 28 and got[0][1]["161"] == b"\x00\x07"


@pytest.mark.parametrize("cut", [*range(1, len(SAMPLE))])
def test_a_datagram_that_is_cut_off_is_refused(cut: int) -> None:
    with pytest.raises(ValueError):
        list(records(SAMPLE[:cut]))
    with pytest.raises(ValueError):  # and one that says it is shorter than it is
        list(records(b"\x30" + cut.to_bytes(2, "big") + SAMPLE[3:cut])) if cut > 5 else list(records(b"\x30\0\0"))


def test_a_time_of_day_is_the_nearest_one() -> None:
    now = datetime(2026, 12, 28, 0, 0, 2, tzinfo=UTC)
    assert time_of(86399 * 128, now) == datetime(2026, 12, 27, 23, 59, 59, tzinfo=UTC)
    assert time_of(3 * 128, now - timedelta(seconds=4)) == datetime(2026, 12, 28, 0, 0, 3, tzinfo=UTC)
    assert time_of(None, now) == now


def test_a_place_is_as_far_and_in_the_direction_that_was_measured() -> None:
    for bearing in range(0, 360, 30):
        assert away(HERE, *place(HERE, 45.0, bearing)) == (pytest.approx(45.0, abs=1e-6), pytest.approx(bearing, abs=1e-4))


async def test_the_made_up_radar_is_read_as_what_it_saw(wire: Wire) -> None:
    quiet = plane(address="f80002", label="", lat=28.7, lon=-96.1, altitude_ft=2500.0, transponder=False, says_where=False)
    down = plane(address="f80003", lat=HERE[1], lon=HERE[0], altitude_ft=0.0, on_ground=True)
    behind_the_horizon = plane(address="f80004", lat=29.4, altitude_ft=900.0)
    sky = Sky(plane(), quiet, down, behind_the_horizon)
    b = bridge(AsterixBridge, wire, listen="127.0.0.1:1", at=list(HERE), source="1/2")
    now = utcnow().timestamp()
    for datagram in Radar(sky, HERE).scan(now):
        await b.take(datagram)
    [env] = wire.sent
    assert env.time.timestamp() == pytest.approx(now, abs=0.02) and env.data["count"] == 2
    known, echo = sorted(props(env), key=lambda p: "address" not in p)
    assert known["address"] == "f80001" and known["label"] == "HARB101" and known["squawk"] == "4312"
    assert (known["altitude_ft"], known["speed_kt"], known["heading_deg"]) == (9000, 240, 135.0) and 0 <= known["seen_s"] <= 5
    assert set(echo) == {"track", "speed_kt", "heading_deg", "seen_s"}  # nobody told it who that is, or how high
    for f in env.data["picture"]["features"]:
        real = quiet if "address" not in f["properties"] else plane()
        assert away((real.lon, real.lat), *f["geometry"]["coordinates"])[0] < 0.15


async def test_an_empty_sky_is_said_and_another_radar_isnt_heard(wire: Wire) -> None:
    b = bridge(AsterixBridge, wire, listen="127.0.0.1:1", at=list(HERE), source="1/2")
    now = utcnow().timestamp()
    for datagram in Radar(Sky(plane()), HERE, source="9/9").scan(now):
        await b.take(datagram)
    assert wire.sent == []
    for datagram in Radar(Sky(), HERE).scan(now):
        await b.take(datagram)
    assert [e.data["count"] for e in wire.sent] == [0]


# -- both, set up and running ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("kind", "bad", "says"),
    [
        (AdsbBridge, {}, "aircraft.json"),
        (AdsbBridge, {"url": "ftp://r/x"}, "aircraft.json"),
        (AdsbBridge, {"url": "http://r/x", "every": "0s"}, "more than zero"),
        (AdsbBridge, {"url": "http://r/x", "silent_after": "soon"}, "it"),
        (AsterixBridge, {"at": [0, 0]}, "listen"),
        (AsterixBridge, {"listen": "127.0.0.1:x", "at": [0, 0]}, "listen"),
        (AsterixBridge, {"listen": "127.0.0.1:1"}, "longitude"),
        (AsterixBridge, {"listen": "127.0.0.1:1", "at": [0, 91]}, "longitude"),
        (AsterixBridge, {"listen": "127.0.0.1:1", "at": [0, 0], "source": "300/1"}, "it"),
    ],
)
def test_a_wrong_setting_is_refused(wire: Wire, kind: type[TracksBridge], bad: dict[str, Any], says: str) -> None:
    with pytest.raises(ValueError, match=says):
        bridge(kind, wire, **bad)


async def test_both_end_up_in_the_last_values(nats_server: Server) -> None:
    """From a file over HTTP and datagrams over UDP, through NATS, to what Conn reads."""
    import uvicorn
    from fastapi import FastAPI

    assert available()["adsb"] is AdsbBridge and available()["asterix"] is AsterixBridge
    sky, web, ear, api = Sky(plane()), free_port(), free_port(), FastAPI()
    api.get("/aircraft.json")(lambda: aircraft_json(sky, {"at": HERE}, utcnow().timestamp()))
    http = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=web, log_level="warning"))
    serving = asyncio.create_task(http.serve())
    bridges = [
        {"name": "adsb", "type": "adsb", "url": f"http://127.0.0.1:{web}/aircraft.json", "every": "1s", "sensor": "ADSB",
         "entities": {"map": {"ADSB": "ent_ADSB"}}},
        {"name": "radar", "type": "asterix", "listen": f"127.0.0.1:{ear}", "at": list(HERE), "sensor": "RADAR"},
    ]  # fmt: skip
    route = {"match": "tracks.*.scan.taken", "ref": "sensor", "value": "count", "attributes": "picture",
             "default_component": "traffic", "stale_after": "1m", "expire_after": "10m"}  # fmt: skip
    cfg = Config.model_validate(
        {"site": "harbor", "nats": {"servers": [nats_server.url]}, "store": "memory",
         "registry": {"mode": "strict", "paths": [str(KINDS)]},
         "topology": {"domains": {"tracks": {"max_age": "1h"}}}, "state": {"routes": [route]}, "bridges": bridges}
    )  # fmt: skip
    rt = Runtime(cfg)
    await rt.start()
    try:

        async def came() -> bool:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
                for datagram in Radar(sky, HERE).scan(utcnow().timestamp()):
                    out.sendto(datagram, ("127.0.0.1", ear))
            return len(await rt.service.state.entities("harbor")) == 2

        await eventually(came, timeout=15)
        got = {e["entity"]: e["components"]["traffic"] for e in await rt.service.state.entities("harbor")}
        assert set(got) == {"ent_ADSB", "RADAR"}
        for value in got.values():
            assert value["value"] == 1 and value["quality"] == "good" and value["attributes"]["type"] == "FeatureCollection"
            assert value["attributes"]["features"][0]["properties"]["address"] == "f80001"
        json.dumps(got)
    finally:
        await rt.stop()
        http.should_exit = True
        await serving
