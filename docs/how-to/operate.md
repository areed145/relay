# Operate Relay

- [The home deployment](home-deployment.md): the hub on the lake NUC and a leaf node at the other house
- [Security](security.md): accounts, per-site permissions and tokens

## What to watch

| Signal | Where | Means |
|---|---|---|
| Source lag on `RELAY_<DOMAIN>` | Console, Streams (`4`); `relay streams --status` | A site's link is down or slow. It's catching up when the number falls. |
| Consumer lag | Console, Consumers | A consumer is down or slower than its traffic |
| Dead letters | Console, Dead letters | A consumer failed on a message, or the guard rejected one |
| Rejected counts | Console, Publishers | A producer is sending payloads that don't fit its schema |
| `/healthz` | Docker healthcheck, uptime monitors | Relay can't reach its NATS server |

NATS has its own monitoring on port 8222 (`/varz`, `/jsz`, `/leafz`), kept local in the shipped configs.

## Backups

The streams live in each NATS server's JetStream store (`/data/jetstream`). The registry lives in the Relay store
and in the kind files, which are in git. A stream's retention is its backup window: messages older than `max_age`
are meant to be gone, and long-term history belongs in the time series store.
