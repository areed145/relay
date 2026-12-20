# Command line

```text
relay [-c CONFIG] [--site SITE] <command>
```

| Command | Does |
|---|---|
| `serve` | Run the node: apply its streams, start the guard and bridges, serve the API and console |
| `check` | Check the config and the connection to NATS |
| `streams [--apply] [--dry-run] [--status]` | Show the streams this node should have; create or update them; show counts and source lag |
| `kinds [KIND] [--load PATH...]` | List kinds, show one's schemas, or register files |
| `pub KIND [JSON] [--entity ID] [--correlation ID] [--live]` | Publish one message (checked against its schema) |
| `sub [PATTERN] [--durable NAME [--all]]` | Tail live messages, or read through a durable consumer that resumes |
| `replay PATTERN [--since 2h] [--limit N] [--json]` | Read stored messages |
| `bridge NAME` | Run one configured bridge on its own |
| `mcp [--transport stdio\|http]` | The MCP server for agents |
| `demo [--every 1] [--count N]` | Publish demo readings |

```bash
relay -c deploy/relay.hub.yaml replay 'ha.hewie.state.changed' --since 1h
relay -c deploy/relay.hub.yaml sub 'sigint.*.alert.>'
relay -c deploy/relay.hub.yaml streams --status
```
