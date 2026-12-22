# 1. A site is quiet when the hub misses its heartbeats

**Accepted, 2026-12-22.** Issues [#110](https://github.com/areed145/relay/issues/110) and
[#109](https://github.com/areed145/relay/issues/109).

## Context

A leaf whose link drops stops sending, and nothing at the hub said so: a house that lost its power and then its
internet read as all clear for three hours. The hub needs to notice, and others need to act on it.

## Decision

- **Relay's own heartbeat, not NATS's view of the link.** NATS knows whether a leaf node is connected, but not whether
  the Relay behind it is running, and asking needs its monitoring port. A heartbeat through the same path the messages
  take tests what matters: whether word from the site can arrive.
- **The hub says it, once, and stores it.** `relay.<hub>.site.quiet` and `.back` are events with a durable stream, so
  Dispatch's trigger treats a quiet site like any alarm. Heartbeats are live only.
- **Relay says "quiet" and nothing more.** Whether it is a dead link or a dead house, and who should look, belong to
  the pieces that own those questions.
- **Never heard is `unknown`, not `quiet`.** Listing a site before it is installed raises no alarm. For Helm, which
  refuses by default, both block.
- **A leaf names what it takes from the hub** (`topology.from_hub`) rather than taking everything, because links are
  thin and other sites' work is not its business. It lands under the hub's stream name, so consumers need no setting.

## What it costs

- One small message per site every 20 seconds, and up to 45 seconds before the hub notices.
- A site whose Relay stops while its link is fine also reads as quiet, although its other services may still publish.
- A consumer needs a `relay-bus` that knows the new kinds: an older one refuses them as reserved and dead-letters them.
