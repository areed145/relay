# Add a site

A new site joins a hub with one line on its machine and a yes from you at the hub. The line has a code that works once, and nobody copies keys.

It needs a hub that [the wizard installed](install-a-site.md), at a release that has this: the wizard says so if yours doesn't. A hub that runs from a checkout can [do it too](#at-a-hub-that-was-set-up-by-hand). Why it works this way is in
[decision 41](../explanation/decisions/0041-a-site-joins-with-a-code.md).

## Once, at the hub

Run the wizard again. It starts from the answers that it has:

```bash
uv run deploy/site/ops_os.py setup sites/mesa
```

It asks how new sites reach this machine:

| You choose | For |
|---|---|
| Over a network or a VPN that is there already | Sites on one network, or with a VPN of their own. Nothing is installed for it |
| Over Tailscale | Sites anywhere. A new machine that isn't on your tailnet yet is offered to join it |
| No new sites that way | As before |

Then it asks for this machine's name or address there, and writes both in `bundle.yaml`:

```yaml
joins: {address: 100.64.0.1, tailscale: true, people: [jo]}
```

| Setting | |
|---|---|
| `address` | How a new machine reaches this one, without a port |
| `tailscale` | Whether the line offers Tailscale to a machine that can't reach the hub. Without it, never |
| `tag` | With `tailscale`: what a new machine is on the tailnet, such as `tag:ops-site`, in place of one of your own machines ([why](#with-tailscale)) |
| `people` | Who may add a site and let it in: some of the site's `people`. Without it, the first of them |

New machines have to reach three ports here: 8097 to ask, 7422 for the link, and 8095 for Lattice. Keep all three off the internet.

`up` also starts `let-in` on this machine, as a service of systemd's. It lets a site in once you said yes, and does nothing else. So Relay can't control Docker. Where there is no systemd, `up` prints the
line to keep running.

### At a hub that was set up by hand

Such a hub runs `deploy/docker-compose.hub.yml` from a checkout of Relay, as the lake house does. Its sites are then listed in a folder beside the checkout, so an update of the checkout goes on as before. NATS and Relay run on files
in that folder: the checkout's, with the new sites and the door for them added. Nothing in the checkout changes.

It needs NATS on `hub.sitekeys.conf` or `hub.twolinks.conf` ([Security](security.md#a-key-for-each-sites-link)), and a Relay that has `joins`.

1. Make a folder with a `hub.yaml`. `compose` is the command that you run this hub's compose with, in full, up to where `up` would come. It can be a script of your own around it:

    ```yaml
    # /root/ops-os/sites/hub.yaml
    compose: [/usr/bin/docker, compose, -f, /root/relay/deploy/docker-compose.hub.yml, --env-file, /root/relay/deploy/hub.env]
    joins: {address: 192.168.4.46, people: [jo]}
    ```

    `joins` is as above, and `people` is needed. Leave `joins` out first, if you like: the hub then runs on the same files as today, to the letter, and only from another place.

2. Have the hub run on them:

    ```bash
    uv run deploy/site/ops_os.py up /root/ops-os/sites
    ```

    NATS and Relay start again on the new files, for some seconds. If either doesn't, both go back to what they ran on. Port 8097 opens, and `let-in` starts as a service.

3. From now on, run this hub's compose with the `compose` in that folder, by hand and in whatever updates the hub: `/root/ops-os/sites/compose up -d relay`. It makes the files again from the checkout as it is then, and stops before it
   changes anything if the sites don't fit in them any more. `check` with the folder says whether the hub runs on what it should.

!!! warning
    The hub's own compose, without that, puts NATS and Relay back on the checkout's files. The sites that were added are then shut out until `up` is run again.

**To go back,** take `joins` out of `hub.yaml` and run `up`, which closes the port and takes the service away. Then start NATS and Relay with the hub's own compose: `… up -d --no-deps --force-recreate nats relay`. They run on the checkout's
files as before, and the folder can go. **To take out a site,** take it out of `sites.json` in the folder and run `up`.

## For each site

1. At the hub, give it a name, such as `barn`. The name is in every message from there, so it stays.

    ```bash
    uv run deploy/site/ops_os.py new-site sites/mesa barn
    ```

    It prints one line, and waits. You can stop it and run it again later: it goes on with the site that asked.

2. Run that line on the new machine, within a day:

    ```bash
    curl -fsSL https://github.com/areed145/relay/releases/download/ops-os-<release>/join.sh | sh -s -- 100.64.0.1:8097 <code>
    ```

    It puts [uv](https://docs.astral.sh/uv/) and Docker there if they are missing, and asks before each. Then the wizard asks [what the site is for and what it reads](install-a-site.md#at-the-site), and installs it. It doesn't ask
    about the hub, which has told it.
3. The machine shows a check, such as `4f2a 91c0 7d3e 55b1`. The hub says that barn wants to join, what it would send, and the same check. Compare them, and type `yes`. Anything else keeps it out.

The hub starts NATS, Relay and Dispatch again for some seconds, and the site links in. Its messages come from then on.

What is known about its things, and which alarms it has, comes from [the site's folder](onboard-a-site.md), as for any site.

## With Tailscale

Tailscale is for a machine that has no other way to the hub. A machine that reaches the hub already isn't asked about it, even with `tailscale: true`.

The machine asks before it installs Tailscale, then shows Tailscale's own link to sign in with. Ops OS keeps no key to your tailnet. To sign in with a key from Tailscale in place of that page, use one that works once:

```bash
curl … | TS_AUTHKEY=tskey-auth-… sh -s -- --tailscale 100.64.0.1:8097 <code>
```

For a [Headscale](https://headscale.net) of your own, set `TS_LOGIN_SERVER` to its address at the hub and at the new machine.

**Give new sites a tag.** Without one, the machine that you sign in is yours on the tailnet, and may reach whatever your phone and laptop may, which is often everything. With `tag: tag:ops-site` in `joins` it is a site, and may reach only
what the tailnet's rules give a site. Put these in the policy first, under *Access controls*, or the new machine is refused:

```json
"hosts": { "ops-hub": "100.64.0.1/32" },
"tagOwners": { "tag:ops-site": ["autogroup:admin"] },
"acls": [
  // a new site: asks to join (8097), links in (7422), and asks Lattice what things are (8095)
  { "action": "accept", "src": ["tag:ops-site"], "dst": ["ops-hub:7422", "ops-hub:8095", "ops-hub:8097"] }
]
```

Add the lines to those that are there. `ops-hub` is the hub's address, as in `joins`. Another rule that is there may give more: one from `*`, as in the policy that a tailnet starts with, lets a site reach everything still. Give that one the source `autogroup:member` in place of `*`, and your own
devices keep what they have. Somebody in
`tagOwners` has to sign the machine in, or make the key for it with that tag. With Headscale, the key needs the tag.

A machine that was on Tailscale before stays what it was there. The line says so when it hasn't the tag.

**A hub that the tailnet reaches through a router,** by its address at home such as `192.168.4.46`, works too: the new machine then takes the tailnet's routes. Don't do that for a site whose own network has the same addresses.

## When it doesn't work

| It says | Do |
|---|---|
| The hub doesn't answer | Put the machine on the hub's network or VPN, and run the line again |
| The hub doesn't know this code | It ran out, was called off, or a newer line took its place. Get a new one with `new-site` |
| Another machine has used this code | Say no to what waits at the hub, unless you know that machine. Then get a new line |
| The checks differ | Say no |
| `check` at the hub: nothing on the hub's machine lets sites in | `let-in` isn't running. `up` says how to start it. `new-site` does without it |
| The hub: it didn't get in, with a reason | The hub went on without the site. Put the reason right, and say yes again |

The same line on the same machine goes on where it stopped. What it fetched is in `~/ops-os/.installer`, and the site's folder is beside that. A site that asked waits up to seven days for an answer.

**To take out a site that is in,** there is no command yet. At a hub that the wizard installed, take it out of `~/.ops-os/<hub>/sites.json` and run `up`, which shuts its keys out.
