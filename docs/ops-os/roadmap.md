# Ops OS roadmap

The buildout is tracked in Relay's repo: one [milestone](https://github.com/areed145/relay/milestones) per phase,
with an issue for each piece of work, labeled with the repo where it lands. Each piece's own roadmap page keeps its
detailed next steps; the milestones are the order they happen in.

## Phases

| Phase | Done when | Status |
|---|---|---|
| [1. Relay core](https://github.com/areed145/relay/milestone/1) | Home Assistant events from both houses reach the hub and survive a link drop | Built; running at both houses is left |
| [2. Lattice and Sigint on Relay](https://github.com/areed145/relay/milestone/2) | A Sigint alert and a Lattice merge show in Relay's console with the right entity ids, and one alert runs end to end in the stack test | Next |
| [3. Dispatch](https://github.com/areed145/relay/milestone/3) | A Sigint alert opens a triage case at home, and the case closes when the alert clears | Built, a first cut; waits on phase 2 |
| [4. Fuzer onto the shared pieces](https://github.com/areed145/relay/milestone/4) | Fuzer's tests pass with its own workflow engine removed | Planned |
| [5. Helm](https://github.com/areed145/relay/milestone/5) | A light and a lock at the lake house change through Helm, the lock only after an approval | Built, a first cut |
| [6. Seer](https://github.com/areed145/relay/milestone/6) | Seer works a `diagnose` step on a real alert case at home, citing lessons | Built, a first cut |
| [7. Conn](https://github.com/areed145/relay/milestone/7) | The person on shift handles an alert, its case and a command from Conn at home | Built, a first cut |
| [8. Home on Ops OS](https://github.com/areed145/relay/milestone/9) | Both houses run on Ops OS for 30 days: every alarm has a written response, every page is acknowledged, every handover accepted, every command confirmed | Planned |
| [Shared foundations](https://github.com/areed145/relay/milestone/8) | Sign-in, paging, watching Ops OS, the home historian, systems of record, a simulation site and an alarm philosophy | Not started |


## Where each piece stands

Sigint and Lattice work on real data. Relay's core is solid and tested across a real link drop. Dispatch, Helm, Seer
and Conn are tested first versions, so far only tested against stand-ins. None of the seven is running anywhere yet.

| Piece | Stands at | Its roadmap |
|---|---|---|
| Lattice | Version 0.2, used on real data; its own scale and governance phases are in its repo | [Lattice](https://areed145.github.io/lattice/project/roadmap/) |
| Relay | Phase 1 built and tested across a real link drop; not running at the houses | [Relay](../project/roadmap.md) |
| Sigint | Version 0.1, used on real data; alerts leave through sinks, not Relay | [Sigint](https://areed145.github.io/sigint/project/roadmap/) |
| Dispatch | First cut, tested; deploy files checked against the hub config | [Dispatch](https://areed145.github.io/dispatch/project/roadmap/) |
| Helm | First cut, tested; Home Assistant only against a fake server | [Helm](https://areed145.github.io/helm/project/roadmap/) |
| Seer | First cut, tested; never run against a real model | [Seer](https://areed145.github.io/seer/project/roadmap/) |
| Conn | First cut, tested against fakes and the real Dispatch, Helm and Seer | [Conn](https://areed145.github.io/conn/project/roadmap/) |

## Issues by phase

The [plan](plan.md#releases) groups these issues into four releases, the order they come together in.

| Phase | Issues |
|---|---|
| 1. Relay core | [#8](https://github.com/areed145/relay/issues/8) Run Relay at both houses, [#44](https://github.com/areed145/relay/issues/44) source liveness and data quality, [#45](https://github.com/areed145/relay/issues/45) a last-value view of state, [#87](https://github.com/areed145/relay/issues/87) live state as components with provenance and expiry, [#88](https://github.com/areed145/relay/issues/88) Relay as a mesh |
| 2. Lattice and Sigint on Relay | [#9](https://github.com/areed145/relay/issues/9) Lattice's events on Relay, [#10](https://github.com/areed145/relay/issues/10) Sigint's alerts on Relay, [#11](https://github.com/areed145/relay/issues/11) serve kind schemas, [#12](https://github.com/areed145/relay/issues/12) the correlation rule, [#13](https://github.com/areed145/relay/issues/13) a stack repo with an end-to-end alert test, [#14](https://github.com/areed145/relay/issues/14) version rules, [#46](https://github.com/areed145/relay/issues/46) Home Assistant's registry into Lattice, [#47](https://github.com/areed145/relay/issues/47) rationalized alarms, [#48](https://github.com/areed145/relay/issues/48) operating modes and mode-aware alarms, [#76](https://github.com/areed145/relay/issues/76) interfaces in ontologies, [#77](https://github.com/areed145/relay/issues/77) functional locations and equipment, [#78](https://github.com/areed145/relay/issues/78) Sigint's hierarchy from Lattice |
| 3. Dispatch | [#15](https://github.com/areed145/relay/issues/15) the alert-to-case flow at home, [#16](https://github.com/areed145/relay/issues/16) BPMN process type, [#17](https://github.com/areed145/relay/issues/17) the console, [#49](https://github.com/areed145/relay/issues/49) on call and shifts, [#50](https://github.com/areed145/relay/issues/50) shift handover, [#51](https://github.com/areed145/relay/issues/51) handoffs on acceptance, [#52](https://github.com/areed145/relay/issues/52) decision records, [#53](https://github.com/areed145/relay/issues/53) playbooks, [#54](https://github.com/areed145/relay/issues/54) acknowledge and shelve, [#55](https://github.com/areed145/relay/issues/55) incident roles and severity, [#68](https://github.com/areed145/relay/issues/68) deferred defects, [#72](https://github.com/areed145/relay/issues/72) impact from Lattice, [#73](https://github.com/areed145/relay/issues/73) DMN decision tables, [#84](https://github.com/areed145/relay/issues/84) triage, [#85](https://github.com/areed145/relay/issues/85) case lifecycle and post-incident flow, [#86](https://github.com/areed145/relay/issues/86) status updates, [#90](https://github.com/areed145/relay/issues/90) one task status vocabulary, [#91](https://github.com/areed145/relay/issues/91) intent, [#92](https://github.com/areed145/relay/issues/92) critical information requirements, [#93](https://github.com/areed145/relay/issues/93) a battle rhythm |
| 4. Fuzer onto the shared pieces | [#18](https://github.com/areed145/relay/issues/18) Fuzer's work onto Dispatch |
| 5. Helm | [#19](https://github.com/areed145/relay/issues/19) Home Assistant at the lake house, [#20](https://github.com/areed145/relay/issues/20) targets from Lattice, [#21](https://github.com/areed145/relay/issues/21) a state interlock, [#22](https://github.com/areed145/relay/issues/22) requests over Relay, [#23](https://github.com/areed145/relay/issues/23) approvals as Dispatch tasks and in Conn, [#24](https://github.com/areed145/relay/issues/24) the safety line, [#25](https://github.com/areed145/relay/issues/25) OPC UA write at work, [#56](https://github.com/areed145/relay/issues/56) confirm the effect, [#57](https://github.com/areed145/relay/issues/57) manual and local control, [#69](https://github.com/areed145/relay/issues/69) anyone on watch can call a hold, [#81](https://github.com/areed145/relay/issues/81) an action catalog per interface |
| 6. Seer | [#26](https://github.com/areed145/relay/issues/26) Lattice MCP server, [#27](https://github.com/areed145/relay/issues/27) the tool loop against the real pieces, [#28](https://github.com/areed145/relay/issues/28) lessons from closed cases, [#29](https://github.com/areed145/relay/issues/29) embeddings and readers, [#30](https://github.com/areed145/relay/issues/30) evals, [#31](https://github.com/areed145/relay/issues/31) run at home, [#58](https://github.com/areed145/relay/issues/58) glass-box answers, [#59](https://github.com/areed145/relay/issues/59) after-action reviews, [#67](https://github.com/areed145/relay/issues/67) investigate when a case opens, [#74](https://github.com/areed145/relay/issues/74) autonomy per decision type, [#79](https://github.com/areed145/relay/issues/79) proposed actions staged for review, [#82](https://github.com/areed145/relay/issues/82) documents linked to entities |
| 7. Conn | [#32](https://github.com/areed145/relay/issues/32) entities, [#33](https://github.com/areed145/relay/issues/33) forms, [#34](https://github.com/areed145/relay/issues/34) run at home and at the hub, [#60](https://github.com/areed145/relay/issues/60) screens for the abnormal, [#61](https://github.com/areed145/relay/issues/61) the phone at home |
| 8. Home on Ops OS | [#65](https://github.com/areed145/relay/issues/65) the first ten home alarms, [#66](https://github.com/areed145/relay/issues/66) thirty days at both houses |
| Shared foundations | [#35](https://github.com/areed145/relay/issues/35) shared sign-in, [#36](https://github.com/areed145/relay/issues/36) paging, [#37](https://github.com/areed145/relay/issues/37) watching Ops OS, [#38](https://github.com/areed145/relay/issues/38) readings into the home historian, [#39](https://github.com/areed145/relay/issues/39) connectors to systems of record, [#62](https://github.com/areed145/relay/issues/62) a home pager through Home Assistant's phone app, [#63](https://github.com/areed145/relay/issues/63) a simulation site and drills, [#64](https://github.com/areed145/relay/issues/64) an alarm philosophy and the loop's measures, [#75](https://github.com/areed145/relay/issues/75) person actions as typed verbs, [#80](https://github.com/areed145/relay/issues/80) agent identities and scopes, [#83](https://github.com/areed145/relay/issues/83) Lattice and Sigint as standard pieces, [#89](https://github.com/areed145/relay/issues/89) every site runs the loop disconnected |

## The path to running the home

The order the home gets there, from [Lessons](lessons.md). Home Assistant keeps devices, integrations, the operating
mode and every reflex that must work with the network down; Ops OS supervises and decides with the person.

1. **Sense:** Relay at both houses ([#8](https://github.com/areed145/relay/issues/8)), with liveness and quality
   ([#44](https://github.com/areed145/relay/issues/44)), last values ([#45](https://github.com/areed145/relay/issues/45))
   and the home historian ([#38](https://github.com/areed145/relay/issues/38)).
2. **Know what exists:** both houses' Home Assistant registries in Lattice ([#46](https://github.com/areed145/relay/issues/46)).
3. **Write the alarm philosophy and the first ten alarms** ([#64](https://github.com/areed145/relay/issues/64),
   [#65](https://github.com/areed145/relay/issues/65)), each with a response and a playbook.
4. **Understand:** Sigint's alerts on Relay ([#10](https://github.com/areed145/relay/issues/10)), rationalized
   ([#47](https://github.com/areed145/relay/issues/47)) and mode-aware ([#48](https://github.com/areed145/relay/issues/48)).
5. **Decide:** cases from alerts ([#15](https://github.com/areed145/relay/issues/15)), on call at home
   ([#49](https://github.com/areed145/relay/issues/49)), playbooks ([#53](https://github.com/areed145/relay/issues/53)),
   and Seer investigating each case ([#67](https://github.com/areed145/relay/issues/67), [#31](https://github.com/areed145/relay/issues/31)).
6. **Reach the person:** the home pager ([#62](https://github.com/areed145/relay/issues/62)) opening Conn on the
   phone ([#61](https://github.com/areed145/relay/issues/61), [#34](https://github.com/areed145/relay/issues/34)).
7. **Act:** Helm at the lake house ([#19](https://github.com/areed145/relay/issues/19)), every command confirmed
   ([#56](https://github.com/areed145/relay/issues/56)) and a hold one tap away ([#69](https://github.com/areed145/relay/issues/69)).
8. **Hand over and learn:** handover ([#50](https://github.com/areed145/relay/issues/50)), decision records
   ([#52](https://github.com/areed145/relay/issues/52)) and reviews ([#59](https://github.com/areed145/relay/issues/59)).
9. **Drill, then run:** a recorded failure through the simulation site ([#63](https://github.com/areed145/relay/issues/63)),
   then 30 days for real ([#66](https://github.com/areed145/relay/issues/66)).

Steps 1 and 2 can start now. Steps 3 and 4 are the critical path: nothing downstream has real work until Sigint's
alarms are on Relay.
