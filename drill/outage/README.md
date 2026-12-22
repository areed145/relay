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

- The lake's Relay now says hewie is quiet ([#110](https://github.com/areed145/relay/issues/110)), but nobody acts on
  it yet: no case, no page. Helm reports success for a command to the house while it is unreachable.

The first runs found four more, which the drill now asserts are fixed:

- Three pages arrived at once when the link came back, one and a half to three hours late, some for alarms that had
  already cleared. Sigint names the outage in each of those alarms
  ([#98](https://github.com/areed145/relay/issues/98)), so they join its case and page nobody
  ([#72](https://github.com/areed145/relay/issues/72)): the outage is one page.
- The outage's case closed when the power came back, before its symptoms reached the lake. It now holds them, and
  closes with the last ([#99](https://github.com/areed145/relay/issues/99)).
- A close could beat its open in the backlog and leave a case open for good
  ([#108](https://github.com/areed145/relay/issues/108)).
- Sigint at a leaf never heard triage: `work.lake.case.triaged` lived only at the hub. hewie's Relay now keeps it too
  (`topology.from_hub`, [#109](https://github.com/areed145/relay/issues/109)).

How these compare with the gas lift findings, and the issues filed, is in [drill/README.md](../README.md).
