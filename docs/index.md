<div class="hero" markdown>

![Relay logo](assets/logo/mark-dark.svg#only-dark){ .hero-logo }
![Relay logo](assets/logo/mark-light.svg#only-light){ .hero-logo }

# Relay

<p class="hero-tag">Every system and every site on one message bus, in one envelope.</p>

</div>

<div class="principle" markdown>

**Relay owns getting a message from whoever said it to whoever cares, reliably.** **It owns nothing about what the
message means or what anyone does about it.**

[The guiding principle and what's in scope](how-it-works/scope.md)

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

    [The envelope](how-it-works/envelope.md)

-   :material-sitemap-outline: **Subjects you can guess**

    ---

    `<domain>.<site>.<kind>.<event>`, such as `sigint.lake.alert.opened`. Subscribe to `sigint.*.alert.>` for every
    site's alerts.

    [Subjects](how-it-works/subjects.md)

-   :material-check-decagram-outline: **Schema checks**

    ---

    Each kind has numbered JSON Schemas. A payload that doesn't fit is refused before it is sent, so one bad
    producer can't quietly break its consumers.

    [Schemas](how-it-works/schemas.md)

-   :material-access-point-network: **Store and forward**

    ---

    A hub and a leaf node per site. Each site keeps its own messages, and the hub catches up when a link comes back,
    in order and without duplicates.

    [Sites and streams](how-it-works/topology.md)

-   :material-power-plug-outline: **Bridges as plug-ins**

    ---

    Home Assistant, MQTT and webhooks ship with Relay. A new protocol is a package with an entry point, not a fork.

    [Bridges](how-it-works/bridges.md)

-   :material-monitor-dashboard: **Console, API and MCP**

    ---

    Live traffic by subject, stream replay, consumer lag, the schema registry and dead letters, for people over
    HTTP and for agents over MCP.

    [The console](getting-started/console.md)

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

## Where it sits

Relay is the messaging layer of a stack in which each piece owns one question:

| Piece | Owns |
|---|---|
| [Lattice](https://github.com/areed145/lattice) | What things exist, which records are the same thing, how they connect |
| **Relay** | Getting a message from whoever said it to whoever cares, reliably |
| [Sigint](https://github.com/areed145/sigint) | What is normal, what changed, why, what comes next |
| Dispatch | Who does what about it, and by when |
| Helm | Changing the world safely: approvals, interlocks, limits, a record of every command |
| Seer | Reasoning over the other pieces, and memory of lessons |
| Conn | One screen over all of it |

The pieces talk over HTTP and Relay, never by importing each other's code. Lattice ids are the only keys they share.
