# Gaps

What Relay doesn't cover yet, and the questions still open. Gaps that span pieces are on the
[Ops OS gaps](../ops-os/gaps.md) page.

## Not covered yet

- **Not running at the houses.** The hub and leaf configs exist, and the link-drop promise is tested, but nothing
  runs on the lake NUC yet ([#8](https://github.com/areed145/relay/issues/8)).
- **Schemas only live in the registry.** A consumer can't fetch a producer's message shapes over HTTP
  ([#11](https://github.com/areed145/relay/issues/11)).
- **`correlation` is carried, not required.** Nothing makes Dispatch and Helm pass it along
  ([#12](https://github.com/areed145/relay/issues/12)).
- **No version rules.** Nothing says which envelope and schema versions each piece accepts
  ([#14](https://github.com/areed145/relay/issues/14)).
- **Passwords, not shared sign-in.** NATS accounts use passwords; credentials from the shared sign-in through NATS's
  auth callout, and NKEY or JWT credentials, are planned ([#35](https://github.com/areed145/relay/issues/35)).
- **Readings pass through and are gone.** Relay keeps messages for its retention period only, and no bridge writes
  readings into a historian at home ([#38](https://github.com/areed145/relay/issues/38)).
- **No work bridges yet.** Sparkplug B, OPC UA, Kafka and Event Hubs are planned.

## Open questions

- When does the hub move from the lake NUC to the cloud, and what has to be true first?
- Should Relay serve schemas from its registry over HTTP, or publish them as messages too?
