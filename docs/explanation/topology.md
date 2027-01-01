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

A new site stream starts its numbers at the time in milliseconds, not at 1. The hub goes on from the last number it copied from a site, so a site on a new machine has to start above
the old one's.

A hub, or a standalone node, also keeps one stream per domain, **sourced** from every site's stream:

| Stream | Sources |
|---|---|
| `RELAY_<DOMAIN>` | `SITE_<site>` filtered to `<domain>.>`, for every site |
| `RELAY_DLQ` | `DLQ_<site>`, for every site |

It also stores what it says itself about its sites (`relay.<hub>.site.quiet` and `.back`, `relay.<hub>.space.low` and `.ok`, `relay.<hub>.piece.stopped` and `.back`,
see [Sites](state.md#sites)) in `RELAY_RELAY`.

A leaf's stream is reached through its JetStream domain, `$JS.<site>.API`. When the link comes back, the hub picks
up from the last message it copied, in order. Because every message has a unique id inside a two-minute
deduplication window, a producer that retries a publish stores it once.

`relay streams` shows the plan for a node, and `relay streams --apply` (or `relay serve`, on start) creates or
updates the streams.

## From the hub down to a leaf

Some decisions are made at the hub about a site, and the site needs them: a detector at a house learns from the triage
of its own alarms, which happens wherever Dispatch runs. A leaf names what it wants in `topology.from_hub`:

```yaml
topology:
  role: leaf
  hub_site: lake
  from_hub: ["work.*.case.triaged"]
```

The leaf then keeps that domain's stream too, under the same name as at the hub: `RELAY_WORK` holds the leaf's own
`work` messages and the chosen ones from every other site. A consumer reads the same stream wherever it runs, and
needs no setting of its own. While the link is down the leaf's own messages still arrive in it, and the hub's follow
when the link returns. Everything else stays at the hub.

This takes a link without limits. One with [a key of its own](../how-to/security.md#a-key-for-each-sites-link) doesn't bring the hub's messages: the leaf's own still
arrive in that stream.

## Live traffic

Live subscriptions cross the leaf link on interest: a subscriber at the hub sees the other house's messages as they
happen, and nothing crosses that nobody is listening for. Leaf nodes can also refuse to export a subject
(`deny_exports` in its NATS file), to keep it at the site.

After an outage the stored messages can take minutes to cross a slow line. The hub copies each domain on its own, so an alert never waits for the readings before it
in the site's stream. But NATS sends what is on one link in turn, and lets as much as 32 MB of copies wait there. So the domains that carry readings
(`topology.readings`) are copied on subjects of their own, and a site can give those [a link of their own](../how-to/security.md#a-second-link-for-readings). What happens
now, and the alerts that were stored, cross on the first link meanwhile ([decision 31](decisions/0031-a-second-link-for-readings.md)).

## Retention

Each domain has its own `max_age` and `max_bytes` at the hub (`topology.domains`); the site buffers keep
`topology.site_buffer` (14 days by default), which is how long a site can be cut off without losing anything.
Past its `max_bytes` a stream drops its oldest messages, however new they are. Without one, only age limits it.

The sites share a domain's stream, so one site that says far too much would push out what the others said. `max_msgs_per_subject` stops that: it is how many
messages are kept of each kind from each site, and a site past it loses only its own oldest. Give it to a domain that carries readings, above what the busiest site
says in `max_age`. A reading from a control system takes about a kilobyte, so a million of them are about 1 GB.

The two houses' deploy files keep what happened for five years, and the readings it was about for much less:

| Domain | Kept at the hub | Why |
|---|---|---|
| `sigint`, `work`, `control`, `agents` | 5 years (`1825d`) | An alert, its case, its commands and Seer's answers: one chain, so all four are kept equally long |
| `lattice` | 90 days | Lattice keeps its own history for good |
| `ha` | 30 days, and at most 3 GB at the lake | Readings are in the historian |
| `z2m` | 7 days, and at most 500 MB at the lake | The same readings, as the devices sent them |
| Dead letters | 14 days and at most 250 MB at the lake (`topology.dead_letters`) | |
| Sites going quiet or running out of room, and recovering | 7 days (`topology.defaults`) | |

Readings have a size limit and what happened has none, so on a full disk [the readings give
way](../how-to/operate.md#when-it-runs-out-of-room).

They are in the hub's JetStream store, `RELAY_<DOMAIN>`, and nowhere else as one chain. Dispatch and Helm also keep
their own events in their own stores. [Decision 12](decisions/0012-history-stays-in-the-streams.md) has the space this
takes and why nothing is exported.

`GET /api/messages?correlation=` reads a chain back however old it is, because the id that ties a chain together says
when it was made. It reads each domain's first 5000 messages from then on, and its newest 1000. If the correlation isn't
a ULID (alone, or behind a prefix such as `case_`), it reads the newest 4000 instead. With `since`, it reads 5000 from there.
Ask the hub: a leaf holds only its site buffer, one stream for all its domains, and what it keeps from the hub.

## Tested

`tests/test_topology.py` runs a real hub and leaf: both houses publish, the hub's subscriber sees both live, then the
hub is stopped, the other house publishes five more, the hub comes back, and all seven arrive once each.
`tests/test_sites.py` stops the leaf instead: the hub calls it quiet, then back, and a triage decision made meanwhile
reaches it when it returns. `tests/test_two_links.py` slows the line between them, lets 40,000 readings catch up, and raises alerts all the while.

## Moving the hub

Clients connect to their own site's NATS server, never to the hub directly, so moving the hub to a cloud node means
changing the leaf nodes' `HUB_LEAF_URL` and running `relay streams --apply` on the new hub. Nothing that publishes
or subscribes changes.
