# Add a site

A new site joins a hub with one line on its machine and a yes from you at the hub. The line has a code that works once, and nobody copies keys.

It needs a hub that [the wizard installed](install-a-site.md), at a release that has this: the wizard says so if yours doesn't. At a hub that was set up by hand, [add the site there](install-a-site.md#at-the-hub). Why it works this way is in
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
| `people` | Who may add a site and let it in: some of the site's `people`. Without it, the first of them |

New machines have to reach three ports here: 8097 to ask, 7422 for the link, and 8095 for Lattice. Keep all three off the internet.

`up` also starts `let-in` on this machine, as a service of systemd's. It lets a site in once you said yes, and does nothing else. So Relay can't control Docker. Where there is no systemd, `up` prints the
line to keep running.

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

If your tailnet has rules, they have to let the new machine reach ports 7422, 8095 and 8097 at the hub.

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

**To take out a site that is in,** there is no command yet. At the hub, take it out of `~/.ops-os/<hub>/sites.json` and run `up`, which shuts its keys out.
