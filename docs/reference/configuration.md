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

## Environment

| Variable | Sets |
|---|---|
| `RELAY_CONFIG` | The config file |
| `RELAY_SITE`, `RELAY_SERVICE`, `RELAY_STORE` | `site`, `service`, `store` |
| `RELAY_NATS_URL` | `nats.servers`, comma-separated |
| `RELAY_NATS_USER`, `RELAY_NATS_PASSWORD`, `RELAY_NATS_CREDS` | NATS credentials |
| `RELAY_TOKEN`, `RELAY_PORT` | `http.token`, `http.port` |

Bridge secrets are named by each bridge's `token_env`.
