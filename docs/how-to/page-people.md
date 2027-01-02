# Page people

Dispatch decides who is paged, when and in what words. This sets up how a page reaches them: through
Conn itself, [ntfy](https://ntfy.sh), Microsoft Teams, email, Home Assistant, or any pager with an HTTP API. None needs another, so a
site uses what it is allowed to run.

| Channel | Runs | Without a sound | Replaces the page before | Takes a page away |
|---|---|---|---|---|
| `webpush` | In Conn, on a phone or in a browser | Yes | Yes | No |
| `ntfy` | On your own server, or ntfy.sh | Yes | Yes[^ios] | Yes[^ios] |
| `teams` | In your Microsoft 365 | No | No | No |
| `email` | On any mail server | No | No, but one thread per case | No |
| `homeassistant` | On your Home Assistant | Yes | Yes | Yes |
| `webhook` | Wherever the pager does | If `body` says `{quiet}` and the pager can | If `body` says `{tag}` and the pager can | If `body` says `{withdraw}` |

[^ios]: ntfy documents this for its Android and web apps only. On an iPhone, expect an update to arrive as one more
    notification without a sound.

Where nothing can be replaced, a page that only says more, such as *with 24 knock-on alarms*, isn't sent, and a page
that cleared is told as a message of its own. A tap opens Conn on every channel, and that is where a person accepts:
Conn knows who they are. **No channel can say a person saw the page**, only that the service took it, so give a queue an
[escalation](https://areed145.github.io/dispatch/explanation/paging/) in Dispatch.

## Say who is reached how

In Relay's config:

```yaml
bridges:
  - name: pager
    type: notify
    channels:
      ntfy: {type: ntfy, url: "https://ntfy.field.example", token_env: NTFY_TOKEN}
      teams: {type: teams, webhooks: {control-room: "${TEAMS_CONTROL_ROOM}"}}
      email: {type: email, host: smtp.field.example, from: "Ops OS <ops@field.example>"}
    people:
      jo:
        - {ntfy: northfield-jo}
        - {email: jo@field.example, when: failed}
        - {teams: control-room, when: unanswered}
      sam: [{ntfy: northfield-control-room}, {teams: control-room}]
    links:
      case: "https://conn.field.example/m/#/case/{case_id}"
      triage: "https://conn.field.example/m/#/"
      command: "https://conn.field.example/m/#/command/{command_id}"
      handover: "https://conn.field.example/m/#/handover/{handover_id}"
      visit: "https://conn.field.example/m/#/out"          # when somebody who is out is asked to check in
      reach: "https://conn.field.example/m/#/reach/{test}"
    routes:
      - {match: "work.*.page.*", page: true}
```

Each way to reach a person is a channel, an address there, and `when` it is used:

- **Nothing:** for every page.
- **`when: failed`:** as soon as no way above it took the page. The ways above are still retried, so once the service is
  back the person may get the page twice. A later "cleared" note goes wherever its page went, with no fallback of its own.
- **`when: unanswered`:** only for a page that says nobody answered, or that the work is overdue. The person has to be
  on a later level of the queue's escalation too.

`everyone` is a list of ways like a person's, for a page to someone who isn't in `people`. Without it, such a page is a dead
letter.

Give each person who has to be reached at any hour two channels that don't fail together: not both in one cloud, nor both
on one server.

**At a site with a neighbor,** `neighbors: [barn]` on the bridge asks that site's pager to send a page when none of a person's ways took it, and `stand_in: true` at the neighbor does what it is
asked. The neighbor uses its own ways for the same name. Unlike with `when: failed`, a page that the neighbor took isn't tried again. [The wizard](install-a-site.md#neighbors) sets both, and the link
they need.

## Let people choose

`people` is where a site starts. In Conn, under **How to reach me**, a person can put their own ways in place of it, send
themselves a test page and say it arrived. Relay keeps that in its store, so loading the config again leaves it alone, and one
tap goes back to the site's. The channels and their passwords stay in the config.

- **They choose from the site's channels.** `choose: false` on a channel keeps people from putting themselves on it; anyone who
  already did stays. A
  `webhook` needs `choose: true` to be offered, because Relay can't know what a page through it costs.
- **A channel you take out of the config** is skipped, and shows as not working until its person removes it. With no other way
  left, their pages go by the config.
- **Only the person changes their own**, and no agent can. Relay has one token, so it takes the name from Conn: let people
  [sign in](https://areed145.github.io/conn/how-to/sign-in/) there before several of them use it.

- **A site that delivers its own pages** can [go by it too](a-site-that-works-alone.md#1-give-the-site-its-pager).

```bash
relay reach          # everyone who has a way, or name some people
```

| It says | It means |
|---|---|
| `confirmed` | They sent a test page and said it arrived |
| `untested` | There is a way, and nobody has said its newest test page arrived |
| `failing` | No way took the last page, until one does again |
| `none` | There is no way. A page to them is a dead letter |

Relay's store being down holds up no page: it goes by the ways last read, or the config's. `GET /api/reach` answers 503 then.

A way for `when: unanswered` alone doesn't count: a first page wouldn't use it. Conn warns beside who is on call about everyone who isn't
`confirmed`.

## Conn

Conn's phone page can get pages itself, on an iPhone's Home Screen or in a browser, with no other app. This is web push.

1. Give Relay a key, and offer the channel:

    ```bash
    echo "WEBPUSH_KEY=$(openssl rand -hex 32)"   # into Relay's environment, and your password manager
    ```

    ```yaml
        channels:
          conn: {type: webpush, key_env: WEBPUSH_KEY}
    ```

2. Give Conn an [HTTPS address](https://areed145.github.io/conn/how-to/notifications/): browsers allow notifications nowhere else. Use
   it in `links`.
3. Each person opens Conn there, on each device, and turns notifications on under **How to reach me**.

| Setting | Default | |
|---|---|---|
| `key_env` | `WEBPUSH_KEY` | Any secret of 32 characters or more. **With another one, everybody has to turn notifications on again.** Without one the channel isn't offered |
| `contact` | Relay's docs | An `https:` or `mailto:` address where a push service can reach whoever runs this |

- **What leaves the site:** Apple, Google, Mozilla or Microsoft carries each page to its own browser. It is encrypted so only that
  browser can read it. They see which browser, when, how long it is and how urgent. Relay sends nowhere else.
- **The words arrive wherever the phone has internet.** Opening the page needs Conn.
- **A page is an ordinary notification**, which the phone's own settings for Conn can silence. It never passes a Focus or the mute
  switch. A quiet page makes no sound.
- **A page waits a day** for a phone that is off, and then only the newest about a case.
- **Where notifications were turned off**, Relay says so the next time it sends one, and the way shows as failing.

## ntfy

It is one small server and an app, so it suits a site that allows no outside cloud.

1. Run it where Relay and the phones can both reach it, closed to anyone without an account:

    ```yaml
    # docker-compose.yml
    services:
      ntfy:
        image: binwiederhier/ntfy
        command: serve
        restart: unless-stopped
        ports: ["80:80"]            # behind your TLS proxy
        environment:
          NTFY_BASE_URL: https://ntfy.field.example
          NTFY_AUTH_FILE: /var/lib/ntfy/auth.db
          NTFY_AUTH_DEFAULT_ACCESS: deny-all
          NTFY_CACHE_FILE: /var/lib/ntfy/cache.db
          NTFY_BEHIND_PROXY: "true"
        volumes: ["ntfy:/var/lib/ntfy"]
    volumes: {ntfy: {}}
    ```

2. Give Relay an account that may only write, and each person one that may only read their own topic:

    ```bash
    docker compose exec ntfy ntfy user add relay
    docker compose exec ntfy ntfy access relay 'northfield-*' write-only
    docker compose exec ntfy ntfy token add relay          # into Relay's environment, as NTFY_TOKEN
    docker compose exec ntfy ntfy user add jo
    docker compose exec ntfy ntfy access jo northfield-jo read-only
    ```

3. On the phone, install the ntfy app, add the server and the account, and subscribe to the topic.

An urgent page has ntfy's highest priority. On Android, let that channel override Do Not Disturb in the phone's settings.

### iPhones

Apple delivers a push only from the app's own maker, so an iPhone is woken through ntfy.sh. Set
`NTFY_UPSTREAM_BASE_URL: https://ntfy.sh`; without it, a page can take hours to arrive. A site that allows no outside traffic
needs Android phones, or a browser left open.

- **What leaves the site:** for each message, a request to ntfy.sh with the message's id and a hash of the topic's address. Never
  its words: the phone fetches those from your server. ntfy.sh sees your site's internet address and when each page went out.
- **The phone has to reach your server when the page comes**, over the site's network or a VPN such as Tailscale. When it can't, all
  it shows is **New message, without a sound**, however urgent the page. Leave the VPN connected, or have the phone connect it on demand.
- **`NTFY_BASE_URL` has to be the server exactly as typed in the app.** With another name or port, nothing arrives.
- **Give each topic a name nobody can guess**, such as `jo-` and the output of `openssl rand -hex 4`. The hash is a topic on
  ntfy.sh that anyone who knows the address could watch, or use to make the phone say *New message*.
- **ntfy.sh takes 250 messages a day** from one address without an account, and quiet pages count. Past that the pages are on your server but
  wake nobody, and Relay can't tell; ntfy's log says so.
- An urgent or high page is time-sensitive, which passes a Focus that allows it. A quiet one goes to the notification list
  without a sound. A tap opens Conn from version 1.6 of the app.

### At the lake house

`deploy/docker-compose.hub.yml` can run the server beside Relay, on port 8111, and `deploy/relay.hub.yaml` has it as a channel.
Both are off: `up` starts no ntfy, and Conn doesn't offer it. Turning them on moves nobody's pages until they put themselves there.

1. Set `COMPOSE_PROFILES=ntfy` and `LAKE_NTFY=true` in `hub.env`. Then start the server, and make the accounts. Run these one at a time, because each `user add` asks for a password:

    ```bash
    cd deploy
    alias hub='docker compose -f docker-compose.hub.yml --env-file hub.env'
    hub up -d ntfy
    hub exec ntfy ntfy user add relay
    hub exec ntfy ntfy access relay '*' write-only
    hub exec ntfy ntfy token add relay                  # into hub.env, as NTFY_TOKEN
    hub exec ntfy ntfy user add adam
    hub exec ntfy ntfy access adam adam-3f9c21ab read-only   # a topic of your own: adam-$(openssl rand -hex 4)
    hub up -d --build relay                             # reads the token
    ```

2. On the phone, subscribe to that topic on `http://lake-nuc:8111` with that account.
3. In Conn, under **How to reach me**, add `ntfy` with the topic, for every page. Home Assistant still gets them too.
4. Send a test page through `ntfy`, with the phone on the house's network and again away from it, and tap it.
5. Remove Home Assistant there. **Go back to how the site has it** undoes that.

To turn it off again, have everyone take `ntfy` off **How to reach me** first: `LAKE_NTFY` only stops it being offered. Then run
`hub rm -sf ntfy`, empty the two settings, and run `hub up -d relay`.

## Teams

Microsoft is retiring the old incoming webhooks; this uses the Workflows app that replaces them.

1. In Teams, open the chat or channel, choose **Workflows**, and add the template that posts when a webhook request is
   received (*Send webhook alerts to a channel*, or to a chat).
2. Copy the address it gives you into Relay's environment, such as `TEAMS_CONTROL_ROOM`. **Whoever has the address can
   post**, so treat it as a password. Relay never logs it.
3. Name it under `webhooks`, and use that name in `people`.

The page is an Adaptive Card with a button that opens Conn. A chat suits one person; a channel suits a room, where each
person's own Teams settings decide whether it makes a sound. Use Teams beside a channel that rings, not in place of one.

## Email

| Setting | Default | |
|---|---|---|
| `host`, `from` | | Required |
| `security` | `starttls` | `tls`, or `none` for a relay on the site's own network that takes mail without a password |
| `port` | 587, 465 or 25 | By `security` |
| `user`, `password_env` | | If the server asks for them |
| `originator` | | For an Adaptive Card in Outlook, below |

Every email has the words and a button that opens Conn. With an `originator`, Outlook shows an Adaptive Card in its
place, and any other mail app shows the ordinary email. Microsoft gives the id when you register the sender at its
[Actionable Email dashboard](https://aka.ms/ActionableMessagesPortal), and it works only for Outlook.com and Exchange
Online mailboxes. Leave it out otherwise: Outlook drops a card from a sender it doesn't know.

Email is slow to be noticed. It is best as `when: failed`, or for people who only need to know.

## Anything else

A `webhook` channel posts JSON to a gateway for texts, voice calls, radio or public address:

```yaml
      sms:
        type: webhook
        url: https://sms.example.com/send
        token_env: SMS_TOKEN                    # sent as Authorization: Bearer
        body: {number: "{address}", text: "{title}: {message} {link}"}
```

`body` can name `to`, `address`, `title`, `message`, `link`, `tag`, `priority`, `quiet` and `withdraw`; without it,
all of them are sent.

## Check it

`GET /api/info` lists each channel under the pager's bridge: what it can do, when it last took a page (`sent_at`), and how it
last failed (`error`, `error_at`). A page that some way still refused after five tries is in
[dead letters](operate.md), and says which channel.
