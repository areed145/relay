# Roadmap

Relay's work is tracked in Relay's [milestones](https://github.com/areed145/relay/milestones), with the issues
labeled `relay`. The [Ops OS roadmap](../ops-os/roadmap.md) has every phase and every piece.

## Phase 1: Relay core

- [x] Envelope, subject rules, schema registry and checks
- [x] Python client SDK: publish, subscribe, durable consume, replay, request and reply, dead letters
- [x] Site streams and hub sourcing, tested across a real link drop
- [x] Bridges: Home Assistant, MQTT, webhooks; plug-ins by entry point
- [x] HTTP API, MCP server, command line and console
- [x] Hub and leaf configs for the lake NUC and the other house
- [ ] [Running at both houses](https://github.com/areed145/relay/issues/8)

## Next steps

1. **Phase 2:** [serve kind schemas](https://github.com/areed145/relay/issues/11),
   [the correlation rule](https://github.com/areed145/relay/issues/12) and
   [version rules](https://github.com/areed145/relay/issues/14).
2. **Shared foundations:** [NATS auth callout to the shared sign-in](https://github.com/areed145/relay/issues/35) and
   [readings into the home historian](https://github.com/areed145/relay/issues/38).
3. **Later:** Sparkplug B, OPC UA, Kafka and Event Hubs bridges, and a terminal console like Lattice's and Sigint's.
