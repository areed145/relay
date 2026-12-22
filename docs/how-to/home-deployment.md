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
| `nats/hub.conf`, `nats/leaf.conf` | The NATS servers: JetStream domains, MQTT, the leaf link, accounts and per-site permissions |
| `relay.hub.yaml`, `relay.leaf.yaml` | Relay at each house |
| `docker-compose.hub.yml`, `docker-compose.leaf.yml` | NATS and Relay together, at each house |
| `hub.env.example`, `leaf.env.example` | The secrets each house needs |
| `relay.service` | Relay under systemd, if not in Docker |

## The hub, on the lake NUC

```bash
cd deploy
cp hub.env.example hub.env            # fill in: openssl rand -hex 24 for each password
docker compose -f docker-compose.hub.yml --env-file hub.env up -d
docker compose -f docker-compose.hub.yml exec relay relay check
```

Open `http://<lake NUC>:8096` for the [terminal console](../reference/console.md), on a computer or a phone. It asks for no
sign-in on the home network unless `LAKE_CONSOLE_SIGN_IN=true` is in `hub.env`. The web page is at `/web`. Ports 4222 (NATS), 1883 (MQTT) and 7422 (the leaf link) should
only be reachable on the LAN and the tailnet.

## The leaf, at the other house

```bash
cd deploy
cp leaf.env.example leaf.env          # HUB_LEAF_URL uses LEAF_NATS_PASSWORD from hub.env
docker compose -f docker-compose.leaf.yml --env-file leaf.env up -d
```

At the hub, `relay streams --status` should show `SITE_HEWIE` as a source of each domain stream with a lag of 0.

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

    Then load the lake's Home Assistant registry. It adds what the export lacks, such as the device classes and units
    Sigint's limits need, and leaves where each thing is to the entity service:

    ```bash
    docker compose -f docker-compose.hub.yml --env-file hub.env run --rm ha-registry
    ```

    Always run both. Between the two, or if the second one fails, an alarm on a room can be without its sensor. It lists
    each device the two have in different areas; its sensors stay in Home Assistant's. Afterwards, `sigint ops
    lattice-sync` shows what each alarm reads.

    It reads Home Assistant at `LAKE_HA_HOST` and `LAKE_HA_PORT`. Both write only to Lattice, and their records join on
    Home Assistant's ids. Run them again whenever devices change, in this order; a second run with no changes adds nothing. A house
    without the entity service can load the registry alone.

3. Set `LAKE_LATTICE=true` in `hub.env` and run `docker compose -f docker-compose.hub.yml --env-file hub.env up -d`.

New `ha.lake.state.changed` messages in the console now have an id under `entities`. Relay remembers each answer
for 10 minutes, so a device added later gets its id within 10 minutes of the next load.

## Checking the link-drop promise

Phase 1 is done when Home Assistant events from both houses arrive at the hub and survive a link drop. To see it:

1. In the console, follow `ha.*.state.changed`. Toggle a light at each house; both appear.
2. Stop the hub's NATS (`docker compose -f docker-compose.hub.yml stop nats`). Toggle lights at the other house.
   `relay replay 'ha.hewie.>' --since 10m` at the other house shows them stored there.
3. Start the hub's NATS again. Within seconds the Streams tab shows the hewie source's lag fall to 0, and
   `relay replay 'ha.hewie.>' --since 10m` at the hub shows every toggle once.

`tests/test_topology.py` does the same with real NATS servers in CI.

## Moving the hub to the cloud later

Run the hub's compose file on the cloud node, point both leaf nodes (the lake NUC becomes a leaf too) at its
`HUB_LEAF_URL`, and run `relay streams --apply` there. Clients keep talking to their own house's NATS server.
