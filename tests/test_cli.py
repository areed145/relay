from __future__ import annotations

from pathlib import Path

import pytest
from conftest import KINDS, Server

from relay.cli import main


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
