# 9. One key goes to another piece, and Conn is the front door

Accepted December 2026. Issue: [#193](https://github.com/areed145/relay/issues/193).

## Context

Seven consoles have seven addresses. Adam wants one to bookmark and a way to move between them, on a phone too. A separate
landing page would be an eighth thing to run, and Conn already asks every piece how it is.

The address a person's browser opens isn't always the one a piece uses to reach another: in Docker Conn reads
`host.docker.internal:8096`, and the same person opens the house by its address at home and by its Tailscale name away.

## Decision

- **Conn is the front door.** Its Home, web page and phone's page list every piece with its health and a link.
- **`0` in every terminal console lists the pieces and goes to one,** in the same browser tab. The digits `1` to `9` are a
  console's own tabs, so `0` is free in all seven. A phone's key bar has a button for it.
- **The links are one environment variable, `OPS_OS_LINKS`,** with the same value for every piece on a host. A link can be a
  bare port, which the browser takes on the host it already has open, so one value works by every name the host has.
- **Consoles don't ask Conn for the list.** The key works while Conn is down, which is when a person goes looking, and no
  piece depends on Conn or holds its token.

## What it costs

- A piece that moves is a change to the variable for every piece that has it.
- The list outside Conn says where the pieces are, not how they are.
- A bare port keeps the page's `http` or `https`. Pieces behind a proxy need full addresses.
