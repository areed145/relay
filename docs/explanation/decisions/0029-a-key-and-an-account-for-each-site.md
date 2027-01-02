# 29. Each site links in with its own key, to its own account

Accepted December 2026. Issue: [#690](https://github.com/areed145/relay/issues/690).

## Context

Every site linked in to the hub with one password, and whoever had it could speak for any site. One site's password couldn't be changed without changing them all.

## Decision

- **Each site's link has a key of its own (an NKEY).** The site keeps the secret half. The hub has the public half in its settings and checks it itself, so nothing
  else has to be running.
- **Each link is in a NATS account of its own at the hub.** The houses' account takes from it only what is for that site, and gives it only what that site needs.
- **The key itself has limits too** ([#717](https://github.com/areed145/relay/issues/717)). The hub passes what one link in an account says on to the others in it. So a copy of a key could
  otherwise listen to its own site, and delete what that site stores.
- **The hub copies each site on subjects of its own**, `$JS.S.<site>`, whatever its link signs in with.
- **Relay checks where a stored message came from**, since NATS doesn't: it takes one only from the site that it names.
- **The hub needs NATS 2.14.10 or later.** Older ones leave part of a link's limits to the machine at the other end. A site can keep an older one.
- **A house changes when somebody changes its env file**, and not by pulling a newer Relay.

## Consequences

- A key is replaced or revoked at the hub and at its own site, and at no other.
- A new site is a copy of one account, and of its lines in the houses' account.
- What the hub decided about a site's alarms (`topology.from_hub`) doesn't cross such a link.
- The site doesn't check the hub beyond its address. A link between neighbors has the same gap ([#88](https://github.com/areed145/relay/issues/88)): it carries pages only.
- The simulators' link stays in the houses' account with a password, limited to its own sites.

## Alternatives

- **Limits on a user in the houses' account.** It is less to write, but the site shares the hub's own subjects with every other site, and each has to be ruled out by name.
- **Signed credentials (JWT) from an operator key.** Then a key can be revoked without touching the hub's settings, but there is one more secret to keep, and it is more than a few
  sites need.
- **Certificates.** They need an authority and renewal. Tailscale already encrypts the link and vouches for the machine.
