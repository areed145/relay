"""The multi-repo workspace: ops-os.code-workspace is what sync_devkit.py writes, and its tasks call real commands."""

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


def test_workspace_file_is_what_the_kit_writes() -> None:
    assert (ROOT / "ops-os.code-workspace").read_text() == load().workspace_json()


def test_every_drill_can_be_picked() -> None:
    data = json.loads(load().workspace_json())
    (pick,) = data["tasks"]["inputs"]
    on_disk = sorted(p.parent.name for p in (ROOT / "drill").glob("*/drill.py"))
    assert pick["options"] == on_disk and len(on_disk) == 5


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
