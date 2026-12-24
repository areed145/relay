from __future__ import annotations

import asyncio
import traceback
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import KINDS, NATS_BIN, Server, free_port, needs_nats, write_conf

from relay.cli import COMMANDS, cmd_sub, main, parser
from relay.config import ConfigError, load_config


def write_cfg(tmp_path: Path, url: str = "nats://127.0.0.1:1") -> Path:
    f = tmp_path / "relay.yaml"
    f.write_text(f"""
site: lake
store: "sqlite:///{tmp_path}/relay.db"
nats: {{servers: ["{url}"]}}
registry: {{paths: ["{KINDS}"]}}
topology: {{role: hub, sites: [lake, hewie], domains: {{ha: {{max_age: 30d}}, demo: {{}}}}}}
""")
    return f


def test_kinds_and_plan(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = str(write_cfg(tmp_path))
    assert main(["-c", cfg, "kinds"]) == 0
    assert "ha.state.changed" in capsys.readouterr().out
    assert main(["-c", cfg, "kinds", "demo.reading.taken"]) == 0
    assert '"latest": 2' in capsys.readouterr().out
    assert main(["-c", cfg, "kinds", "nope.no.no"]) == 1
    assert main(["-c", cfg, "streams"]) == 0
    assert "SITE_HEWIE[ha.>] via $JS.hewie.API" in capsys.readouterr().out


def test_check_reports_unreachable_nats(tmp_path: Path) -> None:
    assert main(["-c", str(write_cfg(tmp_path)), "check"]) == 1


def test_pub_and_replay(tmp_path: Path, nats_server: Server, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = str(write_cfg(tmp_path, nats_server.url))
    assert main(["-c", cfg, "streams", "--apply"]) == 0
    assert main(["-c", cfg, "check"]) == 0
    assert main(["-c", cfg, "pub", "demo.reading.taken", '{"sensor": "a", "value": 1, "unit": "C"}']) == 0
    assert main(["-c", cfg, "pub", "demo.reading.taken", '{"sensor": "a"}']) == 2
    capsys.readouterr()
    assert main(["-c", cfg, "replay", "demo.>", "--json"]) == 0
    assert '"sensor":"a"' in capsys.readouterr().out


@pytest.mark.parametrize(("text", "says"), [
    ('nats: {servers: "nats://relay:s3cret@h:1"}', "nats.servers: Input should be a valid list"),
    ("nats: {passwrod: s3cret}", "nats.passwrod: Extra inputs are not permitted"),
    ("site: lake\nnats:\n  password: *s3cret\n", "this isn't valid YAML at line 3, column 13"),
    ('nats: {password: "s3cret', "this isn't valid YAML at line 1"),
    ("nats: {user: relay, password:s3cret}", "nats.password: Extra inputs are not permitted"),
    ("nats: {password: !!int s3cret}", "this isn't valid YAML"),
    ("nats://relay:s3cret@h:1", "this should be a mapping of settings"),
])
def test_a_config_that_doesnt_load_says_where_and_not_what(
    text: str, says: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    f = tmp_path / "relay.yaml"
    f.write_text(text)
    assert main(["-c", str(f), "kinds"]) == 1
    said = " ".join(capsys.readouterr().err.split())
    assert says in said and "s3cret" not in said
    with pytest.raises(ConfigError) as e:
        load_config(f)
    assert "s3cret" not in "".join(traceback.format_exception(e.value))


def test_half_a_password_isnt_shown_when_a_comma_splits_the_address(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RELAY_NATS_URL", "nats://relay:s3,cret@h:1")
    assert main(["-c", str(write_cfg(tmp_path)), "check"]) == 1
    said = capsys.readouterr().err
    assert "a comma as %2C" in " ".join(said.split()) and "s3," not in said and "relay:s3" not in said


def test_an_empty_section_still_takes_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "relay.yaml"
    f.write_text("nats:\n")
    monkeypatch.setenv("RELAY_NATS_PASSWORD", "s3cret")
    assert load_config(f).nats.password == "s3cret"
    f.write_text("nats: nats://hub:4222\n")
    with pytest.raises(ConfigError, match="nats should be a mapping"):
        load_config(f)


def test_check_doesnt_print_a_password_in_the_address(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["-c", str(write_cfg(tmp_path, "nats://relay:s3cret@127.0.0.1:1")), "check"]) == 1
    said = "".join(capsys.readouterr().err.split())
    assert "nats://127.0.0.1:1" in said and "s3cret" not in said


def test_check_doesnt_print_the_password_once_connected(
    guarded_server: Server, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    url = guarded_server.url.replace("nats://", "nats://relay:s3cret@")
    assert main(["-c", str(write_cfg(tmp_path, url)), "check"]) == 0
    said = capsys.readouterr().out
    assert "connected" in said and "s3cret" not in said


@pytest.fixture
def guarded_server(tmp_path: Path) -> Iterator[Server]:
    """A broker that lets in only who signs in, as deploy/nats/*.conf do."""
    if NATS_BIN is None:
        pytest.skip("nats-server not on PATH (set NATS_SERVER)")
    port = free_port()
    users = "authorization { users: [ { user: relay, password: s3cret } ] }"
    srv = Server("guarded", write_conf(tmp_path, "guarded", port, "lake", users), port).start()
    yield srv
    srv.stop()


@needs_nats
def test_every_command_signs_in_to_the_broker(
    tmp_path: Path, guarded_server: Server, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """relay#147: replay, pub, sub, state, sources, sites and demo left out the credentials that check signs in with."""
    cfg = str(write_cfg(tmp_path, guarded_server.url))
    monkeypatch.setenv("RELAY_NATS_USER", "relay")
    monkeypatch.setenv("RELAY_NATS_PASSWORD", "s3cret")
    reading = ["pub", "demo.reading.taken", '{"sensor": "a", "value": 1, "unit": "C"}']
    ran = [["streams", "--apply"], ["check"], reading, ["replay", "demo.>", "--json"], ["sources"], ["state"], ["sites"],
           ["modes"], ["demo", "--count", "1", "--every", "0"]]
    for args in ran:
        code = main(["-c", cfg, *args])
        said = capsys.readouterr()
        # an empty broker has no state, sites or modes to show, which those say and exit with 1
        assert code == 0 or (args[0] in ("state", "sites", "modes") and f"no {args[0][:4]}" in said.err), (args, said.err)
        if args[0] == "replay":
            assert '"sensor":"a"' in said.out

    async def listen() -> None:
        await asyncio.wait_for(cmd_sub(load_config(cfg), parser().parse_args(["sub", "demo.>"])), 5)

    with pytest.raises(TimeoutError):  # it listens until it is stopped
        asyncio.run(listen())
    assert "listening on demo.>" in capsys.readouterr().err
    # these don't connect, or sign in through Relay.from_config
    others = {None, "serve", "kinds", "reach", "pieces", "bridge", "mcp"}
    assert {a[0] for a in ran} | {"sub"} | others == set(COMMANDS)  # a new command belongs in one of them
