# HTTP API

`relay serve` answers on port 8096. The interactive schema is at `/docs` and `/openapi.json`. When a token is set,
every route except `/healthz`, `/` and `/hooks/*` needs `Authorization: Bearer <RELAY_TOKEN>`.

| Route | Does |
|---|---|
| `GET /healthz` | 200 when connected to NATS, 503 otherwise |
| `GET /` | The [console](../getting-started/console.md) |
| `GET /api/info` | Deployment, site, role, sites, domains, kinds, connection, message rate, bridges |
| `GET /api/kinds` | Every kind with its schemas |
| `GET /api/kinds/<kind>` | One kind |
| `PUT /api/kinds/<kind>` `{version, schema, description}` | Register a version |
| `POST /api/validate` `{kind, data, schema?}` | `{ok, errors}` without publishing |
| `POST /api/publish` `{kind, data, service?, entities?, correlation?, time?, schema?, durable?}` | Publish at this node's site. 422 with `errors` if the payload doesn't fit. |
| `GET /api/messages?subject=&since=&limit=` | Stored messages, newest last |
| `GET /api/tail?subject=` | Live messages as server-sent events |
| `GET /api/streams` | Streams, counts and source lag |
| `GET /api/consumers` | Durable consumers, by how far behind they are |
| `GET /api/deadletters?limit=` | Dead letters, newest first |
| `GET /api/traffic` | Message counts and rejects per source and kind |
| `POST /hooks/<name>` | A [webhook bridge](../how-it-works/bridges.md#webhooks) |

```bash
curl -X POST localhost:8096/api/publish -H "Authorization: Bearer $RELAY_TOKEN" -H 'Content-Type: application/json' \
  -d '{"kind": "sigint.alert.opened", "service": "sigint",
       "data": {"alert_id": "a-17", "monitor": "boiler-temp", "severity": "warning"}}'
curl "localhost:8096/api/messages?subject=sigint.*.alert.>&limit=20" -H "Authorization: Bearer $RELAY_TOKEN"
```
