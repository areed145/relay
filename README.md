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
- **Bridges** as plug-ins: Home Assistant, OPC UA, MQTT, ADS-B receivers, radars (ASTERIX) and webhooks today.
- **A terminal console (also in the browser), HTTP API, MCP server and command line:** live traffic, replay, consumer lag, the registry and dead
  letters.

## The guiding principle

> **Relay owns how the pieces, and what they listen to, reach each other: events on NATS and requests over HTTP.**
> **It owns nothing about what is said, or what anyone does about it.**

See [Principle and scope](docs/explanation/scope.md).

## Part of Ops OS

Relay is one of the seven pieces of **Ops OS**, a small operating system of services where each piece owns one
question:

| Piece | Owns |
|---|---|
| [Lattice](https://areed145.github.io/lattice/) | What things exist, which records are the same thing, and how they connect |
| **Relay** (this one) | How the pieces reach each other: events on NATS, requests over HTTP |
| [Sigint](https://areed145.github.io/sigint/) | What's normal, what changed, why, and what comes next |
| [Dispatch](https://areed145.github.io/dispatch/) | Who does what about it, and by when |
| [Helm](https://areed145.github.io/helm/) | Changing the world safely, with approvals, interlocks, limits and a record of every command |
| [Seer](https://areed145.github.io/seer/) | Reasoning over the other pieces, and memory of lessons |
| [Conn](https://areed145.github.io/conn/) | One screen over all of it |

The pieces connect through Relay, with events on NATS and requests over HTTP, never by importing each other's code.
Lattice ids are the only keys they share.

How they work together, with one alert followed end to end: [Ops OS architecture](https://areed145.github.io/relay/ops-os/).

Relay carries the other pieces' events: Lattice's merges, Sigint's alerts, Dispatch's cases and tasks, Helm's commands
as `control.<site>.command.*` and Seer's answers as `agents.<site>.*`. Producers and consumers import only
`relay.client`, `relay.envelope`, `relay.registry` and `relay.subjects`, and Conn reads Relay's HTTP API.

## Quick start

```bash
pip install "relay-bus[all] @ git+https://github.com/areed145/relay"
nats-server -js &
relay -c examples/relay.local.yaml streams --apply
relay -c examples/relay.local.yaml serve &           # terminal console on http://localhost:8096, web page at /web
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
configs, Relay configs and compose files for both; see [The home deployment](docs/how-to/home-deployment.md).
`tests/test_topology.py` checks the phase 1 promise with real servers: events from both houses reach the hub and
survive a link drop.

## Docs

- **Ops OS:** [Architecture](docs/ops-os.md) · [Plan](docs/ops-os/plan.md) · [Roadmap](docs/ops-os/roadmap.md) · [Gaps](docs/ops-os/gaps.md)
- **Tutorials:** [Getting started](docs/tutorials/index.md)
- **How-to guides:** [Install](docs/how-to/install.md) · [Run the home deployment](docs/how-to/home-deployment.md) · [Secure Relay](docs/how-to/security.md) · [Operate Relay](docs/how-to/operate.md) · [Write a bridge](docs/how-to/write-a-bridge.md)
- **Reference:** [Configuration](docs/reference/configuration.md) · [Command line](docs/reference/cli.md) · [The console](docs/reference/console.md) · [Python client](docs/reference/client.md) · [HTTP API](docs/reference/api.md) · [MCP server](docs/reference/mcp.md)
- **Explanation:** [Principle and scope](docs/explanation/scope.md) · [The envelope](docs/explanation/envelope.md) · [Subjects](docs/explanation/subjects.md) · [Schemas](docs/explanation/schemas.md) · [Sites and streams](docs/explanation/topology.md) · [Bridges](docs/explanation/bridges.md)
- **Project:** [Plan](docs/project/plan.md) · [Roadmap](docs/project/roadmap.md) · [Gaps](docs/project/gaps.md)

The styled site is at [areed145.github.io/relay](https://areed145.github.io/relay/). Run `mkdocs serve` to preview it.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,docs]"
# nats-server 2.10+ on the PATH: https://github.com/nats-io/nats-server/releases
pytest -q && ruff check . && mypy
```
