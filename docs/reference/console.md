# The console

`relay serve` serves Relay's terminal console in the browser at `/`: open `http://<node>:8096/` on a computer or a phone.
The same console opens in a shell with `relay` (see [Command line](cli.md)). It reads the node's HTTP API and changes
nothing.

![Messages, following live traffic](../assets/screens/terminal-messages.png)

| Tab | Key | Shows |
|---|---|---|
| Home | `1` | What needs a look (quiet sites, offline sources, dead letters, consumers failing or behind), the node at a glance, [messages per second](#messages-per-second), the sites and sources this node hears, and who publishes most |
| Messages | `2` | Live messages, newest first, on top of the newest 200 stored |
| Last values | `3` | What each entity is now: its components, their quality and age |
| Delivery | `4` | What carries the messages, with what fails first: missing streams, consumers that had messages sent again because they failed on them or that gave up on some, consumers and site links more than 100 messages behind, and the last day's dead letters (messages a consumer or the guard couldn't handle, with the reason and the body). Then the consumers and streams that are fine, and older dead letters. `/dead` shows only the dead letters |
| Kinds | `5` | The schema registry, with how many messages of each kind came since the node started, from whom, and how many the guard rejected. Rejected ones are first |

A click or tap on a line under **Needs a look** opens the tab that has its rows. A column with nothing in it isn't shown.

### Messages per second

Home has a graph of the last hour, minute by minute: each source's messages per second, stacked, so the top is all of them together. The six
busiest sources have a color each, which they keep while they are shown, and the others are one gray layer. The number beside each name is the
last whole minute's. It is at the top of the web page too, where pointing at a minute, or the left and right keys, gives that minute's numbers.

![Home, with messages per second by source](../assets/screens/terminal-home.png)

Relay counts a message when it reads it, so what a site sends after an outage shows when it arrives. It keeps the counts in memory only: the
graph starts again when Relay does, two or three minutes after.

### Keys

The highlighted row is shown in full below its table. The list follows the newest message while the top row is
highlighted, and stays put when another row is.

| Key | Does |
|---|---|
| `[` `]` | The tab before, the tab after |
| `/` | In Messages, follow a subject pattern, such as `ha.*.state.changed`; elsewhere, show only rows with these words |
| `esc` | Clear the filter |
| `c` | In Messages, only the ones with the same correlation: an alert, its case, its page, its commands |
| `space` | In Messages, pause and carry on |
| `tab` | To the detail, to scroll it, and back |
| `N` | Another project, or all of them, when this node hears [more than one](../how-to/operate.md#more-than-one-project). Delivery and Kinds are the same for every project |
| `0` | Go to [another piece](#going-to-another-piece) |
| `B` | The [web page](#the-web-page), as **Web page** at the top right does |
| `r`, `?`, `q` | Refresh, show the keys, quit |

## Going to another piece

`0` lists the pieces of Ops OS; a digit, `enter` or a tap goes to one in the same browser tab. On a phone the ⇄ button in the
bar at the bottom does the same. In a shell it opens the browser. Every piece's terminal console has the same key.

`OPS_OS_LINKS` says where the pieces are, and without it there is no key:

```bash
OPS_OS_LINKS=conn=:8110,relay=:8096,lattice=:8095,sigint=:8098,dispatch=:8100,helm=https://helm.example.net
```

A bare port is on the host the browser already has open, so one value works by name, by address and over a VPN. A piece
elsewhere, or behind a proxy, gets its full address. Set the same value for every piece on a host, Conn included: its Home
lists them with their health. An entry that can't be a link is left out, and the server's log says so.

## In the browser

- **Addresses.** Each tab has its own (`/#delivery`, `/#kinds`), for bookmarks and links. A reload comes back to it.
- **Times** are in the browser's time zone.
- **On a phone,** tap a tab, a row or a key in the footer, and swipe to scroll. The bar at the bottom has the keys a phone
  lacks; `/` and the keyboard button open the phone's keyboard. `?fontsize=11` in the address fits more on the screen.
- **Sign-in.** When the node has a `RELAY_TOKEN`, the page asks for it once and stays signed in for 30 days.
  `http.console_sign_in: false` turns that off (see [Security](../how-to/security.md#tokens)).
- **Signed in at the gateway.** At Relay's name behind [Badge's door](../how-to/a-name-for-each-piece.md#one-sign-in-for-every-name), with `sign_in` set, the console reads
  with the person's own sign-in, and asks for nothing more.
- **Lost connections.** The page reconnects by itself when the node is back or the phone wakes.
- **Behind a proxy,** pass WebSockets and the `Host` header on.

![The console on a phone](../assets/screens/terminal-phone.png){ width="320" }

`http.consoles` limits how many can be open at once, and `http.console: false` turns the served console off (see
[Configuration](configuration.md)).

## The web page

The web page is at `/web`, with **Terminal** in its header for the way back, with the same lists apart from Home and Last values. It asks for the node's `RELAY_TOKEN` once and
keeps it in the browser. Its keys: `1` to `7` switch tabs, `/` edits the subject pattern (Enter follows it), space pauses,
`h` loads stored history, `r` refreshes and `t` switches between light and dark.

![The web page, following live traffic](../assets/screens/console-live.png)
