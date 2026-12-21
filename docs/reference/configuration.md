# Configuration

One YAML file per node, named by `-c` or `RELAY_CONFIG`. Every node of a deployment shares its `sites` and
`domains`; what differs is `site`, `role` and the bridges.

```yaml
deployment: home
site: lake                       # this node's site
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
    ha: {max_age: 30d}
    sigint: {max_age: 90d}
  defaults: {max_age: 7d}        # for domains without their own
  site_buffer: {max_age: 14d}    # how long a site can be cut off without losing anything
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
http:
  host: 0.0.0.0
  port: 8096
  token: null                    # better: RELAY_TOKEN
bridges:
  - name: lake-ha
    type: homeassistant
    url: ws://homeassistant.local:8123/api/websocket
    token_env: LAKE_HA_TOKEN
```

| Key | Default | Meaning |
|---|---|---|
| `site` | `local` | This node's site: the second token of every subject it publishes |
| `topology.role` | `standalone` | `hub` keeps per-domain streams sourced from every site; `leaf` keeps only its own; `standalone` is a hub with one site |
| `topology.domains` | none | The domains this deployment carries. A domain not listed has no stream, and durable publishes to it fail. |
| `registry.mode` | `strict` | Whether unregistered kinds are refused |
| `http.token` | none | Bearer token for the API and console. Unset: open. |
| `state.enabled` | `true` | Keep `RELAY_STATE` (last values) and `RELAY_SOURCES` (liveness) |
| `state.heartbeat` | `30s` | How often online bridges refresh their liveness |
| `state.routes` | Home Assistant states | Which messages set components and where the parts are; `default_component` names the component when the payload doesn't |

## Environment

| Variable | Sets |
|---|---|
| `RELAY_CONFIG` | The config file |
| `RELAY_SITE`, `RELAY_SERVICE`, `RELAY_STORE` | `site`, `service`, `store` |
| `RELAY_NATS_URL` | `nats.servers`, comma-separated |
| `RELAY_NATS_USER`, `RELAY_NATS_PASSWORD`, `RELAY_NATS_CREDS` | NATS credentials |
| `RELAY_TOKEN`, `RELAY_PORT` | `http.token`, `http.port` |

Bridge secrets are named by each bridge's `token_env`.

Any string in the config file can name an environment variable as `${VAR}`, or `${VAR:-default}` to fall back when
it is unset or empty. Use it for what differs between houses, such as an address: `url: ws://${LAKE_HA_HOST:-homeassistant.local}:8123/api/websocket`.
A `${VAR}` that isn't set and has no default stays as written.
