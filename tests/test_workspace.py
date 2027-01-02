"""The multi-repo workspace sync_devkit.py writes beside the seven repos: its folders, and tasks that call real commands."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "ops-os.sh"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sync_devkit", ROOT / "tools" / "sync_devkit.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sync_devkit"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_a_piece_that_serves_its_console_gets_relays_copy(tmp_path: Path) -> None:
    kit = load()
    ours = [f for f in kit.wanted(tmp_path, kit.PIECES["relay"]) if f.startswith("src/")]
    assert ours == ["src/relay/id_token.py"], "Relay has the sources, but for what checks a sign-in"
    wanted = kit.wanted(tmp_path, kit.PIECES["helm"])
    for f in ("terminal.py", "static/terminal.html"):
        assert wanted[f"src/helm/{f}"] == (ROOT / "src/relay" / f).read_text()


def test_workspace_folders_are_siblings_under_the_workspace_file() -> None:
    folders = json.loads(load().workspace_json())["folders"]
    assert [f["path"] for f in folders] == [f["name"] for f in folders]
    assert all("/" not in f["path"] and not f["path"].startswith(".") for f in folders)
    assert not (ROOT / "ops-os.code-workspace").exists(), "the workspace lives beside the seven, not in a repo"


def test_workspace_flag_writes_beside_the_seven(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    kit = load()
    monkeypatch.setattr(kit, "HERE", tmp_path / "relay" / "tools")
    assert kit.main(["--workspace"]) == 0
    assert (tmp_path / "ops-os.code-workspace").read_text() == kit.workspace_json()
    assert kit.main(["--workspace", "--check"]) == 0


def test_kit_sets_no_interpreter_path() -> None:
    settings = (ROOT / "tools" / "devkit" / "files" / ".vscode" / "settings.json").read_text()
    assert "python.defaultInterpreterPath" not in settings


def test_every_drill_can_be_picked() -> None:
    data = json.loads(load().workspace_json())
    (pick,) = data["tasks"]["inputs"]
    on_disk = sorted(p.parent.name for p in (ROOT / "drill").glob("*/drill.py"))
    assert pick["options"] == on_disk and len(on_disk) == 7


def test_every_task_calls_a_command_the_script_has() -> None:
    commands = set(re.findall(r"^  ([a-z]+)\)", SCRIPT.read_text(), re.M))
    tasks = json.loads(load().workspace_json())["tasks"]["tasks"]
    for t in tasks:
        assert t["command"].startswith("tools/ops-os.sh "), t["label"]
        assert t["command"].split()[1] in commands, t["label"]
    assert [t["label"] for t in tasks if t.get("runOptions")] == ["ops-os: create missing venvs"]


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_script_lists_drills_and_refuses_unknown_ones(tmp_path: Path) -> None:
    (tmp_path / "relay").symlink_to(ROOT)
    run = subprocess.run(
        ["bash", str(SCRIPT), "drills"],
        env={"OPS_OS_ROOT": str(tmp_path), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0 and run.stdout.split() == sorted(p.parent.name for p in (ROOT / "drill").glob("*/drill.py"))
    bad = subprocess.run(
        ["bash", str(SCRIPT), "drill", "nowhere"],
        env={"OPS_OS_ROOT": str(tmp_path), "PATH": "/usr/bin:/bin"},
        capture_output=True,
    )
    assert bad.returncode == 2
