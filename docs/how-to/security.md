# Security

## Accounts and sites

Each deployment is a NATS account (`HOME` at home). At work, each operations center or team is its own account,
joined by explicit exports and imports. Inside an account, every site has its own credentials.

The shipped configs give three kinds of user:

| User | Can publish | Can subscribe | For |
|---|---|---|---|
| `relay` | Anything | Anything | Relay itself: streams, guard, bridges, console |
| `lake`, `hewie` | Only `*.<site>.*.*`, requests, its own dead letters, the JetStream API | Anything | Services at that site |
| `leaf` | Through the leaf link only | | The other house's leaf node |

Because a site's credentials can only publish its own subjects, and the envelope's `source.site` must match the
subject, a message's site can be trusted. The service name is what the publisher says; per-service users can narrow
it further when needed.

## Tokens

- `RELAY_TOKEN` guards the HTTP API and the console. Keep the API on the LAN and tailnet regardless.
- The [terminal console](../reference/console.md) in a browser asks for the same token once, then keeps a signed cookie
  for 30 days that opens that console and nothing else. `http.console_sign_in: false` (`RELAY_CONSOLE_SIGN_IN`) opens it
  to anyone who can reach the node. The console only reads, but it shows every message, and a web site opened
  on the same network could reach it by pointing its own name at the node (DNS rebinding). The lake hub runs this way for
  now; the HTTP API there still needs the token.
- Each webhook has its own token, so a leaked webhook token can only publish that
  webhook's kind, and those its `cloudevents` names. Relay doesn't start when a webhook's `token_env` isn't set.
- Secrets come from the environment (`hub.env`, `leaf.env`, or `/etc/relay/relay.env`), never from config files in
  git.

## Plant networks

At work, data goes up and out through a DMZ, not down into the control layer. A leaf node in the DMZ connects
outward to the hub; nothing connects inward. Anything that writes back to equipment is a separate route owned by
Helm, with its own approval, not an ordinary subscription.

## Next

Credentials from the shared sign-in (Pocket ID at home, Microsoft at work) through NATS's auth callout, and
NKEY or JWT credentials in place of passwords, are planned.
