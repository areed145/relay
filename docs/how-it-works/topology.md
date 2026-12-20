# Sites and streams

One hub in the center and a leaf node at each site. At home the hub runs on the lake NUC, with a leaf node at the
other house; it can move to a cloud node later without changing any client. At work it's a node per field site or
platform and a hub in the operations center.

```mermaid
flowchart LR
  subgraph hewie[Other house: leaf node, JetStream domain hewie]
    HB[HA bridge] --> SH[(SITE_HEWIE)]
  end
  subgraph lake[Lake NUC: hub, JetStream domain lake]
    LB[HA bridge] --> SL[(SITE_LAKE)]
    SL --> RH[(RELAY_HA)]
    SL --> RS[(RELAY_SIGINT ...)]
    G[Guard] --- RH
    CON[Console, API, MCP] --- RH
  end
  SH -- "sourced over the leaf link<br/>resumes after a drop" --> RH
  SH --> RS
```

## Streams at each node

Every node keeps its own site's messages, so a house or a field site keeps working when its link drops:

| Stream | Captures | Where |
|---|---|---|
| `SITE_<SITE>` | `<domain>.<site>.*.*` for every configured domain | Every node |
| `DLQ_<SITE>` | `relay.dlq.<site>.>` | Every node |

A hub, or a standalone node, also keeps one stream per domain, **sourced** from every site's stream:

| Stream | Sources |
|---|---|
| `RELAY_<DOMAIN>` | `SITE_<site>` filtered to `<domain>.>`, for every site |
| `RELAY_DLQ` | `DLQ_<site>`, for every site |

A leaf's stream is reached through its JetStream domain, `$JS.<site>.API`. When the link comes back, the hub picks
up from the last message it copied, in order. Because every message has a unique id inside a two-minute
deduplication window, a producer that retries a publish stores it once.

`relay streams` shows the plan for a node, and `relay streams --apply` (or `relay serve`, on start) creates or
updates the streams.

## Live traffic

Live subscriptions cross the leaf link on interest: a subscriber at the hub sees the other house's messages as they
happen, and nothing crosses that nobody is listening for. Leaf nodes can also refuse to export a subject
(`deny_exports` in `leaf.conf`), to keep it at the site.

## Retention

Each domain has its own `max_age` and `max_bytes` at the hub (`topology.domains`); the site buffers keep
`topology.site_buffer` (14 days by default), which is how long a site can be cut off without losing anything.

## Tested

`tests/test_topology.py` runs a real hub and leaf: both houses publish, the hub's subscriber sees both live, then the
hub is stopped, the other house publishes five more, the hub comes back, and all seven arrive once each.

## Moving the hub

Clients connect to their own site's NATS server, never to the hub directly, so moving the hub to a cloud node means
changing the leaf nodes' `HUB_LEAF_URL` and running `relay streams --apply` on the new hub. Nothing that publishes
or subscribes changes.
