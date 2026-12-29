"""Make the key that a site links in to its hub with, and put it in that site's env file without showing it.

    python deploy/nats/link_key.py deploy/leaf.env

It prints the half that the hub needs, which is no secret. The other half stays in the file, as HUB_LINK_SEED, and nowhere else.
A file that has a key keeps it: say --replace for a new one, and give the hub its new half (docs/how-to/security.md). ``--show``
prints the hub's half of the key that is there. ``--readings`` does the same for the site's second link, whose key is
HUB_READINGS_SEED.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import nkeys

NAME = "HUB_LINK_SEED"
READINGS = "HUB_READINGS_SEED"


def new() -> str:
    return bytes(nkeys.encode_seed(os.urandom(32), nkeys.PREFIX_BYTE_USER)).decode()


def public(seed: str) -> str:
    return bytes(nkeys.from_seed(bytearray(seed.encode())).public_key).decode()


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("file", type=Path, help="the site's env file, such as leaf.env")
    how = p.add_mutually_exclusive_group()
    how.add_argument("--replace", action="store_true", help="make a new key where there is one")
    how.add_argument("--show", action="store_true", help="only print the hub's half of the key that is there")
    p.add_argument("--readings", action="store_true", help="the key of the second link, for readings (leaf.twolinks.conf)")
    a = p.parse_args()
    name = READINGS if a.readings else NAME
    if not a.file.exists():
        print(f"{a.file} isn't there. Nothing was written.", file=sys.stderr)
        return 1
    lines = a.file.read_text().splitlines()
    had = [x.partition("=")[2].strip() for x in lines if x.startswith(f"{name}=")]
    if a.show:
        if not any(had):
            print(f"{a.file} has no {name}.", file=sys.stderr)
            return 1
        print(public(next(x for x in had if x)))
        return 0
    if any(had) and not a.replace:
        print(
            f"{a.file} has a key already. Nothing was written: --show prints the hub's half, --replace makes a new one.",
            file=sys.stderr,
        )
        return 1
    seed = new()
    at = next((i for i, x in enumerate(lines) if x.startswith(f"{name}=")), len(lines))
    kept = [x for x in lines if not x.startswith(f"{name}=")]
    kept.insert(at, f"{name}={seed}")
    a.file.write_text("\n".join(kept) + "\n")  # in place, so that it keeps its owner and mode
    if a.file.stat().st_mode & 0o077:
        print(f"Others on this machine can read {a.file}: chmod 600 {a.file}", file=sys.stderr)
    print(public(seed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
