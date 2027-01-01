# 27. Relay is how the pieces connect: events on NATS, requests over HTTP

Accepted January 2027. Issue: [#677](https://github.com/areed145/relay/issues/677). The gateway is built ([A name for each piece](../../how-to/a-name-for-each-piece.md)), and so is MCP through it for Dispatch, Helm and Sigint.

## Context

The docs say that the pieces talk "over HTTP, MCP and Relay". That sets Relay beside HTTP, as if it were another name for NATS, and nothing says which to use
when. Adam asked whether it could all go through Relay, and whether Relay could keep the connections from sprawling. He would rather have events on NATS and requests on
HTTP, with all of it under Relay. On January 1, 2027 they described Relay as a bundle of all the network infrastructure that the pieces need, and agreed to this.

Each caller has the address and the token of every piece it asks. Seer can have six, Conn seven, and an agent has one MCP server to add for each piece. How bad
that is depends on where they run:

| Where | Calls between machines today |
|---|---|
| The two houses | To one port: the other house reads and loads Lattice at the lake. The pieces at the lake share a machine |
| An agent on a laptop | One address and port for each piece's MCP server. The lake's deploy files serve none over HTTP yet |
| Work, or pieces spread over several machines | Every pair that talks, each with a port to open in a firewall |

## Decision

### What Relay is

**Relay owns how the pieces, and what they listen to, reach each other: events on NATS and requests over HTTP. It owns nothing about what is said, or what anyone does
about it.**

| | Events | Requests |
|---|---|---|
| For | What happened, for whoever cares | A question, or something asked of one piece |
| Carried by | NATS | HTTP, or MCP over HTTP for an agent |
| Relay owns | The envelope, subjects, kinds, streams between sites, bridges, dead letters | The rules every call follows (how a caller shows who it is, errors, trying again), and the pieces' names if a site has a gateway |
| The piece owns | What its events say | Its routes, its answers, and who may ask |

- **Under Relay doesn't mean through Relay's service.** Conn asks Dispatch directly, or through the gateway, and still can while Relay's service is down.
- **Events go on NATS by Relay's rules,** in its envelope and as a registered kind, with Relay's client or its HTTP API. No piece publishes to NATS in a way of its own.
- **"Relay" is the whole, and "Relay's service" is the program** that `relay serve` runs: the bridges, last values, the watch on the pieces, delivery of pages, and the console.

### Which way to talk

- **An event goes on NATS.** The piece that did it says so once, and whoever cares hears it, even if they were down at the time.
- **A request goes to its owner over HTTP.** The caller has to know at once whether it was answered, refused or not heard. A command that waited in a queue and ran an
  hour later could do harm.
- **An event says when to look, and the owner says what is true.** A piece may act on what an event says happened. For how something is now, it asks the owner.
- **Asking on a timer is the backup, not the way to hear of events.** A piece that waits for something its neighbor publishes wakes on the event, and still looks
  now and then in case it missed one. A piece may look on a timer alone where it writes down why, as
  [Dispatch does while a command is open](https://areed145.github.io/dispatch/explanation/decisions/0003-a-step-asks-helm-once/).
- **The one exception is between sites joined only by the NATS link.** There a request may go as `rpc.*`, which is never stored. A hub's Dispatch already asks a site's
  that way ([decision 17](0017-a-site-owns-its-cases.md)).

### A name for each piece

- **A site may run a gateway: a standard reverse proxy, set up in Relay's `deploy/`.** It is to requests what NATS is to events: a program Relay sets up and
  doesn't write. It is Caddy with a config file, and passes [Relay's scope test](../scope.md): where a call goes is the same whatever the call says.
- **Each piece has a name under the site's address.** `https://dispatch.<site>/api/...` goes to Dispatch, and `https://dispatch.<site>/mcp` to its MCP server. The
  site's address and the piece's name are enough, so there is no directory to build or keep. Consoles work too, which they don't under a path.
- **Between machines, calls go through the gateway. On one machine, pieces call each other directly.** A hop there adds something that can fail and saves nothing.
- **The gateway decides nothing about who is asking.** It passes the caller's own token on and holds none of the pieces'. Each owner checks it, as in
  [decision 6](0006-who-is-asking.md), so Helm's approvals rest on Helm alone.
- **An MCP server without a check of its own isn't put behind it.** Relay's, Seer's, Dossier's and Conn's let anyone in over HTTP today, and Relay's can publish.
  They wait for [#35](https://github.com/areed145/relay/issues/35). Lattice has none yet ([#26](https://github.com/areed145/relay/issues/26)).
- **It never sends a request twice.** Whether to try again is the caller's to decide, since only the caller knows whether a second try is safe.
- **Relay watches the gateway like a piece, and goes on watching the pieces directly.** Otherwise a gateway that stops would look like every piece stopping.
- **Each piece's MCP server stays its own.** An agent still adds one for each piece it uses.

```mermaid
flowchart LR
  A[Agent on a laptop] -- requests --> G
  F[A piece on another machine] -- requests --> G
  subgraph RELAY[Relay: how the pieces connect]
    G[Gateway, if a site has one<br/>a name for each piece]
    R{{NATS<br/>envelope, subjects, kinds}}
  end
  G --> LAT[Lattice] & DIS[Dispatch] & HELM[Helm]
  LAT & DIS & HELM <-- events --> R
```

### What is in the bundle

| In Relay | Stays out | Whose it is |
|---|---|---|
| NATS, MQTT for devices, the links between sites and their keys | What a message means | Whoever says it |
| Bridges to other systems, and delivery of pages | Who is paged | Dispatch |
| The rules for requests, and the gateway | Who may do what | Each piece |
| How agents reach each MCP server | The tools, and accounts and sign-in | Each piece, and the sign-in provider |
| | Tailscale, Cloudflare, DNS and the house network | The site |
| | Screens | Conn |

### At the two houses

Each house has had a Caddy of its own since December 30, 2026, in the homelab repo, with names such as `dispatch.lake.kk6gpv.net` that open at home and on Tailscale. It
also serves pages that have nothing to do with Ops OS. So the bundle's file has to be one that an existing Caddy can import, and the houses change nothing until it has
been tried elsewhere. Their names were tried with consoles in a browser, not with one piece calling another. At the synthetic airport Conn did all its reading and acting in the tower drill through the gateway.

## In steps

1. **The words and the rule.** Relay's own pages have them. The section that is the same in every repo is [#739](https://github.com/areed145/relay/issues/739), and Seer is the first piece to follow the
   rule ([seer#94](https://github.com/areed145/seer/issues/94)).
2. **The gateway for HTTP** ([#737](https://github.com/areed145/relay/issues/737)).
3. **MCP through it** ([#738](https://github.com/areed145/relay/issues/738)), one piece at a time, as each checks who is asking.

**Where a piece asks on a timer today:** Seer asks Dispatch every 15 seconds, and listens to no events. All four questions have one that could wake it:

| Seer asks for | Dispatch already publishes |
|---|---|
| Tasks in its queue | `work.<site>.task.created`, `.released`, `.handed_off` |
| Cases to look into | `work.<site>.case.opened`, and `.updated` when the priority changes |
| Closed cases to draft a lesson from | `work.<site>.case.closed` |
| Retrospectives | `work.<site>.retrospective.written` |

It would still ask Dispatch for the case itself, and its timer could go from seconds to minutes.

## What it costs

- **Relay's sentence gets wider, and its name means two things:** the whole, and the program. The pages have to say which.
- **Relay answers for rules it can't enforce.** No code of Relay's sees a call from one piece to another. The conventions check and reviews hold the pieces to them.
- **Calls between machines stop when the gateway does.** Helm then refuses commands if its Lattice is on another machine, because it won't act on a target it can't look up.
  Events don't pass through the gateway, so alerts, cases and pages still flow. The way back is each caller's `url`, set to the piece's own address by hand.
- **It saves addresses and ports, not tokens or dependence.** Every caller still has a token for each piece it asks, and still needs that piece to be up.
- **It is one more thing to run, and a way in.** It stays on the house network and Tailscale. Consoles from outside are
  [#264](https://github.com/areed145/relay/issues/264).
- **Names need DNS and a certificate.** A site with neither needs its own certificate on each device that calls. A path under one address would need one name, but the
  consoles ask for `/static`, `/api` and `/terminal` from the top of the address and wouldn't work.
- **Its defaults don't fit.** Caddy keeps an idle connection to a piece for 2 minutes and uvicorn closes it after 5 seconds, which can lose a request. It has to be
  2 seconds, as [every caller's is](../../conventions.md#operations).

## Alternatives

- **Every call through Relay's service.** One program would see every call. When it stopped, Conn couldn't reach Dispatch or Helm, and it would hold or pass on everyone's
  tokens.
- **Requests on NATS too.** It can carry questions and answers. Then nothing could be looked up while NATS is down, every piece would need a second way in
  beside its HTTP API, and browsers and `curl` would still need the first.
- **Relay for events only,** with HTTP between the pieces as nobody's. That is how the docs read now, and why nothing says which to use, or where a gateway belongs.
- **One MCP server with every piece's tools.** An agent would add one server instead of several. Three things are against it now:
    - Its tools need new names, such as `helm_request_command`. Seer previews a command before it asks for it, and knows to by the exact name `request_command`.
      Under another name it would send the request without the preview.
    - It would have to take the agent's token and hand it on, which [MCP's security rules](https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices#token-passthrough)
      forbid, or hold a token for each piece and speak for every agent.
    - Its code would be ours to keep, where the proxy needs only a config.
- **A directory in Relay of where each piece is.** It would be a third list, beside `OPS_OS_LINKS` and Relay's watches, and every piece would need Relay's service up to find the others.
- **A service mesh.** It gives each piece a proxy of its own, with encryption and rules between them. That is a lot to run for eight services.
- **Leave it.** It works on one machine. Each site with more would work out its own way in, as the houses did.
