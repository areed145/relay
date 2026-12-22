# The freezer drill: Release 1's thin loop at the lake house

Everything that runs Ops OS at the lake house, and the drill that proves the loop works. It lives in Relay's repo for
now (Release 1 planned a separate stack repo, issue #13); it can move out whole when that repo exists. The other
drills are beside it in `drill/` ([README](../README.md)).

```
Home Assistant ─▶ Relay (hub) ─▶ InfluxDB ─▶ Sigint ─▶ Relay ─▶ Dispatch ─▶ Relay pager ─▶ phone
      │                                         ▲                    ▲                       │
      └── registries ─▶ Lattice ── assets ──────┘                    └──── Conn ◀────────────┘
                                                      decline = false alarm ─▶ Sigint's label
```

| File | What it is |
|---|---|
| `lattice/home.yaml` | The `home` namespace's ontology: houses, floors, areas, devices and HA entities |
| `ha_registry.py` | Loads a house's Home Assistant registries into Lattice (#46) |
| `entity_service.py` | Loads the homelab entity service's export into Lattice: things matched across Home Assistant and Proxmox, and how they connect (#155) |
| `sample/ha-lake/` | A small recorded registry (a chest freezer, a fridge, a sump pump), for the drill and the tests |
| `sigint/alarms.yaml` | The home's alarm records: what each alarm means, what to do, and how fast (#47) |
| `sigint/assets.yaml` | Which Lattice devices Sigint watches, and their limits (#78) |
| `scenario.yaml` | The site and ports the drill kit starts, and what it onboards |
| `config/` | Relay, Dispatch and Conn for the drill on one machine |
| `compose.yaml`, `home.env.example` | Lattice, InfluxDB, Sigint, Dispatch and Conn on the NUC, beside `deploy/docker-compose.hub.yml` |
| `drill.py` | The end-to-end test: a warm freezer pages the phone, is accepted or declined in Conn, and closes when it cools (#13) |

## Run the drill on one machine

With the seven repos cloned side by side, `make install` run in each, and relay installed in Sigint's venv:

```bash
sigint/.venv/bin/python relay/drill/freezer/drill.py     # starts NATS, Lattice, Relay, Dispatch and Conn, onboards, runs
```

It starts from an empty state folder, onboards the house (every piece's kinds to Relay, the home ontology and the
sample registry to Lattice, the freezer's limits and alarm records to Sigint), and stops everything at the end. The
drill warms the freezer twice. The first page is accepted and the second declined, and it checks every hop:
the alert on Relay, the triage case, the page with its link, the chain on Conn's case page, the label back in Sigint,
and the case closing when the freezer cools. It ends with the alarm KPIs: one true and one false alarm.

## Run it at the lake house

1. The hub: `deploy/docker-compose.hub.yml` with `deploy/hub.env` (#8). Point the `lake-ha` bridge and the pager
   at Home Assistant, and rename `mobile_app_adams_phone` to the phone's notify service.
2. Register each producer's kinds: `relay kinds --load ../sigint/src/sigint/kinds --push http://lake-nuc:8096` (and
   Lattice's `kinds/`), or keep the copies in `examples/kinds`.
3. `docker compose -f drill/freezer/compose.yaml --env-file drill/freezer/home.env up -d`, then load the registry
   with `docker compose -f drill/freezer/compose.yaml --env-file drill/freezer/home.env run --rm ha-registry`.
4. Put the real freezer's device id in `sigint/assets.yaml` (Home Assistant, Settings > Devices, the id in the
   address), and check its limit.
5. Open `http://lake-nuc:8110/m/` on the phone once and give it Conn's token.
6. Drill it for real: open the freezer lid for ten minutes.
