# The outage drill: a house loses power, then its internet

Ops OS across two sites: the lake hub and the other house (`hewie`), a leaf with its own NATS and Relay. The power
goes out at hewie, which stops its freezer and its sump pump and, half an hour later, takes its internet with it. It
tests what the home stack never had to: one cause raising alarms on several things at once (the field's flood, at a
house's scale), and a site going dark at the moment it has something to say.

```
hewie (leaf)                                         │ uplink (cut 00:40 to 03:52) │  lake (hub)
equipment register ─▶ Lattice (at the hub) ─▶ Sigint ─▶ NATS + Relay (SITE_HEWIE) ═╪═▶ Relay ─▶ Dispatch ─▶ pager
                                                                                    │      Helm, Seer, Conn
```

Sigint runs at the house, beside its leaf node, so it keeps watching while the link is down; the drill owns the
uplink (a TCP proxy between the leaf and the hub's leaf node port) and cuts it.

| File | What it is |
|---|---|
| `scenario.yaml` | The hub's ports (the freezer drill's + 300), the leaf's NATS, Relay and uplink, and what the kit onboards |
| `lattice/house.yaml` | The `house` namespace: supply, battery backup, network, appliances, pumps, `powered_by`, `online_via` |
| `register/` | hewie's equipment register, loaded by `drill/kit/register.py` |
| `sigint/assets.yaml`, `sigint/alarms.yaml` | Mains voltage, battery, freezer and sump limits; their alarm records |
| `seer/lessons.yaml` | What to do first when hewie loses power |
| `config/` | The hub's Relay, Dispatch, Helm, Seer and Conn, and hewie's leaf Relay |
| `data/` | 4 h 40 min of hewie's readings, and `generate.py`, which wrote them |
| `drill.py` | The drill |

## Run it

```bash
sigint/.venv/bin/python relay/drill/outage/drill.py     # about a minute
```

## What it found

The mesh keeps what it promises: hewie kept every alert in its own stream while cut off, and the hub caught up in
about a second, in order, with nothing lost or doubled. Around it:

- *Fixed, and asserted by the drill ([#110](https://github.com/areed145/relay/issues/110)).* Nothing at the lake said
  hewie went dark; silence read as all clear. Now the lake's Relay calls hewie quiet after one missed heartbeat,
  Dispatch opens a case and pages, and Conn marks hewie's open cases as having no news since.
- *Fixed, and asserted ([#102](https://github.com/areed145/relay/issues/102), its site check).* Helm reported success
  for a command to the house while it was unreachable. Its `site_reachable` interlock now refuses it.
- *Fixed, and asserted ([#109](https://github.com/areed145/relay/issues/109)).* Sigint at a leaf never heard triage:
  `work.lake.case.triaged` lived only at the hub. hewie's Relay now keeps it too (`topology.from_hub`).
- After the link comes back, three pages arrive at once, one and a half to three hours late, two or three of them
  for alarms that have already cleared, and they say neither.
- Dispatch's open and close are two consumers: in the backlog a close beat its open, matched no case, and was
  dropped, so two cases never close (a race: two of three runs; the drill closes them by hand and says so).
- The outage's own case closed when the power came back, before its symptoms reached the lake, so they can't be
  merged into it, although Lattice knows they are all on the panel.

How these compare with the gas lift findings, and the issues filed, is in [drill/README.md](../README.md).
