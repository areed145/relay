# How it works

A message's life in Relay:

1. A producer builds an **envelope** with the [client](../reference/client.md), the [HTTP API](../reference/api.md)
   or a [bridge](bridges.md). Its kind says what it is: `ha.state.changed`.
2. The payload is **checked** against that kind's schema in the [registry](schemas.md). A payload that doesn't fit
   is refused before anything is sent.
3. It is published on its **subject**, the kind plus the producer's site: `ha.hewie.state.changed`.
   See [Subjects](subjects.md).
4. The **site's own stream** stores it at once, so it's safe even if the site is cut off. Live subscribers anywhere
   see it straight away. See [Sites and streams](topology.md).
5. The **hub** sources it into the domain's stream (`RELAY_HA`), now or when the link comes back.
6. **Durable consumers** read it at least once, from wherever they left off. A message that keeps failing is parked
   in **dead letters** with the reason.
7. The **guard** at the hub reads everything, counts who publishes what, and parks any message that slipped past the
   checks (from a producer that skipped the client).

```mermaid
sequenceDiagram
  participant P as Producer (hewie)
  participant L as Leaf node (hewie)
  participant H as Hub (lake)
  participant C as Consumer
  P->>P: build envelope, check schema
  P->>L: publish ha.hewie.state.changed
  L->>L: store in SITE_HEWIE
  L-->>H: live, to subscribers with interest
  H->>L: source SITE_HEWIE into RELAY_HA (resumes after a drop)
  H->>C: durable consumer delivers, consumer acks
```

Read on:

- [Principle and scope](scope.md): what Relay owns, and what it doesn't
- [The envelope](envelope.md) and [subjects](subjects.md)
- [Schemas](schemas.md): the registry and its checks
- [Sites and streams](topology.md): hubs, leaf nodes and store and forward
- [Bridges](bridges.md): Home Assistant, MQTT, webhooks, the historian, the pager and your own
- [Last values and liveness](state.md): what each entity is now, with quality, and which sources are alive
