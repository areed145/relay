# 32. Dispatch keeps the list of people, and Pocket ID keeps their passkeys

Proposed December 2026. Issue: [#723](https://github.com/areed145/relay/issues/723). Nothing here is built. Builds on
[decision 6](0006-who-is-asking.md).

## Context

Adam asked for identity management for assigning work, if possible by taking in the passkey sign-in that the homelab has. That is
[Pocket ID](https://github.com/pocket-id/pocket-id), which runs at the lake and already signs people in to Conn, and through it to Helm.

So who is *asking* is mostly settled, and sign-in in the other pieces is [#35](https://github.com/areed145/relay/issues/35). Who work can be *given to* is not:

| What | Where it is today | Who changes it |
|---|---|---|
| Account, passkey and groups | Pocket ID | An admin, there |
| Who can be paged, and who is on call | `roles` and `on_call` in Dispatch's file or a site's setup | Whoever edits the file |
| Who may approve | Pocket ID's groups for someone who signed in, else `roles` in Helm's file or a setup | Both |
| How to reach them | Relay, by name | The person, in Conn |
| What they are qualified to do | Nowhere | |

- A new person is added in Pocket ID and again in Dispatch's file.
- Someone removed from Pocket ID stays on the rota and is still paged.
- With sign-in on, a step can be handed to a name nobody has, because Dispatch can't ask who exists
  ([dispatch#192](https://github.com/areed145/dispatch/issues/192)).

## Decision

**Pocket ID becomes a part that Ops OS installs, as NATS is. The list of people is Dispatch's, and the sign-in provider keeps it current.**

| Who | Keeps |
|---|---|
| **Sign-in provider**: Pocket ID, or Microsoft Entra at work | Accounts, passkeys, groups, and whether an account is active |
| **Dispatch** | Everyone work can be given to: name, sign-in id, roles from their groups, rotas, and what they are qualified for |
| **Relay** | How each person is reached, as today |
| **Helm** | Which roles may approve, as today, from the person's own sign-in |
| **Conn** | A People page over all of it. It keeps nothing |

- **The provider sends the list over SCIM**, the standard for this. Pocket ID and Entra both speak it, so one receiver serves home and work. Pocket ID sends
  each person's id, username, name, email and whether they are active, and each group with its members.
- **Dispatch keeps its copy**, so paging works while the provider is down.
- **A person is known by their sign-in id**, so a changed name is still the same person.
- **Someone removed or switched off gets no new work or pages.** Their open steps go back to the queue, and whoever is on call hears of it.
- **A list that would leave nobody to page isn't taken.** Dispatch keeps the last good one and says so.
- **Qualifications are Dispatch's**, each with an end date, because SCIM from Pocket ID doesn't carry them. A step can need one, and then only people who
  have it are offered. A person still chooses.
- **Made-up people come from the site's setup, as today.** The oilfield's and airport's crews never get an account.
- **Without a provider nothing changes.** `roles` in the file still works.

## In steps, each useful alone

1. **The list.** Dispatch takes it over SCIM, refuses a name that isn't on it, and lists the people a step can go to
   ([dispatch#139](https://github.com/areed145/dispatch/issues/139)).
2. **Pocket ID in the install,** with the groups and Conn's client made for it. The lake keeps the one it has.
3. **The People page in Conn:** roles, on call, whether a page reaches them, and open work. Adding someone sends a passkey invitation.
4. **Qualifications,** and steps that need one. Crews and clashes ([#520](https://github.com/areed145/relay/issues/520)) build on this.

## What it costs

- Pocket ID is one more program to keep updated, with a database to back up. The lake already does both.
- **The lake's Pocket ID can't move to another address:** a passkey belongs to the address it was made for, and all of them would stop working.
- Pocket ID sends a change about five minutes after it is made, and at least hourly. At work, provisioning by group needs an Entra P1 or P2 license.
- At the lake, Pocket ID's container may not reach Dispatch's. It needs one firewall rule and a token of its own.
- Invitations from Conn need Pocket ID 3.5.0 or later. Before it, a key that may only invite could put someone in any group. The lake was
  last seen on 3.2.0.
- Somebody removed can still use a sign-in they have for up to an hour, as today. Dispatch can refuse them at once; Helm can't yet.
- Nobody can sign in at home while the internet is down ([conn#168](https://github.com/areed145/conn/issues/168)). This doesn't fix that.

## Alternatives

- **Build passkeys into Ops OS.** One program fewer, but it would be our own security code, with recovery, sessions, key rotation and a sign-in service that
  Cloudflare, Grafana and others can use. Pocket ID is about 55,000 lines of Go without its tests, and its latest release alone fixes several security
  bugs. Work would still use Microsoft.
- **Copy Pocket ID's code in.** Its license (BSD 2-Clause) allows it. Every fix would then be ours to carry over.
- **Pocket ID's groups and nothing else.** Dispatch would know people only once they sign in, so it couldn't page somebody who hasn't, and a group can't say
  that a qualification has run out.
- **A ninth piece for people.** Dispatch would need it to page anyone, so its failure would stop paging. The list is small, and most of it is who does what.
- **People in Lattice.** Lattice says what a thing is. Rotas, roles and qualifications decide who gets work, and paging mustn't wait for Lattice.

## What this rests on

Read in the code of the pieces, the homelab's files, Pocket ID 3.5.0's code and Microsoft's documentation. No SCIM connection has been tried yet, with either provider.
