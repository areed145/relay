# Configuration

One YAML file per node, named by `-c` or `RELAY_CONFIG`. Every node of a deployment shares its `sites` and
`domains`; what differs is `site`, `role` and the bridges.

```yaml
deployment: home
site: lake                       # this node's site
namespace: home                  # the project it is part of: its namespace in Lattice
service: relay                   # the source service for Relay's own messages
nats:
  servers: ["nats://nats:4222"]  # this site's NATS server
  user: relay                    # or creds: /etc/relay/relay.creds, or token
store: "sqlite:////var/lib/relay/relay.db"   # or postgresql://relay@db/relay
registry:
  mode: strict                   # strict: unknown kinds are refused; open: allowed
  paths: [/etc/relay/kinds]      # YAML or JSON kind files, or directories of them
topology:
  role: hub                      # hub, leaf or standalone
  sites: [lake, hewie]
  domains:                       # retention at the hub, per domain
    ha: {max_age: 30d, max_bytes: 3GB}   # past 3 GB its oldest messages go, however new
    sigint: {max_age: 1825d}     # five years
  defaults: {max_age: 7d}        # for domains without their own
  readings: [ha]                 # copied apart from the rest, so that they never hold up an alert
  site_buffer: {max_age: 14d}    # how long a site can be cut off without losing anything
  dead_letters: {max_age: 14d, max_bytes: 250MB}   # without it: site_buffer at a site, defaults at the hub
state:                           # last values and liveness (NATS KV), see Explanation > Last values
  enabled: true
  heartbeat: 30s                 # a source with no heartbeat for two of these reads as offline
  routes:                        # which messages set components; the default reads ha.*.state.changed
    - match: ha.*.state.changed
      ref: entity_id             # dotted paths into the payload
      value: new_state.state
      component: component
      quality: quality
      stale_after: 1h            # older than this: good becomes uncertain
      expire_after: 6h           # not refreshed by then: the component drops out (stale)
      components:                # per component
        temperature: {stale_after: 15m, expire_after: 1h}
liveness:                        # every node says it is there; the hub notices when one stops
  enabled: true
  interval: 20s                  # how often this site's heartbeat goes out
  grace: 2                       # heartbeats in a row that may be missed before the site is quiet
  sites:                         # one site's own values, such as a satellite link's
    hewie: {interval: 1m, grace: 3}
modes:                           # a hub's: which reading is each site's operating mode
  lake: {ref: input_select.house_mode}
pieces:                          # is each part of Ops OS still working
  every: 15s                     # how often to look
  after: 2m                      # how long one may give no good answer before somebody is told
  watch:
    sigint: {url: "http://sigint:8000", path: /readyz, means: "no alarm can go off until it is back"}
    dispatch: {url: "http://dispatch:8100", page: [adam]}   # Relay pages Adam itself
    nats: {page: [adam]}         # this node's own connection
space:                           # say it while there is still room for messages
  path: /var/lib/relay           # any folder on the disk NATS's streams are on
  min_free: 2GB                  # less than this left on it is low
  max_store: 10GB                # NATS's max_file_store, which Relay can't read; 80% of it is low
http:
  host: 0.0.0.0
  port: 8096
  token: null                    # better: RELAY_TOKEN
  console: true                  # serve the terminal console at /; when false, / is the web page
  console_sign_in: true          # a browser gives the token once to open the console; RELAY_CONSOLE_SIGN_IN
  consoles: 8                    # how many can be open at once, about 80 MB each
bridges:
  - name: lake-ha
    type: homeassistant
    url: ws://homeassistant.local:8123/api/websocket
    token_env: LAKE_HA_TOKEN
```

| Key | Default | Meaning |
|---|---|---|
| `site` | `local` | This node's site: the second token of every subject it publishes |
| `namespace` | what the bridges' `entities` name, when that is one | The [project](../ops-os/projects.md) this site is part of: its namespace in Lattice. Its heartbeat says it, so the hub can show [one project at a time](../how-to/operate.md#more-than-one-project) |
| `exercise` | `false` | The site isn't real. What isn't heard there doesn't call from another project |
| `topology.role` | `standalone` | `hub` keeps per-domain streams sourced from every site; `leaf` keeps only its own; `standalone` is a hub with one site |
| `topology.domains` | none | The domains this deployment carries. A domain not listed has no stream, and durable publishes to it fail. |
| `topology.hub_site` | this site at a hub | At a leaf, the hub's site. Needed with `from_hub`. |
| `topology.from_hub` | none | A leaf only: `<domain>.*.<kind>.<event>` patterns to keep from the hub as well, such as `work.*.case.triaged`. See [Sites and streams](../explanation/topology.md#from-the-hub-down-to-a-leaf). |
| `topology.readings` | none | A hub only: the domains that carry readings. The hub copies them on subjects of their own (`$JS.S.<site>.readings`), which a site can give [a second link](../how-to/security.md#a-second-link-for-readings). Without one it makes no difference. |
| `registry.mode` | `strict` | Whether unregistered kinds are refused |
| `http.token` | none | Bearer token for the API and console. Unset: open. |
| `joins.people` | none | A hub only: who may [add a site](../how-to/add-a-site.md) and let it in, besides who signed in with a group that has `sites`. People, never an agent. Without `joins` it takes none |
| `joins.address`, `.port` | none, `8097` | How a new machine reaches this one, and the port where it asks. Nothing else answers there |
| `joins.command` | none | The line to run on a new machine, up to the address and the code |
| `joins.tell` | none | Words that a machine with a code is told, such as the project. Relay passes them on as they are |
| `joins.code_lasts` | `24h` | How long a code can be used |
| `sign_in.issuer` | none | The OpenID Connect provider that [people sign in with](../how-to/security.md#people-who-sign-in), beside `http.token`. Unset: only the token |
| `sign_in.audience` | needed | The client ids whose tokens count: the one Ops OS has at the provider |
| `sign_in.roles.<group>` | none | What a group may change: `watch`, `kinds`, `send`, `sites` ([new sites](../how-to/add-a-site.md)) |
| `sign_in.name_claim`, `.roles_claim` | `preferred_username`, `groups` | Where the token says who it is, and their groups |
| `sign_in.timeout` | `5` | Seconds to wait for the provider |
| `state.enabled` | `true` | Keep `RELAY_STATE` (last values) and `RELAY_SOURCES` (liveness) |
| `state.heartbeat` | `30s` | How often online bridges refresh their liveness |
| `modes.<site>.ref` | none | At a hub: the reading that is the site's [operating mode](../explanation/state.md#operating-modes), as `state.routes` finds it. Put it in the bridge's `reread` too |
| `modes.<site>.things` | none | The readings that are the mode of one thing there: `ref` (it may have `*`), `of` (the thing's Lattice id; without it, the first one the reading names), `options`, and `names` for a source that doesn't say them |
| `modes.<site>.options` | `new_state.attributes.options` | Where in its payload the names it is chosen from are |
| `pieces.every`, `pieces.after` | `15s`, `2m` | How often Relay looks at each piece, and how long one may give no good answer before it has [stopped](../how-to/operate.md#when-a-piece-stops) |
| `pieces.watch.<name>.url`, `.path` | none, `/healthz` | Where the piece is asked. Anything but a 200 is no good answer. A `path` that gives a 404 is asked at `/healthz` instead. Only `nats` has no `url` |
| `pieces.watch.<name>.site` | none | At a leaf, in place of `url`: the hub's site, watched by its heartbeats |
| `pieces.watch.<name>.page` | none | People this Relay pages itself, in place of the event for Dispatch. Needed for `nats` and at a leaf, and it needs a `notify` bridge |
| `pieces.watch.<name>.means` | none | What doesn't work meanwhile, for the page |
| `pieces.watch.<name>.after`, `.title`, `.enabled` | `pieces.after`, the name, `true` | Its own patience, its name on a page, and whether it is watched |
| `liveness.interval` | `20s` | How often this site says it is there. The heartbeat carries it, so the hub follows each site's own pace. |
| `liveness.grace` | `2` | At a hub: how many heartbeats in a row may be missed before it publishes `relay.<hub>.site.quiet` |
| `liveness.sites` | none | `interval` and `grace` for one site, where they differ |
| `topology.*.max_bytes` | `-1`, no limit | The most a stream may hold, in bytes or as `500MB`, `3GB` (thousands) or `2GiB` (1024s). NATS sets it aside, so all of them must fit in `max_file_store`. A stream over a new limit drops the excess at once. |
| `topology.*.max_msgs_per_subject` | `-1`, no limit | The most messages kept of one subject, which is one kind of one site. Past it, that site's own oldest go and no other site's. A limit that is added later is kept to from the site's next message on. |
| `topology.dead_letters` | none | Retention of `DLQ_<SITE>` and `RELAY_DLQ`. Without it they use `site_buffer` and `defaults`. |
| `space.path` | `.` | A folder on the disk to watch |
| `space.min_free` | `1GB` | Less free space than this is low: `/healthz` says so, and the hub publishes `relay.<hub>.space.low`. `0` never is. See [When it runs out of room](../how-to/operate.md#when-it-runs-out-of-room). |
| `space.max_store` | none | NATS's `max_file_store`; 80% used is low. Unset: not watched. |
| `state.routes` | Home Assistant states | Which messages set components and where the parts are; `default_component` names the component when the payload doesn't. `changed` is where the source says when the value last changed (`new_state.last_changed`) |

## Environment

| Variable | Sets |
|---|---|
| `RELAY_CONFIG` | The config file. Relay doesn't start when it isn't there; leave it empty to run without one |
| `RELAY_SITE`, `RELAY_SERVICE`, `RELAY_STORE` | `site`, `service`, `store` |
| `RELAY_NATS_URL` | `nats.servers`, comma-separated |
| `RELAY_NATS_USER`, `RELAY_NATS_PASSWORD`, `RELAY_NATS_CREDS` | NATS credentials, for `relay serve` and every command that connects |
| `RELAY_TOKEN`, `RELAY_PORT` | `http.token`, `http.port` |
| `OPS_OS_LINKS` | Where a person opens each piece's console, for the [switcher](console.md#going-to-another-piece): `conn=:8110,relay=:8096`. Every piece reads it, so give them all the same value. |

An empty `RELAY_TOKEN` is the same as an unset one: it never turns off the token the file asks for. To run without a token, leave `http.token` out of the file. With `token: "${NAME}"`, Relay won't start if that variable isn't set.

Bridge secrets are named by each bridge's `token_env`.

Any string in the config file can name an environment variable as `${VAR}`, or `${VAR:-default}` to fall back when
it is unset or empty. Use it for what differs between houses, such as an address: `url: ws://${LAKE_HA_HOST:-homeassistant.local}:${LAKE_HA_PORT:-8123}/api/websocket`.
A `${VAR}` that isn't set and has no default stays as written, except in `http.token`, `nats.password`, `nats.token` and a webhook's `token`, where it is an error.

The same way, a house can switch off a piece of the config until what it talks to exists. A bridge's `enabled`, and
`enabled` in a bridge's `entities` lookup, take `false` (or `0`, `no`, `off`): `enabled: ${LAKE_HISTORIAN:-true}`.
The lake's `hub.env` turns off the InfluxDB historian with `LAKE_HISTORIAN=false` and the Lattice lookup with
`LAKE_LATTICE=false`. `LAKE_HA_RETENTION` and `LAKE_SITE_BUFFER` set how long it keeps Home Assistant events and its
site buffer, such as `7d` while testing. `LAKE_HA_MAX_BYTES` and `LAKE_SITE_BUFFER_MAX_BYTES` set how large each may get, and
`LAKE_MIN_FREE` how much free disk is too little; run `relay streams --apply` after changing them.
