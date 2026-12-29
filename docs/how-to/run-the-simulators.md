# Run the simulators beside the homes

The synthetic oilfield and airport, for good, on the Ops OS that the homes use. [Three projects, one Ops OS](../ops-os/projects.md) says why, and
[the simulation kit](https://github.com/areed145/relay/tree/main/sim/kit) what each one is. The simulators, their two small Relays and their historian run on a
machine of their own, from `deploy/sims`. At the hub, `deploy/sims/lake` is what each piece gains.

The hub's pieces have to have the project picker ([#550](https://github.com/areed145/relay/issues/550)), Sigint above all: an older one refuses a folder that
says it is an `exercise`. Update them first, and give Relay every file of `examples/kinds`.

## Set it up

1. **The machine.** 2 cores, 4 GB of memory and 64 GB of disk, with Docker and this repo. Its firewall lets it out only to the hub's machine, on 7422
   (NATS), 8095 (Lattice), 8100 (Dispatch), 8102 (Helm) and 8110 (Conn), and lets only the hub's machine in, on 8086 (their historian), 8830 and 8930 (their
   equipment and phones). It needs the internet only to build. Without it,
   build the images on another machine and copy them over with `docker save` and `docker load`.
2. **The keys.** On the hub's machine, in this repo. It shows none of them:

    ```bash
    python3 deploy/sims/keys.py --hub 192.0.2.10 --sims 192.0.2.20
    ```

    Move `deploy/sims/sims.env` to the same place on the new machine. `deploy/sims/lake/sims.env` stays. Neither goes in Git.

3. **Build it,** and don't start it yet: `docker compose -f deploy/sims/compose.yaml build`
4. **What the hub gains.** `add.py` reads each piece's own file, adds the two sites and writes the result to another folder. It stops, and writes nothing, when
   a name is taken, such as a real person called `mia`. It needs Python with PyYAML, which Relay's image has:

    ```bash
    python3 deploy/sims/add.py --to /srv/sims nats=hub.conf relay=relay.yaml helm=helm.yaml dispatch=dispatch.yaml conn=conn.yaml
    ```

    Run it again whenever one of those files changes.

5. **Start the hub's pieces with it.** Two files in `deploy/sims/lake` have each piece read its new one: `compose.relay.yaml` for NATS and
   Relay, `compose.pieces.yaml` for Sigint, Helm, Dispatch and Conn. Add each to the Compose file those run from, or both when that is the same file:

    ```bash
    export LAKE_CONFIGS=/srv/sims RELAY_REPO=/srv/relay
    docker compose -f docker-compose.hub.yml -f $RELAY_REPO/deploy/sims/lake/compose.relay.yaml --env-file hub.env up -d
    docker compose -f compose.yaml -f $RELAY_REPO/deploy/sims/lake/compose.pieces.yaml up -d
    ```

    NATS and Relay restart, so no alarm gets through for a moment. Then check that the other houses are online.

6. **Send both sites' folders,** before the simulators start. Until Dispatch knows that a site is made up, it takes it for one of the homes. The oilfield is
   drawn at the size that `WELLS` in `sims.env` says:

    ```bash
    python sim/northfield/grow.py --wells 200 --to /srv/field --without-seer
    for site in /srv/field sim/airport; do python tools/onboard.py $site --check && python tools/onboard.py $site; done
    ```

    `--without-seer` leaves out the field's made-up lessons and the step in each case that Seer does. Seer keeps every project's lessons together and also
    picks them by their words, so the homes' answers could draw on the field's ([#457](https://github.com/areed145/relay/issues/457)). And where Seer
    doesn't work Dispatch's tasks (`dispatch` in its config), a case would wait at that step for good
    ([dispatch#152](https://github.com/areed145/dispatch/issues/152)).

    [Onboard a site](onboard-a-site.md) has the addresses and tokens it needs. Dispatch's and Helm's are in `lake/sims.env`.

7. **Start the simulators:** `docker compose -f deploy/sims/compose.yaml up -d`. The oilfield first writes a month of history, over nine million readings, which
   takes several minutes, and `northfield-sim` is `unhealthy` until then. It starts over if it is stopped before that is done.

Something goes wrong at each site about once a week. `docker compose -f deploy/sims/compose.yaml exec harbor-sim cat /var/lib/relay/report.md` has the scores.

## Bring in a newer version

Pull the repository on the simulators' machine and on the hub, send both sites' folders again as in step 6, and start the simulators again. When a site's world has
other things in it than before, its simulator stops and says that what it kept is of an older version. Begin that site anew, which keeps what it was under a name:

```bash
C="docker compose -f deploy/sims/compose.yaml"
$C stop northfield-sim
$C run --rm --no-deps northfield-sim python /relay/sim/kit/anew.py /relay/sim/northfield --state /var/lib/relay --keep oilfield
$C up -d northfield-sim
$C restart northfield-relay                                 # it reads what the control system has when it starts
```

It copies the site's readings to a bucket of their own, `northfield-oilfield`, counts both, and takes them out of the live one only when none is missing. The other
site's stay as they are. Then the simulator writes a new month of history. To go back, stop the simulator, run
`anew.py` with `--back oilfield --keep gasfield`, check out the older commit, start the simulator, and send the older folder to the hub. The live bucket keeps 120
days, so readings older than that can't come back to it.

The field became a shale gas field in December 2026 ([#626](https://github.com/areed145/relay/issues/626)), so it needs this once. Add `--shrink`
to `onboard.py` if it says that more than half of the records would go.

## Switch it off, or take it away

- **Off:** stop the machine, or `docker compose -f deploy/sims/compose.yaml stop`. The hub says that both sites are quiet, and nobody is paged. Started again,
  the world catches up.
- **Away:** stop it, take both setups out of Helm (`DELETE /api/setups/<site>`, with `ONBOARD_HELM_TOKEN`)
  and Sigint (`DELETE /ops/setups/<site>`, with its own key), and start the hub's pieces without
  the two added files. Remove the setups first, since Helm takes that only from a caller they add. Leave Dispatch's: they mark the old cases as an exercise.

## What the simulators' machine can do

Its keys can't change anything real. On NATS it speaks and hears only as its two sites, so it can't send as a house, read one, overhear or forge what
the hub's pieces answer each other, or delete a stream of the hub's. At Dispatch and Helm it can only read, which includes the houses' cases. At Conn it acts as the made-up people, and Dispatch and Helm refuse them what is real.
