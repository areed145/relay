# Plan

## Goal

Relay owns how the pieces, and what they listen to, reach each other: events on NATS and requests over HTTP.
Every other piece publishes and subscribes through it, with one envelope, subject rules, schema checks and protocol bridges on NATS JetStream.

**Done when** Home Assistant events from both houses arrive at the hub and survive a link drop
([phase 1](https://github.com/areed145/relay/milestone/1) of the Ops OS roadmap). Relay's share of
[phase 2](https://github.com/areed145/relay/milestone/2) then makes the seams between pieces explicit: schemas any
piece can fetch, a rule for `correlation`, and version rules.

## Decisions already made

- **Guiding sentence:** Relay owns how the pieces, and what they listen to, reach each other, with events on NATS and requests over
  HTTP; nothing about what is said, or what anyone does about it. See [Principle and scope](../explanation/scope.md).
- **The broker is NATS JetStream.** Broker features come from NATS, not Python.
- **One envelope** in the shape of CloudEvents, carrying Lattice ids, and subjects as
  `<domain>.<site>.<kind>.<event>`.
- **A hub and leaf nodes.** The hub is on the lake NUC with a leaf at the other house; leaf nodes keep working when
  their link drops. The hub can move to the cloud later.
- **Bridges translate and never write to equipment.** Writes are Helm commands.
- **A small, stable client.** Other pieces import only `relay.client`, `relay.envelope`, `relay.registry` and
  `relay.subjects`.
- **Relay hosts the overall buildout:** the Ops OS architecture, plan, roadmap milestones and cross-repo issues.
