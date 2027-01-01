"""Copy a site's folder without Seer's part in it, for a hub whose Seer the exercises leave alone.

    python sim/kit/lean.py sim/ocant --to /srv/ocant

Seer keeps every project's lessons together, and a case would wait for good at a step that no Seer works.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def without_seer(site: Path) -> None:
    """Take Seer's part out of a copy: its lessons, and each step a case would wait at when no Seer works Dispatch's tasks."""
    for file, starts in ((site / "site.yaml", "seer:"), (site / "setup" / "dispatch.yaml", "- {name: brief,")):
        lines = file.read_text().splitlines(keepends=True)
        kept = [x for x in lines if not x.lstrip().startswith(starts)]
        if len(kept) == len(lines):
            raise ValueError(f"{file} has no line that starts with {starts!r}")
        file.write_text("".join(kept))
    shutil.rmtree(site / "seer")


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("site", type=Path, help="the site's folder, which stays as it is")
    p.add_argument("--to", type=Path, required=True, help="the copy, which mustn't be there yet")
    a = p.parse_args()
    shutil.copytree(a.site, a.to, ignore=shutil.ignore_patterns("__pycache__"))
    without_seer(a.to)


if __name__ == "__main__":
    main()
