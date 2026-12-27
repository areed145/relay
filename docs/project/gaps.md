# Gaps

What Relay doesn't cover yet, and the questions still open. Gaps that span pieces are on the
[Ops OS gaps](../ops-os/gaps.md) page.

## Not covered yet

- **No version rules.** Nothing says which envelope and schema versions each piece accepts
  ([#14](https://github.com/areed145/relay/issues/14)).
- **Passwords, not shared sign-in.** NATS accounts use passwords; credentials from the shared sign-in through NATS's
  auth callout, and NKEY or JWT credentials, are planned ([#35](https://github.com/areed145/relay/issues/35)).
- **The first replay on a new connection can come up short** ([#295](https://github.com/areed145/relay/issues/295)).
- **A site going quiet is forgotten after 7 days,** though its case is kept for years ([#233](https://github.com/areed145/relay/issues/233)).
- **One hub.** Sites can't reach each other when it is down ([#88](https://github.com/areed145/relay/issues/88)).
- **OPC UA is the only bridge for work.** Sparkplug B ([#377](https://github.com/areed145/relay/issues/377)), Kafka and Event Hubs are planned. The OPC UA bridge has read
  a simulated control system only.

## Open questions

- When does the hub move from the lake NUC to the cloud, and what has to be true first?
- Should Relay also publish schemas as messages, beside serving them over HTTP?
