# The lake house drill: Release 1's thin loop

Everything that runs Ops OS at the lake house, and the drill that proves the loop works. The alarm is the kitchen dropping
below 60 °F, the lake house's first; the folder keeps the name of the freezer alarm it started with. It lives in Relay's repo for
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
| `lattice/home.yaml` | The `home` namespace's ontology: houses, floors, areas, devices and HA entities, where they are (`location`) and how they connect (`network`) |
| `ha_registry.py` | Loads a house's Home Assistant registries into Lattice (#46), once or `--every 10m` (#557) |
| `entity_service.py` | Loads the homelab entity service's export into Lattice: things matched across Home Assistant and Proxmox, and how they connect (#155), once or `--every 10m` (#557) |
| `sample/ha-lake/` | A small recorded registry (a kitchen sensor, a chest freezer, a fridge, a sump pump, a lock, a light), for the drill and the tests |
| `sigint/alarms.yaml` | The home's alarm records: what each alarm means, what to do, and how fast (#47) |
| `sigint/assets.yaml` | Which Lattice devices Sigint watches, and their limits (#78) |
| `scenario.yaml` | The site and ports the drill kit starts |
| `site.yaml`, `setup/` | What `tools/onboard.py` sends to each piece: Dispatch's processes, people and rotas, and where the rest is |
| `config/` | Relay, Dispatch and Conn for the drill on one machine |
| `compose.yaml`, `home.env.example` | Lattice, InfluxDB, Sigint, Dispatch and Conn on the NUC, beside `deploy/docker-compose.hub.yml` |
| `drill.py` | The end-to-end test: a cold kitchen pages the phone, is accepted or declined in Conn, and closes when it warms up (#13) |

## Run the drill on one machine

With the seven repos cloned side by side, `make install` run in each, and relay installed in Sigint's venv:

```bash
sigint/.venv/bin/python relay/drill/freezer/drill.py     # starts NATS, Lattice, Relay, Dispatch and Conn, onboards, runs
```

It starts from an empty state folder, onboards the house (every piece's kinds to Relay, the home ontology and the
sample registry to Lattice, the kitchen's limits and alarm records to Sigint), and stops everything at the end. The
drill first checks that 60 °F itself and a 10 minute dip open nothing, then cools the kitchen twice. The first page is
accepted and the second declined, and it checks every hop: the alert on Relay, the triage case, the page with its
link, the chain on Conn's case page, the label back in Sigint, and the case closing when the kitchen warms up. Between
the two, the kitchen gets cold again within the hour, which must open a second case and page again.

Then the sensor goes silent for six hours, which pages too. Its repair is put off with a limit to keep until then: the
alarm is out of service with that reason, a handover lists it, and on its day (25 seconds here) the repair is late and
pages ([#68](https://github.com/areed145/relay/issues/68)). Last, the drill swaps the kitchen's sensor in the registry,
and the alarm follows with no change to Sigint's files.

Then the front door: opening and closing it is one quiet page each and no case, and left open it alarms after 10 minutes
though it sends nothing more. The UPS on battery alarms after 2 minutes. Shelved while somebody tests the
breaker, it pages nobody, and comes back by itself when the time is up ([#54](https://github.com/areed145/relay/issues/54)). A UPS behind a battery power station
doesn't notice a power cut until that is empty, so two things on wall power, a speaker and a thermostat, that stop answering
for 5 minutes while the router on the rack's batteries still does say that the power is probably out. One of them alone says
nothing, and nor does the router restarting. Any of the three unavailable for a day is a quiet page. If the router drops during a
cut the alarm closes, and opens again 5 minutes after it is back. A night below 40 °F is a quiet page. So is
the bedroom's sensor going silent, and the door's or the UPS's being unavailable for a day: of the sensors, only a room's
that an alarm reads, like the kitchen's, pages out loud. A door nobody uses for a day says nothing, because Relay reads it
again each hour.

Then a person makes an alarm in Conn for the chest freezer, chooses who hears about it, runs it on trial, turns it on and
takes it away again, with no file edited and nothing restarted. They also change which phone rings, send it a test page and
say it arrived, and the next alarm rings only that phone. Another alarm they make watches three things: the front door open
and freezing outside, unless the house is on battery. It opens one alert once both have lasted and the power is back, closes
it when the door shuts, and with the thermometer silent it opens nothing and says why. Then the house goes from home to away:
an alarm for each mode watches the same door, only the one that applies pages, and the other pages when everyone leaves with
the door still open. One that opened while they were away is told though somebody is home before Sigint looks, and an alarm
for no mode in particular pages every time. Then come the alarm KPIs: one true and one false alarm. Then a cold
kitchen starts steps of its own instead of the usual ones, Conn shows them all on its case, and a person adds one: the case that is open keeps its steps, and the next one follows the new ones.

At the end the fridge is sold while its alarm is on ([#381](https://github.com/areed145/relay/issues/381)). Here `sigint serve` reads the
historian on its own schedule, as at the lake. Once the fridge is retired in Lattice, Sigint stops watching it within seconds and closes the
alert as `retired`. The case stays open for a person, and Conn says on it who retired the fridge and why.

## Run it at the lake house

1. The hub: `deploy/docker-compose.hub.yml` with `deploy/hub.env` (#8). Point the `lake-ha` bridge and the pager
   at Home Assistant, and rename `mobile_app_adams_phone` to the phone's notify service.
2. Register each producer's kinds: `relay kinds --load ../sigint/src/sigint/kinds --push http://lake-nuc:8096` (and
   Lattice's `kinds/`), or keep the copies in `examples/kinds`.
3. `docker compose -f drill/freezer/compose.yaml --env-file drill/freezer/home.env up -d`, then load the registry
   with `docker compose -f drill/freezer/compose.yaml --env-file drill/freezer/home.env run --rm ha-registry`.
4. In Home Assistant, give the kitchen's temperature sensor the area Kitchen (Settings > Devices). If the area has more
   than one temperature sensor, or one that two integrations report, name the one to use: Settings > Areas, edit the
   area, Temperature sensor. `sigint ops lattice-sync` then shows `lake-kitchen` active, or says what is in the way.
   The limit in `sigint/assets.yaml` is in the unit Home Assistant reports: 60 for °F, 15.6 for °C. Take out the assets
   the house doesn't have, such as the sample fridge, and put your own entity ids in the rest. Give each outside door
   an entry like the front door's. `deploy/relay.hub.yaml` writes a door's `on` and a UPS's `OB` as numbers for them.
   `lake-wall-power` needs Home Assistant's Ping integration on three things, each with a reserved address: two of different kinds
   on wall power that nothing backs up, and one on the rack's batteries. Take it out if you have no such things.
5. Open `http://lake-nuc:8110/m/` on the phone once and give it Conn's token.
6. Drill it for real: set the limit a few degrees above the room's temperature, wait for the page (15 minutes, and at
   least two readings below the limit), then put it back to 60.
