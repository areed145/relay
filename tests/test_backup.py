"""Backing up every piece and putting them back (#744). ``deploy/site/trial_rebuild.py`` does it all with containers."""

from __future__ import annotations

import datetime as dt
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "deploy/site"))
import backup  # noqa: E402
import sealed  # noqa: E402

HEAD = {"made": "2027-01-31T09:30:00+00:00", "machine": "nuc", "projects": ["ops-os"], "release": None, "images": []}
BIG = bytes(range(256)) * 12_000  # more than one chunk


def written(key: str, *parts: bytes) -> bytes:
    out = io.BytesIO()
    into = sealed.Sealing(out, key, HEAD)
    for x in parts:
        into.part(iter([x[:1000], x[1000:]]))
    into.close()
    return out.getvalue()


def read(raw: bytes, key: str, parts: int) -> list[bytes]:
    got = sealed.Opened(io.BytesIO(raw), key)
    out = [b"".join(got.part()) for _ in range(parts)]
    got.end()
    return out


def test_what_goes_in_comes_out_and_says_what_it_is_without_a_key() -> None:
    machine, person = sealed.new_key()
    raw = written(machine, b"secret-token", BIG, b"")
    assert read(raw, person, 3) == [b"secret-token", BIG, b""]
    assert b"secret-token" not in raw
    assert sealed.head_of(io.BytesIO(raw))["machine"] == "nuc"


def test_the_machine_cannot_read_its_own_backup_and_another_key_cannot_either() -> None:
    machine, _ = sealed.new_key()
    raw = written(machine, b"x")
    for key in (machine, sealed.new_key()[1], "", "ops-os-backup-short"):
        with pytest.raises(sealed.Unreadable):
            read(raw, key, 1)


def test_a_backup_from_another_machine_is_not_taken() -> None:
    """Who has only the public part of the key, such as from an old copy, can't sign as the machine."""
    machine, person = sealed.new_key()
    seal, _ = sealed._bytes(sealed.MACHINE, machine)
    _, other = sealed._bytes(sealed.MACHINE, sealed.new_key()[0])
    with pytest.raises(sealed.Unreadable, match="isn't the one"):
        read(written(sealed._text(sealed.MACHINE, seal, other), b"x"), person, 1)


def test_a_damaged_or_short_backup_or_a_changed_date_is_noticed() -> None:
    machine, person = sealed.new_key()
    raw = written(machine, BIG, b"more")
    line = raw.index(b"\n")
    middle = line + (len(raw) - line) // 2
    flipped = raw[:middle] + bytes([raw[middle] ^ 1]) + raw[middle + 1 :]
    for bad in (flipped, raw[:middle], raw[:-1], raw[:-30], raw.replace(b"2027-01-31", b"2027-02-28")):
        with pytest.raises(sealed.Unreadable):
            read(bad, person, 2)
    with pytest.raises(sealed.Unreadable, match="more in the backup"):
        read(raw, person, 1)
    with pytest.raises(sealed.Unreadable, match="isn't a backup"):
        sealed.head_of(io.BytesIO(b"PK\x03\x04"))


def test_when_it_stopped_lies_between_the_backup_and_now() -> None:
    made = dt.datetime.now(dt.UTC) - dt.timedelta(hours=5)
    good = made + dt.timedelta(hours=2)
    assert backup.moment(good.isoformat(), made) == good
    here = good.astimezone().replace(microsecond=0)
    assert backup.moment(here.strftime("%Y-%m-%d %H:%M:%S"), made) == here  # in the machine's own time zone
    for bad in (made - dt.timedelta(minutes=1), dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)):
        with pytest.raises(backup.Failed, match="can't have stopped"):
            backup.moment(bad.isoformat(), made)
    with pytest.raises(backup.Failed, match="isn't a time"):
        backup.moment("last night", made)


def test_a_project_comes_after_the_one_whose_network_it_uses() -> None:
    conn = {"networks": {"hub": {"name": "ops-os_default", "external": True}}}
    hub = {"networks": {"default": {"name": "ops-os_default"}}}
    assert backup.owners_first({"conn": conn, "ops-os": hub}) == ["ops-os", "conn"]
    assert backup.owners_first({"conn": conn}) == ["conn"]  # the network is somebody else's
    both = {"a": {"networks": {"x": {"name": "x"}, "y": {"name": "y", "external": True}}},
            "b": {"networks": {"y": {"name": "y"}, "x": {"name": "x", "external": True}}}}  # fmt: skip
    assert sorted(backup.owners_first(both)) == ["a", "b"]


def test_a_second_key_does_not_replace_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("OPS_OS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(sys, "argv", ["backup.py", "key"])
    assert backup.main() == 0
    file = tmp_path / "home/backup.key"
    first, shown = file.read_text(), capsys.readouterr().out
    assert file.stat().st_mode & 0o77 == 0 and first.strip() not in shown
    person = next(x for x in shown.splitlines() if x.startswith(sealed.PERSON))
    assert read(written(first, b"x"), person, 1) == [b"x"]
    assert backup.main() == 1 and file.read_text() == first


def test_a_piece_is_known_by_how_it_is_started() -> None:
    def started(*cmd: str) -> dict[str, object]:
        return {"Config": {"Entrypoint": None, "Cmd": list(cmd)}}

    assert backup.runs(started("helm", "serve"), "helm")
    assert not backup.runs(started("helm", "version"), "helm") and not backup.runs(started("dispatch", "serve"), "helm")


def test_a_link_is_followed_step_by_step(tmp_path: Path) -> None:
    (tmp_path / "far").mkdir()
    (tmp_path / "far/x.env").write_text("A=1")
    (tmp_path / "way").symlink_to("far")
    (tmp_path / "x").symlink_to(tmp_path / "way/x.env")
    links, real = backup.follow(str(tmp_path / "x"))
    assert real == str(tmp_path / "far/x.env")
    assert links == {str(tmp_path / "x"): str(tmp_path / "way/x.env"), str(tmp_path / "way"): "far"}
    (tmp_path / "loop").symlink_to("loop")
    for bad in ("loop", "not-there"):
        with pytest.raises(backup.Failed):
            backup.follow(str(tmp_path / bad))


def test_a_folder_that_only_begins_the_same_is_not_under_another() -> None:
    assert backup.under("/dev/x", *backup.NEVER) and backup.under("/dev", *backup.NEVER)
    assert not backup.under("/devices/x", *backup.NEVER) and backup.under("/a/b", "/a/")


def test_a_variable_that_only_the_starting_shell_has_is_named() -> None:
    warned = 'level=warning msg="The \\"CONFIGS\\" variable is not set. Defaulting to a blank string."\n'
    warned += warned.replace("CONFIGS", "AREA") + warned.replace("CONFIGS", "cret9")
    said = backup.unset(warned, "a: ${CONFIGS}/x ${AREA:-}\npassword: se$cret9")
    assert "takes AREA, CONFIGS from the shell" in said and said.endswith("front of this command: AREA=... CONFIGS=...")
    assert "cret9" not in said  # which is a part of a password
    assert backup.unset("env file /x.env not found", "a: ${CONFIGS}") == ""


def test_an_image_without_a_tag_is_the_latest_and_no_other() -> None:
    assert backup.with_tag("relay") == "relay:latest"
    assert backup.with_tag("localhost:5000/ops/relay") == "localhost:5000/ops/relay:latest"
    assert backup.with_tag("localhost:5000/ops/relay:3") == "localhost:5000/ops/relay:3"


def test_an_image_of_a_registry_gets_a_name_of_its_own_in_a_backup() -> None:
    digest = "0123456789ab" + "c" * 52
    assert backup.own_name(f"nats@sha256:{digest}") == "ops-os-backup/nats:0123456789ab"
    assert backup.own_name(f"ghcr.io:443/Ops/relay@sha256:{digest}") == "ops-os-backup/ghcr-io-443-ops-relay:0123456789ab"
