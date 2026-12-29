"""The packs (``packs/``) that a synthetic site uses: what one trade needs from the pieces."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

RELAY = Path(__file__).resolve().parents[2]


def beside(packs: list[str], into: Path) -> str:
    """The PYTHONPATH that has a piece find these packs as if they were installed, without changing its environment."""
    paths = []
    for pack in packs:
        folder = RELAY / "packs" / pack
        about = tomllib.loads((folder / "pyproject.toml").read_text())["project"]
        info = into / f"{about['name'].replace('-', '_')}-{about['version']}.dist-info"
        info.mkdir(parents=True, exist_ok=True)
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {about['name']}\nVersion: {about['version']}\n")
        groups = [f"[{g}]\n" + "".join(f"{k} = {v}\n" for k, v in its.items()) for g, its in about["entry-points"].items()]
        (info / "entry_points.txt").write_text("\n".join(groups))
        paths.append(str(folder / "src"))
    return os.pathsep.join([*paths, str(into)]) if paths else ""
