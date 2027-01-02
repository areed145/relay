# Install a site

A wizard installs Ops OS at a site as one thing: it asks what the site is for, shows what it will do, and does it after a yes. There are three sizes. Why it is one install
is in [decision 28](../explanation/decisions/0028-a-site-is-one-install.md).

| Size | Runs | While its link to the hub is down |
|---|---|---|
| `relay`, a **feeder** | NATS and Relay | It keeps 14 days of messages, so nothing is lost. No alarm goes off and nobody is paged from there |
| `alone`, a site that **works alone** | Also Sigint, Dispatch, and InfluxDB unless the site has one | It goes on finding problems, opening cases and paging its people. The hub has all of it once the link is back |
| `hub`, where **the others come together** | Also Lattice, Helm, Seer and Conn, and Dossier if it has documents to read | It is the other end. Feeders keep their messages for it, and sites that work alone go on |

Start with the hub, since the others ask for its address. Once it is there, [a line from the hub](add-a-site.md) can install the others and join them.

## Before you start

- A machine at the site with [Docker](https://docs.docker.com/engine/install/), [uv](https://docs.astral.sh/uv/) and about 11 GB of free disk. It opens no port to the internet. Its clock has to be right:
  a new machine in the place of an old one is heard only if its clock isn't behind what the old one's said. A site that works alone needs 4 GB of memory too, and a hub 8 GB.
- For a site that isn't the hub: a hub that it can reach. One that the wizard installed is ready for it. One set up by hand needs a key for each site's link and NATS 2.14.10 or later ([Security](security.md#a-key-for-each-sites-link)).
- A [release](make-a-release.md). If its run warned that a site has to sign in to fetch the images, run `docker login ghcr.io` first.

## At the site

```bash
git clone https://github.com/areed145/relay && cd relay
uv run deploy/site/ops_os.py setup sites/shed
```

| It asks | For |
|---|---|
| What the site is for | Which pieces run there |
| Its name, the hub's name and address | The site's place in every message, and its link |
| The project | The site's namespace in Lattice |
| What it reads from | Home Assistant, Zigbee2MQTT, a control system over OPC UA, or weather warnings. Each has a question or two of its own |
| The address of the hub's Lattice | Putting the ids of things on messages, and telling Sigint what there is to watch. A feeder can do without |

A site that works alone is asked four more:

| It asks | For |
|---|---|
| Where readings are kept | An InfluxDB of its own, or the address, organization and bucket of one that is there |
| How people are paged from there | Home Assistant's app, or [ntfy](page-people.md). It has to work without the hub |
| Who, and their phones | The people that the site's setup puts on call |
| The time zone | When shifts change, and the times in pages |

It is also asked for [neighbors](#neighbors), which is `none` unless there are some.

It reads from Home Assistant or a control system at least, since only their readings are kept for Sigint.

A hub is asked the same four, and five more. It isn't asked for a hub or a Lattice, since it is its own, and may read from nothing, if all its data comes from other sites:

| It asks | For |
|---|---|
| Where phones and browsers reach Conn | The links in pages. It can be a proxy's address, such as `https://conn.example.net` |
| A folder with documents | Dossier, which reads them and changes nothing. Without one it isn't installed |
| How people sign in to Conn | A word each, a passkey, or [a sign-in that the site has already](#how-people-sign-in) |
| How new sites reach this machine | [Adding a site with one line](add-a-site.md): over the network that is there, or over Tailscale |
| What Seer's model may cost in a month | Answers from a model of Anthropic's, with your own API key. Say `none` for a Seer that only keeps lessons, and tells nobody outside about the site |

Then it shows what will run, what is missing on the machine, and which secrets it will ask for. Until you type `yes` it has changed nothing.

At the end a site prints one line for the hub. A hub says where Conn is, and which line of `secrets.env` each person signs in with. Give everyone their own
and nobody else's, since what they do in Conn is in their name. Keep `CONN_TOKEN` to yourself: whoever has it can act as anyone. Conn's terminal console asks for that one, so it is off.

## How people sign in

| You choose | You need | What it does |
|---|---|---|
| A word each | Nothing | Makes one for each person, in `secrets.env` |
| A passkey, such as Face ID or a fingerprint | Two addresses with HTTPS, one for Conn and one for the sign-in | Installs [Pocket ID](https://pocket-id.org) with Badge, makes an account for each person, and connects the two with Conn |
| A sign-in that the site has already, such as a Pocket ID | Conn's address with HTTPS, and an account there that can add a client | Uses it, and changes nothing there |

With either of the last two the hub also runs [Badge](https://github.com/areed145/badge), which keeps the list of who acts. Dispatch goes by it: somebody switched off there gets no new work and no pages.

**Passkeys with Badge's Pocket ID:**

1. Choose the address for good. A passkey belongs to it, so with another one everybody has to start over. Use one under the same domain as Conn's, such as `id.example.net` beside `conn.example.net`.
2. Have your proxy or tunnel send it to port 1411 of this machine, and Conn's to port 8110. Until then `up` and `check` say that nobody can sign in.
3. Make each person the link for their first passkey, and give it to them and nobody else. Whoever opens it first is in as them. It works once, within the hour:

    ```bash
    uv run deploy/site/ops_os.py invite sites/mesa jo
    ```

The first person in the list can also manage accounts there. Somebody who lost their passkey gets a new link the same way. For a new person, add them to `people` and run `up`. When somebody leaves, turn their account
off at the sign-in's own page: taking them out of `people` only stops their pages. Don't delete an account whose name is still used: a new one is somebody else to Badge, which never gives a name to a second person. If Pocket ID's volume is ever lost, put both volumes back from a backup.

**With a sign-in that is there:**

1. Add a client for Conn there. It comes back to `https://<Conn's address>/login/callback`, and it should let in only the people of this site: whoever it lets in can answer in Conn. Their usernames have to be the names in `people`, and they can't be free to change them, since people are known by them.
2. Give the wizard its address, the client's id and, when it asks, its secret.
3. Have it send its people to Badge, over SCIM: to `http://<this machine>:8112/scim/v2`, with the token in `secrets.env` whose name `up` says, `BADGE_PEOPLE_TOKEN_` and a few letters that stand for this sign-in. Pocket ID has that on the client's **SCIM** tab. Then run `up`. This goes over plain HTTP, so use a network you trust.

Until the third step Dispatch goes by the site's setup alone, as it does without Badge. Badge can't take people from Microsoft Entra yet, so leave that step out there.

**When something is down:**

| Down | Still works | Doesn't |
|---|---|---|
| Badge | Signing in, pages and work | Changes to people wait |
| The sign-in, or the internet on the way to it | Pages, and Conn for whoever is signed in, for up to an hour | Signing in |

Nobody is locked out for good. On this machine, Dispatch's page at `http://localhost:8100` takes `DISPATCH_TOKEN`. To go back to a word each, take `sign_in` out of `bundle.yaml` and run `up`. The accounts and passkeys
stay, for when you put it back.

A problem with Badge or the sign-in never keeps `up` from sending the site's alarms. It says at the end what is left to do. With another sign-in Badge starts a new list, and Dispatch goes by the site's setup until
that one has everybody.

Conn vouches for who signed in when it passes an answer on to Dispatch or Helm, as it does with words. To have them check the sign-in themselves, see [Conn's page](https://areed145.github.io/conn/how-to/sign-in/).

## What a hub watches

[Its folder](onboard-a-site.md) has a `site.yaml` too, and `up` sends all of it: Lattice's things, Dispatch's steps and people, Helm's policies, Sigint's alarms and Seer's lessons. Until there is one,
no alarm goes off. A hub's Helm has no way to change any equipment yet, so no command can run
([#823](https://github.com/areed145/relay/issues/823)). Leave `routes` out of its setup until then: Helm refuses one to equipment it has no way to.

The folders of its feeders are sent to the same pieces, with `onboard.py`. A role, a rota or a page rule is in one folder only, such as the hub's, or Dispatch refuses the second.

## At the hub

A site that was installed with [the hub's line](add-a-site.md) needs none of this. For any other, run that line in Relay's repo there. It has the public halves of the site's two keys, which are no secret:

```bash
uv run deploy/site/ops_os.py add-site shed --key U... --readings-key U... --domains ha,z2m
```

**At a hub that the wizard installed**, it finds the hub by itself, writes the site down in `~/.ops-os/<hub>/sites.json`, and starts the hub's pieces again on files that have it, after
a yes. If they don't start, the hub goes on without the site, and it says so. For a site that works alone it also tells the hub's Dispatch. Nothing below is needed.

**At a hub that was set up by hand**, it adds the site to the hub's NATS file and to `topology.sites` in its Relay config, after a yes. The site can then speak for itself and for no other. NATS and Relay
there start again, which takes some seconds: whoever is connected comes back by itself. If either doesn't start on the change, both files go back to what they were, and it says so.

The command finds the two files by the hub's compose file, `deploy/docker-compose.hub.yml` with `deploy/hub.env`. For others, name them with `--compose` (more than once if there are
several) and `--env-file`. If a file is in Git, it reminds you to commit it. To keep the checkout as it is, have the sites in [a folder beside it](add-a-site.md#at-a-hub-that-was-set-up-by-hand) and say `--folder`.

For a site that works alone the line ends in `--works-alone`. The hub's pager is then given only the pages of the hub's own Dispatch, or the site's would arrive twice. The command also
says what to add to the config of the hub's Dispatch, which it doesn't know the place of.

If the hub doesn't carry one of the site's domains, the command says so and stops: add it to `topology.domains` with how long to keep it, and run it again.

## What a site that works alone watches

Its alarms, the steps of its cases and who is on call are in [the site's folder](onboard-a-site.md), beside `bundle.yaml`, as for any site. `up` sends the `dispatch` and `sigint` parts to
the site's own pieces, each time. Until there is a `site.yaml`, no alarm goes off there, and `up` and `check` say so.

The other parts are the hub's. Send them there, and first, since Sigint asks Lattice for the things it watches:

```bash
relay/.venv/bin/python relay/tools/onboard.py sites/shed --only lattice        # with LATTICE_URL, and seer or helm if the folder has them
```

While the site is cut off, people answer on Dispatch's own page, `http://<this machine>:8100`. It asks for `DISPATCH_TOKEN`, which is in `secrets.env`.

**To turn a feeder into one,** run `setup` again and choose the second size. It keeps its keys and its messages. Do the hub's part right after, because both work the site's alarms until then.
If the hub already worked them, [turn it over](a-site-that-works-alone.md#4-turn-it-over) says what to take away there.

**To go back,** the hub has to take over first: [the steps](a-site-that-works-alone.md#go-back). Until they are done and its `dispatch.yaml` is taken away, `setup` and `up` refuse the smaller size.

## Neighbors

A site that works alone pages its own people. If its internet is down, or its Home Assistant is, a page may reach nobody. A **neighbor** is another site that works alone and can send
that page. Nothing of this needs the hub.

1. Name it in `setup`, as `barn=barn-nuc`, or in `bundle.yaml`, and run `up`. The address is how this machine reaches it without the internet, such as over a radio link or a cable
   between the two.
2. `up` prints one line for the neighbor. Run it there, in Relay's repo. The key in it is no secret:

    ```bash
    uv run deploy/site/ops_os.py add-neighbor shed --key U... --people jo
    ```

3. `check` at the site asks the neighbor's pager, and says whether it would send a page, and for whom it couldn't.

Both sites need a release that has this, which is one after 2027.01.05. With an older one at the neighbor, `check` says that its pager doesn't answer.

- **The neighbor is asked only when none of a person's own ways took the page,** so no phone rings twice. It sends the page by the ways it has for that person there. So both sites have to know them by the
  same name, and the line says whom the neighbor doesn't know.
- **If neither can send it,** the site tries five times in all, over half a minute or more, and asks the neighbor each time. Then the page is a [dead letter](../explanation/subjects.md#dead-letters).
- **What follows a page,** such as that it is over, goes to the neighbor too if the page went there.
- **Nothing else crosses.** The link carries that request and its answer: no readings, alarms or commands, and the neighbor doesn't work the site's cases. It opens port 7422 at the
  neighbor, to the network. Keep that off the internet.
- **For both ways,** do the same from the other site.
- **To stop it,** run `add-neighbor shed --remove` at the neighbor, and take it out of `neighbors` at the site.
- **For a new key,** take the `NEIGHBOR_..._SEED` line out of `secrets.env`, run `up`, and run the line that it prints, with `--replace`.

## What is where

| | In it |
|---|---|
| `sites/shed/bundle.yaml` | What the site is. Change it by hand or with the wizard, and keep it in Git if you like |
| `sites/shed/kinds/` | Message kinds of the site's own, if it has any |
| `sites/shed/site.yaml` and what it names | What is watched and who does what, at a site that works alone |
| `~/.ops-os/shed/secrets.env` | The site's secrets, which only its owner can read. They are nowhere else, and there is no copy |
| `~/.ops-os/shed/at-the-hub` | The line for the hub, as it was printed last. `check` names it, since only you know whether it was run |
| `~/.ops-os/shed/neighbors.json` | The sites that this one pages for. `add-neighbor` writes it |
| `~/.ops-os/shed/`, the rest | The files that Docker runs on, made from the bundle. A change there is lost the next time |

```yaml
# sites/shed/bundle.yaml
site: shed
size: relay                # a feeder
hub: {site: lake, address: lake-nuc}
project: home
reads:
  homeassistant: {address: "homeassistant.local:8123"}
  zigbee2mqtt: {topic: zigbee2mqtt}
store: 10GB                # the most that messages may take
release: 2027.01.05
```

A site that works alone has these too:

```yaml
size: alone
lattice: http://lake-nuc:8095
historian: own             # or {url: "http://influx:8086", org: home, bucket: readings}
pager: {ntfy: "https://ntfy.sh"}       # or {homeassistant: "homeassistant.local:8123"}
people: {jo: a-topic-nobody-can-guess} # with Home Assistant: the phone's service, such as mobile_app_jos_phone
timezone: America/Chicago
neighbors: {barn: barn-nuc}            # only if another site should page for this one when it can't
```

A hub has these in place of `hub` and `lattice`:

```yaml
size: hub
address: http://ops-hub:8110
documents: /srv/documents  # only if there are any
model: 20                  # dollars a month. Without it, Seer has no model
sign_in: {pocket_id: https://id.example.net}    # or {issuer: https://id.example.net, client: <id>}. Without it, a word each
```

`images: {relay: ...}` runs another image of a piece in place of the release's. `check` then says that this set wasn't tested.

## Afterwards

| To | Do |
|---|---|
| See what is wrong, and whether it is linked | `uv run deploy/site/ops_os.py check sites/shed` |
| Change something | Edit `bundle.yaml`, and `uv run deploy/site/ops_os.py up sites/shed`. Or run `setup` again, which starts from what you said before. If the site now reads something new, run the hub's line again too, with the new `--domains` |
| Let Zigbee2MQTT in | Its server is `mqtt://<this machine>:1883`, its user `devices`, and its password is `DEVICES_PASSWORD` in `secrets.env` |
| Give it a token for ntfy, if the server asks for one | `NTFY_TOKEN='...'` in `secrets.env`, then `up` |
| Give it another token for an InfluxDB of yours | `HISTORIAN_TOKEN='...'` in `secrets.env`, then `up` |
| Give it a token for Lattice, if Lattice protects its reads | `LATTICE_TOKEN='...'` in `secrets.env`, then `up` |
| Replace the keys, when somebody else may have them | Take the two `HUB_..._SEED` lines out of `secrets.env`, run `up`, and run the hub's line that it prints, with `--replace` |
| Put the site on a new machine | Run `setup` there with the same `bundle.yaml`, and the hub's line with `--replace`: it shuts out the old machine. What the hub had copied from the old one stays. What it hadn't is lost |
| Go to the newest release | `uv run deploy/site/ops_os.py upgrade sites/shed`. [More](#to-a-new-release-and-back) |
| Back it up, and put it on an empty machine | [Rebuild from a backup](rebuild-from-a-backup.md), with `--project ops-os-shed` |
| Stop it | `docker compose -p ops-os-shed stop`. It starts again with the machine unless it is stopped |

A hub opens 8110 for Conn, 7422 for the links of sites, and 8095 for their Lattice, to the network. Anyone who reaches 8095 can read what there is without a token, and change
nothing. Keep all three off the internet, except Conn's behind a proxy with HTTPS. With a Pocket ID of its own it also opens 1411, for your proxy. With another sign-in it opens 8112, where only
`BADGE_PEOPLE_TOKEN`, or the one named after its sign-in, may send people.

Ports 4222, 8096 and 8000 answer only on the machine itself, and so do Dispatch's, Helm's, Seer's and Dossier's at a hub. Port 8100 is open to the local network at a site that works alone, where people answer while the hub is gone. Port 1883 is open to the local network, and only if Zigbee2MQTT was chosen.

## To a new release, and back

```bash
uv run deploy/site/ops_os.py upgrade sites/shed                  # the newest, or: --to 2027.01.12
uv run deploy/site/ops_os.py rollback sites/shed                 # undo the last upgrade
```

`upgrade` says which pieces change, and asks. Then it fetches the images while the site runs on, stops the pieces, copies the store of each, and starts them one after the other: NATS, the
historian, Relay, and then the rest. It writes the new release into `bundle.yaml`. In the trial the pieces are away for under half a minute. A large store takes longer to copy. NATS keeps
what devices and other sites say meanwhile. At a site that reads Home Assistant or OPC UA, what they say while Relay is away isn't read.

- **If a power cut or a reboot comes in between,** run `up`. It says so if `rollback` has to come first.
- **If a piece isn't ready,** it stops there, shows the end of that piece's log, and leaves the pieces after it off. Run `rollback`, or put it right and run `up`. Until one of them is done, there
  is no other upgrade.
- **If it is stopped before the new release starts,** the site runs on the old one as before.

`rollback` puts back the release before and each piece's store as it was at the upgrade:

- **Lost:** what people and pieces did since, such as cases, answers, settings, commands and new ids. So go back soon, or not at all.
- **Kept:** readings, and the messages in NATS. A piece doesn't hear again what it had already heard.
- **Helm holds every command** at a hub, since it forgets those that ran since, and Dispatch could ask for one again. Look at the equipment, and then lift the hold. It is in the name of the
  person you give with `--by`.
- **Dispatch pages nobody for an hour** about what began before the rollback, since people may have answered it.

A rollback that is cut off has to be run again, and nothing else works until then. Only the last upgrade can be undone, and only once. The copies are on the same disk, as volumes that end in `-before`, and need as much room as the stores. `docker volume prune -a` takes them away, and `rollback` then says that it can't. They are no backup: for a disk that
breaks, [make one](rebuild-from-a-backup.md) before a big step.

## Try it first

`deploy/site/trial.py` installs a feeder with the wizard beside a test hub, joins them, cuts the link and compares what arrived. It needs Docker and the ports above, so run it on a machine
where no site runs. GitHub does it for each change to these files.

```bash
docker build -t relay:trial . && uv run --with pyyaml --with nkeys deploy/site/trial.py --relay relay:trial
```

Without `--relay` it installs the newest release, which CI does every Monday.

`deploy/site/trial_alone.py` turns a feeder into a site that works alone, stops the hub, and has a pump's pressure fall. It checks for one case, one page, and the same case at the hub
afterwards. It needs the images of Sigint, Dispatch and Lattice as well.

`deploy/site/trial_upgrade.py` takes such a site to a made-up new release and back, and then to one with a piece that doesn't start. It needs the images of Relay, Sigint and Dispatch.

`deploy/site/trial_hub.py` installs a hub with the wizard, has a second site link in, and follows a problem there to a phone and to somebody who accepts it in Conn. It needs every piece's image
but Dossier's and Badge's.

`deploy/site/trial_passkeys.py` installs a hub with Badge and Pocket ID, signs two people in through HTTPS, stops each of the two, and then has the hub use another Pocket ID. It needs every image but Dossier's.
