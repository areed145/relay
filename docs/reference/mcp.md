# MCP server

`relay mcp` serves the same operations as the HTTP API to agents, over stdio or streamable HTTP.

```bash
claude mcp add relay -- relay mcp -c /etc/relay/relay.yaml
relay mcp -c /etc/relay/relay.yaml --transport http --port 8097
```

| Tool | Does |
|---|---|
| `info` | This node: site, role, sites, domains, connection |
| `list_kinds` | Every kind, with its description and latest version |
| `get_kind` | One kind's schemas |
| `get_schema` | One version of a kind's JSON Schema, with its `$id` |
| `get_state` | What an entity is now: live components with value, quality, source and age, and stale ones |
| `list_projects` | The projects whose sites this hub hears, whether each is an exercise, and how many of its sites and sources need a look |
| `sources` | Each source's liveness, all or of one `project` |
| `sites` | Each site's liveness, as this hub hears it, all or of one `project` |
| `pieces` | Which [pieces of Ops OS](../how-to/operate.md#when-a-piece-stops) are up, and who is told when one stops |
| `modes` | The operating mode of each site and of each thing with one of its own (`entity`), since when, and the names it is chosen from |
| `validate` | Check a payload without publishing it |
| `publish` | Publish one message at this node's site (source service `agent` by default) |
| `recent_messages` | Stored messages on a subject pattern, all or about one `project` |
| `streams` | Streams, counts and source lag |
| `consumers` | Durable consumers and their lag |
| `reachable` | Whether each person has a working way to be paged, and what is wrong. Only a person can change it |
| `dead_letters` | What couldn't be handled, and why |
