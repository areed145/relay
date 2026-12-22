# The shift-change drill: a well loads up overnight

Ops OS at an operations center (site `mesa`) watching six gas wells, and a drill about time: a problem that builds
for hours before it crosses a limit, and a case that outlives the shift that opened it. MW-04 loads up from 21:00;
Sigint's forecast alarms before 23:00, about four hours before the rate crosses its limit; the shut-in it needs is asked
for at night and approved by day.

```
wells register ─▶ Lattice ──▶ Sigint ─▶ Relay ─▶ Dispatch ─▶ pager ─▶ whoever is on shift
                                          │        │  kim (nights) ──handover 06:00──▶ lee (days)
                                          │        └─ brief ◀── Seer
                                          └── Helm ◀── shut-in asked by kim, approved by sue
```

The people: kim and ned (operator and supervisor) at night, lee and sue by day. A night is minutes here, so the
respond step's four hours is 90 seconds in Dispatch's config.

| File | What it is |
|---|---|
| `scenario.yaml` | The site, ports (the freezer drill's + 400) |
| `lattice/wells.yaml` | The `wells` namespace: wells, the sales line, SCADA readings, and `flows_to` |
| `register/` | The wells register, loaded by `tools/register.py` |
| `sigint/assets.yaml`, `sigint/alarms.yaml` | Each well's gas rate limit and forecast, and their alarm records |
| `seer/lessons.yaml` | MW-04 loads up on cold nights |
| `site.yaml`, `setup/` | What `tools/onboard.py` sends to each piece: Dispatch's processes, people and rotas, Helm's policies, and where the rest is |
| `config/` | Relay (each person's phone), Dispatch (two shifts, compressed time), Helm (a supervisor approves a shut-in), Seer, Conn |
| `data/` | 18 hours of SCADA readings, and `generate.py`, which wrote them |
| `drill.py` | The drill |

## Run it

```bash
sigint/.venv/bin/python relay/drill/shift-change/drill.py      # about 2 minutes
```

## What it found

The case holds together across the shift: one chain on Conn from kim's accept to sue's approval and lee's close,
hours after it opened. What an operations center needs and doesn't get:

- Fixed: the decline was plain five hours before the alarm, because a Lattice asset's only monitor was a limit. Now each
  well has a `forecast` too, and the drill asserts that it alarms within an hour of a plain decline, and that the limit's
  own alarm joins its case without a page ([#114](https://github.com/areed145/relay/issues/114)).
- A handover was one task at a time with no note, kim's pending command didn't move, nothing listed what a shift leaves in
  flight, and lee's question to Seer wasn't on the case. Now Conn lists all of it, kim offers it with a note, and it is
  lee's once lee accepts; the answer is on the case ([#50](https://github.com/areed145/relay/issues/50)). Handing one
  step over works the same way ([#51](https://github.com/areed145/relay/issues/51)).
- The escalation went to every supervisor, ned (gone home) as much as sue. Now Dispatch knows who is on, so it is in
  sue's work and on sue's phone only ([#49](https://github.com/areed145/relay/issues/49)). It still leaves lee, who
  just took the step over.
- Helm ran kim's command after kim had gone home, with nobody on site following it. Now it is lee's to follow, and Helm
  still names kim as who asked; neither can approve it.

How these compare with the gas lift findings, and the issues filed, is in [drill/README.md](../README.md).
