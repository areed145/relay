# The home deployment

Two houses, one bus. The hub runs on the lake NUC (the weekend house) and the other house, `hewie`, runs a leaf node.
They link over Tailscale, so no port is open to the internet.

```mermaid
flowchart LR
  subgraph hewie[hewie: main house]
    HA2[Home Assistant] --> R2[Relay<br/>hewie-ha bridge]
    Z2[MQTT devices] --> N2
    R2 --> N2[NATS leaf<br/>JetStream domain hewie]
  end
  subgraph lake[lake: weekend house, NUC]
    HA1[Home Assistant] --> R1[Relay<br/>lake-ha bridge, guard,<br/>console :8096]
    Z1[MQTT devices] --> N1
    R1 --> N1[NATS hub<br/>JetStream domain lake]
  end
  N2 -- "leaf link :7422<br/>over Tailscale" --> N1
```

Everything is in `deploy/`:

| File | For |
|---|---|
| `nats/hub.twolinks.conf`, `nats/leaf.twolinks.conf` | The NATS servers: JetStream domains, MQTT, the leaf's two links, accounts and per-site permissions |
| `nats/hub.sitekeys.conf`, `nats/leaf.sitekeys.conf` | The same with one link, where old readings can hold up a new alarm after an outage ([Security](security.md#a-second-link-for-readings)) |
| `nats/hub.conf`, `nats/leaf.conf` | The same for houses that still link in with one password ([Security](security.md#a-key-for-each-sites-link)) |
| `relay.hub.yaml`, `relay.leaf.yaml` | Relay at each house |
| `docker-compose.hub.yml`, `docker-compose.leaf.yml` | NATS and Relay together, at each house |
| `hub.env.example`, `leaf.env.example` | The secrets each house needs |
| `relay.service` | Relay under systemd, if not in Docker |

## The hub, on the lake NUC

```bash
cd deploy
cp hub.env.example hub.env            # fill in: echo "p$(openssl rand -hex 24)" for each password, and the two HEWIE_ keys
docker compose -f docker-compose.hub.yml --env-file hub.env up -d
docker compose -f docker-compose.hub.yml exec relay relay check
```

`HEWIE_LINK_KEY` and `HEWIE_READINGS_KEY` are the public halves of the other house's keys, and NATS doesn't start without them. [Make them
there](security.md#a-key-for-each-sites-link) before the `up`, the second with `--readings`.

Start each password with a letter, as the `p` above does. NATS can take one that starts with a digit for a number, and then it
doesn't start.

Open `http://<lake NUC>:8096` for the [terminal console](../reference/console.md), on a computer or a phone. It asks for no
sign-in on the home network unless `LAKE_CONSOLE_SIGN_IN=true` is in `hub.env`. The web page is at `/web`. Ports 4222 (NATS), 1883 (MQTT), 7422 (the leaf link) and, if you turn it on, 8111 (ntfy) should
only be reachable on the LAN and the tailnet.

Pages go through Home Assistant's app at first. To get them without it, [turn on ntfy](page-people.md#at-the-lake-house).

## The leaf, at the other house

The leaf needs two ports at the hub, 7422 (the leaf link) and 8095 (Lattice). If a Tailscale policy limits what this
house may reach, let the leaf's machine, and no other, through to both first, since Lattice's console has no sign-in at the lake unless `LATTICE_CONSOLE_SIGN_IN=true` is in its `lake.env`.

```bash
cd deploy
cp leaf.env.example leaf.env          # and make its key: docs/how-to/security.md
docker compose -f docker-compose.leaf.yml --env-file leaf.env up -d
```

`HEWIE_HA_PORT` is 80 for a Home Assistant that listens there. At the hub, `relay streams --status` should show
`SITE_HEWIE` as a source of each domain stream with a lag of 0. That can take half a minute the first time.

Once it is linked, what the hub does for every site covers this house too:

- Its readings go into the historian, and count toward `LAKE_HA_MAX_BYTES`.
- Dispatch at the lake opens a case and pages when the house goes quiet for about 45 seconds, or runs out of room.
- Dispatch's `door-opened` and `door-closed` pages match `ha.*`, so this house's doors send them too.

## Home Assistant

Each house's Relay runs a Home Assistant bridge with a long-lived access token from that house's Home Assistant
(Profile, Security, Long-lived access tokens), in `LAKE_HA_TOKEN` or `HEWIE_HA_TOKEN`.

## Lattice, for entity ids

With Lattice beside the hub, every Home Assistant message carries the Lattice id of the thing it is about. Until it
runs, keep `LAKE_LATTICE=false` in `hub.env`, so the bridge doesn't look ids up and fill the log.

1. Start Lattice from the lattice repo, after the hub (it joins the hub's Docker network):

    ```bash
    cd lattice/deploy
    cp lake.env.example lake.env        # LATTICE_TOKEN: a new one; RELAY_TOKEN: the same as in hub.env
    docker compose -f docker-compose.lake.yml --env-file lake.env up -d
    ```

2. Put the same `LATTICE_TOKEN` in `hub.env`, with the homelab entity service's address in `ENTITY_SERVICE_URL`. From
   Relay's `deploy/`, see what its export would add, then load it:

    ```bash
    docker compose -f docker-compose.hub.yml --env-file hub.env run --build --rm entity-service --dry-run
    docker compose -f docker-compose.hub.yml --env-file hub.env run --rm entity-service
    ```

    This brings both houses' things, already matched across Home Assistant and Proxmox, with the names a person gave
    them and what each connects to. It is refused while the entity service can't read one of its sources. The dry run
    creates the empty namespace if it isn't there.

    Then load the lake's Home Assistant registry, which adds the device classes and units Sigint's limits need:

    ```bash
    docker compose -f docker-compose.hub.yml --env-file hub.env run --rm ha-registry
    ```

    It reads Home Assistant at `LAKE_HA_HOST` and `LAKE_HA_PORT`. Both write only to Lattice, and their records join on
    Home Assistant's ids. A second run with no changes adds nothing. A house
    without the entity service can load the registry alone.

    The other house's registry is loaded from its leaf, which can reach its Home Assistant:

    ```bash
    read -rs LATTICE_TOKEN && export LATTICE_TOKEN      # the one in hub.env, for these two commands only
    docker compose -f docker-compose.leaf.yml --env-file leaf.env run --build --rm ha-registry --dry-run
    docker compose -f docker-compose.leaf.yml --env-file leaf.env run --rm ha-registry
    unset LATTICE_TOKEN
    ```

    It never sends the ontology: the hub's loaders own it.

    Each load also gives the house the latitude and longitude that its Home Assistant has, under **Settings > System > General**, so
    that Conn's map can draw it. They go only into Lattice, where anyone who can read the namespace can read them. Never put them in a
    repository.

3. Set `LAKE_LATTICE=true` in `hub.env` and run `docker compose -f docker-compose.hub.yml --env-file hub.env up -d`.

New `ha.lake.state.changed` messages in the console now have an id under `entities`. Relay remembers each answer
for 10 minutes, so a device added later gets its id within 10 minutes of the next load.

The leaf asks the same Lattice, at `HEWIE_LATTICE_HOST`. Looking up an id needs no token unless Lattice protects its reads, so
Lattice's admin token stays out of `leaf.env`. While the link is down its messages go out
with the last ids it knew, or with none, and it tries Lattice again every 30 seconds.

### Load it every 10 minutes

Loaded by hand, Lattice is as fresh as the last time somebody did it. Once each load has run by hand, have it run by itself:

1. At the hub, put `loaders` in `COMPOSE_PROFILES` in `hub.env` (`ntfy,loaders` if ntfy is there), and start the two:

    ```bash
    docker compose -f docker-compose.hub.yml --env-file hub.env up -d --build --no-deps entity-service-sync ha-registry-sync
    docker compose -f docker-compose.hub.yml --env-file hub.env logs --tail 5 entity-service-sync ha-registry-sync
    ```

2. For the other house, give it a token that writes to the `home` namespace and nothing else, never the admin token: put
   `openssl rand -hex 24` in `LATTICE_HEWIE_TOKEN` in Lattice's `lake.env`, and restart Lattice with `up -d`. At the leaf, put
   the same value in `HEWIE_LATTICE_WRITE_TOKEN` in `leaf.env`, with `COMPOSE_PROFILES=loaders`, then:

    ```bash
    docker compose -f docker-compose.leaf.yml --env-file leaf.env up -d --build --no-deps ha-registry-sync
    docker compose -f docker-compose.leaf.yml --env-file leaf.env logs --tail 5 ha-registry-sync
    ```

Each run logs one line: `loaded:` with what changed, or `not loaded` with why. A run that isn't loaded changes nothing in Lattice,
and the next one tries again. That is so when:

- the entity service, Home Assistant or Lattice doesn't answer, or Home Assistant is still starting;
- the entity service couldn't read one of its own sources, or hasn't refreshed for an hour;
- Lattice has things of a kind from this source, such as Hewie's Proxmox guests or the lake's areas, and the load has none;
- the load has less than 80% of the records Lattice has from that source.

The last two can be true: a house's last area deleted, or an integration with many entities removed. They wait for a person, who
looks with `--dry-run` and then loads it once with `--force`:

```bash
docker compose -f docker-compose.hub.yml --env-file hub.env run --rm ha-registry --dry-run
docker compose -f docker-compose.hub.yml --env-file hub.env run --rm ha-registry --force
```

While loads keep failing, Lattice's console says on Home that the source hasn't synced for a day. Nothing pages about it yet
([#508](https://github.com/areed145/relay/issues/508)).

The scheduled loads leave the ontology as it is. After a change to `drill/freezer/lattice/home.yaml`, run `entity-service` once by
hand, which sends it. To stop the schedule, stop the services and take `loaders` out of `COMPOSE_PROFILES`.

A machine in Proxmox that is off for over an hour is not in the entity service's export, so it retires in Lattice
until it is back, with the same id.

## Checking the link-drop promise

Phase 1 is done when Home Assistant events from both houses arrive at the hub and survive a link drop. To see it:

1. In the console, follow `ha.*.state.changed`. Toggle a light at each house; both appear.
2. Stop the hub's NATS (`docker compose -f docker-compose.hub.yml stop nats`). Toggle lights at the other house.
   `relay replay 'ha.hewie.>' --since 10m` at the other house shows them stored there.
3. Start the hub's NATS again. Within seconds the Delivery tab shows the hewie source's lag fall to 0, and
   `relay replay 'ha.hewie.>' --since 10m` at the hub shows every toggle once.

`tests/test_topology.py` does the same with real NATS servers in CI.

## Moving the hub to the cloud later

Run the hub's compose file on the cloud node, point both leaf nodes (the lake NUC becomes a leaf too) at its
`HUB_LEAF_URL`, and run `relay streams --apply` there. Clients keep talking to their own house's NATS server.
