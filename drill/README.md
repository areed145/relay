# Drills: one loop, six kinds of site, and three at once

Each drill runs Ops OS end to end on one machine, on a site of its own, from an empty state,
and replays a recorded fault through them. Six sites, chosen so that each tests something different rather than the
same loop in a new setting:

| Drill | Site | What it tests |
|---|---|---|
| [`freezer/`](freezer/README.md) | A house (`lake`) | The thin loop on a cold kitchen: one alarm, one person, accept or decline (Release 1) |
| [`gas-lift/`](gas-lift/README.md) | A gas lift field (`northfield`) | A cascade: one compressor trip, 25 alarms, cause and symptoms, a two-person restart |
| [`tower/`](tower/README.md) | An airport tower (`harbor`) | Positions, a relief mid-fault, time limits of a minute, no action without approval |
| [`outage/`](outage/README.md) | Two houses (`lake` hub, `hewie` leaf) | Several faults from one cause, and the site going dark while it happens |
| [`pad/`](pad/README.md) | A well pad (`pad7`) and its field's hub | A site that works alone while its link is down, and the hub catching up |
| [`shift-change/`](shift-change/README.md) | An operations center (`mesa`) | A problem that builds for hours, and a case that crosses a shift handover |
| [`side-by-side/`](side-by-side/README.md) | A house, an oilfield and an airport on one set of pieces | That nothing of one project reaches another, and that a made-up one rings nobody who isn't taking part |

The lake house's own files, run over simulated hours on a fast clock, are in [`sim/lake/`](../sim/lake/README.md).

## Run one

With the seven repos cloned side by side, `make install` run in each, and relay installed in Sigint's venv
(`uv pip install -p sigint/.venv/bin/python -e relay`), and `nats-server` on the PATH:

```bash
sigint/.venv/bin/python relay/drill/tower/drill.py              # start, onboard, replay, check, stop
sigint/.venv/bin/python relay/drill/tower/drill.py --keep       # and leave it running, to look at in Conn
sigint/.venv/bin/python relay/drill/tower/drill.py --report tower.json   # and write the numbers and findings
sigint/.venv/bin/python relay/drill/shift-change/drill.py --clock 14:40   # as if run at 14:40, for a time-of-day bug
```

Every drill uses its own ports (the freezer drill's plus 100 per drill), so they can run side by side, and its own
temporary state folder, so it passes as many times as it is run. Lines marked `✓` are checks; lines marked `!` are
findings: things that work but show where the design still assumes one kind of site. Exit 0 when every check passed.

## How a drill is built

Everything a drill needs is in its folder; nothing reads another repo's files:

| In `drill/<scenario>/` | What the kit does with it |
|---|---|
| `scenario.yaml` | The site, the ports and the history; for `outage` and `pad`, the leaf site and its uplink |
| `site.yaml` | What [`tools/onboard.py`](../docs/how-to/onboard-a-site.md) sends to each piece, as for any real site |
| `config/` | Starts each piece with its file (`${STATE}` and `${KINDS}` filled in), with nothing about the site but Helm's adapters |
| `hub/` | What the hub itself is sent, when the site's cases aren't the hub's to work (`pad`) |
| `setup/` | **Onboards** Dispatch (processes, triggers, roles, rotas, escalation, page rules) and Helm (policies, routes, roles) |
| `lattice/`, `register/` | **Onboards** Lattice: creates the namespace with the ontology, then syncs the register (the generic `tools/register.py`, or the site's own loader) |
| `seer/lessons.yaml` | **Onboards** Seer: posts each lesson, its entities resolved to Lattice ids |
| `sigint/assets.yaml`, `sigint/alarms.yaml` | **Onboards** Sigint: it reads the assets and their tags from Lattice, and takes the alarm records |
| `data/historian.csv.gz` | The recorded history the drill replays, shifted so it ends now (`data/generate.py` wrote the synthetic ones) |
| `drill.py` | The steps, each through a piece's own API: Conn for what a person does, the owner's API for the rest |

Every drill onboards its site twice, and the second time must change nothing. The kinds come from `examples/kinds`, where
Relay keeps a copy of each piece's. `sigint serve` holds the site's assets and alarm records, and the drill is its runner,
on the same state store: it replays hours of history faster than any schedule. The pager is a stand-in for the services behind Relay's notify bridge: Home Assistant's notify
service for the houses and the operations center, ntfy at the tower, and ntfy, Teams and a mail server at the field.

`kit/drillkit.py` holds the rest: starting and stopping the processes, the stand-in pager, the leaf link the outage
and pad drills cut, and the calls a drill makes. Every drill ends with its check that each task that has ended has one event saying
how, `work.task.completed` or `work.task.cancelled`.

## What generalizes

The gas lift drill found where Ops OS assumed a house ([#106](https://github.com/areed145/relay/issues/106), fixes
[#98](https://github.com/areed145/relay/issues/98) to [#105](https://github.com/areed145/relay/issues/105)). The three
new drills say which of those fixes are patterns every site needs and which belong to one domain.

### Patterns every site needs

| Pattern | Gas lift | Tower | Outage | Shift change | Issues |
|---|---|---|---|---|---|
| **Group symptoms under their cause, by what is upstream in Lattice.** The relation is the site's (`lift_gas_from`, `powered_by`, `online_via`, `serves`), never a word in code. Built: the ontology marks it with `impact`, and both drills assert one case and one page | 24 wells under one trip | | Freezer, sump and battery all on the panel | | [#98](https://github.com/areed145/relay/issues/98), [#72](https://github.com/areed145/relay/issues/72) |
| **A case lives as long as its alerts, in any order they arrive** | Trip closed with 23 symptoms open | | The cause closed before its symptoms reached the hub; a close that beat its open left cases open forever | | [#99](https://github.com/areed145/relay/issues/99), [#108](https://github.com/areed145/relay/issues/108) |
| **Paging is a policy: to whom, how many, how stale** Built: Dispatch pages whoever is on call, and all six drills assert it | 25 pages in a second | Pages to positions; a blank escalation page | 3 pages at once, hours late, for alarms already cleared | Supervisor's phone, not the supervisor on shift | [#100](https://github.com/areed145/relay/issues/100), [#113](https://github.com/areed145/relay/issues/113), [#49](https://github.com/areed145/relay/issues/49) |
| **Who is on, and handing over.** Built: a handover moves cases, steps and commands together once the next person accepts it, and the tower and shift-change drills assert it | | Relief mid-fault: no hand-off in Conn, no briefing, the command stays with the relieved | | Escalation to the off-shift supervisor; handover one task at a time; the command doesn't move | | [#49](https://github.com/areed145/relay/issues/49), [#50](https://github.com/areed145/relay/issues/50) |
| **Time limits come from the alarm, and someone hears when one is missed** | 15 min triage for a trip and a well alike | 1 min for a 2 min and a 15 min alarm alike; an expired approval nobody hears of | | | [#112](https://github.com/areed145/relay/issues/112), [#113](https://github.com/areed145/relay/issues/113) |
| **Only people approve, and Helm knows who** | Two-person rule rests on a name | An agent approved under a policy with no roles | | A night operator's command runs after they leave | [#111](https://github.com/areed145/relay/issues/111), [#35](https://github.com/areed145/relay/issues/35) |
| **Silence is a signal, and the edge keeps learning** | | | Fixed: the hub said nothing when the house went dark; triage never reached the house's Sigint; a command to the dark house "succeeded" | | [#110](https://github.com/areed145/relay/issues/110), [#109](https://github.com/areed145/relay/issues/109), [#102](https://github.com/areed145/relay/issues/102) (permissives), [#89](https://github.com/areed145/relay/issues/89) |
| **Sigint's assets from Lattice in a site's shape, trends included** | 28 entries, roles from tag names | 6 near-identical entries | | 6 identical entries; a decline 6 h before its limit (fixed: `forecast`) | [#101](https://github.com/areed145/relay/issues/101), [#114](https://github.com/areed145/relay/issues/114) |
| **A site is onboarded over each piece's API.** Built: one tool, run twice by every drill | Every drill | Every drill | Every drill | Every drill | [#115](https://github.com/areed145/relay/issues/115), [#105](https://github.com/areed145/relay/issues/105) |
| **Conn forwards an owner's answer unchanged** | Helm's 409 as a 502 | No hand-off action (now built) | Dispatch's 409 as a 502 | Seer's answer not on the case (now there) | [#103](https://github.com/areed145/relay/issues/103), [#50](https://github.com/areed145/relay/issues/50) |

### Specific to one kind of site

- **An industrial adapter and grouped commands** ([#102](https://github.com/areed145/relay/issues/102)): OPC UA or
  Modbus, and shedding lift gas over many wells as one decision, are the field's. What carries across from #102 is
  the permissive read from live state, now including "is the target's site reachable" (the outage drill).
- **Lessons recalled by entity** ([#104](https://github.com/areed145/relay/issues/104)): the three new drills name
  their lessons' entities and Seer cited the right ones; the miss showed only at the field, where one lesson's words
  fit a neighbor's fault. Built with the relations of #98.
- **ISA-18.2's flood count** (more than 10 alarms in 10 minutes): an industrial operator's measure. At home the same
  pattern is four pages from one outage, still worth one page.

### The order that pays off now

1. [#108](https://github.com/areed145/relay/issues/108): cases that never close after any reconnect or replay.
2. [#98](https://github.com/areed145/relay/issues/98) and [#72](https://github.com/areed145/relay/issues/72) with
   the relation configurable per namespace, then [#99](https://github.com/areed145/relay/issues/99). Done.
3. [#100](https://github.com/areed145/relay/issues/100) and [#113](https://github.com/areed145/relay/issues/113):
   one page per flood, saying when and whether still open; deadlines that reach someone. Done.
4. [#49](https://github.com/areed145/relay/issues/49), who is on, and
   [#50](https://github.com/areed145/relay/issues/50), a handover that moves cases, steps and commands together. Done.
5. [#111](https://github.com/areed145/relay/issues/111) and [#35](https://github.com/areed145/relay/issues/35).
6. [#110](https://github.com/areed145/relay/issues/110) and [#109](https://github.com/areed145/relay/issues/109),
   toward [#89](https://github.com/areed145/relay/issues/89).
7. [#112](https://github.com/areed145/relay/issues/112), [#114](https://github.com/areed145/relay/issues/114),
   [#101](https://github.com/areed145/relay/issues/101), [#115](https://github.com/areed145/relay/issues/115),
   [#103](https://github.com/areed145/relay/issues/103); then [#102](https://github.com/areed145/relay/issues/102)
   and [#104](https://github.com/areed145/relay/issues/104).
