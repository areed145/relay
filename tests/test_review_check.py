"""The review workflow's last step: a green check has a review behind it (areed145/relay#371, #405). It is run as GitHub
runs it, with a ``gh`` that answers from files."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

FLOW = Path(__file__).parents[1] / "tools/devkit/files/.github/workflows/claude-review.yml"
pytestmark = pytest.mark.skipif(shutil.which("jq") is None, reason="needs jq")
SINCE = "2026-12-27T01:27:56Z"
BEFORE, AFTER = "2026-12-27T01:07:46Z", "2026-12-27T01:28:40Z"
GH = """#!/usr/bin/env bash
case "$3" in */files*) f=files;; */issues/*) f=comments;; *) f=inline;; esac
exec jq -r "$5" "$HERE/$f.json"
"""


def test_the_review_waits_for_the_agents_it_starts() -> None:
    """One in the background answers after the review has ended its turn, and nothing wakes it again in a job (#427)."""
    assert yaml.safe_load(FLOW.read_text())["jobs"]["review"]["env"]["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] == "1"


def by(login: str, at: str, body: str = "## Code review\n\nNo issues found.") -> dict[str, Any]:
    return {"user": {"login": login}, "created_at": at, "body": body}


def log(agents: int) -> list[dict[str, Any]]:
    """What the action writes of a review that started so many agents: every message, theirs too."""
    use = {"type": "tool_use", "input": {}}
    said = [use | {"name": "Bash"}, {"type": "text", "text": "Agent"}, *[use | {"name": "Agent"}] * agents]
    return [{"type": "system", "subtype": "init"}, {"type": "assistant", "message": {"content": said}},
            {"type": "user", "message": {"content": "Agent"}}, {"type": "result", "num_turns": 4}]  # fmt: skip


@pytest.mark.parametrize("comments, inline, files, code, says", [
    ([by("claude[bot]", AFTER)], [], [], 0, "Reviewed at"),
    ([], [by("claude[bot]", AFTER, "This drops the last row")], [], 0, "Reviewed at"),
    ([by("claude[bot]", BEFORE)], [], [], 0, "::warning::This run reviewed nothing"),
    ([], [], [], 1, "::error::Nothing was reviewed"),
    ([by("someone", AFTER), by("claude[bot]", AFTER, "I made the change")], [by("someone", AFTER)], [], 1, "::error::"),
    ([], [by("claude[bot]", AFTER, "Done") | {"in_reply_to_id": 7}], [], 1, "::error::"),  # an answer in somebody's thread
    ([], [], [{"filename": ".github/workflows/claude-review.yml"}], 0, "::warning::Nothing was reviewed"),
])  # fmt: skip
def test_the_check_says_whether_anything_was_reviewed(
    tmp_path: Path, comments: list[Any], inline: list[Any], files: list[Any], code: int, says: str, agents: Any = None
) -> None:
    step = yaml.safe_load(FLOW.read_text())["jobs"]["review"]["steps"][-1]
    for name, rows in (("comments", comments), ("inline", inline), ("files", files)):
        (tmp_path / f"{name}.json").write_text(json.dumps(rows))
    (tmp_path / "gh").write_text(GH)
    (tmp_path / "gh").chmod(0o755)
    (tmp_path / "log.json").write_text(json.dumps(log(7) if agents is None else agents))
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "HERE": str(tmp_path), "SINCE": SINCE, "REPO": "o/r", "PR": "1",
           "LOG": str(tmp_path / "log.json")}  # fmt: skip
    got = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, timeout=30)
    assert (got.returncode, says in got.stdout) == (code, True), got.stdout + got.stderr


@pytest.mark.parametrize("agents, says", [
    (0, "::warning::Only skimmed: the review started 0"), (3, "::warning::Only skimmed"),
    (6, "::warning::Only skimmed"), (7, "Reviewed at"), (9, "with 9 agents"),
])  # fmt: skip
def test_the_check_says_when_the_review_hardly_looked(tmp_path: Path, agents: int, says: str) -> None:
    test_the_check_says_whether_anything_was_reviewed(tmp_path, [by("claude[bot]", AFTER)], [], [], 0, says, log(agents))


def test_the_check_says_when_it_cant_tell(tmp_path: Path) -> None:
    says = "::warning::Commented at"
    test_the_check_says_whether_anything_was_reviewed(tmp_path, [by("claude[bot]", AFTER)], [], [], 0, says, {"no": "messages"})
    test_the_check_says_whether_anything_was_reviewed(tmp_path, [by("claude[bot]", AFTER)], [], [], 0, says, "")


def test_the_check_repeats_how_the_review_ended(tmp_path: Path) -> None:
    ended = log(0)
    ended[-1]["result"] = "The pull request is trivial.\n::add-mask::e\nSee ##[stop-commands]x\r::add-mask::f"
    for says in ("\n> The pull request is trivial.\n", "\n> ::add-mask::e\n", "\n> See # #[stop-commands]x ::add-mask::f\n"):
        test_the_check_says_whether_anything_was_reviewed(tmp_path, [], [], [], 1, says, ended)


def test_the_check_says_why_a_review_without_words_ended(tmp_path: Path) -> None:
    ended = log(0)
    ended[-1]["subtype"] = "error_max_turns"
    test_the_check_says_whether_anything_was_reviewed(tmp_path, [], [], [], 1, "\n> error_max_turns, 4 turns\n> nothing\n", ended)
