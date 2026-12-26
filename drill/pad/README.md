# The pad drill: a well pad that works alone

Ops OS at an oil field: a hub (`field`) with every piece but Helm, and a well pad (`pad7`) with a Relay, a Sigint and a Dispatch of its
own. The link between them drops in the middle of a fault. The pad goes on finding problems, opening cases and paging people,
and the hub has all of it when the link is back, once ([#89](https://github.com/areed145/relay/issues/89),
[decision 17](../../docs/explanation/decisions/0017-a-site-owns-its-cases.md)).

```
pad7:   readings ─▶ Sigint ─▶ Relay ─▶ Dispatch ─▶ the pad's pager ─▶ Jo, or Sam
                                │         ▲
════════ a link the drill cuts ═╪═════════╪══════════════════════════════
                                ▼         │ cases that changed; answers to them
field:              Seer ◀─▶ Dispatch (copies) ◀─▶ Conn       Relay ─▶ the hub's pager: "pad7 went quiet"
```

| File | What it is |
|---|---|
| `scenario.yaml` | The two sites, their ports and the link |
| `site.yaml`, `setup/` | What `tools/onboard.py` sends about the pad; its Dispatch part goes to the pad's own |
| `hub/` | What it sends about the hub itself: who hears that a site went quiet |
| `lattice/field.yaml`, `register/` | The `field` namespace: a pump, the tank it empties, and a generator |
| `sigint/`, `seer/lessons.yaml` | Three limits with their alarm records, and a lesson about the pump |
| `config/` | Each piece at the hub, and the pad's `relay-leaf.yaml` and `dispatch-leaf.yaml` |
| `data/` | 2 h 30 min of readings, and `generate.py`, which wrote them |
| `drill.py` | The drill |

## Run it

```bash
sigint/.venv/bin/python relay/drill/pad/drill.py      # about a minute
```

The two Relays have a stand-in pager each, so the drill can tell which one a page came from.

## What it doesn't show

- **Conn at the pad** ([#356](https://github.com/areed145/relay/issues/356)). Sam answers through the pad's Dispatch while it is cut off.
- **Restarting Sigint while the pad is cut off**, when Lattice can't be asked ([#355](https://github.com/areed145/relay/issues/355)).
- **How people are reached.** The pad's config lists the phones ([#354](https://github.com/areed145/relay/issues/354)).
