# Let a site work alone

A site that only has a Relay loses nothing while its link to the hub is down, but nobody hears of a problem there until the link is
back. With its own Sigint and Dispatch it goes on finding problems, opening cases and paging people, and the hub shows its cases as
before. [Decision 16](../explanation/decisions/0016-a-site-owns-its-cases.md) says how the two share the work, and the
[pad drill](https://github.com/areed145/relay/tree/main/drill/pad) runs it with a link that really drops.

You need a site that is already [a leaf](home-deployment.md#the-leaf-at-the-other-house), called `hewie` here, with `lake` as its hub.

## 1. Give the site its pager

The site's Relay delivers the site's own pages. In its config, the notify bridge needs the people, a way to reach them that works
without the hub, and a route:

```yaml
    routes:
      - {match: "work.hewie.page.*", page: true}
```

A phone's app usually needs the internet. If the site loses that together with the link, a page only gets out by something
at the site, such as a siren or a light in Home Assistant.

## 2. Start Dispatch and Sigint at the site

Dispatch, on the site's own NATS:

```yaml
site: hewie
nats: {servers: ["nats://nats:4222"], user: hewie}
relay: {enabled: true}
hub:
  site: lake
  roles: [on-call]       # who the hub puts on call counts here too
```

Sigint, publishing on the site's own Relay. It reads its assets from Lattice at the hub, and the readings from a historian at
the site, or it is blind when the link drops.

Then [send the site's setup](onboard-a-site.md) with `DISPATCH_URL` and `SIGINT_URL` naming the site's own.

## 3. Turn it over

Do these together. Between them an alarm would be worked twice, or by nobody.

1. At the hub's Dispatch, list the site, and it opens no more cases for it:

    ```yaml
    sites:
      hewie: {}
    ```

2. At the hub's Relay, send only the hub's own pages. With `work.*.page.*` each of the site's would arrive twice:

    ```yaml
        routes:
          - {match: "work.lake.page.*", page: true}
    ```

3. Take its assets away from the hub's Sigint: `DELETE /ops/setups/hewie`.

A case that the hub already opened stays at the hub, and closes there when its alarm clears. Once none is left, take the site's setup
away from the hub's Dispatch too: `DELETE /api/setups/hewie`. Its triggers are what hears the alarm clear, so not before.

## 4. Check it

- `GET /api/sites` at the hub's Dispatch says `reachable: true`, and lists no `problems`.
- Try an alarm at the site. One phone rings once, and the case is in Conn with the site's name on it.
- Take the link down for a minute, such as with `tailscale down` at the site. The hub pages that the site is quiet. An alarm at the site
  still rings. When the link is back the case is in Conn.

## Go back

Take the site out of `sites`, put `work.*.page.*` back, send the site's setup to the hub's Dispatch and Sigint, and stop the site's
own. The cases it had stay in its store, and are no longer shown at the hub.
