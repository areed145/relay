"""The conventions checker (tools/check_conventions.py): shared sections compare across repos, gaps are reported."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_conventions", ROOT / "tools" / "check_conventions.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_conventions"] = mod
    spec.loader.exec_module(mod)
    return mod


SECTION = """# {name}

## Part of Ops OS

{name} is one of the seven pieces of **Ops OS**, a small operating
system of services.

| Piece | Owns |
|---|---|
{rows}

{own}

## Next
"""


def readme(piece: str, own: str, shared_extra: str = "") -> str:
    rows = []
    for p in ["lattice", "relay", "sigint"]:
        name = p.capitalize()
        rows.append(f"| **{name}** (this one) | x |" if p == piece else f"| [{name}](https://areed145.github.io/{p}/) | x |")
    return SECTION.format(name=piece.capitalize(), rows="\n".join(rows), own=own + shared_extra)


def make(tmp: Path, piece: str, text: str) -> Path:
    root = tmp / piece
    root.mkdir()
    (root / "README.md").write_text(text)
    return root


def test_shared_sections_match_apart_from_own_row_and_paragraph(tmp_path: Path) -> None:
    cc = load()
    repos = [cc.Repo(p, make(tmp_path, p, readme(p, f"{p} does its own thing."))) for p in ["lattice", "relay", "sigint"]]
    cc.check_shared(repos)
    for r in repos:
        res = {x.name: x for x in r.results}
        assert res["README.md matches the other repos"].ok, res["README.md matches the other repos"].note
        assert res["README marks its own row"].ok


def test_a_drifted_shared_paragraph_is_reported(tmp_path: Path) -> None:
    cc = load()
    texts = {p: readme(p, f"{p} does its own thing.") for p in ["lattice", "relay", "sigint"]}
    texts["sigint"] = texts["sigint"].replace("a small operating\nsystem", "a large operating\nsystem")
    repos = [cc.Repo(p, make(tmp_path, p, t)) for p, t in texts.items()]
    cc.check_shared(repos)
    bad = {r.piece: next(x for x in r.results if x.name == "README.md matches the other repos") for r in repos}
    assert bad["lattice"].ok and bad["relay"].ok
    assert not bad["sigint"].ok


def test_missing_files_are_reported(tmp_path: Path) -> None:
    cc = load()
    r = cc.Repo("relay", make(tmp_path, "relay", "# Relay\n"))
    cc.check_files(r)
    missing = {x.name for x in r.results if not x.ok}
    assert "SECURITY.md" in missing and "README.md" not in missing
