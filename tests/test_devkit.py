"""The files that sync_devkit.py copies into the pieces, and the workflow that notices when a copy differs."""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path

import pytest
from test_workspace import load

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github/workflows/devkit.yml"


each_copy = pytest.mark.parametrize("name", ["id_token.py", "terminal.py", "links.py", "switcher.py", "static/terminal.html"])


@pytest.fixture
def helm(tmp_path: Path) -> Path:
    """Helm's repo with everything that the kit writes, the terminal and the sign-in check among them."""
    repo = tmp_path / "helm"
    repo.mkdir()
    assert load().main([str(repo)]) == 0
    return repo


@each_copy
def test_a_copy_that_was_edited_or_missed_a_fix_is_named(helm: Path, name: str, capsys: pytest.CaptureFixture[str]) -> None:
    kit = load()
    assert kit.main(["--check", str(helm)]) == 0
    copy = helm / "src/helm" / name
    edited = copy.read_text() + "\n"
    copy.write_text(edited)
    capsys.readouterr()
    assert kit.main(["--check", str(helm)]) == 1
    out = capsys.readouterr().out
    assert f"helm: differs src/helm/{name}\n" in out and "python tools/sync_devkit.py" in out
    assert copy.read_text() == edited, "a check changes nothing"


@each_copy
def test_a_copy_that_is_gone_is_named(helm: Path, name: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Somebody who moves the sign-in check into another module changes it where nothing compares it."""
    (helm / "src/helm" / name).unlink()
    capsys.readouterr()
    assert load().main(["--check", str(helm)]) == 1
    assert f"helm: differs src/helm/{name}\n" in capsys.readouterr().out


def test_the_workflow_runs_when_any_source_changes() -> None:
    """A source that isn't in its paths would be noticed only at night."""
    text = WORKFLOW.read_text()
    paths = re.findall(r"^      - (\S+/\S+)$", text.split("paths:")[1].split("schedule:")[0], re.M)
    kit = load()
    copies = (*kit.TERMINAL, kit.PICKER)
    sources = [f"src/relay/{f}" for f in copies] + [f"tools/devkit/shared/{kit.SIGN_IN}"]
    sources += ["tools/sync_devkit.py", "tools/release.py"]
    for source in sources:
        assert (ROOT / source).exists()
        assert any(fnmatch.fnmatch(source, p) for p in paths), source


def test_the_workflow_checks_every_piece() -> None:
    found = re.search(r'pieces="([^"]+)"', WORKFLOW.read_text())
    assert found and set(found[1].split()) == set(load().PIECES)


def test_every_repo_gets_the_nats_a_site_gets(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Its tests and drills said nothing about the NATS in use while they ran an older one (#697)."""
    kit = load()
    said = re.search(r'^NATS = "(.+?)"', (ROOT / "tools/release.py").read_text(), re.M)
    assert said and said[1] == kit.NATS
    repo = tmp_path / "helm"
    ci = repo / ".github/workflows/ci.yml"
    ci.parent.mkdir(parents=True)
    ci.write_text("name: CI\nenv:\n  NATS_VERSION: v2.12.3\n  OTHER: v2.12.3\n")
    assert kit.main(["--check", str(repo)]) == 1
    assert ".github/workflows/ci.yml" in capsys.readouterr().out
    assert kit.main([str(repo)]) == 0
    assert ci.read_text() == f"name: CI\nenv:\n  NATS_VERSION: v{kit.NATS}\n  OTHER: v2.12.3\n", "only that line is the kit's"
    assert f"NATS_VERSION: v{kit.NATS}\n" in (repo / ".github/workflows/drills.yml").read_text()
    assert f"ARG NATS_VERSION=v{kit.NATS}\n" in (repo / ".devcontainer/Dockerfile").read_text()
    assert f"image: nats:{kit.NATS}\n" in (repo / ".devcontainer/compose.yaml").read_text()
