# Roadmap

Relay's work is tracked in Relay's [milestones](https://github.com/areed145/relay/milestones), with the issues
labeled `relay`. The [Ops OS roadmap](../ops-os/roadmap.md) has every phase and every piece.

## Phase 1: Relay core

- [x] Envelope, subject rules, schema registry and checks
- [x] Python client SDK: publish, subscribe, durable consume, replay, request and reply, dead letters
- [x] Site streams and hub sourcing, tested across a real link drop
- [x] Bridges: Home Assistant, MQTT, webhooks; plug-ins by entry point
- [x] HTTP API, MCP server, command line and console
- [x] Terminal console, served in the browser
- [x] Hub and leaf configs for the lake NUC and the other house
- [x] Running at both houses: the hub at the lake house since December 22, 2026, and a leaf at Hewie since December 23.
  The drill with a real link drop is still to do ([#8](https://github.com/areed145/relay/issues/8))

## Built since

- [x] Kind schemas over HTTP ([#11](https://github.com/areed145/relay/issues/11)) and the `correlation` rule ([#12](https://github.com/areed145/relay/issues/12))
- [x] Quality, liveness and last values ([#44](https://github.com/areed145/relay/issues/44), [#45](https://github.com/areed145/relay/issues/45), [#87](https://github.com/areed145/relay/issues/87)), and a site that goes quiet ([#110](https://github.com/areed145/relay/issues/110))
- [x] Readings into the home historian ([#38](https://github.com/areed145/relay/issues/38))
- [x] Pages to people, through several channels ([#36](https://github.com/areed145/relay/issues/36), [#62](https://github.com/areed145/relay/issues/62), [#262](https://github.com/areed145/relay/issues/262))
- [x] A page when a piece of Ops OS stops ([#37](https://github.com/areed145/relay/issues/37))
- [x] A control system read over OPC UA ([#346](https://github.com/areed145/relay/issues/346)), against a simulated one

## Next steps

1. **Fix first:** [the first replay on a new connection can come up short](https://github.com/areed145/relay/issues/295), and
   [a house doesn't catch up after a link drop on nats-server 2.15](https://github.com/areed145/relay/issues/322).
2. **Phase 2:** [version rules](https://github.com/areed145/relay/issues/14).
3. **Shared foundations:** [NATS auth callout to the shared sign-in](https://github.com/areed145/relay/issues/35).
4. **No single hub:** [Relay as a mesh](https://github.com/areed145/relay/issues/88).
5. **Later:** [Sparkplug B](https://github.com/areed145/relay/issues/377), Kafka and Event Hubs bridges.
