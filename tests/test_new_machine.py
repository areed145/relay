"""A site whose machine, and NATS store, was replaced: the hub gets everything the new one says (#765)."""

from __future__ import annotations

import shutil
from pathlib import Path

from conftest import Pair, eventually
from test_site_keys import cfg, count

from relay.service import RelayService


async def test_what_a_new_machine_says_first_reaches_the_hub(hub_and_leaf: Pair, tmp_path: Path) -> None:
    hub, leaf = hub_and_leaf.hub, hub_and_leaf.leaf
    lake = RelayService(cfg("lake", "hub", hub))
    await lake.start(guard=False)
    try:
        for run, said in enumerate((5, 3)):
            hewie = RelayService(cfg("hewie", "leaf", leaf))
            await hewie.start(guard=False)
            for n in range(said):
                await hewie.relay.publish("ha.state.changed", {"n": n, "machine": run})
            want = 5 if run == 0 else 8

            async def there(want: int = want) -> bool:
                return await count(lake.relay, "RELAY_HA") == want

            await eventually(there, timeout=40)
            await hewie.stop()
            leaf.stop()
            shutil.rmtree(tmp_path / "leaf-js")
            leaf.start()
    finally:
        await lake.stop()
