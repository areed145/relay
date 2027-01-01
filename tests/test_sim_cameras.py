"""The made-up cameras (#746): what one sees, and what the recorder still has of it."""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "sim" / "kit"), str(ROOT / "tools")]
import onboard  # noqa: E402
import yaml  # noqa: E402
from cameras import HIGH, KEEPS, TIMES, WIDE, Recorder, png, words  # noqa: E402
from world import load  # noqa: E402

AIRPORT = ROOT / "sim" / "airport"
START = 1797753600.0


def pixels(picture: bytes) -> bytes:
    """What is in a PNG, once its parts are as they should be."""
    assert picture.startswith(b"\x89PNG\r\n\x1a\n")
    at, body = 8, b""
    while at < len(picture):
        (size,), kind = struct.unpack(">I", picture[at : at + 4]), picture[at + 4 : at + 8]
        part = picture[at + 8 : at + 8 + size]
        assert struct.unpack(">I", picture[at + 8 + size : at + 12 + size]) == (zlib.crc32(kind + part),)
        if kind == b"IHDR":
            assert struct.unpack(">II", part[:8]) == (WIDE * TIMES, HIGH * TIMES)
        body += part if kind == b"IDAT" else b""
        at += 12 + size
    out = zlib.decompress(body)
    assert len(out) == HIGH * TIMES * (1 + 3 * WIDE * TIMES)
    return out


def test_a_camera_tells_a_jam_from_a_dirty_eye() -> None:
    w = load(AIRPORT)("s", START)

    def moves(camera: str) -> bool:
        return w.scenes(START) != w.scenes(START + 60) and w.scenes(START)[camera] != w.scenes(START + 60)[camera]

    assert moves("CAM-1")
    w.go_wrong("dirty_eye", "BAG-1")
    w.go_wrong("bag_jam", "BAG-2")
    assert w.readings()["BAG-1.jam"] and w.readings()["BAG-2.jam"], "the instruments say the same of both"
    assert moves("CAM-1") and not moves("CAM-2")
    jammed = w.scenes(START)["CAM-2"]
    assert pixels(png("CAM-2", jammed, START)) != pixels(png("CAM-2", w.scenes(START)["CAM-1"], START))


def test_the_recorder_has_two_days_and_never_passes_one_moment_for_another() -> None:
    w, r = load(AIRPORT)("s", START), Recorder()
    for at in (START, START + 60, START + KEEPS + 90):
        r.look(w, at)
    assert r.picture("CAM-1", START) is None, "it is too old"
    assert r.picture("CAM-1", START + KEEPS + 100) == png("CAM-1", w.scenes(START + KEEPS + 90)["CAM-1"], START + KEEPS + 90)
    assert r.picture("CAM-1", START + KEEPS) is None, "the last before that is from long ago"
    assert r.picture("CAM-9", START + KEEPS + 100) is None


def test_every_camera_sees_something_in_the_register_and_is_marked_as_made_up() -> None:
    _, source = onboard.Site(AIRPORT).register() or ({}, {})
    sees = {r["from"].rpartition("/")[2]: r["to"].rpartition("/")[2] for r in source["relations"] if r["type"] == "sees"}
    w = load(AIRPORT)("s", START)
    assert sees.keys() == w.scenes(START).keys() and set(sees.values()) == set(w.state["bags"])
    assert yaml.safe_load((AIRPORT / "simulator.yaml").read_text())["cameras"] is True
    assert words("MADE UP FOR AN EXERCISE 0123456789-:", 0, 0)
