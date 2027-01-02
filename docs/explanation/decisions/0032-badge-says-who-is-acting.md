# 32. Badge, a piece for who is acting

Accepted January 2027. Issue: [#723](https://github.com/areed145/relay/issues/723). The first two steps are built, and the lake runs Badge for its practice sites. Builds on
[decision 6](0006-who-is-asking.md).

## Context

Adam asked in December for identity management for assigning work, taking in the homelab's passkey sign-in, and in January for it to be a service of its own:
**Badge**, which does user management, with [Pocket ID](https://github.com/pocket-id/pocket-id) for the passkeys. An earlier draft of this page kept the list of people in Dispatch.

Pocket ID already signs people in to Conn at the lake, and through it to Helm. What is missing is everything around it:

| What | Where it is today |
|---|---|
| Account, passkey and groups | Pocket ID |
| Who can be paged, and who is on call | `roles` and `on_call` in Dispatch's file or a site's setup |
| Who may approve | Pocket ID's groups for someone who signed in, else `roles` in Helm's file or a setup |
| How to reach them | Relay, by name |
| Which projects they belong to, and what they are qualified for | Nowhere |
| Agents' and services' tokens | In the settings of each piece they call |

A new person is added twice. Someone removed from Pocket ID is still paged. With sign-in on, a step can be handed to a name nobody has
([dispatch#192](https://github.com/areed145/dispatch/issues/192)).

## Decision

Badge is the ninth piece, and this is its guiding principle:

!!! abstract "The guiding principle"
    **Badge owns who is acting: every person, agent and service, and how each proves it.** **It owns nothing about what they may do, or what
    work they are given.**

If a change helps answer "who is this, is it really them, and who answers for them?", it belongs in Badge. If it decides what somebody may do or what they
should do next, it belongs to the piece that they do it in.

| Badge owns | Stays where it is |
|---|---|
| People: name, sign-in id, whether they are active | **Dispatch**: rotas, who is on call, who gets a step |
| Accounts, passkeys and invitations, through Pocket ID | **Helm**: which roles may approve, and every approval |
| Groups, and which projects someone belongs to | **Relay**: how each person is reached, and the keys that link sites |
| Qualifications, each with an end date | **Every piece**: what each role may do there |
| Agents and services: what each is for, the person who answers for it, and its key | **Conn**: the screens, with one page for people and agents |

- **Pocket ID is a part inside Badge, unchanged,** as NATS is in Relay. People still sign in to Pocket ID itself, and Badge never sees a passkey.
- **A new hub gets Pocket ID with Badge, or uses a sign-in that the site has** ([#871](https://github.com/areed145/relay/issues/871)), as Adam decided on January 2, 2027. The lake goes on using the one it
  had, at its own address, for Ops OS and for the other sites there. Whether those come under Ops OS later is open.
- **Work can use Microsoft Entra in place of Pocket ID.** Accounts are then made there, and Badge only reads them. Both send people and groups over SCIM, the
  standard for it.
- **Badge isn't in the middle of a sign-in or a page.** Pieces go on checking a sign-in with the provider, and each keeps its own copy of the people it
  needs. With Badge stopped, people still sign in, get paged and approve. Only changes to people wait.
- **A person is known by their sign-in id**, so a changed name is still the same person.
- **Someone switched off gets no new work or pages.** Dispatch puts their open steps back in the queue and tells whoever is on call.
- **A list that would leave nobody to page isn't taken.** Dispatch keeps the last good one and says so.
- **Only a person changes who is in Badge.** An agent can't add, change or switch on anyone, itself included.
- **Made-up people are in Badge too,** marked as such: see [below](#made-up-people).
- **Badge is optional.** Without it, `roles` in each file still works.

Changes go out on Relay as `identity.<site>.actor.*`, by the glossary's word for a person, an agent or a service, and pieces read the whole list over HTTP.

### Deciding where something goes

Ask these in order. The first "yes" decides.

1. **Is it about a thing, and not about somebody who acts?** Lattice. It says what exists; Badge says who is acting.
2. **Is it what a role may do in a piece, or a yes to a command?** That piece, and Helm for anything that changes equipment.
3. **Is it who gets work, who is on call, or by when?** Dispatch.
4. **Is it how somebody is reached, or whether a message arrived?** Relay.
5. **Is it what an agent thought, answered or learned?** Seer.
6. **Is it who somebody is, how they prove it, who answers for them, which groups and projects they are in, or what they are qualified for?** **It belongs in Badge.**

A shorter test: *if it stays true of them whatever work they are given, it's Badge's.*

### Agents

People and agents are in one list, and always told apart.

- **An agent has a person who answers for it.** Its entry says what it is for, who that is, which projects it is for, and whether it is switched on. Seer is the first.
- **An agent reaches no further than the person who answers for it.** Badge records the projects, and each piece holds the agent to them. It never approves a command,
  whatever its groups ([decision 6](0006-who-is-asking.md)).
- **When that person is switched off, the agent waits** until somebody else answers for it.
- **Switching an agent off** stops it getting new work at once, and its key once each piece has the change.
- **What it is doing now isn't Badge's.** The page in Conn shows its open steps from Dispatch, its requests from Helm and its answers from Seer beside its entry.


### Made-up people

The synthetic sites at the lake have 18: eight at the airport and ten at the oilfield. Each is written down in up to seven places: the crew file, who takes part, Dispatch's and Helm's parts of the
setup, and the settings of Conn, Dispatch and Helm, which each need their token. In Badge each is one person, sent with the site's setup.

- **The mark is for good.** A made-up person never becomes a real one, or the other way round, and belongs to one exercise and its project.
- **No account and no passkey.** They never reach Pocket ID. They act with a key of their own, as today.
- **Each piece still keeps them apart.** Conn, Dispatch and Helm already refuse them anything real, and go on doing so from the mark in their own copy. A piece that
  doesn't know someone refuses them, because today an unmarked name counts as real.
- **A real person can take part in an exercise,** by name, as the setup's `taking_part` has it. They stay real.
- **Paging isn't fully apart yet:** an exercise's page can still show, silently, on a real phone ([dispatch#171](https://github.com/areed145/dispatch/issues/171)). With the mark,
  Dispatch can check each person and not only the role's name.
- **What they do stays with the simulator:** when they answer, how often they are wrong, and their pretend phones.

### One sign-in for every screen

Adam's goal, January 2027: Conn, Trends and the rest all share one sign-in that Badge manages. Today only Conn has it, and passes it on to Dispatch, Helm and Sigint.

1. **You sign in once,** with a passkey, on Badge's sign-in page. That is Pocket ID, or Entra at work, and it remembers the browser.
2. **Each screen sends you there and straight back.** When the browser is remembered and the screen is one that Badge trusts, no page is shown: you are just in.
3. **Each screen gets its own signed proof of who you are,** checks it itself against the provider's public keys, and reads your groups from it. No screen sees another's
   proof, and none asks Badge, so this works while Badge is stopped.
4. **Conn passes its proof on** to the pieces behind it, as it does now.

- **Badge manages it:** it registers each screen with the provider, marks it as trusted, and says which groups may open it. Nobody sets that up by hand in two places.
- **Switching somebody off ends it everywhere.** They can't sign in again, and a proof they have runs out within the hour.
- **Which screens:** Conn and Trends first, then the pieces' own pages and consoles that still ask for a token: Seer, Lattice, Relay, Dossier and Badge itself.
- **A Trends panel inside Conn** needs no login page when Trends trusts the same provider, as long as both addresses and the sign-in page are under one domain, such as
  `kk6gpv.net`. That is read from Pocket ID's code, which goes straight back without drawing a page, and its cookies' rules. It hasn't been tried. If the
  sign-in has run out, its page refuses to be drawn inside another, so the panel has to offer a link.
- **Signing in doesn't say who may see which readings.** That is [settled apart](#beside-the-other-two-bundles).
- **At home without the internet** nobody can sign in to what asks for it. Trends keeps its way in at home without one.

## Beside the other two bundles

Both are proposals too.

- **Relay as the network** ([#677](https://github.com/areed145/relay/issues/677)). Relay connects the pieces and Badge says who is calling. Sign-in stays out of Relay,
  and permissions stay with each piece. Opening MCP through the front door waits until each piece checks who calls. Badge's identities for agents
  ([#80](https://github.com/areed145/relay/issues/80)) would make that one list, not a token list in every piece.
- **Conn and Grafana as one site** ([#720](https://github.com/areed145/relay/issues/720)). Grafana takes Conn's sign-in
  ([#729](https://github.com/areed145/relay/issues/729)), which needs nothing from Badge. Its direct address at home stays open without the internet.
- **Who sees what in Grafana isn't solved by signing in.** Badge can say which projects someone belongs to. Whoever holds the readings has to refuse the rest: Sigint can,
  and a dashboard that reads the database directly can't. So other people get only dashboards that read through Sigint, until that is settled.

## In steps, each useful alone

1. **One list, first for the airport's crew.** Badge takes those eight from the site's setup and Dispatch keeps a copy, for that site only. The weekly exercises try it, and no real
   person, sign-in or Pocket ID is touched. The oilfield's ten follow.
2. **Real people.** Badge takes people and groups from Pocket ID. A wrong name is refused, and someone removed is no longer paged. Sign-in doesn't change, and Pocket ID
   stays where it runs.
3. **One sign-in for every screen,** managed by Badge: [above](#one-sign-in-for-every-screen). It comes after real people, because Badge has to know them before it
   can say who gets in where. Trends doesn't have to wait for it: it can use the Pocket ID there is now ([#729](https://github.com/areed145/relay/issues/729)).
4. **One page in Conn for people and agents:** add someone, send a passkey invitation, set groups, switch off. It shows who is on call and whether a page reaches
   them. Agents are on it from the start, with who answers for each and what it is doing.
5. **Projects and qualifications.** Helm reads the same people, and a step can need a qualification.
6. **One key each for agents, services and made-up people,** in place of a token in every settings file. Until then, switching an agent off in Badge stops its new work and
   not its tokens.

## What it costs

- One more piece to build, run, back up and keep to the conventions. At the lake today it would serve one real person and 18 made-up ones.
- The pieces' copies can be minutes old. Pocket ID sends a change after about five minutes, and at least hourly.
- **The lake's Pocket ID can't change its address:** a passkey belongs to the address it was made for. It can stay in its container while Badge runs beside the
  other pieces, with one firewall rule between them.
- Badge's key to Pocket ID can make accounts, so it is among the most sensitive secrets there is. Steps 1 and 2 don't need it, because Pocket ID calls Badge.
- Invitations need Pocket ID 3.5.0 or later. Before it, a key that may only invite could put someone in any group. The lake was last seen on 3.2.0.
- Somebody switched off can still use a sign-in they have for up to an hour. Dispatch can refuse them at once from step 2, Helm from step 5.
- Nobody can sign in to Conn at home while the internet is down ([conn#168](https://github.com/areed145/conn/issues/168)). This doesn't fix that.

## Alternatives

- **The list in Dispatch,** as the earlier draft had it. Less to run, and enough for assigning work. But projects, qualifications and agents matter to Helm, Conn and Seer
  too, and Dispatch would become the owner of accounts.
- **Passkeys of our own.** Our own security code to keep, and Cloudflare Access signs in through Pocket ID today, so ours would have to serve it too. Pocket ID is about 55,000
  lines of Go without its tests.
- **Badge signs people in and hands out its own tokens.** Then nobody could approve or open Conn while Badge was down, and every piece would have to trust it.
- **Badge says what each role may do.** One place to look, but Helm's approvals would then rest on another piece.
- **People in Lattice.** Lattice says what a thing is, and has no accounts. A person can still be an entity there, pointing at the same id.

## What this rests on

Read in the code of the pieces, the homelab's files, Pocket ID 3.5.0's code and Microsoft's documentation. No connection between Pocket ID and a piece of ours has been tried over SCIM.
