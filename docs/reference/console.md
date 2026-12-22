# The console

`relay serve` serves a console at `/`, in the house style. It opens on the newest stored messages and then follows
live traffic.

![The console, following live traffic](../assets/screens/console-live.png)

| Tab | Key | Shows |
|---|---|---|
| Live | `1` | Messages as they arrive, filtered by a subject pattern. Click a row for the whole envelope. |
| Streams | `2` | Each stream's message count and size, and how far behind each site's source is |
| Consumers | `3` | Durable consumers, sorted by how many messages they have yet to handle |
| Publishers | `4` | Who publishes what, and how many were rejected, as counted by the guard |
| Kinds | `5` | The schema registry. Click a kind for its schemas. |
| Dead letters | `6` | Messages a consumer or the guard couldn't handle, with the reason and the body |
| Liveness | `7` | Which sites this hub is hearing and which have gone quiet, and which of this node's sources are online |

![Consumers, by how far behind they are](../assets/screens/console-consumers.png)

![Dead letters, with the reason each was parked](../assets/screens/console-dead.png)

Each tab has its own address (`/#consumers`, `/#dead`), for bookmarks and links.

Other keys: `/` edits the subject pattern (Enter follows it), space pauses, `h` loads stored history for the
pattern, `r` refreshes, `t` switches between light and dark.

When the node has a `RELAY_TOKEN`, the console asks for it once and keeps it in the browser.
