"""tools/release.py: what goes into a release of all the pieces, and what stops one."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).parents[1]
A, B = "a" * 40, "b" * 40


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release", ROOT / "tools" / "release.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["release"] = module
    spec.loader.exec_module(module)
    return module


def git(folder: Path, *args: str) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", *who, *args], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str]:
    folder = tmp_path / "helm"
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        '[project]\nversion = "0.3.0"\ndependencies = ["relay-bus @ git+https://github.com/areed145/relay"]\n'
    )
    (folder / "code.py").write_text("x = 1\n")
    git(folder, "init", "-q")
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "one")
    return folder, git(folder, "rev-parse", "HEAD")


def release(**pieces: str) -> dict[str, Any]:
    return {"release": "2027.01.05", "nats": {"version": "2.14.11"}, "pieces": {p: {"commit": c} for p, c in pieces.items()}}


def test_a_name_is_the_day_and_never_one_that_was_used(tool: ModuleType) -> None:
    day = dt.date(2027, 1, 5)
    assert tool.next_name(day, []) == "2027.01.05"
    assert tool.next_name(day, ["ops-os-2027.01.04"]) == "2027.01.05"
    assert tool.next_name(day, ["ops-os-2027.01.05", "ops-os-2027.01.05.2"]) == "2027.01.05.3"


@pytest.mark.parametrize(
    "line",
    [
        '  "relay-bus @ git+https://github.com/areed145/relay",',
        'relay = ["relay-bus @ git+https://github.com/areed145/relay"]',
        '  "relay-bus[mcp] @ git+https://github.com/areed145/relay.git@main",',
    ],
)
def test_relays_client_is_named_by_its_commit_however_often_it_is_done(tool: ModuleType, line: str) -> None:
    once = tool.pin(line, A)
    assert f"areed145/relay@{A}" in once
    assert tool.pin(once, A) == once
    assert f"@{B}" in tool.pin(once, B) and A not in tool.pin(once, B)


def test_a_client_named_in_a_new_way_stops_the_release(tool: ModuleType) -> None:
    with pytest.raises(tool.Failed):
        tool.pin('"relay-bus @ https://github.com/areed145/relay/archive/main.zip"', A)


def test_fetch_pins_the_client_and_says_each_version(tool: ModuleType, repo: tuple[Path, str]) -> None:
    folder, commit = repo
    (folder.parent / "relay").mkdir()
    own = folder.parent / "relay"
    (own / "pyproject.toml").write_text('[project]\nversion = "0.1.0"\n')
    git(own, "init", "-q")
    git(own, "add", ".")
    git(own, "commit", "-qm", "one")
    relay = git(own, "rev-parse", "HEAD")
    r = release(relay=relay, helm=commit)
    tool.fetch(r, folder.parent)
    tool.fetch(r, folder.parent)
    assert f"areed145/relay@{relay}" in (folder / "pyproject.toml").read_text()
    assert r["pieces"]["helm"]["version"] == "0.3.0"


def test_a_folder_that_isnt_what_the_release_names_stops_it(tool: ModuleType, repo: tuple[Path, str]) -> None:
    folder, commit = repo
    with pytest.raises(tool.Failed, match="the release has helm at"):
        tool.at("helm", A, folder)
    (folder / "code.py").write_text("x = 2\n")
    with pytest.raises(tool.Failed, match=r"changes of its own: code\.py"):
        tool.at("helm", commit, folder)


def test_build_refuses_a_piece_whose_client_wasnt_pinned(tool: ModuleType, repo: tuple[Path, str]) -> None:
    folder, commit = repo
    r = release(relay=A, helm=commit)
    del r["pieces"]["relay"]
    r["pieces"] = {"helm": {"commit": commit}, "relay": {"commit": A}}
    with pytest.raises(tool.Failed, match="run fetch first"):
        tool.build(r, folder.parent)


def test_an_image_gets_the_libraries_that_the_drills_ran_with(tool: ModuleType) -> None:
    lines = tool.dockerfile("# a piece\nFROM python:3.13-slim\nRUN pip install .\n").splitlines()
    assert lines[1].startswith("FROM") and lines[2].startswith("COPY ") and lines[3].startswith("ENV PIP_CONSTRAINT=")
    assert lines[4] == "RUN pip install ."
    with pytest.raises(tool.Failed):
        tool.dockerfile("FROM a\nFROM b\n")


def test_build_refuses_when_nothing_says_what_was_tested(tool: ModuleType, repo: tuple[Path, str]) -> None:
    folder, commit = repo
    project = folder / "pyproject.toml"
    project.write_text(tool.pin(project.read_text(), A))
    with pytest.raises(tool.Failed, match="run libraries first"):
        tool.build({**release(), "pieces": {"helm": {"commit": commit}, "relay": {"commit": A}}}, folder.parent)


def test_a_short_commit_or_an_unknown_piece_is_refused(tool: ModuleType) -> None:
    with pytest.raises(tool.Failed, match="whole commit"):
        tool.plan({"conn": "12bb1cb"})
    with pytest.raises(tool.Failed, match="no piece"):
        tool.plan({"badger": A})


def test_notes_say_what_changed_since_the_last_release(tool: ModuleType) -> None:
    text = tool.notes(release(relay=A, conn=B, helm=A), release(relay=A, conn=A))
    row = {line.split("|")[1].strip(): line for line in text.splitlines() if line.startswith("| ")}
    assert "unchanged" in row["Relay"]
    assert f"conn/compare/{A}...{B}" in row["Conn"]
    assert "the first" in row["Helm"]


def test_a_failed_step_ends_the_run_and_writes_nothing(
    tool: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "release.json"
    file.write_text(json.dumps(release(relay=A, helm=A)))
    before = file.read_text()
    assert tool.main(["build", str(tmp_path), "--file", str(file)]) == 1
    assert "build:" in capsys.readouterr().err
    assert file.read_text() == before


def test_the_workflow_publishes_last_and_only_when_asked() -> None:
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    assert jobs["images"]["needs"] == "drills" and jobs["drills"]["needs"] == "plan"
    steps = jobs["images"]["steps"]
    pushes = [i for i, s in enumerate(steps) if "release.py publish" in s.get("run", "") or "release create" in s.get("run", "")]
    tried = next(i for i, s in enumerate(steps) if "release.py try" in s.get("run", ""))
    assert len(pushes) == 2 and min(pushes) > tried
    assert all(steps[i]["if"] == "inputs.publish" for i in pushes)


def test_an_image_has_a_name_of_the_releases_own(tool: ModuleType) -> None:
    assert tool.image("lattice", {"release": "2027.01.05"}) == "ghcr.io/areed145/ops-os-lattice:2027.01.05"


@pytest.mark.parametrize(
    ("said", "tries", "works"),
    [
        (["docker push: denied", ""], 2, True),
        (["docker push: denied", "docker push: denied"], 2, False),
        (["docker push: no space left on device"], 1, False),
    ],
)
def test_a_refused_push_is_tried_once_more(
    tool: ModuleType, monkeypatch: pytest.MonkeyPatch, said: list[str], tries: int, works: bool
) -> None:
    """GitHub refuses the first push of a new image, which makes its package (#803)."""
    left, pushed = list(said), []

    def run(*cmd: str) -> str:
        pushed.append(cmd)
        if why := left.pop(0):
            raise tool.Failed(why)
        return ""

    monkeypatch.setattr(tool, "run", run)
    if works:
        tool.push("x", wait=0)
    else:
        with pytest.raises(tool.Failed):
            tool.push("x", wait=0)
    assert len(pushed) == tries
