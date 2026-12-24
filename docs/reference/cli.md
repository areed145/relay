# Command line

```text
relay [-c CONFIG] [--site SITE] [--url URL] [--tab NAME] [--no-splash]   # the terminal console
relay [-c CONFIG] [--site SITE] <command>
```

With no command, `relay` opens the [terminal console](console.md) on the node at `--url` (default `$RELAY_URL`, else this
machine's port in the config), signing in with `RELAY_TOKEN`. `--tab messages` opens it on that tab. It needs the `tui`
extra.

| Command | Does |
|---|---|
| `serve` | Run the node: apply its streams, start the guard and bridges, serve the API, the terminal console and the web page |
| `check` | Check the config and the connection to NATS |
| `streams [--apply] [--dry-run] [--status]` | Show the streams this node should have; create or update them; show counts and source lag |
| `kinds [KIND] [--load PATH...] [--push URL]` | List kinds, show one's schemas, or register files; with `--push`, register them with a running Relay over HTTP (`RELAY_TOKEN`) |
| `state [ENTITY] [--at SITE] [--json]` | What an entity is now: each component's value, quality, age and source, and any stale ones |
| `sources [--at SITE]` | Which sources are online, since when |
| `reach [PERSON ...] [--json]` | Whether each person has a [working way to be reached](../how-to/page-people.md#let-people-choose), and what is wrong |
| `sites [--json]` | Which sites the hub is hearing: `online`, `quiet` or `unknown`, since when |
| `pieces [--json]` | Which [pieces of Ops OS](../how-to/operate.md#when-a-piece-stops) are up, as the running Relay last kept it, and who is told when one stops |
| `pub KIND [JSON] [--entity ID] [--correlation ID] [--causation ID] [--live]` | Publish one message (checked against its schema) |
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
