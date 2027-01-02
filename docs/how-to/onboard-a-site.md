# Onboard a site

A site is a folder. `tools/onboard.py` sends each part of it to the piece that owns it, over that piece's own API, with no
config file to edit on any node and nothing to restart. Run it as often as you like: every step replaces what the last
run sent, so a second run changes nothing.

## The folder

```text
sites/hewie/
  site.yaml             # what there is, and where
  lattice/house.yaml    # the ontology of its namespace
  register/             # its things: elements.csv and attributes.csv, or your own loader. places.geojson puts them on the map, details.csv says what is known of them, labels.csv what people call each reading
  setup/dispatch.yaml   # processes, triggers, roles, rotas, escalation and page rules
  setup/helm.yaml       # policies, routes and roles
  sigint/assets.yaml    # what Sigint watches, and the limits
  sigint/alarms.yaml    # what each alarm means and what to do
  seer/lessons.yaml     # what is known already
```

```yaml
# site.yaml
site: hewie
lattice:
  namespace: house
  ontology: lattice/house.yaml
  register: register               # or add loader: my_register.py
badge: setup/badge.yaml             # an exercise only
dispatch: setup/dispatch.yaml
helm: setup/helm.yaml
sigint: {assets: sigint/assets.yaml, alarms: sigint/alarms.yaml}
seer: seer/lessons.yaml
dossier: documents.yaml
```

The `namespace` is the site's **project**: Dispatch, Helm and Sigint are all told it, and a rule in this folder is only for alarms, people and
things of sites in the same one ([decision 22](../explanation/decisions/0022-a-project-is-a-namespace.md)). Without a `lattice` part the site is in
the node's own project. Two houses that should hear each other's alarms share a namespace.

A part you leave out leaves that piece alone. The folders in
[`drill/`](https://github.com/areed145/relay/tree/main/drill) are working examples: a house, a gas lift field, an airport
tower, a second house behind a hub, a well pad that works alone, and an operations center.

| Part | What goes in it |
|---|---|
| `lattice` | `register` is a folder of CSV files, described in [`tools/register.py`](https://github.com/areed145/relay/blob/main/tools/register.py). For any other source, `loader` names a Python file in the folder with `load(site, path)` that returns one Lattice source. Leave out `register` when something else already fills the namespace |
| `dispatch` | The [setup Dispatch takes](https://areed145.github.io/dispatch/how-to/set-up-a-site/) |
| `badge` | Who acts at a made-up site: its `people`, `agents` and `services` ([decision 32](../explanation/decisions/0032-badge-says-who-is-acting.md)). Only with `exercise: true`; real people come from your sign-in. Where `BADGE_URL` isn't set, this part is left out with a line that says so |
| `helm` | The [setup Helm takes](https://areed145.github.io/helm/how-to/set-up-a-site/) |
| `sigint` | The same two files that `SIGINT_LATTICE_ASSETS` and `SIGINT_ALARMS` name. The assets file's `lattice` and the records' `targets` belong to the node, so they aren't sent. `historian` names the one the site's readings are in, when that isn't the node's ([below](#a-historian-of-its-own)). `second_person` in the alarms file lists the alarms that [one person can't turn off](#what-takes-two-people) |
| `dossier` | The [setup Dossier takes](../explanation/decisions/0024-the-eighth-piece-dossier.md): which documents and tables to read, and how things are written in them. Where `DOSSIER_URL` isn't set, this part is left out with a line that says so |
| `seer` | `lessons`, each with a `title` of its own, a `body`, `tags`, and the `entities` it is about as Lattice references |

## What takes two people

A site can list what one person can't turn off or loosen alone ([decision 40](../explanation/decisions/0040-two-people-to-weaken-a-protection.md)). Nothing is listed until
its folder says so, so leave it out at a house or a site that one person often looks after.

| In | What it lists |
|---|---|
| `sigint/alarms.yaml` | The alarms that take two people to turn off or loosen, as Sigint names them, and the `longest` that one may be off |
| `setup/dispatch.yaml` | The alarms that take two people to shelve or put off, and the `rules` and `processes` that page somebody |
| `setup/helm.yaml` | The `policies` that take two people to loosen |

```yaml
second_person: {alarms: [header-low], longest: 12h}     # in both Sigint's file and Dispatch's
```

List an alarm in both, or one person can still shelve it. The pages of [Sigint](https://areed145.github.io/sigint/explanation/ops-os/),
[Dispatch](https://areed145.github.io/dispatch/explanation/shelving/#a-second-person) and [Helm](https://areed145.github.io/helm/explanation/policies/#a-second-person) have the rest.
The site needs at least two people who may agree, or nothing that is listed can ever be turned off. The gas lift drill's field does this.

Nobody is paged about an alarm in Sigint that waits, or one that somebody else turned on again, until a page rule in `setup/dispatch.yaml` says who is. These two do, as at the
drill's field. Dispatch pages about its own changes by itself when its list names a `role`.
Instead of `control-room`, name a role whose people may set the site up. When an agent asked, the first yes ends the page, and the second person has to look in Conn.

```yaml
paging:
  events:
    - name: alarm-change                         # somebody wants an alarm off that takes two people: whoever can agree hears of it
      match: sigint.*.alarm_change.asked
      answered_by: [sigint.*.alarm_change.agreed, sigint.*.alarm_change.turned_down, sigint.*.alarm_change.withdrawn, sigint.*.alarm_change.lapsed]
      ref: data.change_id
      to: control-room
      not_to: {person: data.asked_by}
      title: "{data[asked_by]} wants to turn off or loosen an alarm"
      message: "{data[why]}. It stays as it is until somebody else agrees, in Conn"
    - name: alarm-back-on                        # somebody else ended it: whoever had turned it off is told
      match: sigint.*.alarm.restored
      when: {data.how: overridden}
      person: data.weakened_by
      to: control-room
      title: "{data[by]} turned an alarm on again that you had off"
      message: "{data[name]}: {data[why]}"
```

The list holds for this folder too. A run that loosens something on it, or shortens the list, is kept waiting by the piece that owns it, which goes by the old setup until
two people agree in Conn. The tool isn't a person, so whoever ran it may be one of them. The run says so, sends the other parts, and exits 0. `--why` tells them the reason.
Once agreed, a setup stays: it doesn't end by itself as a silenced alarm does. While somebody else's change to the same setup waits, a run is refused until that one is answered.

Dispatch is stricter with a setup than the others: any change to a listed rule or process waits. With an alarm listed, so does any change to the site's triggers, since a trigger
opens the alarms' cases.

## A site that isn't real

A made-up site, for a drill or a test beside real ones, says so in `site.yaml`:

```yaml
exercise: true
taking_part: [ana]                 # leave out when nobody real plays
```

Then its namespace has to be its own: Dispatch and Helm refuse one that a real site or the node uses. Helm runs its commands only on adapters marked
`exercise: true`, so it can't reach real equipment. Dispatch marks its cases, and its pages begin with "Exercise:" and make no sound, but for the
people in `taking_part`. Relay sends such a page only to the people it names, and never to `everyone`'s phones. Say it in `site.yaml` and not in
the setups, so that no piece is missed. Anything unclear there is refused, since a site taken for real can ring real phones.

## A historian of its own

A second field often has its readings in a historian of its own, and a made-up site's should never be in the real sites' one. Write them there with the
[`influxdb` bridge](../explanation/bridges.md#historian) of the site's own Relay, name it in
[Sigint's file of historians](https://areed145.github.io/sigint/how-to/connect-data-sources/#a-historian-of-its-own-for-a-site), and say so in `site.yaml`:

```yaml
sigint: {assets: sigint/assets.yaml, alarms: sigint/alarms.yaml, historian: exercise}
```

Sigint reads each historian on its own, so one that is slow or away keeps only its own sites' alarms waiting. It refuses a name that its file doesn't have. At the
hub, check that no route of the `influxdb` bridge matches the site: `ha.*.state.changed` takes no reading that comes as `scada.<site>.tag.changed`. To hear
when that historian is away, have Relay [watch](../reference/configuration.md) Sigint's `/readyz?historian=exercise`.

## What each node needs first

Once per node, not per site:

- **Helm** asks for a caller with its own token that may change setups, since a setup decides who approves a command. It
  also keeps the `adapters`, which hold the addresses and secrets of equipment. Give a Home Assistant adapter a `site`, and the config a `lattice` section, and a
  device added to Lattice needs no edit there.
- **Dispatch** needs a `paging` section to page anyone (`paging: {}` is enough), and a caller with `may: [setup]` if its
  API asks for a token.
- **Badge**, where a site has a part for it, needs a caller with `sends: true` and the site under `sites`. Dispatch goes by its list for the sites under its own
  `badge.sites`. Add a site there only once Badge has its people: until then Dispatch refuses the site's setup.
- **Sigint** needs `LATTICE_URL`, and `LATTICE_TOKEN` if Lattice asks for one.

## Run it

1. Say where the pieces are. Nothing about a machine or a secret goes in the folder:

    ```bash
    export RELAY_URL=http://relay:8096 LATTICE_URL=http://lattice:8095 DISPATCH_URL=http://dispatch:8100
    export HELM_URL=http://helm:8102 SIGINT_URL=http://sigint:8000 SEER_URL=http://seer:8104
    export ONBOARD_HELM_TOKEN=...        # and ONBOARD_<PIECE>_TOKEN for any other that asks for one
    ```

    When the site is a leaf with its own Relay, name both with a comma between: `RELAY_URL=http://hub:8096,http://leaf:8097`.

2. Check it. Dispatch, Helm and Sigint each check their whole part. Relay, Lattice and Seer have no such check, so the
   tool reads from each with its token, and looks in the register and the lessons for what they are known to refuse. It
   changes nothing:

    ```bash
    relay/.venv/bin/python relay/tools/onboard.py sites/hewie --check
    ```

3. Send it. The same check runs first, so most mistakes stop the run before any piece is changed. What it can't foresee is
   a piece that goes down halfway, or a token that may read but not write. Fix that and run it again:

    ```bash
    relay/.venv/bin/python relay/tools/onboard.py sites/hewie
    ```

In a workspace, `tools/ops-os.sh onboard sites/hewie` does the same.

`--only dispatch,sigint` sends those parts and leaves the others, for a folder whose parts go to two places: the site's own pieces, and the hub's.

`--why "the new pump"` is the reason that a second person reads, where a change [takes two](#what-takes-two-people).

It exits 1 and says what stopped it. A `warning:` is something that works but
won't do what you may expect, such as a step for a role that pages nobody, or a limit whose sensor Lattice doesn't have.

## Change a site, or take it away

Edit the folder and run it again. Where Dispatch goes by Badge, `--check` warns of somebody new until Badge has them; the run itself sends Badge its part first.
What you left out is gone from Dispatch and Helm, and paused in Sigint. A lesson you
left out stays in Seer, and so does a kind in Relay.

An alarm that someone added on its own (`PUT /ops/alarms/<id>` at Sigint) and its recipient rule at Dispatch aren't in the
folder, and a run leaves them as they are ([decision 11](../explanation/decisions/0011-an-alarm-on-its-own.md)).

Lattice refuses a register with fewer than half the records it had, since that is usually a broken export. If they are
really gone, add `--shrink`.

To take a site away, `DELETE` its setup from each: `/api/setups/<site>` at Dispatch, Helm and Badge, `/ops/setups/<site>` at
Sigint. Where the site lists [what takes two people](#what-takes-two-people), say `?by=<you>&why=<reason>`, and it goes once somebody else agrees. Its entities, events, cases and audit log are history, and they stay.

!!! warning "Two sites in one namespace"

    The ontology belongs to the namespace, and each run replaces it. Two sites that share a namespace must send the same
    ontology file.

## A node that runs on files

A node's config file still works, and comes first. To move a site from the file to a setup, take its names out of the file
and restart before you send it: Dispatch, Helm and Sigint each refuse a name that is already in their file.
