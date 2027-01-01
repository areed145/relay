# What each piece changes

The [architecture](../ops-os.md) after the [lessons](lessons.md), piece by piece: what each one keeps, what it
adds, and the issues that carry the change. The release number says when it's needed (see the
[plan](plan.md#releases)), and **Built** that it is merged. Every piece also closes its gaps in the conventions report (`tools/check_conventions.py`)
and takes the shared developer kit.

## Lattice: knowledge

**Keeps:** identity, matching with a review queue, relationships, containment trees, history. It stays the owner of
nouns, not of live state.

| Change | Why | Release | Issue |
|---|---|---|---|
| Publish mint, merge, split and retire events on Relay | Every piece hears identity changes | Built | [#9](https://github.com/areed145/relay/issues/9) |
| Load Home Assistant's area, device and entity registry | Start from the model the site already has | Built | [#46](https://github.com/areed145/relay/issues/46) |
| Hold each asset's tag map, so Sigint reads its hierarchy from Lattice | Which tag belongs to which entity is identity | Built | [#78](https://github.com/areed145/relay/issues/78) |
| Interfaces in ontologies (`lockable`, `pump`) that name signals and verbs | Foundry's interfaces: one shape, many kinds | Built | [#76](https://github.com/areed145/relay/issues/76) |
| An MCP server | Seer and other agents look entities up | 2 | [#26](https://github.com/areed145/relay/issues/26) |
| Become a standard piece: service class, `/api/`, health routes, outbox | 42 conventions gaps, the most of any piece | 2 | [#83](https://github.com/areed145/relay/issues/83) |
| Positions and installed equipment, with history; an ISA-95 and ISO 14224 pack | Cognite's core model and how plants keep assets | Built | [#77](https://github.com/areed145/relay/issues/77) |
| Accept document links proposed by Seer in the review queue | Cognite's diagram annotations | 3 | [#82](https://github.com/areed145/relay/issues/82) |
| Matches with a measured confidence; what is missing about a thing | Records from many systems | 6 | [#509](https://github.com/areed145/relay/issues/509) |

## Relay: sense

**Keeps:** the envelope, subjects, schemas, sites, store-and-forward, bridges. It stays domain-free.

| Change | Why | Release | Issue |
|---|---|---|---|
| Run at both houses | Everything else talks through it | 1 | [#8](https://github.com/areed145/relay/issues/8) |
| Source liveness and data quality; NTP and source time | Sparkplug and OPC UA: never treat stale as fresh | Built | [#44](https://github.com/areed145/relay/issues/44) |
| A last-value view of state, as components with provenance and expiry | "What is it now", and nothing stale that looks current | Built | [#45](https://github.com/areed145/relay/issues/45), [#87](https://github.com/areed145/relay/issues/87) |
| A mesh: site-to-site links, no single hub, priority under low bandwidth | Anduril's Lattice Mesh | 2 | [#88](https://github.com/areed145/relay/issues/88) |
| Serve kind schemas | Consumers find producers' shapes | Built | [#11](https://github.com/areed145/relay/issues/11) |
| Version rules | An old shape keeps working for a known time | 2 | [#14](https://github.com/areed145/relay/issues/14) |
| A notify bridge (Home Assistant's phone app, ntfy, Teams, email or a webhook) for pages and status updates | Getting a person's attention | Built | [#62](https://github.com/areed145/relay/issues/62), [#36](https://github.com/areed145/relay/issues/36) |
| Readings into the home historian | Sigint reads history at home | Built | [#38](https://github.com/areed145/relay/issues/38) |
| A simulation site that replays history and injected faults | Drills, and the stack test | Built | [#63](https://github.com/areed145/relay/issues/63) |
| Conventions: typed verbs, agent identities | One rule for every piece | 2, 3 | [#75](https://github.com/areed145/relay/issues/75), [#80](https://github.com/areed145/relay/issues/80) |
| Messages in plain words, from mail, chat and radio | Most field work starts as a sentence | 6 | [#526](https://github.com/areed145/relay/issues/526) |

## Sigint: understand

**Keeps:** detection, forecasts, alarm logic and the ISA-18.2 and EEMUA 191 measures, labels. It still decides
nothing about what anyone does.

| Change | Why | Release | Issue |
|---|---|---|---|
| Publish alerts on Relay with Lattice ids and correlation | The loop has nothing to carry until it does | Built | [#10](https://github.com/areed145/relay/issues/10), [#12](https://github.com/areed145/relay/issues/12) |
| Read the hierarchy and tag map from Lattice | One model of what exists | Built | [#78](https://github.com/areed145/relay/issues/78) |
| An alarm record per alarm: cause, consequence, response, time to respond, priority | Every alarm demands a response | Built | [#47](https://github.com/areed145/relay/issues/47) |
| Mode-aware alarms, suppressed by design and recorded | The biggest single cut to nuisance alarms | Built | [#48](https://github.com/areed145/relay/issues/48) |
| Alarm rules: a few conditions on several things, joined by and, or and not | Most real problems show in more than one value | Built | [#197](https://github.com/areed145/relay/issues/197) |
| Try an alarm on past data before turning it on | A noisy alarm is caught before it pages someone | Built | [#198](https://github.com/areed145/relay/issues/198) |
| Add or change one alarm without resending the site's setup | A person changes one alarm, not a site | Built | [#199](https://github.com/areed145/relay/issues/199) |
| Take triage labels from Dispatch (declined is false, merged is consequential) | Every case teaches the alarm | Built | [#84](https://github.com/areed145/relay/issues/84) |
| Mark knock-on alarms with the alert that caused them, from Lattice's `impact` relations | One failure is one cause | Built | [#98](https://github.com/areed145/relay/issues/98) |
| Lead forecasts with time to threshold | Projection is the product | Built | [#47](https://github.com/areed145/relay/issues/47) |
| Become a standard piece: service class, `/api/`, MCP tools, health routes | 44 conventions gaps | 2 | [#83](https://github.com/areed145/relay/issues/83) |
| Fuzer's detectors, scored | [Replacing Fuzer](fuzer.md) | 6 | [#515](https://github.com/areed145/relay/issues/515) |
| Watch what a method of Seer's works out | One place that alarms ([decision 25](../explanation/decisions/0025-seer-holds-the-methods.md)) | 6 | [#600](https://github.com/areed145/relay/issues/600) |

## Dispatch: decide, and act through people

**Keeps:** cases, tasks, queues, claims, hand-offs, SLAs, escalation, triggers, process types, the outbox. Most of
the new work lands here, because most of an operations center's work is deciding and coordinating.

| Change | Why | Release | Issue |
|---|---|---|---|
| The alert-to-case flow at home | The first real cases | Built | [#15](https://github.com/areed145/relay/issues/15) |
| Triage: accept, decline, merge | incident.io: commit only to real problems | Built | [#84](https://github.com/areed145/relay/issues/84) |
| Case lifecycle: statuses apart from severity, timestamps, a post-incident flow | incident.io's lifecycle | 2 | [#85](https://github.com/areed145/relay/issues/85) |
| Impact from Lattice relationships, and grouping by shared upstream cause | ServiceNow's service map | Built | [#72](https://github.com/areed145/relay/issues/72) |
| On call and shifts; handover; handoffs on acceptance | Who is on watch, and what they were told | Built | [#49](https://github.com/areed145/relay/issues/49), [#50](https://github.com/areed145/relay/issues/50), [#51](https://github.com/areed145/relay/issues/51) |
| Add or change one rule for who hears about an alarm, without resending the site's setup | The alarm designer saves it here | Built | [#199](https://github.com/areed145/relay/issues/199) |
| Decision records | What was decided, and why | Built | [#52](https://github.com/areed145/relay/issues/52) |
| Playbooks; DMN decision tables | Decisions made ahead | 2 | [#53](https://github.com/areed145/relay/issues/53), [#73](https://github.com/areed145/relay/issues/73) |
| Who is out at a place, checking in, and who is where a case is | Somebody who went quiet is looked for | Built | [#577](https://github.com/areed145/relay/issues/577) |
| An alarm still on opens a case again after a person closes its case | A closed case never hides an alarm | Built | [Dispatch 153](https://github.com/areed145/dispatch/issues/153) |
| Acknowledge and shelve with expiry; deferred defects | Hidden alarms can't become normal | Built | [#54](https://github.com/areed145/relay/issues/54), [#68](https://github.com/areed145/relay/issues/68) |
| Incident roles and severity; status updates to those affected | The incident lead coordinates; people stop asking | 2 | [#55](https://github.com/areed145/relay/issues/55), [#86](https://github.com/areed145/relay/issues/86) |
| One task status vocabulary shared with Helm; capability catalogs for routing | Anduril's Tasks API | 2 | [#90](https://github.com/areed145/relay/issues/90) |
| Intent on playbooks and cases; critical information requirements; a battle rhythm of briefs | Mission command | 2 | [#91](https://github.com/areed145/relay/issues/91), [#92](https://github.com/areed145/relay/issues/92), [#93](https://github.com/areed145/relay/issues/93) |
| After-action reviews | Learn on purpose | 3 | [#59](https://github.com/areed145/relay/issues/59) |
| BPMN; Fuzer's processes; systems of record | Work at scale | 5, 6 | [#16](https://github.com/areed145/relay/issues/16), [#18](https://github.com/areed145/relay/issues/18), [#39](https://github.com/areed145/relay/issues/39) |
| A plan on the cases, with crews, resources and what each job waits for | [decision 34](../explanation/decisions/0034-dispatch-holds-the-plan.md) | 6 | [#519](https://github.com/areed145/relay/issues/519), [#520](https://github.com/areed145/relay/issues/520), [#521](https://github.com/areed145/relay/issues/521) |
| How each process is doing, and where its work waits | [Replacing Fuzer](fuzer.md#fuzers-workflows-and-jobs) | 6 | [#772](https://github.com/areed145/relay/issues/772) |
| Rounds and routines; work from a date or a record; close-out with a cause; approved changes to other systems | [Replacing Fuzer](fuzer.md) | 6 | [#524](https://github.com/areed145/relay/issues/524), [#516](https://github.com/areed145/relay/issues/516), [#527](https://github.com/areed145/relay/issues/527), [#511](https://github.com/areed145/relay/issues/511) |

## Helm: act on equipment

**Keeps:** refuse by default, policies, limits, interlocks, previews, approvals, the hash-chained audit log, never
retrying on its own.

| Change | Why | Release | Issue |
|---|---|---|---|
| Home Assistant at the lake house | The first real commands | 2 | [#19](https://github.com/areed145/relay/issues/19) |
| Targets from Lattice | A command names the thing, not its address | Built | [#20](https://github.com/areed145/relay/issues/20) |
| An action catalog per interface: typed parameters, preconditions, the effect to confirm | Foundry's action types | Built | [#81](https://github.com/areed145/relay/issues/81) |
| Confirm the effect from Relay's last values | Readback and hearback | Built | [#56](https://github.com/areed145/relay/issues/56) |
| A state interlock; respect manual and local control | Know who has control | 2 | [#21](https://github.com/areed145/relay/issues/21), [#57](https://github.com/areed145/relay/issues/57) |
| Anyone on watch can call a hold | Stopping is cheap, going needs agreement | Built | [#69](https://github.com/areed145/relay/issues/69) |
| Report commands in the shared status vocabulary (acknowledged, executing, done) | One way to follow any work | 2 | [#90](https://github.com/areed145/relay/issues/90) |
| Approvals as Dispatch tasks and in Conn | The decision record stays in Helm | 3 | [#23](https://github.com/areed145/relay/issues/23) |
| The safety line, requests over Relay, OPC UA at work | Before anything writes at work | 5 | [#24](https://github.com/areed145/relay/issues/24), [#22](https://github.com/areed145/relay/issues/22), [#25](https://github.com/areed145/relay/issues/25) |
| Safeguards and permits seen before a command | Protection out of service changes what is safe | 6 | [#522](https://github.com/areed145/relay/issues/522) |

## Seer: advise and learn

**Keeps:** lessons, answers with citations, calculation methods, providers as plug-ins, the tool loop over the pieces' MCP servers. It
never decides and never approves.

| Change | Why | Release | Issue |
|---|---|---|---|
| The tool loop against the real pieces; run at home | Never yet run on a real case | 2 | [#27](https://github.com/areed145/relay/issues/27), [#31](https://github.com/areed145/relay/issues/31) |
| Start investigating when a case opens, with validated and invalidated hypotheses | incident.io's AI SRE | 2 | [#67](https://github.com/areed145/relay/issues/67) |
| Glass-box answers: evidence, confidence, the rule used | Advice labeled as advice | 2 | [#58](https://github.com/areed145/relay/issues/58) |
| Proposed typed actions, staged for review in Conn, with a reasoning log | AIP Logic proposals | 2 | [#79](https://github.com/areed145/relay/issues/79) |
| Its own identity and scope | Agents inherit scope, never widen it | 2 | [#80](https://github.com/areed145/relay/issues/80) |
| Lessons from closed cases; reviews; document readers and links; evals | Learn by retrieval | 3 | [#28](https://github.com/areed145/relay/issues/28), [#59](https://github.com/areed145/relay/issues/59), [#29](https://github.com/areed145/relay/issues/29), [#82](https://github.com/areed145/relay/issues/82), [#30](https://github.com/areed145/relay/issues/30) |
| Recall lessons by entity and relationship, not only words | A lesson about a trip isn't about a valve | Built | [#104](https://github.com/areed145/relay/issues/104) |
| Track acceptance per decision type, so autonomy is earned | Aera and Anduril: autonomy per decision | 3 | [#74](https://github.com/areed145/relay/issues/74) |
| Methods: tested calculations that a model may pick and never does itself; production, reliability and integrity through a pack | [decision 25](../explanation/decisions/0025-seer-holds-the-methods.md) | 6 | [#514](https://github.com/areed145/relay/issues/514), [#517](https://github.com/areed145/relay/issues/517), [#518](https://github.com/areed145/relay/issues/518), [#601](https://github.com/areed145/relay/issues/601) |
| What is known about a thing, drafted by Seer and accepted by a person: built for each thing, a page for a kind of thing is left | A lesson is one event; this is what they add up to | 6 | [#599](https://github.com/areed145/relay/issues/599) |
| Skills with scores; options side by side (built for the decision on a case, a changed plan is left) | [decision 35](../explanation/decisions/0035-seer-holds-the-skills.md) | 6 | [#533](https://github.com/areed145/relay/issues/533), [#525](https://github.com/areed145/relay/issues/525) |

## Dossier: what documents say

**Keeps:** every fact with its place, nothing decided, sources only read. Lattice has a copy of a thing's key facts, such as its maker. New, by [decision 24](../explanation/decisions/0024-the-eighth-piece-dossier.md);
[Replacing Fuzer](fuzer.md#dossier) has where it stops.

| Change | Why | Release | Issue |
|---|---|---|---|
| Drawings, procedures and tables read into facts, matched with Lattice | What several pieces read had no owner | Built | [#587](https://github.com/areed145/relay/issues/587) |
| GeoJSON and shapefiles | A map of the real place | Built | [#586](https://github.com/areed145/relay/issues/586) |
| What documents say, on a case and a thing | A procedure helps only where the work is | 6 | [#589](https://github.com/areed145/relay/issues/589) |
| Loads on a schedule with quality checks, and packs for known systems | SAP and Maximo, not only a table | 6 | [#508](https://github.com/areed145/relay/issues/508) |
| Its own sign-in, by project | Real documents aren't for everybody | 6 | [#593](https://github.com/areed145/relay/issues/593) |
| Scans, with a model and a limit in money | Old drawings are pictures | 6 | [#592](https://github.com/areed145/relay/issues/592) |

## Conn: the person's window

**Keeps:** no data of its own, a panel per question, actions as an allowlist of owners' verbs, a missing neighbor
empties only its panels.

| Change | Why | Release | Issue |
|---|---|---|---|
| Phone first at home, opened from a page | At home the console is a phone | Built | [#61](https://github.com/areed145/relay/issues/61), [#34](https://github.com/areed145/relay/issues/34) |
| The entity view: one entity assembled from every owner, with its case timeline | The federated ontology, seen whole | 2 | [#32](https://github.com/areed145/relay/issues/32) |
| Screens for the abnormal: ISA-101, quality overlays, an overview by Endsley's levels | Situation awareness | 2 | [#60](https://github.com/areed145/relay/issues/60) |
| An alarm designer: what to watch, what it means, who hears about it, tried on the past week | Nobody in a control room edits config files | Built | [#200](https://github.com/areed145/relay/issues/200) |
| A proposals list, beside shelve, defer, handover, triage and hold (built) | The owners' typed verbs, one tap away | 2, 3 | [#79](https://github.com/areed145/relay/issues/79), [#75](https://github.com/areed145/relay/issues/75) |
| The loop's measures | Learn on purpose | Built | [#64](https://github.com/areed145/relay/issues/64) |
| Forms | Complete tasks and request commands | Built | [#33](https://github.com/areed145/relay/issues/33) |
| Sign-in (Conn's part is built) | Do both as yourself | 2 | [#35](https://github.com/areed145/relay/issues/35) |
| Field jobs offline; grouped trends; maps; measures across sites; signed reports | [Replacing Fuzer](fuzer.md) | 6 | [#523](https://github.com/areed145/relay/issues/523), [#530](https://github.com/areed145/relay/issues/530), [#531](https://github.com/areed145/relay/issues/531), [#528](https://github.com/areed145/relay/issues/528), [#529](https://github.com/areed145/relay/issues/529) |


## Everyone

- **Conventions and the developer kit.** Close each repo's gaps in the conventions report; Lattice and Sigint have
  the most ([#83](https://github.com/areed145/relay/issues/83)).
- **Correlation.** Copy it from the alert to the case, its tasks, Seer's answers and Helm's commands ([#12](https://github.com/areed145/relay/issues/12)).
- **Every site runs the loop disconnected** and syncs after ([#89](https://github.com/areed145/relay/issues/89)).
- **The stack test.** One compose file and the alert flow end to end, on the simulation site ([#13](https://github.com/areed145/relay/issues/13), [#63](https://github.com/areed145/relay/issues/63)).
- **Sign-in, for people and agents** ([#35](https://github.com/areed145/relay/issues/35), [#80](https://github.com/areed145/relay/issues/80)), and **watching Ops OS itself** ([#37](https://github.com/areed145/relay/issues/37)).
