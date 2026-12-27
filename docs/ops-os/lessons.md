# Lessons from proven operations centers

Ops OS is a decision system that sits above a control layer. Process plants, mission control, air traffic control,
airline operations and incident response all run the same loop: **sense, understand, decide, act, learn**. They
differ in vocabulary, not in shape, which is why one Ops OS can serve a house, an oil and gas operations center, a
mission control room or a tower. This page says what Ops OS takes from them; the
[plan](plan.md), [roadmap](roadmap.md) and [gaps](gaps.md) carry it into the work.

## The loop

```mermaid
flowchart LR
  S["Sense<br/>Relay"] --> U["Understand<br/>Sigint"] --> D["Decide<br/>Dispatch and a person<br/>Seer advises"] --> A["Act<br/>Helm, or a Dispatch task"] --> L["Learn<br/>Seer lessons, Sigint labels,<br/>Dispatch reviews"]
  L -- lessons, tuned alarms, playbooks --> S
  K[("Knowledge<br/>Lattice")] -.- S & U & D & A & L
  C["Conn: the person's window on every stage"] -.- S & U & D & A & L
```

The backbone is **MAPE-K** (monitor, analyze, plan, execute over shared knowledge, from autonomic computing), with a
person in the decide step and learn made explicit. Three frameworks fill in the human parts MAPE-K leaves out:

| Stage | Owner | Framework | What it adds |
|---|---|---|---|
| Sense | Relay | Sparkplug, OPC UA data quality | Source liveness, quality on every value, source time versus received time |
| Understand | Sigint | Endsley's situation awareness | Three levels to serve: what is happening, what it means, what happens next |
| Decide | Dispatch and a person; Seer advises | Rasmussen's decision ladder, Klein's recognition-primed decisions | Experts shortcut from "I recognize this" to a known procedure; flight rules and playbooks write the shortcut down |
| Act | Helm for equipment, Dispatch tasks for people | ISA-18.2, ATC readback | Every action has an owner, a deadline and a confirmation |
| Learn | Seer, with Sigint and Dispatch | ISA-18.2 monitoring and assessment, blameless reviews | Measure the loop itself and change it through a controlled change |
| Knowledge | Lattice | ISA-95 equipment hierarchy | One model of what exists, read by every stage |

Conn is not a stage. It is the person's window onto every stage, designed around situation awareness rather than
around the pieces.

## The ten things to adopt

1. **Stay above the control layer.** Plants keep reflexes and safety in the DCS, PLCs and safety systems (ISA-95
   levels 0 to 2). At home, Home Assistant is that layer. Losing Ops OS loses help, never safety.
2. **Every alarm demands a response** (ISA-18.2). Priority comes from consequence and time to respond, each alarm is
   rationalized, and floods, chatter and standing alarms are measured. The [alarm philosophy](alarm-philosophy.md) says how.
3. **Know when data can't be trusted.** Every value is good, uncertain or bad, and a source that goes quiet says so.
4. **Make the operating mode explicit:** home, away, asleep; startup, normal, shutdown; launch, cruise, docking.
5. **Exactly one owner, and handoffs that need acceptance,** as in air traffic control.
6. **Make decisions ahead of time.** NASA's flight rules and playbooks; record the decisions that weren't pre-made.
7. **Advice is labeled as advice.** Back rooms recommend and the flight director decides; Seer advises and a person
   or a written rule decides.
8. **Close the loop on every action.** A command is done when the world shows it took, not when it was sent.
9. **Shift handover and on-call are core work.** Failed handover contributed to Piper Alpha.
10. **Learn on purpose:** reviews, alarm performance, simulations and drills.

## What each source teaches

| Source | Lesson for Ops OS |
|---|---|
| Home Assistant | It is the control layer at home: keep its integrations and local automations, import its area, device and entity registry into Lattice, and use its phone app as the pager. |
| ISA-18.2 and EEMUA 191 | An alarm needs a response and a time to respond; about one alarm per 10 minutes per operator; shelving expires; suppress by design per mode. Sigint already computes the KPIs. |
| ISA-101 | Gray screens, color only for the abnormal, values against their normal range, an overview before detail. |
| ISA-95 | Supervision runs in minutes to days above control in seconds; one equipment hierarchy. |
| SCADA platforms and Sparkplug | Quality on every value, overlays for bad data, birth and death messages for sources, one namespace. |
| UK HSE on shift handover | Prepared, two-way, written and accepted. |
| Mission control | One decider, back rooms that recommend, flight rules, go and no-go polls, positions rather than people, constant simulation. |
| Air traffic control | One owner per aircraft, handoffs on acceptance, readback, predictive alerts, decision support that stays advisory. |
| Airline operations | Dispatcher and captain share authority and either can stop; fly with known defects only under written limits; recovery as a planned mode; daily non-punitive reporting. |
| Incident command and PagerDuty | Roles (commander, scribe, experts), severity, on-call schedules, blameless postmortems. |
| Agentic SRE (incident.io) | The agent starts investigating when an incident opens, shows validated and invalidated hypotheses with evidence, and the person approves before anything runs. |

## Lessons by piece

| Piece | Adopt | Issues |
|---|---|---|
| Lattice | Load the model the site already has (Home Assistant's registry, PI AF); ontology packs per kind of operation | [#46](https://github.com/areed145/relay/issues/46) |
| Relay | Source liveness and data quality; a last-value view; a home pager; a simulation site | [#44](https://github.com/areed145/relay/issues/44), [#45](https://github.com/areed145/relay/issues/45), [#62](https://github.com/areed145/relay/issues/62), [#63](https://github.com/areed145/relay/issues/63) |
| Sigint | Rationalized alarms with response and time to respond; mode-aware alarms; lead with time to threshold | [#47](https://github.com/areed145/relay/issues/47), [#48](https://github.com/areed145/relay/issues/48) |
| Dispatch | On call and shifts; handover; handoffs on acceptance; decision records; playbooks; acknowledge and shelve; deferred defects; incident roles | [#49](https://github.com/areed145/relay/issues/49) to [#55](https://github.com/areed145/relay/issues/55), [#68](https://github.com/areed145/relay/issues/68) |
| Helm | Confirm the effect; respect manual and local control; anyone on watch can call a hold | [#56](https://github.com/areed145/relay/issues/56), [#57](https://github.com/areed145/relay/issues/57), [#69](https://github.com/areed145/relay/issues/69) |
| Seer | Investigate when a case opens; glass-box answers; after-action reviews; learn by retrieval | [#67](https://github.com/areed145/relay/issues/67), [#58](https://github.com/areed145/relay/issues/58), [#59](https://github.com/areed145/relay/issues/59) |
| Conn | Screens for the abnormal (ISA-101); phone first at home; show the loop's own health | [#60](https://github.com/areed145/relay/issues/60), [#61](https://github.com/areed145/relay/issues/61), [#64](https://github.com/areed145/relay/issues/64) |

## Decision platforms

Several products sell the same loop. They confirm the shape (a model of the world, events, typed actions and a
record of decisions), but each keeps data, model, logic and apps in one platform. Ops OS keeps them as seven pieces
with contracts, so a house runs without a platform and a plant keeps PI and SAP as they are.

### Palantir Foundry and AIP

Foundry's ontology has nouns (object types, properties, links with cardinality, and interfaces that several types
share) and verbs (action types: parameters, rules, submission criteria, side effects and a log). Functions and
LLM-backed AIP Logic return proposed edits; Automate runs them on conditions and either applies them or stages them
as proposals a person accepts, with an agent decision log. Agents act through the same actions under a scope they
inherit from a user. For Ops OS this means a **federated ontology**: Lattice holds the nouns and interfaces
([#76](https://github.com/areed145/relay/issues/76)), Relay the live properties, Dispatch and Helm the typed verbs ([#75](https://github.com/areed145/relay/issues/75), [#81](https://github.com/areed145/relay/issues/81)), and Seer proposes
actions staged for review ([#79](https://github.com/areed145/relay/issues/79)) under its own identity ([#80](https://github.com/areed145/relay/issues/80)), earning autonomy per decision type
([#74](https://github.com/areed145/relay/issues/74)). Conn's entity view assembles one entity from all of them ([#32](https://github.com/areed145/relay/issues/32)).

### Cognite Data Fusion

Cognite's industrial knowledge graph separates functional locations (assets, in a hierarchy) from equipment, links
time series, files, work orders and 3D to them, and records each record's source. Contextualization fills in the
links: entity matching scoped by site, and diagram parsing that turns P&ID tags into annotations with a confidence
and a status of suggested, approved or rejected. Atlas AI agents reason over the graph and cite their sources. For
Ops OS: Sigint reads its hierarchy and tag map from Lattice ([#78](https://github.com/areed145/relay/issues/78)), Lattice ships an ISA-95 and ISO 14224 pack
with functional locations and equipment ([#77](https://github.com/areed145/relay/issues/77)), and Seer's readers propose document links for Lattice's review
queue ([#82](https://github.com/areed145/relay/issues/82)).

### incident.io: the reference for upsets

An alert opens an incident in triage; responders accept, decline or merge it, and the clock starts at accept.
Statuses (how close to normal) are separate from severity (how bad) and kept few. Mitigate before fixing. An
incident lead coordinates rather than debugs. Every transition is timestamped. A post-incident flow of owned,
due, reminded tasks runs before the incident closes, and follow-ups outlive it. Its AI SRE investigates on declare
and shows its evidence. For Ops OS this is Dispatch's lifecycle: triage that also teaches Sigint ([#84](https://github.com/areed145/relay/issues/84)),
statuses, timestamps and the post-incident flow ([#85](https://github.com/areed145/relay/issues/85)), status updates to those affected ([#86](https://github.com/areed145/relay/issues/86)), roles
([#55](https://github.com/areed145/relay/issues/55)) and Seer investigating each case ([#67](https://github.com/areed145/relay/issues/67)).

### Anduril Lattice and Lattice Mesh

The closest product to Ops OS in shape (and unrelated to Ops OS's Lattice despite the name). Entities are bags of
components with provenance on every update and an expiry after which they are deleted unless refreshed, so nothing
lingers looking current; templates separate assets you control from tracks you observe, and a fusion engine merges
tracks from many sensors. Anything that can work is a taskable agent (a person, a team, a service, a machine) with a
task catalog, and tasks move through one vocabulary: sent, received, acknowledged, will comply, executing, done or
not done, with delivery kept apart from status, versioned updates and cancel as a request. Lattice Mesh shares data
among edge nodes without a central hub. For Ops OS: live state as components with provenance and expiry ([#87](https://github.com/areed145/relay/issues/87)),
one task status vocabulary and capability catalogs across Dispatch and Helm ([#90](https://github.com/areed145/relay/issues/90)), Relay as a mesh with no
single hub ([#88](https://github.com/areed145/relay/issues/88)), and every site able to run the whole loop disconnected ([#89](https://github.com/areed145/relay/issues/89)).

### Command and control practice

Mission command doctrine (the US Army's ADP 6-0) names what every operations center reinvents: **commander's intent**
(purpose and end state, so people act sensibly when the plan breaks; [#91](https://github.com/areed145/relay/issues/91)), **critical information requirements**
(what a decision-maker must hear at once, whatever the priority; [#92](https://github.com/areed145/relay/issues/92)), a **common operating picture** filtered
per echelon ([#60](https://github.com/areed145/relay/issues/60)), a **battle rhythm** of scheduled briefs ([#93](https://github.com/areed145/relay/issues/93)), **decision points** planned ahead
([#53](https://github.com/areed145/relay/issues/53), [#73](https://github.com/areed145/relay/issues/73)), **rules of engagement** for what may be done without asking ([#74](https://github.com/areed145/relay/issues/74)), and planning for
**denied, disrupted, intermittent and limited links** ([#88](https://github.com/areed145/relay/issues/88), [#89](https://github.com/areed145/relay/issues/89)).

### The others

| Product | Borrow |
|---|---|
| Aera Decision Cloud | Count decisions recommended, accepted and automated per type ([#74](https://github.com/areed145/relay/issues/74)) |
| AVEVA Unified Operations Center, Honeywell Forge | KPI hierarchies from site to equipment on the overview ([#60](https://github.com/areed145/relay/issues/60)) |
| ServiceNow AIOps | Impact from the dependency map, and grouping by shared cause ([#72](https://github.com/areed145/relay/issues/72)) |
| Decision Model and Notation (OMG) | Decision tables as data beside BPMN ([#73](https://github.com/areed145/relay/issues/73)) |

## How it generalizes

| Piece | Home | Oil and gas operations center | Mission control | Tower or airline operations |
|---|---|---|---|---|
| Lattice | Houses, areas, devices | ISA-95 sites, units, wells, compressors | Vehicle, subsystems, ground stations | Airspace, runways, gates, aircraft |
| Relay | Home Assistant, MQTT | PI, OPC UA, SCADA through the DMZ | Telemetry from the ground system | Surveillance, flight plans, weather |
| Sigint | Freezer warm, pump running long | Compressor drift, alarm floods | Limit and trend checks | Delay and flow forecasts |
| Dispatch | Who is on call this weekend | Shift teams, work orders, handover | Positions, shifts, anomaly reports | Recovery, maintenance deferrals |
| Helm | Locks, lights, water main | Setpoints behind the plant's approval | Stays out of the commanding path | Ground and airline systems only |
| Seer | Diagnoses, lessons | Diagnoses, procedures, lessons | Back-room analysis, flight-rule lookup | Recovery options, lessons |
| Conn | A phone | Control-room screens | Front- and back-room consoles | Operations center screens |

**The safety line holds everywhere.** Ops OS never replaces a safety instrumented system, a certified flight or air
traffic system, or management of change. In mission control and a tower, Helm stays out of the commanding path, and
Ops OS serves the operations center around it: awareness, coordination, maintenance, recovery and learning.

## What not to copy

- **Monolithic platforms.** Keep data, alarms, screens and work in separate pieces with contracts.
- **Autonomy without approval.** A person, or a rule a person wrote, stays in the decide step.
- **Alarm counts as a feature.** ISA-18.2's targets are ceilings.
- **Color as decoration.** Color is for what needs a person.
- **Rebuilding Home Assistant.** Ops OS never owns a device driver.
- **Retraining as learning.** Agents learn by retrieving reviewed lessons and decisions.

## Sources

[OPC UA alarms and conditions](https://reference.opcfoundation.org/Core/Part9/4.8),
[Ignition quality codes](https://docs.inductiveautomation.com/docs/8.3/platform/tags/quality-codes-and-overlays),
[Sparkplug sessions](https://hivemq.com/blog/mqtt-sparkplug-session-management-iiot),
[UK HSE on shift handover](https://www.hse.gov.uk/humanfactors/topics/shift-handover.htm),
[flight controllers](https://en.wikipedia.org/wiki/Flight_controller),
[FAA decision support tools](https://www.faa.gov/Air_traffic/publications/atpubs/atc_html/chap13_section_2.html),
[flight dispatchers](https://en.wikipedia.org/wiki/Flight_dispatcher),
[incident.io on AI SRE](https://incident.io/blog/what-is-ai-sre-complete-guide-2026) and
[running an incident with it](https://incident.io/blog/how-it-feels-to-run-an-incident-with-ai-sre),
[Home Assistant actionable notifications](https://companion.home-assistant.io/docs/notifications/actionable-notifications),
and Sigint's alarm module, which already implements the ISA-18.2 and EEMUA 191 measures. ISA-18.2, ISA-101, ISA-95,
EEMUA 191, MAPE-K, Endsley, Rasmussen and Klein are cited from their published summaries.
