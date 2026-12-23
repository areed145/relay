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


GLOSSARY = """# Glossary

## Dispatch: work

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| case | Work. | Dispatch | `Case`, `CaseState` | `work.<site>.case.*` | **incident**, **ticket**, issue (for a case) |
| outbox | The table. | All | `Outbox` | | event queue |

## Relay: messages

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| source | Who published. | Relay | `Source` | | sender |

## Kinds on Relay

| Kind | Owner | Meaning | Status |
|---|---|---|---|
| `work.case.opened` | Dispatch | A case started | Built |
| `control.hold.*` | Helm | Holds | Planned |

## Names any piece may use

`Model`, `Config`.
"""


def piece_repo(tmp: Path, piece: str, models: str, kinds: str = "", record: str = "") -> Path:
    root = tmp / piece
    pkg = root / "src" / piece
    pkg.mkdir(parents=True)
    (pkg / "models.py").write_text(models)
    (pkg / "service.py").write_text(
        f'outbox = Outbox(db, bus, domain="work")\noutbox.record("{record}", ref, {{}})\n' if record else ""
    )
    if kinds:
        (root / "kinds").mkdir()
        (root / "kinds" / "work.yaml").write_text(kinds)
    (root / "CLAUDE.md").write_text("See https://areed145.github.io/relay/ops-os/glossary/ for names.\n")
    return root


def names(tmp: Path, piece: str, **kw: str) -> dict[str, object]:
    cc = load()
    (tmp / "glossary.md").write_text(GLOSSARY)
    cc.GLOSSARY_FILE = tmp / "glossary.md"
    r = cc.Repo(piece, piece_repo(tmp, piece, **kw))
    cc.check_names(r)
    return {x.name: x for x in r.results}


def test_glossary_parses_classes_kinds_and_bold_words(tmp_path: Path) -> None:
    cc = load()
    g = cc.Glossary.parse(GLOSSARY)
    assert g.classes["Case"] == {"dispatch"} and g.classes["Outbox"] == {"all"}
    assert g.kinds == {"work.case.opened": "dispatch", "control.hold.*": "helm"}
    assert g.avoid == {"incident", "ticket"}
    assert g.plumbing == {"Model", "Config"}


def test_names_pass_when_everything_is_listed(tmp_path: Path) -> None:
    res = names(
        tmp_path,
        "dispatch",
        models="class Case:\n    pass\nclass Config:\n    pass\n",
        kinds="kinds:\n  - kind: work.case.opened\n",
        record="case.opened",
    )
    assert all(x.ok for x in res.values()), [(k, x.note) for k, x in res.items() if not x.ok]


def test_names_report_unlisted_and_foreign_kinds(tmp_path: Path) -> None:
    res = names(tmp_path, "dispatch", models="", kinds="kinds:\n  - kind: control.hold.placed\n", record="incident.opened")
    assert res["kinds in the glossary"].note == "not listed: work.incident.opened"
    assert res["kinds it owns"].note == "owned by another piece: control.hold.placed"


def test_names_report_unlisted_borrowed_and_ruled_out_classes(tmp_path: Path) -> None:
    res = names(tmp_path, "sigint", models="class Case:\n    pass\nclass Source:\n    pass\nclass IncidentView:\n    pass\n")
    assert "IncidentView" in res["models.py classes in the glossary"].note
    assert "Case (src/sigint/models.py) is Dispatch's" in res["no other piece's class names"].note
    assert "Source (src/sigint/models.py) is Relay's" in res["no other piece's class names"].note
    assert res["no words the glossary rules out"].note == "IncidentView (incident)"


def test_the_real_glossary_lists_every_published_kind() -> None:
    cc = load()
    g = cc.Glossary.parse((ROOT / "docs" / "ops-os" / "glossary.md").read_text())
    assert {"sigint.alert.opened", "work.case.triaged", "control.command.approved", "agents.answer.given"} <= set(g.kinds)
    assert g.classes["Case"] == {"dispatch"} and "relay" in g.classes["Envelope"]


def test_a_copy_of_another_pieces_kinds_that_fell_behind_is_reported(tmp_path: Path) -> None:
    cc = load()
    relay, dispatch = (make(tmp_path, p, "x") for p in ("relay", "dispatch"))
    (relay / "examples" / "kinds").mkdir(parents=True)
    (dispatch / "src" / "dispatch" / "kinds").mkdir(parents=True)
    copy, own = relay / "examples" / "kinds" / "work.yaml", dispatch / "src" / "dispatch" / "kinds" / "work.yaml"
    (relay / "examples" / "kinds" / "demo.yaml").write_text("kinds: []\n")  # nobody else's

    def found() -> tuple[bool, str]:
        repos = [cc.Repo("relay", relay), cc.Repo("dispatch", dispatch)]
        cc.check_copies(repos)
        [res] = repos[0].results
        return res.ok, res.note

    own.write_text("# Dispatch's\nkinds:\n  - kind: work.case.opened\n")
    copy.write_text("# Copied from Dispatch\nkinds:\n  - kind: work.case.opened\n")
    assert found() == (True, "")
    own.write_text(own.read_text() + "  - kind: work.process.changed\n")
    assert found() == (False, "differ: work.yaml (dispatch's)")
    alone = cc.Repo("relay", relay)
    cc.check_copies([alone])
    assert alone.results == [], "nothing was compared, so nothing is said to match"
