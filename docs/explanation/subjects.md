# Subjects

Every message is published on `<domain>.<site>.<kind>.<event>`:

| Subject | Domain | Site | Kind | Event |
|---|---|---|---|---|
| `lattice.crm.entity.merged` | `lattice` | `crm` | `entity` | `merged` |
| `sigint.lake.alert.opened` | `sigint` | `lake` | `alert` | `opened` |
| `ha.hewie.state.changed` | `ha` | `hewie` | `state` | `changed` |
| `work.ioc.case.closed` | `work` | `ioc` | `case` | `closed` |

A message's **kind** is the same name without the site, `<domain>.<kind>.<event>`. One registered kind is
published from every site: `sigint.alert.opened` is `sigint.lake.alert.opened` at the lake house and
`sigint.hewie.alert.opened` at the other.

Each token is 1 to 64 lowercase letters, digits, `_` or `-`. The domains `relay` and `rpc` are reserved.

## Subscribing

NATS wildcards do the filtering: `*` matches one token, `>` the rest.

| Pattern | Matches |
|---|---|
| `sigint.*.alert.>` | Every site's alerts |
| `*.hewie.>` | Everything at the other house |
| `ha.*.state.changed` | Every Home Assistant state change |
| `>` | Everything |

`relay.subjects.pattern("sigint", kind="alert")` builds `sigint.*.alert.*`.

## Request and reply

Requests travel on the same four tokens behind `rpc.`: `rpc.dispatch.ioc.case.start`. Streams capture
`<domain>.<site>.*.*`, so they never store a request or answer it with a storage acknowledgment.

## Dead letters

A message a consumer can't handle is copied to `relay.dlq.<consumer's site>.<original subject>`, with the reason in
its headers.

## Each deployment defines its own

Sites and domains are configuration, the way a Lattice namespace defines its ontology. The home deployment has the
sites `lake` and `hewie` and domains like `ha`, `z2m`, `sigint` and `lattice`; an operations center has a site per
field or platform and domains of its own. Relay's code knows none of them.
