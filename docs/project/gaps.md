# Gaps

What Relay doesn't cover yet, and the questions still open. Gaps that span pieces are on the
[Ops OS gaps](../ops-os/gaps.md) page.

## Not covered yet

- **No version rules.** Nothing says which envelope and schema versions each piece accepts
  ([#14](https://github.com/areed145/relay/issues/14)).
- **Passwords, not shared sign-in.** Services sign in to NATS with passwords; credentials for people from the shared sign-in, through NATS's
  auth callout, are planned ([#35](https://github.com/areed145/relay/issues/35)). Between sites, each link has
  [a key of its own](../how-to/security.md#a-key-for-each-sites-link).
- **A link with its own key doesn't carry `from_hub`,** so a site that uses one doesn't get what the hub decided about its alarms.
- **A leaf doesn't check the hub it links to,** beyond its address, and neither does a site the neighbor it asks to send a
  page. Whoever answers at that address could say that a page was sent when it wasn't.
- **The first replay on a new connection can come up short** ([#295](https://github.com/areed145/relay/issues/295)).
- **A site going quiet is forgotten after 7 days,** though its case is kept for years ([#233](https://github.com/areed145/relay/issues/233)).
- **One hub.** When it is down, sites that are [neighbors](../how-to/install-a-site.md#neighbors) send each other's pages. Nothing else goes between them.
- **OPC UA is the only bridge for work.** Sparkplug B ([#377](https://github.com/areed145/relay/issues/377)), Kafka and Event Hubs are planned. The OPC UA bridge has read
  a simulated control system only.

## Open questions

- When does the hub move from the lake NUC to the cloud, and what has to be true first?
- Should Relay also publish schemas as messages, beside serving them over HTTP?
