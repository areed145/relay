# The side-by-side drill: a house, an oilfield and an airport

Every other drill has the pieces to itself. This one puts three sites on one set of pieces, each a
[project](../../docs/ops-os/projects.md) of its own, and checks that nothing of one reaches another. The house is real. The oilfield
and the airport are exercises.

| Project | Site | Comes from |
|---|---|---|
| `home`, whose node it is | `lake` | The [freezer](../freezer/README.md) drill's folder, named in `site.yaml` |
| `field`, an exercise | `northfield` | The [gas lift](../gas-lift/README.md) drill's folder |
| `airfield`, an exercise that ana takes part in | `harbor` | The [tower](../tower/README.md) drill's folder |

| File | What it is |
|---|---|
| `scenario.yaml` | The node's site and its ports (the freezer drill's + 1000) |
| `config/` | The pieces' files. Relay knows Adam's phone, ana's, and one for everyone, which must stay quiet. Two of Helm's adapters are marked for exercises. Conn and Helm ask people to sign in |
| `setup/helm.yaml` | The house's light, which an owner approves |
| `drill.py` | The drill |

## Who is who

Adam, jean and ana sign in, with a stand-in for the provider in `drill/kit`. jo, sam and dee are made up: each has a token of their own at
Conn and Helm, and works with it. The drill has them try to act as somebody else, take the house's case and turn on its light, and each time a
piece says no.

## Run it

```bash
sigint/.venv/bin/python relay/drill/side-by-side/drill.py      # about a minute
```

## What it found

Before projects were kept apart, one alarm at the airport opened three cases and rang three people, Adam among them. The table of what leaked
is in [Three projects, one Ops OS](../../docs/ops-os/projects.md#what-leaks-between-projects-today).

What it doesn't check yet:

- The drill gives the oilfield's and the airport's rules names of their own, because two projects can't use the same one
  ([#454](https://github.com/areed145/relay/issues/454)).
- Conn's measures count all three projects together ([#457](https://github.com/areed145/relay/issues/457)).
