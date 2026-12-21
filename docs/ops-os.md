# Ops OS architecture

**Ops OS** is a small operating system of services for running operations, at home and at work. The same code
serves two houses and an oil and gas operations center. It has seven pieces, and each one owns exactly one question.
A new capability goes in the first piece whose question it answers.

| Piece | Owns | Owns nothing about | Docs |
|---|---|---|---|
| **Lattice** (identity) | What things exist, which records are the same thing, and how they connect | What things do over time | [Lattice](https://areed145.github.io/lattice/) |
| **Relay** (messages) | Getting a message from whoever said it to whoever cares, reliably | What the message means or what anyone does about it | [Relay](index.md) |
| **Sigint** (behavior) | What's normal, what changed, why, and what comes next | What things are, or what anyone does about it | [Sigint](https://areed145.github.io/sigint/) |
| **Dispatch** (work) | Who does what about it, and by when | What things are or how they behave | [Dispatch](https://areed145.github.io/dispatch/) |
| **Helm** (control) | Changing the world safely: approvals, interlocks, limits and a record of every command | Deciding to change it | [Helm](https://areed145.github.io/helm/) |
| **Seer** (reasoning) | Reasoning over the other pieces, and memory of lessons | Any state the other pieces own | [Seer](https://areed145.github.io/seer/) |
| **Conn** (console) | One screen over all of it | Any data of its own | [Conn](https://areed145.github.io/conn/) |

Ops OS is a decision system above the control layer. Its pieces form one loop, **sense, understand, decide, act,
learn**: Relay senses, Sigint understands, Dispatch and a person decide with Seer advising, Helm (or a person doing a
Dispatch task) acts, and Seer, Sigint and Dispatch learn, all over Lattice's shared knowledge, with Conn as the
person's window on every stage. Reflexes and safety stay in the control layer below. See
[Lessons](ops-os/lessons.md) for the frameworks and operations centers behind this.

Two more layers are adopted, not built: the **time series store** (PI and ADX at work, InfluxDB or TimescaleDB at
home) owns what was measured and when, and **sign-in** (Microsoft at work, Authentik or Keycloak at home) owns who
someone is and what they may touch.

## How the pieces fit

```mermaid
flowchart TB
  TS[(Time series<br/>PI, ADX, InfluxDB)] -- readings --> SIG
  HA[Home Assistant, MQTT,<br/>webhooks] -- bridges --> R
  subgraph R[Relay: one envelope, subjects, schemas, sites]
    direction LR
    BUS{{NATS JetStream}}
  end
  LAT[Lattice<br/>identity] -- merges, review items --> R
  SIG[Sigint<br/>behavior] -- alerts --> R
  R -- events start cases --> DIS[Dispatch<br/>work]
  DIS -- case and task changes --> R
  DIS -- agent steps --> SEER[Seer<br/>reasoning]
  DIS -- requested change --> HELM[Helm<br/>control]
  SEER -- suggested change --> HELM
  HELM -- approved command --> EQ[Equipment<br/>through adapters]
  HELM -- command events --> R
  SEER -- answers --> R
  CONN[Conn<br/>one screen] -. reads every API .-> LAT & SIG & DIS & HELM & SEER & R
  LAT -. entity ids .- SIG & DIS & HELM & SEER
```

Services publish and subscribe through Relay and call each other's HTTP and MCP APIs. Conn and agents sit on top and
use every piece. Only Helm's adapters touch equipment.

## One alert, end to end

1. **Sigint** sees a compressor's discharge temperature drift and publishes `sigint.<site>.alert.opened` on Relay,
   with the compressor's Lattice id in the envelope.
2. **Relay** checks the payload against the kind's schema, stores it in the site's stream and forwards it to the hub.
   If the site's link is down it buffers and catches up later.
3. **Dispatch** has a trigger on `sigint.*.alert.opened`. It opens a triage case for that entity (ten alerts on one
   compressor make one case, not ten) and publishes `work.<site>.case.opened`.
4. An agent step goes to **Seer**, which reads the alert from Sigint, the asset from Lattice and its own lessons
   about that compressor, and records an answer on the task.
5. If the fix is a setpoint change, the step or Seer makes a **Helm** request. Helm checks policy, limits and
   interlocks, can preview it with a dry run, waits for a person to approve, then sends it through an adapter and
   writes an audit record. Each step goes out as `control.<site>.command.*`.
6. **Conn** shows the alert, the case waiting on the person on shift and the command waiting for approval, and sends
   their claim, complete or approve to the piece that owns it.
7. When Sigint publishes `sigint.<site>.alert.closed`, Dispatch closes the case. The `correlation` field ties the
   alert, the case and the command together.

## The rules that keep them separate

1. **Contracts, not imports.** Pieces talk over HTTP, MCP and Relay, never by importing each other's code. The only
   shared code is Relay's client: `relay.client`, `relay.envelope`, `relay.registry` and `relay.subjects`.
2. **Lattice ids are the only shared keys.** A message, an alert, a case, a command and a lesson all point at the
   same entity id.
3. **Every piece runs alone.** Each has a local mode with an embedded store and a `demo` command.
4. **Optional neighbors.** A piece works without the others and gets better with them. Sigint without Dispatch
   still writes alerts; with it, alerts become cases. Conn with a neighbor missing empties only that neighbor's
   panels.
5. **One guiding sentence and a scope page** in each repo, with the same "first yes decides" test.
6. **No domain in code.** Sites, kinds, ontologies, processes, policies and panels are configuration.
7. **Plug-ins at the edges.** Bridges, connectors, sinks, triggers, process types, adapters, interlocks, providers
   and panels are plug-ins under entry-point groups, so a deployment adds what it needs without forking the core.
8. **Same look, same ops.** Each piece ships docs and a console in the shared style, a container image, health
   checks, an HTTP API and an MCP server for agents.

## On the wire

Every message carries the same [envelope](explanation/envelope.md): `id`, `source`, `kind`, `schema`, `time`,
`entities` (Lattice ids), `correlation` and `data`. It follows the shape of CloudEvents.

Subjects are `<domain>.<site>.<kind>.<event>` ([Subjects](explanation/subjects.md)):

| Piece | Publishes | Status |
|---|---|---|
| Lattice | `lattice.<namespace>.entity.*` (merges, splits, retirements), `lattice.<namespace>.review.added` | Planned. Today the events are served at `GET /api/ns/<ns>/events`. |
| Sigint | `sigint.<site>.alert.*`, such as `alert.opened` and `alert.closed` | Planned. Today alerts leave through sinks (webhook, Kafka, MQTT, PI). |
| Dispatch | `work.<site>.case.*`, `work.<site>.task.*` | Built |
| Helm | `control.<site>.command.*` | Built |
| Seer | `agents.<site>.*`, such as `agents.<site>.answer.given` | Built |
| Conn | Nothing. It reads APIs and has no Relay connection. | Built |
| Bridges | `ha.<site>.state.changed` and the like, from Home Assistant, MQTT and webhooks | Built |

## Sites

One hub in the center and a leaf node at each site: the lake NUC and the other house at home, a node per field site
and a hub in the operations center at work. Leaf nodes keep working when their link drops and choose which subjects
cross to the hub. Plant networks send data up and out through a DMZ; anything that writes back to equipment is a
Helm command with its own approval, never an ordinary subscription. See [Sites and streams](explanation/topology.md).

## Shared stack

Python, typed throughout; FastAPI for HTTP; FastMCP for agents; nats-py for Relay; Pydantic models per message
kind; Postgres, or SQLite for local runs. Relay's broker is NATS, written in Go, so heavy routing never runs in
Python.

[Conventions](conventions.md) has the rest: the stack, the UI, APIs, messages and operations every piece follows,
and where each piece differs today.

## Plan, roadmap and gaps

The plan for Ops OS as a whole lives beside this page:

- [Plan](ops-os/plan.md): what Ops OS is for, the order it's built in, and the decisions already made.
- [Roadmap](ops-os/roadmap.md): the phases, where each piece stands, and the issues for each phase.
- [Gaps](ops-os/gaps.md): what the design doesn't cover yet, as seams between pieces and jobs no piece owns.
- [Lessons](ops-os/lessons.md): what mission control, air traffic control, airline operations, process control
  rooms, incident response and Home Assistant teach Ops OS, mapped to each piece.

Each piece's docs have the same three pages under Project, for its own share of the work.

## Roadmap

One [milestone](https://github.com/areed145/relay/milestones) per phase in Relay's repo, with an issue for each
piece of work, labeled with the repo where it lands. Phase 1 (Relay core) is built and phase 2 (Lattice and Sigint
on Relay) is next. The last phase, Home on Ops OS, runs both houses on it for 30 days. See the
[roadmap](ops-os/roadmap.md).

## Gaps

The first four gaps are what it takes for [one alert, end to end](#one-alert-end-to-end) to actually run: Lattice
and Sigint publishing on Relay, a home for schemas, a rule for passing `correlation` along, and a test that runs all
seven together. Six more come from what proven operations centers do that Ops OS doesn't yet: data
quality, operating modes, who is on watch, decision records, confirmed actions and measuring the loop. See
[Gaps](ops-os/gaps.md) for all seventeen.
