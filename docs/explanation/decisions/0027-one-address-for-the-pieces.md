# 27. News goes on Relay, questions go over HTTP, and a site has one address

Proposed December 2026. Issue: [#677](https://github.com/areed145/relay/issues/677). Nothing here is built.

## Context

The pieces talk over HTTP, MCP and Relay, and nothing says which to use when. Adam asked whether it could all go through Relay, and if not, whether
Relay could keep the connections from sprawling.

Each caller has the address and the token of every piece it asks. Seer can have six, Conn seven, and an agent has one MCP server to add for each piece. How bad
that is depends on where they run:

| Where | Calls between machines today |
|---|---|
| The two houses | To one port: the other house reads and loads Lattice at the lake. The pieces at the lake share a machine |
| An agent on a laptop | One address and port for each piece's MCP server. The lake's deploy files serve none over HTTP yet |
| Work, or pieces spread over several machines | Every pair that talks, each with a port to open in a firewall |

## Decision

### Which way to talk

- **What happened goes on Relay.** The piece that did it says so once, and whoever cares hears it, even if they were down at the time.
- **A question, or a request that needs an answer now, goes to its owner over HTTP,** or MCP for an agent. The caller has to know at once whether it was
  answered, refused or not heard. A command that waited in a queue and ran an hour later could do harm.
- **A message says when to look, and the owner says what is true.** A piece may act on what a message says happened. For how something is now, it asks the owner.
- **Asking on a timer is the backup, not the way to hear news.** A piece that waits for something its neighbor publishes wakes on the message, and still looks
  now and then in case it missed one. A piece may look on a timer alone where it writes down why, as
  [Dispatch does while a command is open](https://areed145.github.io/dispatch/explanation/decisions/0003-a-step-asks-helm-once/).
- **Between sites joined only by Relay's link, a question may go as a `rpc.*` request,** which is never stored. A hub's Dispatch already asks a site's that way
  ([decision 17](0017-a-site-owns-its-cases.md)).

### One address for each site

- **A site may run a gateway: a standard reverse proxy, set up in Relay's `deploy/`.** It is Caddy with a config file. Relay's Python has no part in it, as with NATS.
  It passes [Relay's scope test](../scope.md): where a call goes is the same whatever the call says.
- **The path names the piece.** `/lattice/api/...` goes to Lattice as `/api/...`, and `/dispatch/mcp` to Dispatch's MCP server. A caller's `url` becomes
  `https://<gateway>/lattice`, so there is no directory to build or keep: one address and the piece's name are enough.
- **Between machines, calls go through the gateway. On one machine, pieces call each other directly.** A hop there adds something that can fail and saves nothing.
- **The gateway decides nothing about who is asking.** It passes the caller's own token on and holds none. Each owner checks it, as in
  [decision 6](0006-who-is-asking.md), so Helm's approvals rest on Helm alone.
- **A piece without a check of its own isn't put behind it.** Relay's, Seer's, Dossier's and Conn's MCP servers let anyone in over HTTP today, and Relay's can publish.
  They wait for [#35](https://github.com/areed145/relay/issues/35).
- **It never sends a request twice.** Whether to try again is the caller's to decide, since only the caller knows whether a second try is safe.
- **Relay watches the gateway like a piece, and goes on watching the pieces directly.** Otherwise a gateway that stops would look like every piece stopping.
- **Each piece's MCP server stays its own.** They share the gateway's address, and an agent still adds one for each piece it uses.

```mermaid
flowchart LR
  A[Agent on a laptop] --> G
  F[A piece on another machine] --> G
  G[Gateway<br/>one address, by path] --> LAT[Lattice] & DIS[Dispatch] & HELM[Helm]
  LAT & DIS & HELM <-- what happened --> R{{Relay}}
```

## In steps

1. **The rule,** on the [architecture page](../../ops-os.md), when this is accepted. Seer is the first to follow it (below).
2. **The gateway for HTTP,** when a second machine runs pieces or an agent off the machine needs them. At the two houses it would replace one port today, so it can wait.
3. **MCP through it,** one piece at a time, as each checks who is asking.

**Where a piece asks on a timer today:** Seer asks Dispatch every 15 seconds, and hears nothing from Relay. All four questions have a message that could wake it:

| Seer asks for | Dispatch already publishes |
|---|---|
| Tasks in its queue | `work.<site>.task.created`, `.released`, `.handed_off` |
| Cases to look into | `work.<site>.case.opened`, and `.updated` when the priority changes |
| Closed cases to draft a lesson from | `work.<site>.case.closed` |
| Retrospectives | `work.<site>.retrospective.written` |

It would still ask Dispatch for the case itself, and its timer could go from seconds to minutes.

## What it costs

- **Calls between machines stop when the gateway does.** Helm then refuses commands if its Lattice is on another machine, because it won't act on a target it can't look up.
  Messages don't pass through the gateway, so alerts, cases and pages still flow. The way back is each caller's `url`, set to the piece's own address by hand.
- **It saves addresses and ports, not tokens or dependence.** Every caller still has a token for each piece it asks, and still needs that piece to be up.
- **It is one more thing to run, and a way in.** It stays on the house network and Tailscale. Consoles from outside are
  [#264](https://github.com/areed145/relay/issues/264).
- **The consoles don't work under a path.** Their pages ask for `/static`, `/api` and `/terminal` from the top of the address. They keep their own addresses
  ([decision 9](0009-one-key-to-another-piece.md)), or would need a host name each.
- **Its defaults don't fit.** Caddy keeps an idle connection to a piece for 2 minutes and uvicorn closes it after 5 seconds, which can lose a request. It has to be
  2 seconds, as [every caller's is](../../conventions.md#operations).

## Alternatives

- **Everything through Relay.** NATS can carry questions and answers. Then nothing could be looked up while Relay is down, every piece would need a second way in
  beside its HTTP API, and browsers and `curl` would still need the first.
- **One MCP server with every piece's tools.** An agent would add one server instead of several. Three things are against it now:
    - Its tools need new names, such as `helm_request_command`. Seer previews a command before it asks for it, and knows to by the exact name `request_command`.
      Under another name it would send the request without the preview.
    - It would have to take the agent's token and hand it on, which [MCP's security rules](https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices#token-passthrough)
      forbid, or hold a token for each piece and speak for every agent.
    - Its code would be ours to keep, where the proxy needs only a config.
- **A directory in Relay of where each piece is.** It would be a third list, beside `OPS_OS_LINKS` and Relay's watches, and every piece would need Relay up to find the others.
- **A service mesh.** It gives each piece a proxy of its own, with encryption and rules between them. That is a lot to run for eight services.
- **Leave it.** This is right for the two houses today. It stops being right when pieces run on several machines.
