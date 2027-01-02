# Ops OS gaps

What the design doesn't cover yet. Each one is either a seam between pieces or a job no piece owns. Gaps 12 to 22 come
from [what proven operations centers do](lessons.md), 23 to 28 from
[checking the concepts against an oilfield](oilfield.md), 29 to 33 from [three projects on one node](projects.md), 34 to 41 from
[replacing Fuzer](fuzer.md), 42 to 44 from planning [an offshore field](projects.md#then-an-offshore-field), and 45 from assigning work to people. The numbers stay when a gap closes, because issues point at them.
What is built is not always installed: see [Where each piece stands](roadmap.md#where-each-piece-stands).

## Open

**Between pieces**

- **5. Sign-in isn't shared everywhere.** ([#35](https://github.com/areed145/relay/issues/35)) Conn, Helm, Dispatch, Sigint and Relay can check who is asking with one
  sign-in provider. It is on in Conn and Helm at the lake. [One sign-in at the front door](../explanation/decisions/0042-one-sign-in-at-the-front-door.md) is how every page gets it.
  Seer, Lattice, Dossier and Badge still take only a shared token, NATS uses passwords, and Dispatch
  pages people by its config.
- **6. No version rules between pieces.** ([#14](https://github.com/areed145/relay/issues/14)) Relay serves every version of a schema, but nothing says which
  versions each piece accepts, or how long an old one keeps working.

**Jobs no piece owns**

- **7. Getting a person's attention.** Built: Dispatch pages whoever is on call, and Relay delivers it to the browser or through
  ntfy, Teams, email, Home Assistant or a webhook, with a fallback when one fails
  ([decision 10](../explanation/decisions/0010-a-person-has-several-channels.md)). Still open: texts and voice calls,
  which need a paid provider ([#205](https://github.com/areed145/relay/issues/205)), and status updates to others ([#86](https://github.com/areed145/relay/issues/86)).
- **8. Watching Ops OS itself.** Built for a piece that stops: a case opens, and Relay pages by itself when Dispatch or NATS is what
  stopped ([decision 15](../explanation/decisions/0015-who-says-a-piece-stopped.md)). If the whole hub stops, only another site
  can say so: Hewie's Relay can watch the lake, but that isn't on yet ([#647](https://github.com/areed145/relay/issues/647)). A piece that runs but falls
  behind raises nothing yet ([#293](https://github.com/areed145/relay/issues/293)).
- **10. Systems of record.** ([#39](https://github.com/areed145/relay/issues/39)) Raising SAP notifications and shift logs is planned as a Dispatch step through a
  connector, but no connector exists.

**What proven operations centers have that Ops OS doesn't**

- **13. Changing the operating mode.** Sigint's alarms follow the mode that Relay reads from the control layer
  ([#48](https://github.com/areed145/relay/issues/48), [decision 13](../explanation/decisions/0013-the-mode-is-a-reading.md)), where a site's setup names one. The lake's doesn't yet. Changing it from Conn, through Helm, isn't
  built ([#249](https://github.com/areed145/relay/issues/249)).
- **15. Decisions made ahead, cited.** Dispatch keeps what a person decided, why and on what evidence, and an alarm can
  start steps agreed ahead of time. Seer doesn't cite those steps yet ([#53](https://github.com/areed145/relay/issues/53)), and there are no decision tables
  ([#73](https://github.com/areed145/relay/issues/73)).
- **16. Manual control isn't respected.** ([#57](https://github.com/areed145/relay/issues/57)) Helm confirms that a command took effect ([#56](https://github.com/areed145/relay/issues/56)), and anyone can put one on
  hold ([#69](https://github.com/areed145/relay/issues/69)). It doesn't know when a person has just switched the same thing by hand.
- **18. Verbs aren't typed, and no screen shows one thing whole.** ([#75](https://github.com/areed145/relay/issues/75) and [#32](https://github.com/areed145/relay/issues/32)) Nothing
  declares the pieces' operations as typed verbs. An ontology names each interface's verbs, and Helm's action catalog says what each takes, but only for equipment. Conn's page for a thing has its last value and what Helm
  lets a person ask of it, not its cases, alerts and lessons.
- **19. Agents' scopes.** ([#80](https://github.com/areed145/relay/issues/80) and [#79](https://github.com/areed145/relay/issues/79)) Seer can have a token of its own in Lattice, Sigint,
  Dispatch and Helm. In Helm it never approves. In Sigint it saves only drafts. In Dispatch it works its own
  steps, and can only draft a change to how cases are worked. Relay can't tell agents apart yet, and a change to equipment that Seer proposes has no list to wait in.
- **20. Nothing holds a case open until its review is done.** ([#85](https://github.com/areed145/relay/issues/85) and [#59](https://github.com/areed145/relay/issues/59)) A case can be declined or merged, and
  Sigint learns from it ([#84](https://github.com/areed145/relay/issues/84)). A big case asks what was learned
  after it closes, but nothing holds it open meanwhile, and no model drafts it.
- **21. One hub, and pieces that assume a link.** ([#88](https://github.com/areed145/relay/issues/88) and [#89](https://github.com/areed145/relay/issues/89)) Relay buffers through a link drop, but without the hub
  sites can only send [a neighbor's pages](../how-to/install-a-site.md#neighbors), and Helm and Conn assume they can reach theirs. A site with its own Dispatch works alone
  ([decision 17](../explanation/decisions/0017-a-site-owns-its-cases.md)).
- **22. Work has no shared status words.** ([#90](https://github.com/areed145/relay/issues/90)) A person's task and a machine's command report progress
  differently.

**What an oilfield has that a house doesn't**

- **23. One site's rules can decide for another.** Closed ([#342](https://github.com/areed145/relay/issues/342)): what a site's setup adds in Helm is for that site only.
- **24. An alarm can't go to whoever has that place.** Closed ([#343](https://github.com/areed145/relay/issues/343)): `areas` on a trigger in Dispatch.
- **25. A mode is a whole site's.** Closed ([#344](https://github.com/areed145/relay/issues/344)): `things` under a site's `modes` in Relay, and Sigint goes by the nearest one.
- **26. A hold isn't enough for work on equipment.** Closed ([#345](https://github.com/areed145/relay/issues/345)): a hold for work covers the parts, and someone else can only override it.
- **27. A field's own control system.** ([#377](https://github.com/areed145/relay/issues/377) and [#412](https://github.com/areed145/relay/issues/412)) Relay reads it over OPC UA ([#346](https://github.com/areed145/relay/issues/346)), not yet over Sparkplug B. Its alarms are Sigint's to mark ([#347](https://github.com/areed145/relay/issues/347)), as far as they are tags.
- **28. Nothing says how much is at stake.** Closed ([#350](https://github.com/areed145/relay/issues/350)): `loss` in an alarm record, and Conn lists the case that is losing the most first.

**What several projects on one node need**

From running a house, an oilfield and an airport on one set of pieces ([Three projects, one Ops OS](projects.md)).

- **29. One project's alarm reaches another's people.** Closed ([#451](https://github.com/areed145/relay/issues/451), [#453](https://github.com/areed145/relay/issues/453)): one case in its own project, and the page says which site.
- **30. A node knows one namespace.** ([#454](https://github.com/areed145/relay/issues/454)) Dispatch, Helm and Seer now ask Lattice about each project's own ([#452](https://github.com/areed145/relay/issues/452)). Two sites
  still can't both have a role called `on-call`.
- **31. Nothing says that a site isn't real.** Closed ([#455](https://github.com/areed145/relay/issues/455)): a project is marked as an exercise, and its pages, cases and commands say so.
- **32. Everything is counted together.** ([#457](https://github.com/areed145/relay/issues/457)) Every console shows one project at a time ([#456](https://github.com/areed145/relay/issues/456), [#550](https://github.com/areed145/relay/issues/550)). Dispatch's and Helm's measures still add
  them all up.
- **33. No site runs by itself for weeks.** Closed ([#460](https://github.com/areed145/relay/issues/460)): the simulation kit. The oilfield and the airport run at the lake since December 28, 2026.

- **42. What a failure reaches is fixed.** ([#629](https://github.com/areed145/relay/issues/629)) A pad can be lined up to either station, and a concourse fed from
  either side. The relations in Lattice say one of them, whatever is open.
- **43. Starting up again is a row of single commands.** ([#630](https://github.com/areed145/relay/issues/630)) Nothing in Helm holds them in order, or lets one person agree to the whole.
- **44. A place has no level.** ([#631](https://github.com/areed145/relay/issues/631)) Decks, floors and terminal levels are at one spot on the map.

**Who work is given to**

- **45. No piece has a list of people.** ([#723](https://github.com/areed145/relay/issues/723)) Accounts are in Pocket ID, roles and rotas in Dispatch's settings, and nothing
  joins them but a typed name. Somebody removed from one is still paged by the other. A piece for it, Badge, is being built by
  [decision 32](../explanation/decisions/0032-badge-says-who-is-acting.md).

**What Fuzer does that Ops OS can't**

From mapping every capability of Fuzer to a piece ([Replacing Fuzer](fuzer.md)).

- **34. Records and documents from elsewhere have no home.** ([#507](https://github.com/areed145/relay/issues/507), [#508](https://github.com/areed145/relay/issues/508)) Work orders, stock, permits, production volumes and drawings are read by several pieces and
  owned by none. Dossier has a first version for drawings, procedures and tables ([#587](https://github.com/areed145/relay/issues/587)), and runs at the lake for the synthetic sites only. It reads the text on a scan ([#621](https://github.com/areed145/relay/issues/621)) and not the lines of a scanned drawing ([#592](https://github.com/areed145/relay/issues/592)), and Conn shows the limits and map layers it has, but not yet what the documents say about a case's things ([#589](https://github.com/areed145/relay/issues/589)).
- **35. There is no plan of the work ahead.** ([#519](https://github.com/areed145/relay/issues/519), [#520](https://github.com/areed145/relay/issues/520), [#521](https://github.com/areed145/relay/issues/521)) Dispatch knows what is open, not what happens on Thursday, with whom, or what a job still
  waits for. The plan goes in Dispatch ([decision 34](../explanation/decisions/0034-dispatch-holds-the-plan.md)), and isn't built.
- **36. Only what was written down starts by the calendar.** ([#524](https://github.com/areed145/relay/issues/524), [#516](https://github.com/areed145/relay/issues/516)) A *routine* in Dispatch opens a case at a set time ([#784](https://github.com/areed145/relay/issues/784)), a bad reading on
  a round opens one of its own ([#786](https://github.com/areed145/relay/issues/786)), and a report gets one for each day ([#789](https://github.com/areed145/relay/issues/789)). The homes have their two filter changes, and the synthetic gas field
  and airport a daily round each ([#791](https://github.com/areed145/relay/issues/791)). Work that is due so long after it was last done or by running hours, and overdue inspections, still raise
  nothing. No site has a daily report, and none is a page with its figures yet ([#93](https://github.com/areed145/relay/issues/93), [#529](https://github.com/areed145/relay/issues/529)). [Fuzer's workflows and jobs](fuzer.md#fuzers-workflows-and-jobs) has each job and where it goes.
- **37. A field job needs a signal, and takes no photo.** ([#523](https://github.com/areed145/relay/issues/523))
- **38. Domain knowledge has nowhere of its own.** ([#512](https://github.com/areed145/relay/issues/512), [#514](https://github.com/areed145/relay/issues/514), [#533](https://github.com/areed145/relay/issues/533)) Methods, equipment classes, skills and playbooks for an industry would be
  spread over every piece.
- **39. A person can't sign a report, or compare two sites.** ([#529](https://github.com/areed145/relay/issues/529), [#528](https://github.com/areed145/relay/issues/528))
- **40. Few numbers can be worked out, and none by itself.** ([#514](https://github.com/areed145/relay/issues/514), [#600](https://github.com/areed145/relay/issues/600), [#601](https://github.com/areed145/relay/issues/601)) Seer has ten methods and the oil and gas pack seven, against 69 in Fuzer; the homes pack has three and the airport pack two. Somebody has to give one its curve and
  its limit, and nothing alarms on a result.
- **41. What is known stops at single things.** ([#599](https://github.com/areed145/relay/issues/599), [#28](https://github.com/areed145/relay/issues/28)) Seer drafts lessons, and what is known about each thing, and a
  person accepts them. Nothing holds what is true of every thing of a kind, and no real model has drafted either yet.

## Closed

| Gap | What closed it |
|---|---|
| 1. The main flow doesn't run end to end | Lattice and Sigint publish on Relay ([#9](https://github.com/areed145/relay/issues/9), [#10](https://github.com/areed145/relay/issues/10)), and a Sigint alert opens a Dispatch case at the lake house ([#15](https://github.com/areed145/relay/issues/15)) |
| 2. No home for schemas | Relay serves each kind's schema over HTTP ([#11](https://github.com/areed145/relay/issues/11)) |
| 3. No rule for passing `correlation` along | [The rule](../explanation/envelope.md), which Dispatch and Helm follow ([#12](https://github.com/areed145/relay/issues/12)) |
| 4. Nothing runs all seven together | The drills in `relay/drill/` ([#13](https://github.com/areed145/relay/issues/13)), which CI runs |
| 9. No readings in the historian at home | The bridge that writes them to InfluxDB ([#38](https://github.com/areed145/relay/issues/38)) |
| 11. The safety line isn't written down | [Helm's safety line](https://areed145.github.io/helm/explanation/safety/) ([#24](https://github.com/areed145/relay/issues/24)) |
| 12. No one can tell stale data from fresh | Quality on every value, and sources and sites that say when they go quiet ([#44](https://github.com/areed145/relay/issues/44), [#45](https://github.com/areed145/relay/issues/45), [#110](https://github.com/areed145/relay/issues/110)) |
| 14. No one is on watch | Rotas, and handovers that the next person accepts ([#49](https://github.com/areed145/relay/issues/49), [#50](https://github.com/areed145/relay/issues/50), [#51](https://github.com/areed145/relay/issues/51); [decision 7](../explanation/decisions/0007-a-handover-is-an-offer.md)) |
| 17. No one measures the loop | The [alarm philosophy](alarm-philosophy.md), and its measures in Conn beside their targets ([#64](https://github.com/areed145/relay/issues/64)) |

Settled: Dispatch owns an alarm's acknowledged and shelved state, since acknowledging is claiming the work, with Sigint
unchanged ([#54](https://github.com/areed145/relay/issues/54), [Dispatch's
decision 4](https://areed145.github.io/dispatch/explanation/decisions/0004-what-is-set-aside-comes-back/)).

Each piece's own gaps, the ones inside its scope, are on its Project pages:
[Lattice](https://areed145.github.io/lattice/project/gaps/), [Relay](../project/gaps.md),
[Sigint](https://areed145.github.io/sigint/project/gaps/), [Dispatch](https://areed145.github.io/dispatch/project/gaps/),
[Helm](https://areed145.github.io/helm/project/gaps/), [Seer](https://areed145.github.io/seer/project/gaps/),
[Dossier](https://areed145.github.io/dossier/project/gaps/) and [Conn](https://areed145.github.io/conn/project/gaps/).
