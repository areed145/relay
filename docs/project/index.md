# Project

Relay is phase 1 of the build plan for Ops OS, a small operating system of services, each owning one question: Lattice
(identity), Relay (messaging), Sigint (behavior), Dispatch (work), Helm (control), Seer (agents and knowledge) and
Conn (console). The same code serves two houses and an oil and gas operations center.

## Phase 1: Relay core

Done when Home Assistant events from both houses arrive at the hub and survive a link drop.

- [x] Envelope, subject rules, schema registry and checks
- [x] Python client SDK: publish, subscribe, durable consume, replay, request and reply, dead letters
- [x] Site streams and hub sourcing, tested across a real link drop
- [x] Bridges: Home Assistant, MQTT, webhooks; plug-ins by entry point
- [x] HTTP API, MCP server, command line and console
- [x] Hub and leaf configs for the lake NUC and the other house
- [ ] Running at both houses

## Next

Relay hosts the plan for all of Ops OS: one [milestone per phase](https://github.com/areed145/relay/milestones), with
an issue for each piece of work. See the [roadmap](../ops-os.md#roadmap) on the architecture page. Relay's own share:

- **Phase 2:** [serve kind schemas](https://github.com/areed145/relay/issues/11), [the correlation rule](https://github.com/areed145/relay/issues/12) and [version rules](https://github.com/areed145/relay/issues/14).
- **Shared foundations:** [NATS auth callout to the shared sign-in](https://github.com/areed145/relay/issues/35) and [readings into the home
  historian](https://github.com/areed145/relay/issues/38).
- Later: Sparkplug B, OPC UA, Kafka and Event Hubs bridges, and a terminal console like Lattice's and Sigint's.
