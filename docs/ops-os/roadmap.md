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
| [Shared foundations](https://github.com/areed145/relay/milestone/8) | Sign-in, paging, watching Ops OS, the home historian and systems of record | Not started |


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

| Phase | Issues |
|---|---|
| 1. Relay core | [#8](https://github.com/areed145/relay/issues/8) Run Relay at both houses |
| 2. Lattice and Sigint on Relay | [#9](https://github.com/areed145/relay/issues/9) Lattice's events on Relay, [#10](https://github.com/areed145/relay/issues/10) Sigint's alerts on Relay, [#11](https://github.com/areed145/relay/issues/11) serve kind schemas, [#12](https://github.com/areed145/relay/issues/12) the correlation rule, [#13](https://github.com/areed145/relay/issues/13) a stack repo with an end-to-end alert test, [#14](https://github.com/areed145/relay/issues/14) version rules |
| 3. Dispatch | [#15](https://github.com/areed145/relay/issues/15) the alert-to-case flow at home, [#16](https://github.com/areed145/relay/issues/16) BPMN process type, [#17](https://github.com/areed145/relay/issues/17) the console |
| 4. Fuzer onto the shared pieces | [#18](https://github.com/areed145/relay/issues/18) Fuzer's work onto Dispatch |
| 5. Helm | [#19](https://github.com/areed145/relay/issues/19) Home Assistant at the lake house, [#20](https://github.com/areed145/relay/issues/20) targets from Lattice, [#21](https://github.com/areed145/relay/issues/21) a state interlock, [#22](https://github.com/areed145/relay/issues/22) requests over Relay, [#23](https://github.com/areed145/relay/issues/23) approvals as Dispatch tasks and in Conn, [#24](https://github.com/areed145/relay/issues/24) the safety line, [#25](https://github.com/areed145/relay/issues/25) OPC UA write at work |
| 6. Seer | [#26](https://github.com/areed145/relay/issues/26) Lattice MCP server, [#27](https://github.com/areed145/relay/issues/27) the tool loop against the real pieces, [#28](https://github.com/areed145/relay/issues/28) lessons from closed cases, [#29](https://github.com/areed145/relay/issues/29) embeddings and readers, [#30](https://github.com/areed145/relay/issues/30) evals, [#31](https://github.com/areed145/relay/issues/31) run at home |
| 7. Conn | [#32](https://github.com/areed145/relay/issues/32) entities, [#33](https://github.com/areed145/relay/issues/33) forms, [#34](https://github.com/areed145/relay/issues/34) run at home and at the hub |
| Shared foundations | [#35](https://github.com/areed145/relay/issues/35) shared sign-in, [#36](https://github.com/areed145/relay/issues/36) paging, [#37](https://github.com/areed145/relay/issues/37) watching Ops OS, [#38](https://github.com/areed145/relay/issues/38) readings into the home historian, [#39](https://github.com/areed145/relay/issues/39) connectors to systems of record |
