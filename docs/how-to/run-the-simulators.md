# Run the simulators beside the homes

The synthetic oilfield, airport and offshore field, for good, on the Ops OS that the homes use. [Three projects, one Ops OS](../ops-os/projects.md) says why, and
[the simulation kit](https://github.com/areed145/relay/tree/main/sim/kit) what each one is. The simulators, their small Relays and their historian run on a
machine of their own, from `deploy/sims`. At the hub, `deploy/sims/lake` is what each piece gains.

The hub's pieces have to have the project picker ([#550](https://github.com/areed145/relay/issues/550)), Sigint above all: an older one refuses a folder that
says it is an `exercise`. Helm, Dispatch, Conn and Sigint also have to know `exercises` on a caller
([helm#103](https://github.com/areed145/helm/issues/103), [dispatch#174](https://github.com/areed145/dispatch/issues/174),
[conn#282](https://github.com/areed145/conn/issues/282), [sigint#201](https://github.com/areed145/sigint/issues/201)), or they don't start. Dispatch also has to know `routines` and `findings`
([#791](https://github.com/areed145/relay/issues/791)), or it refuses both sites' setups. Update them first, and give Relay every file of `examples/kinds`.

## Set it up

1. **The machine.** 2 cores, 4 GB of memory and 64 GB of disk, with Docker and this repo. Its firewall lets it out only to the hub's machine, on 7422
   (NATS), 8095 (Lattice), 8100 (Dispatch), 8102 (Helm) and 8110 (Conn), and lets only the hub's machine in, on 8086 (their historian), 8830, 8930 and 9130 (their
   equipment and phones). It needs the internet only to build. Without it,
   build the images on another machine and copy them over with `docker save` and `docker load`.
2. **The keys.** On the hub's machine, in this repo. It shows none of them:

    ```bash
    python3 deploy/sims/keys.py --hub 192.0.2.10 --sims 192.0.2.20
    ```

    Move `deploy/sims/sims.env` to the same place on the new machine. The files in `deploy/sims/lake` stay: one for each piece, with the keys that its
    own settings name, and `onboard.env` for step 7. None goes in Git.

3. **Badge,** which has the list of who acts at the made-up sites. It is a container of its own at the hub, and Dispatch goes by its list for these sites. Give Badge
   `deploy/sims/lake/badge.env` as its `deploy/lake.env`, and start it as its own *Run it beside the other pieces* says. Without Badge, take `badge` out of
   `deploy/sims/lake/dispatch.yaml` before step 5: with it there, Dispatch takes neither site's setup.
4. **Build it,** and don't start it yet: `docker compose -f deploy/sims/compose.yaml build`
5. **What the hub gains.** `add.py` reads each piece's own file, adds the made-up sites and writes the result to another folder. It stops, and writes nothing, when
   a name is taken, such as a real person called `mia`. It needs Python with PyYAML, which Relay's image has:

    ```bash
    python3 deploy/sims/add.py --to /srv/sims nats=hub.conf relay=relay.yaml helm=helm.yaml dispatch=dispatch.yaml conn=conn.yaml \
        sigint=access.yaml
    ```

    NATS's is the one that `HUB_CONF` names in `hub.env`: `nats=hub.twolinks.conf` where the houses have [keys of their own](security.md#a-key-for-each-sites-link).
    Without `NATS_TAG` 2.14.10 or later at the hub, part of the simulators' limits are left to their own machine.
    Before you run it at a hub that is already running, [update Relay there](security.md#a-key-for-each-sites-link): an older one copies nothing over the simulators' link.
    Sigint's is the file that its `SIGINT_ACCESS` names. Without one, leave the name out: `sigint=`. Its `SIGINT_API_KEY` goes on working beside it.
    A Sigint that has neither a key nor such a file lets everyone in, and with these callers it no longer does: first give it a `SIGINT_API_KEY`, and the
    same one to whatever reads it, such as Conn and Seer.

    Run it again whenever one of those files changes.

6. **Start the hub's pieces with it.** Two files in `deploy/sims/lake` have each piece read its new one: `compose.relay.yaml` for NATS and
   Relay, `compose.pieces.yaml` for Sigint, Helm, Dispatch and Conn. Add each to the Compose file those run from, or both when that is the same file:

    ```bash
    export LAKE_CONFIGS=/srv/sims RELAY_REPO=/srv/relay
    docker compose -f docker-compose.hub.yml -f $RELAY_REPO/deploy/sims/lake/compose.relay.yaml --env-file hub.env up -d
    docker compose -f compose.yaml -f $RELAY_REPO/deploy/sims/lake/compose.pieces.yaml up -d
    ```

    NATS and Relay restart, so no alarm gets through for a moment. Then check that the other houses are online.

7. **Send each site's folder,** before the simulators start. Until Dispatch knows that a site is made up, it takes it for one of the homes. The oilfield is
   drawn at the size that `WELLS` in `sims.env` says:

    ```bash
    python sim/northfield/grow.py --wells 200 --to /srv/field --without-seer
    python sim/kit/lean.py sim/ocant --to /srv/ocant
    for site in /srv/field sim/airport /srv/ocant; do python tools/onboard.py $site --check && python tools/onboard.py $site; done
    ```

    `--without-seer`, and `lean.py` for the offshore field, leave out a field's made-up lessons and the step in each case that Seer does. Seer keeps every project's lessons together and also
    picks them by their words, so the homes' answers could draw on the field's ([#457](https://github.com/areed145/relay/issues/457)). And where Seer
    doesn't work Dispatch's tasks (`dispatch` in its config), a case would wait at that step for good
    ([dispatch#152](https://github.com/areed145/dispatch/issues/152)).

    [Onboard a site](onboard-a-site.md) has the addresses and tokens it needs. Badge's, Dispatch's, Helm's and
    Sigint's are in `lake/onboard.env`. Its
    `ONBOARD_LATTICE_TOKEN` works only once [Lattice asks who reads](#have-lattice-ask-who-reads). Until then, use the token that the hub's Lattice takes for
    writing. `--check` only reads, so it doesn't notice a wrong one.

8. **Start the simulators:** `docker compose -f deploy/sims/compose.yaml up -d`. The oilfield first writes a month of history, over eighteen million readings.
   It waits whenever the historian holds too much of it in memory, so that takes about ten minutes,
   and `northfield-sim` is `unhealthy` until then. It starts over if it is stopped before that is done.

Something goes wrong at each site about once a week. `docker compose -f deploy/sims/compose.yaml exec harbor-sim cat /var/lib/relay/report.md` has the scores.

## Add the offshore field to a hub that runs the other two

For a hub that has run the oilfield and the airport for a while, and whose Dispatch [goes by Badge](#have-dispatch-go-by-badge) already. Neither of the other sites changes, and no home does.
Do it while neither has an open case, since their hub's pieces start again.

1. **Room.** The simulators' machine needs about 400 MB of memory more, and its firewall has to let the hub's machine in on 9130 too.
2. **Pull this repository** on both machines. At the hub, run `python3 deploy/sims/keys.py --more`. It adds the new crew's eight keys, changes none and shows none.
   Add what is in `deploy/sims/sims.more.env` to `sims.env` on the simulators' machine, then remove that file.
3. **Badge** has to take the new site from its two callers: its own settings name the sites of each. Start it with them, and send it the new crew (step 5) before you go on:
   a Dispatch that asks Badge for a site it has no list of isn't healthy, and takes no setup of that site.
4. **Run `add.py` again** as in step 5 above, and see that each new file differs from the last only by what has `ocant`, `offshore` or the crew's names in it. Keep the last ones.
   Start NATS, Relay, Helm, Dispatch, Conn and Sigint with them, as in step 6. Check that the houses and the other two sites are online. Where
   [Lattice asks who reads](#have-lattice-ask-who-reads), it needs its new file too, and the hub's own pieces have to be let into `offshore`.
5. **Send the folder,** before its simulator starts, so that nobody takes the site for a home. For step 3, only Badge's part, with `PUT /api/setups/ocant`:

    ```bash
    python sim/kit/lean.py sim/ocant --to /srv/ocant
    python tools/onboard.py /srv/ocant --check && python tools/onboard.py /srv/ocant
    ```

    Leave out `DOSSIER_URL`, unless its settings have the folder `ocant` and the database `ocant-records`.
6. **See who would be paged** before there is anything to page about: for each of its four roles, Dispatch's `GET /api/on-call` has only the made-up crew.
7. **Start it:** `docker compose -f deploy/sims/compose.yaml up -d ocant-nats ocant-relay ocant-sim`. It first writes ten days of history.

To go back, stop those three, take its setup out of Helm (`DELETE /api/setups/ocant`) and Sigint (`DELETE /ops/setups/ocant`), and start the hub's pieces with the
files you kept.

## Let people practice there

A person who signs in to Conn can [start an upset and answer it](https://areed145.github.io/conn/how-to/practice/) at any of the three sites ([#745](https://github.com/areed145/relay/issues/745)).
A new set of keys has what it needs. A hub from before it needs this once:

1. **Update Dispatch and Conn first.** An older Conn refuses to start with `practice` in its file, and an older Dispatch doesn't page a real person for an exercise.
2. **Pull this repository** on both machines. At the hub, run `python3 deploy/sims/keys.py --more`. It adds `SIMS_PRACTICE_TOKEN` and `SIMS_URL` to `lake/conn.env`, changes no key and shows none.
   Add what is in `deploy/sims/sims.more.env` to `sims.env` on the simulators' machine, then remove that file.
3. **Run `add.py` again** as in step 5 of the setup, and start Conn with the new file, as in step 6. The hub's machine has to reach 8830, 8930 and 9130 there, as Helm does already.
4. **Start the simulators again:** `docker compose -f deploy/sims/compose.yaml up -d --force-recreate northfield-sim harbor-sim ocant-sim`. Each goes on from where it was.

**Practice** is then on the phone's first page in Conn. To switch it off, take `SIMS_PRACTICE_TOKEN` out of `lake/conn.env` and recreate
Conn's container: a site without its key isn't offered. Don't take `practice` out of Conn's file, as the next run of `add.py` puts it back. `keys.py --more` makes a
new key, which the simulators need too.

## Bring in a newer version

!!! warning "Conn first"
    Since January 2027 the files have made-up cameras for Conn, at all three sites ([#746](https://github.com/areed145/relay/issues/746)), and a Conn that doesn't know `cameras` and their `page` won't start with them. Update Conn
    before you run `add.py` again. Run `keys.py --more` too, which gives Conn the address of the simulators' machine. Without that address Conn starts and leaves the cameras out.

A hub from before January 2027 first reads [From one file of keys to one for each piece](#from-one-file-of-keys-to-one-for-each-piece).

Pull the repository on the simulators' machine and on the hub, send each site's folder again as in step 7, and start the simulators again. When a site's world has
other things in it than before, its simulator stops and says that what it kept is of an older version. Begin that site anew, which keeps what it was under a name:

```bash
C="docker compose -f deploy/sims/compose.yaml"
$C up -d historian                                           # with the settings that keep its memory down, if they are new
$C stop northfield-sim
$C run --rm --no-deps northfield-sim python /relay/sim/kit/anew.py /relay/sim/northfield --state /var/lib/relay --keep oilfield
$C up -d northfield-sim
$C restart northfield-relay                                 # it reads what the control system has when it starts
```

It copies the site's readings to a bucket of their own, `northfield-oilfield`, compares both day by day, and takes them out of the live one only when none is missing.
The other site's stay as they are. It works in small pieces, and goes on where it stopped when you run it again. Then the simulator writes a new month of history.

To go back, stop the simulator, run `anew.py` with `--back oilfield --keep gasfield`, check out the older commit, start the simulator, and send the older folder
to the hub. If the simulator was stopped before its new month was done, there is nothing to keep yet: use `--back oilfield` alone, which also takes away what was
written of that month. The live bucket keeps 120 days, so readings older than that can't come back to it.

The field became a shale gas field in December 2026 ([#626](https://github.com/areed145/relay/issues/626)), so it needs this once. Add `--shrink`
to `onboard.py` if it says that more than half of the records would go.

### Have Dispatch go by Badge

For a hub that ran the simulators before Badge (January 2027). Badge has both crews before Dispatch asks for them, so nobody's shift is without a name.

1. Pull this repository at the hub, and run `python3 deploy/sims/keys.py --more`. It adds Badge's three keys, changes none, and shows none.
2. Start Badge with `lake/badge.env`, as in step 3 above.
3. Send both sites' folders with `BADGE_URL` and `ONBOARD_BADGE_TOKEN` set, as in step 7. Draw the field again first, so that its folder has `setup/badge.yaml`:
   the same `--wells` as before.
4. Run `add.py` again as in step 5, and start Dispatch with the new file. Its `/api/info` then says `badge: {sites: [northfield, harbor, ocant, lake], away: null, off: []}`.

To go back, take `badge` out of `deploy/sims/lake/dispatch.yaml` and do step 4 again. Dispatch then goes by the two sites' setups, as it did.

`lake` is the hub's own site, whose people came to Badge from Pocket ID. Leave it out at a hub whose Badge has nobody real. Dispatch doesn't take a list that leaves a role without anybody, so whoever is on call
stays so until Badge has them.

### From one file of keys to one for each piece

A hub that was set up before January 2027 has every key in `deploy/sims/lake/sims.env`. The callers in `deploy/sims/lake` now say which sites they are for
(`exercises`), which an older piece refuses to start with. The new Compose files also need the new files of keys. So the order is:

1. Before you pull this repository at the hub, and while neither site has an open case, update Helm, then Dispatch, Conn and Sigint.
2. Pull this repository there, and run `python3 deploy/sims/keys.py --split`. It keeps every key, makes the new ones and shows none.
3. Run `add.py` again as in step 5, with Sigint's own file if it has one (`sigint=` alone would leave its callers out), and start the pieces as in step 6.
4. `python tools/onboard.py <site> --check` for both sites, with the keys of `lake/onboard.env`. Then remove `lake/sims.env`.

## Have Lattice ask who reads

Lattice lets anyone who reaches it read, unless its own settings say otherwise. `deploy/sims/lake/lattice.yaml` has what they gain for the sites: a token
that reads their namespaces, `field`, `airfield` and `offshore`, for the simulators and Helm, and one that also writes there, for `tools/onboard.py`. Every read then
needs a token, unless Lattice's own file says `protect_reads: false` (step 4). So do this last, and by itself:

1. Give every other reader a token of its own, or the one it writes with: the hub's Relay, Sigint, Dispatch, Helm, Seer and Conn, and each house's Relay. In
   Dispatch's own file that is `lattice.token`. A client's token reads only the namespaces it lists, so those of the hub's pieces need `field`,
   `airfield` and `offshore` too.
2. On the simulators' machine, `LATTICE_TOKEN` in `sims.env` is the hub's `SIMS_LATTICE_TOKEN`. A new set of keys has it already.
3. `add.py --to /srv/sims lattice=lattice.yaml`, and start Lattice with that file and `lake/lattice.env`.
4. If Lattice's own file says `protect_reads: false`, reading is still open: take that line out, once every reader has its token, and do step 3 again.
5. Check that each piece still shows the names of its things. If one doesn't, start Lattice with its own file again.

## Switch it off, or take it away

- **Off:** stop the machine, or `docker compose -f deploy/sims/compose.yaml stop`. The hub says that both sites are quiet, and nobody is paged. Started again,
  the world catches up.
- **Away:** stop it, take both setups out of Helm (`DELETE /api/setups/<site>`, with `ONBOARD_HELM_TOKEN`)
  and Sigint (`DELETE /ops/setups/<site>`, with `ONBOARD_SIGINT_TOKEN`), and start the hub's pieces without
  the two added files. Remove the setups first, since Helm takes that only from a caller they add. Leave Dispatch's: they mark the old cases as an exercise.

## What the simulators' machine can do

Its keys can't change anything real. On NATS it speaks and hears only as its sites, so it can't send as a house, read one, overhear or forge what
the hub's pieces answer each other, or delete a stream of the hub's. At Dispatch and Helm it can only read, and only what is its sites'. At Conn it acts as the
made-up people, each at their own site, and Conn, Dispatch and Helm refuse them everything else. The key that Conn asks them with for a practice opens nothing at the hub. At Lattice it reads what anyone on the network can, or only
its own namespaces once Lattice asks who reads.

Each of the hub's pieces has the keys that it needs for this and no other. The key that `tools/onboard.py` sends a site's folder with works for these sites
only.
