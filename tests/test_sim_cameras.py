"""The made-up cameras (#746): what one sees, and what the recorder still has of it."""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "sim" / "kit"), str(ROOT / "tools")]
import onboard  # noqa: E402
import pytest  # noqa: E402
import simulate  # noqa: E402
import yaml  # noqa: E402
from cameras import HIGH, KEEPS, TIMES, WIDE, Box, Pass, Recorder, Scene, png, words  # noqa: E402
from world import World, load  # noqa: E402

AIRPORT, FIELD, OCANT = (ROOT / "sim" / s for s in ("airport", "northfield", "ocant"))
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


def test_what_stays_as_it_was_is_kept_once() -> None:
    w, r = load(FIELD)("s", START), Recorder()
    r.look(w, START)
    r.look(w, START + 60)
    (_, first), (_, second) = r.kept
    assert all(first[c] is second[c] for c in first), "nine cameras for two days would be a hundred megabytes"


def test_a_camera_has_a_picture_before_the_first_minute_after_a_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(simulate.historian, "write", lambda *a: len(list(a[3])))
    monkeypatch.setenv("SIM_TOKEN", "x")
    site = simulate.Site(ROOT / "sim" / "toy", tmp_path, "1", START)
    site.recorder, seen = Recorder(), Scene((0, 0, 0), ())
    monkeypatch.setattr(type(site.world), "scenes", lambda *a: {"CAM": seen}, raising=False)
    site.catch_up(START + 30)
    assert site.recorder.picture("CAM", START + 30) == png("CAM", seen, START)


def test_a_recorder_has_its_pictures_after_a_restart_and_those_it_missed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(simulate.historian, "write", lambda *a: len(list(a[3])))
    monkeypatch.setenv("SIM_TOKEN", "x")
    sees = {
        "CAM": lambda at: Scene((int(at / 60) % 200, 0, 0), (Box((1, 2, 3), 1, 2.5, 3, 4),)),
        "STILL": lambda at: Scene((9, 9, 9), ()),
    }

    def start(at: float, cameras: tuple[str, ...] = ("CAM", "STILL")) -> tuple[simulate.Site, Recorder]:
        site = simulate.Site(ROOT / "sim" / "toy", tmp_path, "1", at)
        site.recorder = r = Recorder(tmp_path / "cameras.jsonl", anew=not (tmp_path / "state.json").exists())
        monkeypatch.setattr(type(site.world), "scenes", lambda _, t, *a: {c: sees[c](t) for c in cameras}, raising=False)
        return site, r

    def has(r: Recorder, at: float, camera: str = "CAM") -> bool:
        return r.picture(camera, at) == png(camera, sees[camera](at), at)

    site, r = start(START)
    site.catch_up(START)
    site.keep()
    assert has(r, START - KEEPS + 60) and len(r.kept) <= KEEPS // 60 + 1
    r.look(site.world, START + 60)  # the world of this minute wasn't written down any more
    with (tmp_path / "cameras.jsonl").open("a") as f:
        f.write('{"at": 17977')  # nor this line whole
    site, r = start(START + 3600, ("CAM",))
    site.catch_up(START + 3600)
    assert all(has(r, START + 60 * n) for n in (-600, -1, 0, 1, 30, 60)), "from before, while it was off, and now"
    assert has(r, START - 600, "STILL") and r.picture("STILL", START + 3600) is None, "a camera that went stays in the past"
    assert [t for t, _ in r.kept] == sorted({t for t, _ in r.kept})
    site.keep()
    _, again = start(START + 3600)
    assert list(again.kept)[-len(r.kept) :] == list(r.kept)
    (tmp_path / "state.json").unlink()
    assert not start(START)[1].kept, "a site begun anew has no past"


def test_the_recorders_file_does_not_grow_for_ever(tmp_path: Path) -> None:
    class Any:
        def scenes(self, at: float, passed: object = ()) -> dict[str, Scene]:
            return {"CAM": Scene((int(at / 60) % 200, 0, 0), ())}

    r = Recorder(tmp_path / "c.jsonl")
    for n in range(3 * KEEPS // 60):
        r.look(Any(), START + 60 * n)
    assert len((tmp_path / "c.jsonl").read_text().splitlines()) <= 2 * KEEPS // 60 + 1
    assert list(Recorder(tmp_path / "c.jsonl").kept)[-len(r.kept) :] == list(r.kept)


@pytest.mark.parametrize("site", [AIRPORT, FIELD, OCANT])
def test_every_camera_sees_something_in_the_register_and_conn_lists_it(site: Path) -> None:
    _, source = onboard.Site(site).register() or ({}, {})
    sees = {r["from"].rpartition("/")[2] for r in source["relations"] if r["type"] == "sees"}
    listed = {c["entity"].rpartition("/")[2] for c in yaml.safe_load((site / "config" / "conn.yaml").read_text())["cameras"]}
    assert sees == listed == load(site)("s", START).scenes(START).keys()
    assert yaml.safe_load((site / "simulator.yaml").read_text())["cameras"] is True


def test_every_picture_says_that_it_is_made_up() -> None:
    assert words("MADE UP FOR AN EXERCISE 0123456789-:", 0, 0)


def field(site: Path = FIELD) -> World:
    w: World = load(site)("s", START)
    for _ in w.until(START + 300):
        pass
    return w


def changed(w: World, passed: tuple[Pass, ...] = (), **wrong: tuple[str, dict[str, int]]) -> set[str]:
    """The cameras whose picture is another one a few minutes after something went wrong, or somebody passed."""
    before = w.scenes(START)
    for does, (thing, how) in wrong.items():
        w.go_wrong(does, thing, **how)
    for _ in w.until(w.at + 300):
        pass
    return {c for c, s in w.scenes(START, passed).items() if s != before[c]}


def test_a_pad_shows_its_power_and_its_valves_and_nothing_that_only_a_gauge_says() -> None:
    assert changed(field(), power_dip=("PAD-2", {"minutes": 9})) == {"PAD-2-CAM"}
    assert changed(field(), gauge_drifts=("W-402", {"psi_per_minute": 5})) == set()


def test_a_flare_burns_what_cannot_be_sold_and_a_station_that_stopped_smokes_no_more() -> None:
    w = field()
    assert changed(w, burner_out=("NCS-DH", {})) == set(), "the gas isn't too wet yet"
    for _ in w.until(w.at + 3600):
        pass
    assert changed(w) == set() and w.readings()["NCS-FL.flow"]
    assert len(w.scenes(START)["NCS-CAM"].boxes) > len(field().scenes(START)["NCS-CAM"].boxes)
    assert changed(field(), unit_trips=("SCS-A", {})) == {"SCS-CAM"}


def test_a_gate_shows_who_came_and_left_and_a_place_who_is_still_there() -> None:
    came, left = (START - 60, "W-401", True), (START - 30, "W-401", False)
    assert changed(field(), (came,)) == {"LG-S-CAM", "PAD-4-CAM"}
    assert changed(field(), (came, left)) == {"LG-S-CAM"}
    assert changed(field(), ((START - 60, "NORTH", True),)) == {"LG-N-CAM"}, "a round is no one place"
    assert changed(field(), ((START - 60, "SWD-P", True),)) == {"LG-S-CAM"}, "no camera is at the pump, and the gate says it"
    assert changed(field(), ((START + 60, "SCS", True),)) == set(), "not before they come"


def test_the_deck_shows_which_trains_run_and_how_much_is_flared() -> None:
    w = field(OCANT)
    well = w.scenes(START)["GGCP-CAM"].boxes
    assert changed(w, liquid_carries_over=("20-V-2001", {"per_minute": 20})) == {"GGCP-CAM"}
    flared = w.scenes(START)["GGCP-CAM"].boxes
    assert len(flared) == len(well) - 6, "none of the three smokes"
    assert flared[-2].high > 3 * well[-2].high, "all of the gas is in the flare"
    assert changed(field(OCANT), meter_drifts=("10-FT-3001", {"per_hour": 50})) == set(), "only an instrument says so"


def test_a_line_whitens_as_it_freezes_and_a_shut_jacket_has_a_red_lamp() -> None:
    assert changed(field(OCANT), hydrates_form=("OK-NWP-G2", {})) == {"NWP-CAM"}
    assert changed(field(OCANT), valve_shuts=("OKJ-18", {})) == {"J18-CAM"}


def test_a_landing_shows_the_boat_of_whoever_is_still_out_there() -> None:
    came, left = (START - 60, "OKJ-05", True), (START - 30, "OKJ-05", False)
    assert changed(field(OCANT), (came,)) == {"J05-CAM"}
    assert changed(field(OCANT), (came, left)) == set()
    assert changed(field(OCANT), ((START - 60, "20-K-2200B", True),)) == {"GGCP-CAM"}, "at a part of it is at it"
