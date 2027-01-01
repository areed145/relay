<div class="hero" markdown>

<p class="hero-eyebrow"><a href="#ops-os">Part of Ops OS</a></p>

![Relay logo](assets/logo/mark-dark.svg#only-dark){ .hero-logo }
![Relay logo](assets/logo/mark-light.svg#only-light){ .hero-logo }

# Relay

<p class="hero-tag">Every system and every site on one message bus, in one envelope.</p>

</div>

<div class="principle" markdown>

**Relay owns how the pieces, and what they listen to, reach each other: events on NATS and requests over HTTP.** **It owns nothing about what is said, or what anyone does about it.**

[The guiding principle and what's in scope](explanation/scope.md)

</div>

Every piece of the stack has something to say and something to hear. Sigint opens alerts, Lattice merges entities,
Home Assistant sees a door open, a work system closes a case. Without a shared bus each pair of systems gets its own
webhook, its own retry logic and its own idea of what an event looks like.

Relay is that bus. The broker is [NATS](https://nats.io) with JetStream, not something written from scratch. What
Relay adds is the layer that makes it one system: **one envelope** every message carries, **subject rules** so
anyone can find anything, **schema checks** when a message is published, **bridges** for the protocols already in
use, **a site topology** that keeps each house or field site working when its link drops, and **a console**.

<div class="grid cards" markdown>

-   :material-email-outline: **One envelope**

    ---

    Id, source, kind, schema version, event time, Lattice entity ids, correlation and data, on every message. It
    follows the shape of CloudEvents, so it maps onto Event Hubs and Kafka.

    [The envelope](explanation/envelope.md)

-   :material-sitemap-outline: **Subjects you can guess**

    ---

    `<domain>.<site>.<kind>.<event>`, such as `sigint.lake.alert.opened`. Subscribe to `sigint.*.alert.>` for every
    site's alerts.

    [Subjects](explanation/subjects.md)

-   :material-check-decagram-outline: **Schema checks**

    ---

    Each kind has numbered JSON Schemas. A payload that doesn't fit is refused before it is sent, so one bad
    producer can't quietly break its consumers.

    [Schemas](explanation/schemas.md)

-   :material-access-point-network: **Store and forward**

    ---

    A hub and a leaf node per site. Each site keeps its own messages, and the hub catches up when a link comes back,
    in order and without duplicates.

    [Sites and streams](explanation/topology.md)

-   :material-power-plug-outline: **Bridges as plug-ins**

    ---

    Home Assistant, OPC UA, MQTT, ADS-B receivers, radars and webhooks ship with Relay. A new protocol is a package with an entry point, not a fork.

    [Bridges](explanation/bridges.md)

-   :material-monitor-dashboard: **Console, API and MCP**

    ---

    Live traffic by subject, stream replay, consumer lag, the schema registry and dead letters, for people over
    HTTP and for agents over MCP.

    [The console](reference/console.md)

</div>

## Quick start

```bash
pip install "relay-bus[all] @ git+https://github.com/areed145/relay"
nats-server -js &                                  # or: docker run -p 4222:4222 nats:2.12-alpine -js
relay -c examples/relay.local.yaml streams --apply
relay -c examples/relay.local.yaml serve &         # API and console on http://localhost:8096
relay -c examples/relay.local.yaml demo            # publish demo readings
```

```python
from relay import Relay, Registry

async with Relay("sigint", site="lake", registry=Registry.from_paths(["kinds/"])) as relay:
    await relay.publish("sigint.alert.opened", {"alert_id": "a-17", "monitor": "boiler", "severity": "warning"},
                        entities=["ent_01JBOILER"])
    await relay.consume("sigint.*.alert.>", "dispatch-triage", handle)   # durable: catches up after downtime
```

## Part of Ops OS { #ops-os }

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

How they work together, with one alert followed end to end: [Ops OS architecture](ops-os.md).

Relay carries the other pieces' events: Lattice's merges, Sigint's alerts, Dispatch's cases and tasks, Helm's commands
as `control.<site>.command.*` and Seer's answers as `agents.<site>.*`. Producers and consumers import only
`relay.client`, `relay.envelope`, `relay.registry` and `relay.subjects`, and Conn reads Relay's HTTP API.
