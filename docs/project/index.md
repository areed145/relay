# Project

Relay is phase 1 of a build plan for a small operating system of services, each owning one question: Lattice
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

- **Phase 2:** Lattice's event stream (merges, splits, retirements, review items) and Sigint's outputs on Relay. Done
  when a Sigint alert and a Lattice merge both show in the console with the right entity ids.
- **Phase 3:** Dispatch, the work system, starting cases from Relay triggers.
- Later: NATS auth callout to the shared sign-in, Sparkplug B, OPC UA, Kafka and Event Hubs bridges, and a terminal
  console like Lattice's and Sigint's.
