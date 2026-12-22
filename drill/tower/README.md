# The tower drill: a glide slope fails in an arrival push

Ops OS at an airport tower (site `harbor`), and a drill that tests what a tower needs that a house and a field
didn't: pages to a position rather than a person, a controller relieved in the middle of a fault, time limits of a
minute that must hold, and no action without a person's approval.

```
facilities register ─▶ Lattice ── navaids, lighting, serves ──▶ Sigint ─▶ Relay ─▶ Dispatch ─▶ pager ─▶ local control
                                                                            │         │   └ overdue ─▶ CIC desk
                                                                            │         └─ brief ◀── Seer
                                                                            └── Helm ◀── transfer to standby, approved by tech ops
```

Harbor has two runways, an ILS (localizer and glide slope) on each, and an edge light regulator on each. In 22
minutes of monitor readings, GS-28R's glide slope walks out of tolerance at 00:05 and CCR-28L's edge lights dim at
00:09. The people are positions: ana and ben can work local control, cat is the controller in charge (CIC), dee is
tech ops.

| File | What it is |
|---|---|
| `scenario.yaml` | The site, ports (the freezer drill's + 200) |
| `lattice/airfield.yaml` | The `airfield` namespace: runways, navaids, lighting, monitor readings, and `serves` |
| `register/` | The facilities register (`elements.csv`, `attributes.csv`), loaded by `tools/register.py` |
| `sigint/assets.yaml`, `sigint/alarms.yaml` | Each facility's limits, and what each alarm means and how fast to act |
| `seer/lessons.yaml` | A lesson about GS-28R in rain |
| `site.yaml`, `setup/` | What `tools/onboard.py` sends to each piece: Dispatch's processes, people and rotas, Helm's policies, and where the rest is |
| `config/` | Relay (ntfy on a phone at local control, the CIC desk and tech ops), Dispatch (who is on each position, 1 minute triage, 5 s sweep), Helm (every command needs a second person), Seer, Conn |
| `data/` | The readings, and `generate.py`, which wrote them |
| `drill.py` | The drill |

## Run it

```bash
sigint/.venv/bin/python relay/drill/tower/drill.py      # about 3 minutes: it waits out real time limits
```

## What it found

The loop holds its times: a case and a page 0.1 s after the readings, Seer's brief 0.3 s after the accept, Helm's
expiry and Dispatch's escalation within 2 s of their deadlines. What a tower needs and doesn't get:

- The glide slope's alarm record gives 2 minutes and the edge lights 15, but Dispatch's triage SLA is the process's
  60 s for both.
- A relief couldn't go through Conn, the hand-off carried no briefing, and the command ana asked for stayed ana's. Now ana
  offers the position the work with a briefing, ben accepts it in Conn, and the command is ben's to follow
  ([#50](https://github.com/areed145/relay/issues/50)).
- When tech ops let the approval window close, nobody was told, and the escalation page to the CIC had no title. Now
  the page and a mark on the respond step reach ben, who took it over, and the CIC's page names the edge lights
  ([#113](https://github.com/areed145/relay/issues/113)).
- An agent approved a lighting step change, because its policy named no approver roles. Fixed: Helm refuses an agent under
  every policy, and the drill checks it ([#111](https://github.com/areed145/relay/issues/111)).

How these compare with the gas lift findings, and the issues filed, is in [drill/README.md](../README.md).
