# 42. One sign-in at the front door, and each piece checks it again

Accepted January 2027. Issue: [#35](https://github.com/areed145/relay/issues/35).

## Context

Each piece has a page of its own, and each asked for a shared token, or for nothing. Only Conn had people sign in with a passkey. Adam wants all of Ops OS behind the same
sign-in, with the people that Badge has, and each piece at a name of its own, such as `relay.example.net`.

## Decision

- **A name for each piece, and one front door.** It is Relay's gateway, a standard Caddy ([decision 27](0027-events-on-nats-requests-over-http.md)).
- **Badge signs people in there,** with the site's provider: the Pocket ID that comes with it, or one the site has already. `badge door` is a program of its own, without
  Badge's list or its store, so the sign-in goes on while Badge is stopped. It alone has the provider's secret.
- **There is one client at the provider, for Ops OS,** with one address to come back to for each name.
- **The person's own token goes on to the piece, and the piece checks it itself** and says what they may do, by the roles their groups have there. Somebody who gets past the
  door has gained nothing. This is [decision 6](0006-who-is-asking.md), which doesn't change.
- **Each name has a cookie of its own.** One cookie for the whole address would also go to every other site under it. The price is a pass through the provider at each name,
  which asks for no passkey while it still knows the person.
- **Programs don't sign in.** A request to `/api/` that brings a token goes straight to the piece. So a piece whose API answers anybody gets no sign-in at the door, and no
  name on the internet, until it asks who is calling. Relay is the first, and the others follow one at a time.
- **Pieces on one machine go on calling each other directly.** Alerts, pages and the work between pieces never wait for the door, the gateway or the provider.

## Consequences

- A site without names of its own has what it had: Conn's sign-in, and each piece's port with its token. That port is also the way in when the door is down.
- A new name takes two lines from a person: one where the names are kept, and an address to come back to at the provider.
- Signing out at one name signs out of that one.
- Conn keeps its own sign-in for now. It can move behind the door once the others are.

## Alternatives

- **Every page at Conn's address, such as `/relay/`.** There would be one name and one address to come back to, and it was partly built. Then every page is down when Conn is, and every piece
  has to work at two addresses.
- **Each piece signs people in itself.** Every piece would have the client's secret and the same pages to keep right.
- **oauth2-proxy at the door.** It is widely used, and does this. It is one more program to follow, with several critical fixes in 2026 alone, and Conn already had the
  same sign-in, tried every day at the lake. Badge's door is that code, and a site that prefers another can put it there: the gateway asks it one question.
