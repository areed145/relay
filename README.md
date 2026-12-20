<p align="center">
  <img src="docs/assets/logo.svg" alt="Relay" width="96">
</p>

<h1 align="center">Relay</h1>

<p align="center">Every system and every site on one message bus, in one envelope.</p>

Relay is the messaging layer for a stack of small services (Lattice, Sigint, Dispatch, Helm, Seer, Conn), at two
houses and in an oil and gas operations center alike. The broker is [NATS](https://nats.io) with JetStream. Relay
adds the layer that makes it one system:

- **One envelope** on every message: id, source (service and site), kind, schema version, event time, Lattice
  entity ids, correlation and data. It follows the shape of CloudEvents.
- **Subjects you can guess:** `<domain>.<site>.<kind>.<event>`, such as `sigint.lake.alert.opened`.
- **Schema checks** on publish, from a registry of versioned JSON Schemas, with a guard at the hub for producers
  that skip them.
- **Store and forward:** each site keeps its own messages, and the hub catches up when a link comes back, in order
  and without duplicates.
- **Bridges** as plug-ins: Home Assistant, MQTT and webhooks today.
- **A console, HTTP API, MCP server and command line:** live traffic, replay, consumer lag, the registry and dead
  letters.

## The guiding principle

> **Relay owns getting a message from whoever said it to whoever cares, reliably.** **It owns nothing about what the
> message means or what anyone does about it.**

See [Principle and scope](docs/how-it-works/scope.md).

## Quick start

```bash
pip install "relay-bus[all] @ git+https://github.com/areed145/relay"
nats-server -js &
relay -c examples/relay.local.yaml streams --apply
relay -c examples/relay.local.yaml serve &           # console on http://localhost:8096
relay -c examples/relay.local.yaml demo
```

```python
from relay import Relay, Registry

async with Relay("sigint", site="lake", registry=Registry.from_paths(["examples/kinds"])) as relay:
    await relay.publish("sigint.alert.opened", {"alert_id": "a-17", "monitor": "boiler", "severity": "warning"},
                        entities=["ent_01JBOILER"])
    await relay.consume("sigint.*.alert.>", "dispatch-triage", handle)
```

## At home

The hub runs on the lake NUC, with a leaf node at the other house, linked over Tailscale. `deploy/` has the NATS
configs, Relay configs and compose files for both; see [The home deployment](docs/operations/home.md).
`tests/test_topology.py` checks the phase 1 promise with real servers: events from both houses reach the hub and
survive a link drop.

## Docs

- [Overview](docs/index.md) · [Install](docs/getting-started/install.md) · [Configuration](docs/getting-started/configuration.md) · [The console](docs/getting-started/console.md) · [Command line](docs/getting-started/cli.md)
- [How it works](docs/how-it-works/index.md) · [The envelope](docs/how-it-works/envelope.md) · [Subjects](docs/how-it-works/subjects.md) · [Schemas](docs/how-it-works/schemas.md) · [Sites and streams](docs/how-it-works/topology.md) · [Bridges](docs/how-it-works/bridges.md)
- [Python client](docs/reference/client.md) · [HTTP API](docs/reference/api.md) · [MCP server](docs/reference/mcp.md)

The styled site is at [areed145.github.io/relay](https://areed145.github.io/relay/). Run `mkdocs serve` to preview it.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,docs]"
# nats-server 2.10+ on the PATH: https://github.com/nats-io/nats-server/releases
pytest -q && ruff check . && mypy
```
