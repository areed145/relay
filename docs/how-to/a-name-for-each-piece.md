# A name for each piece

A site can run a gateway, so that every piece has a name under one address, such as `https://dispatch.harbor.example.com`. It is for calls between machines: pieces on a
second machine, an agent on a laptop, or a person's browser. Pieces on one machine go on calling each other directly.
[Decision 27](../explanation/decisions/0027-events-on-nats-requests-over-http.md) says why.

It is [Caddy](https://caddyserver.com), a standard reverse proxy, with the settings in `deploy/gateway`. It passes on the caller's own token and decides nothing, so a
piece refuses whom it refused before. Relay and NATS don't depend on it: when it stops, calls through it fail, and alerts and pages go on.

## Before you start

- **Each piece needs its own token or sign-in.** One that lets everyone in lets in everyone who reaches the gateway.
- **Names.** In the site's DNS, a record `*.harbor.example.com` that leads to the gateway's machine. The address needs at least two parts: a certificate for
  `*.harbor` isn't accepted.

## With no Caddy yet

On the gateway's machine, in this repo. It takes ports 80, 443 and 8108.

1. Write the settings, with the site's address in `GATEWAY_ADDRESS`:

    ```bash
    cd deploy/gateway
    cp gateway.env.example gateway.env
    ```

2. Say where a piece runs if it isn't this machine with the piece's usual port: `LATTICE_AT=192.0.2.11:8095`.
3. Start it with `docker compose -f docker-compose.gateway.yml up -d`, and again with `--force-recreate` after a change to the settings.
4. Open `https://conn.harbor.example.com`.

| Setting | Without it | |
|---|---|---|
| `GATEWAY_ADDRESS` | It doesn't start | The address that the names are under |
| `GATEWAY_TLS` | Caddy makes its own certificate | `/certs/fullchain.pem /certs/key.pem`, for files you put in `deploy/gateway/certs` |
| `DOOR_AT` | Nobody signs in at the names | Where [Badge's door](#one-sign-in-for-every-name) runs, such as `127.0.0.1:8114` |
| `GATEWAY_ALLOW` | Private networks and Tailscale | The networks that may call, with spaces between. Anyone else gets no answer |
| `DISPATCH_MCP_AT`, `HELM_MCP_AT`, `SIGINT_MCP_AT` | None | Where the piece's [MCP server](#agents) runs |
| `CONN_AT`, `LATTICE_AT` and so on | `127.0.0.1` and the piece's port | Where each piece runs |
| `GATEWAY_HTTPS_PORT`, `GATEWAY_HTTP_PORT`, `GATEWAY_HEALTH_PORT` | 443, 80, 8108 | The ports it takes |

**Its own certificate has to be trusted by whoever calls.** Copy it out, and give it to each device:

```bash
docker compose -f docker-compose.gateway.yml cp gateway:/data/caddy/pki/authorities/local/root.crt .
```

A piece trusts it when `SSL_CERT_FILE` names the file. The piece then trusts only what is in that file. If it also calls addresses on the internet, as Seer does, add the
certificate to a copy of the machine's own list, and name that.

## With a Caddy already

Copy `deploy/gateway/pieces.caddy` beside its Caddyfile. Import it at the top, and say which pieces the site has in the block for its names:

```
import pieces.caddy

*.harbor.example.com {
	import piece dispatch harbor.example.com 192.0.2.10:8100
	import piece helm harbor.example.com 192.0.2.10:8102
}
```

To drop callers from elsewhere, put the `abort` in a `handle` that comes first, as `deploy/gateway/Caddyfile` does. A plain `abort` is never reached once the block has a
`handle` that answers everything.

## One sign-in for every name

People can sign in once, with a passkey, for the pages of every piece ([decision 42](../explanation/decisions/0042-one-sign-in-at-the-front-door.md)). Badge's door does it at the gateway,
and the piece gets the person's own token and checks it. It is there for Relay, Sigint, Dispatch, Helm and Badge, and Conn has the same sign-in itself. The other pieces
[follow](https://github.com/areed145/relay/issues/35), each once it checks a person's token and refuses a made-up one. Until then they stay at their names as they were.

1. At the provider, give the client that Ops OS has there one more callback address for each name: `https://relay.harbor.example.com/login/callback`.
2. Write `door.yaml`, and start the door beside the gateway with `badge door --config door.yaml`. It listens on `127.0.0.1:8114`, and only the gateway may reach it.

    ```yaml
    issuer: https://id.example.com
    client_id: "<the client's id>"
    client_secret: "${DOOR_SECRET}"
    names: [relay.harbor.example.com, sigint.harbor.example.com, dispatch.harbor.example.com, helm.harbor.example.com, badge.harbor.example.com]
    ```

3. Give Relay a [`sign_in`](security.md#people-who-sign-in) with the same issuer and client, beside its `RELAY_TOKEN`, and give Sigint, Dispatch, Helm and Badge theirs (*Configuration* in each one's docs). Without `sign_in` a piece refuses whoever signed in, and without a token either it lets everybody in.
4. Put `DOOR_AT=127.0.0.1:8114` in `gateway.env`, and start the gateway again. In a Caddy of your own, put this line before the piece's:

    ```
    import piece_signed_in relay harbor.example.com 192.0.2.10:8096 127.0.0.1:8114
    ```

    Sigint, Dispatch, Helm and Badge have some of their API outside `/api/`, so their lines go on with those paths. Copy them from `deploy/gateway/Caddyfile`.

5. Open `https://relay.harbor.example.com/web`. It asks for the passkey, and then shows the page.

Programs go on as before: a request to the piece's API with a token goes to the piece. The token has to be in `Authorization: Bearer`, for Sigint too: with `X-API-Key` alone, the name asks for the sign-in. Anything else at that name needs the sign-in, `/healthz`, `/docs` and webhooks too, so
point a watch or a webhook at the piece's own address. With `console_sign_in: false`, whoever signed in can also open the terminal console at `/`, which only reads. To go back, take `DOOR_AT` or the line out.

## Point a caller at it

A caller's `url` becomes the piece's name, and its token stays as it is. In Conn on another machine:

```yaml
neighbors:
  dispatch: {url: "https://dispatch.harbor.example.com", token: "${DISPATCH_TOKEN}"}
```

To go back, set the `url` to the piece's own address.

## Agents

An agent on another machine reaches a piece's MCP server at the piece's own name, `https://dispatch.harbor.example.com/mcp`. Dispatch, Helm and Sigint can have one.
The other pieces' servers let anyone in, so they stay off the gateway until they ask who is calling ([#35](https://github.com/areed145/relay/issues/35)).

1. Give the agent a token of its own in each piece: `http.callers` in Dispatch's and Helm's config, and the file that `SIGINT_ACCESS` names for Sigint.

    ```yaml
    http:
      callers:
        - {name: "agent:claude", token: "${CLAUDE_TOKEN}"}
    ```

2. Run the server beside the piece: `dispatch mcp --transport http --port 8101`, `helm mcp --transport http --port 8103` or
   `sigint mcp --transport streamable-http --port 8099`. In a container or
   on another machine than the gateway it also needs `--host 0.0.0.0`.
3. Name it in `gateway.env`, as `DISPATCH_MCP_AT=127.0.0.1:8101`, and start the gateway again. In a Caddy of your own, put the line before the piece's:

    ```
    import piece_mcp dispatch harbor.example.com 192.0.2.10:8101
    import piece dispatch harbor.example.com 192.0.2.10:8100
    ```

4. Add it to the agent. In Claude Code:

    ```bash
    claude mcp add --transport http dispatch https://dispatch.harbor.example.com/mcp --header "Authorization: Bearer $CLAUDE_TOKEN"
    ```

What the agent does is recorded under its name, and a call without a token is refused. It can ask Helm for a command, and never approve one.

## Hear when it stops

Relay watches it like a piece. Keep the watches on the pieces at their own addresses, or a gateway that stops would look like all of them stopping:

```yaml
pieces:
  watch:
    gateway: {url: "http://127.0.0.1:8108", means: "calls from other machines don't get through"}
```

A Relay in a container asks at `http://host.docker.internal:8108`, as it does for the other pieces on its machine.

## When something is wrong

| You see | Because |
|---|---|
| `No piece has this name` | The name isn't one of the eight |
| 502 | The piece isn't running, or isn't where its `_AT` says |
| 401 or 403 | The piece itself refused the token. After a sign-in: it has no `sign_in`, or the person's groups have no role there |
| `nobody signs in at this name` | The name isn't in the door's `names` |
| No answer at all | The caller isn't in `GATEWAY_ALLOW`, or the name leads elsewhere |
| A certificate warning | The device doesn't trust the gateway's certificate yet |
