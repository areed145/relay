"""The review workflow's last step: a green check has a review behind it (areed145/relay#371). It is run as GitHub runs it, with
a ``gh`` that answers from files."""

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
SINCE = "2026-12-27T01:27:56Z"
BEFORE, AFTER = "2026-12-27T01:07:46Z", "2026-12-27T01:28:40Z"
GH = """#!/usr/bin/env bash
case "$3" in */files*) f=files;; */issues/*) f=comments;; *) f=inline;; esac
exec jq -r "$5" "$HERE/$f.json"
"""


def by(login: str, at: str, body: str = "## Code review\n\nNo issues found.") -> dict[str, Any]:
    return {"user": {"login": login}, "created_at": at, "body": body}


@pytest.mark.skipif(shutil.which("jq") is None, reason="needs jq")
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
    tmp_path: Path, comments: list[Any], inline: list[Any], files: list[Any], code: int, says: str
) -> None:
    step = yaml.safe_load(FLOW.read_text())["jobs"]["review"]["steps"][-1]
    for name, rows in (("comments", comments), ("inline", inline), ("files", files)):
        (tmp_path / f"{name}.json").write_text(json.dumps(rows))
    (tmp_path / "gh").write_text(GH)
    (tmp_path / "gh").chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "HERE": str(tmp_path), "SINCE": SINCE, "REPO": "o/r", "PR": "1"}
    got = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True, timeout=30)
    assert (got.returncode, says in got.stdout) == (code, True), got.stdout + got.stderr
