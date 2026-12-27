# 6. Who is asking

Accepted December 2026. Issues: [#35](https://github.com/areed145/relay/issues/35),
[#111](https://github.com/areed145/relay/issues/111), [#123](https://github.com/areed145/relay/issues/123),
[#80](https://github.com/areed145/relay/issues/80).

## Context

Every piece took one shared token and believed whatever name a request gave. Helm's rules, that a second person approves
and an agent never does, rested on that name: in the tower drill `agent:seer` approved a lighting change over HTTP. Adam
decided on December 21 that an agent never approves, under any policy.

Pocket ID is the sign-in at home and Microsoft is at work. Both speak OpenID Connect. A home on a private network
doesn't need a sign-in yet, so it has to be possible to leave out.

## Decision

- **An actor is a person, an agent or a service.** Agents are named `agent:<name>` and services `service:<name>`. Only a
  person approves or rejects a command, and no policy can say otherwise. That holds with or without sign-in.
- **People sign in to Conn, and owners check the sign-in themselves.** Conn keeps the provider's signed ID token in a
  cookie and passes it on. Helm checks its signature, issuer and audience against the provider, so it trusts the
  provider and not Conn. Conn still stores nothing.
- **Roles come from the provider's groups**, and each piece maps groups to its own roles in its config. For someone who
  signed in, the file's list of who has which role no longer counts.
- **Agents and services have a token each**, given in the config of the piece they call. It says who they are.
- **A verified caller is only itself.** Naming anyone else is a 403.
- **Sign-in is off unless configured.** Once it is on, the shared token may only read.

## Why not

- **Access tokens in place of ID tokens.** They are the usual thing to send to an API, but Pocket ID puts no name or
  groups in one unless each deployment sets up a claim mapping. Pinning the audience to Conn's client gives an owner the
  same assurance, the way Kubernetes accepts ID tokens.
- **Conn vouching for people with its own token.** Whoever held that token could approve as anyone.
- **Client credentials from Pocket ID for services.** Version 3 has them, which #35 didn't expect. A token per caller
  needs nothing running to be checked. Worth another look when there are more callers than a person can keep track of.
- **A shared sign-in module in `relay`.** Identity is not Relay's to own, and pieces import only its four client modules.
  Each piece carries its own check, copied from one source since December 27
  ([#416](https://github.com/areed145/relay/issues/416)): the source is with the developer kit, not in the `relay` package.

## What it costs

- A sign-in is good until it expires, an hour with Pocket ID, even if the person has left the group.
- After that hour the page goes back through the provider, which may ask for a passkey again.
- The check is a copy in each piece, so a fix to it is made once, in `tools/devkit/shared/id_token.py`, and then needs a pull
  request in each piece. Relay's *Dev kit* workflow is red while a copy differs. What someone may do is written per piece.
- A person in very many groups has a token too big for a cookie. The provider then has to send fewer.
