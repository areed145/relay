# The home stack: Release 1, the thin loop

Everything that runs Ops OS at the lake house, and the drill that proves the loop works. It lives in Relay's repo for
now (Release 1 planned a separate stack repo, issue #13); it can move out whole when that repo exists.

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
| `sample/ha-lake/` | A small recorded registry (a chest freezer, a fridge, a sump pump), for the drill and the tests |
| `sigint/alarms.yaml` | The home's alarm records: what each alarm means, what to do, and how fast (#47) |
| `sigint/assets.yaml` | Which Lattice devices Sigint watches, and their limits (#78) |
| `compose.yaml`, `home.env.example` | Lattice, InfluxDB, Sigint, Dispatch and Conn on the NUC, beside `deploy/docker-compose.hub.yml` |
| `run-local.sh`, `local/` | The same loop on one machine, from each repo's `.venv` |
| `drill.py` | The end-to-end test: a warm freezer pages the phone, is accepted or declined in Conn, and closes when it cools (#13) |
| `field/` | The work-site twin: a gas lift field, and a drill where a compressor trip cascades to 24 wells ([field/README.md](field/README.md)) |

## Run the drill on one machine

With the seven repos cloned side by side and `make install` run in each:

```bash
relay/stack/run-local.sh                         # NATS, Lattice, Relay, Dispatch, Conn; loads the sample registry
sigint/.venv/bin/python relay/stack/drill.py     # Sigint runs inside the drill (pip install -e relay in its venv)
relay/stack/run-local.sh stop
```

The drill warms the freezer twice. The first page is accepted and the second declined, and it checks every hop:
the alert on Relay, the triage case, the page with its link, the chain on Conn's case page, the label back in Sigint,
and the case closing when the freezer cools. It ends with the alarm KPIs: one true and one false alarm.

## Run it at the lake house

1. The hub: `deploy/docker-compose.hub.yml` with `deploy/hub.env` (#8). Point the `lake-ha` bridge and the pager
   at Home Assistant, and rename `mobile_app_adams_phone` to the phone's notify service.
2. Register each producer's kinds: `relay kinds --load ../sigint/src/sigint/kinds --push http://lake-nuc:8096` (and
   Lattice's `kinds/`), or keep the copies in `examples/kinds`.
3. `docker compose -f stack/compose.yaml --env-file stack/home.env up -d`, then load the registry with
   `docker compose -f stack/compose.yaml --env-file stack/home.env run --rm ha-registry`.
4. Put the real freezer's device id in `sigint/assets.yaml` (Home Assistant, Settings > Devices, the id in the
   address), and check its limit.
5. Open `http://lake-nuc:8110/m/` on the phone once and give it Conn's token.
6. Drill it for real: open the freezer lid for ten minutes, or run `drill.py --no-pager` against the NUC's URLs.
