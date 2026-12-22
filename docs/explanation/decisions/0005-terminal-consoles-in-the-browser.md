# 5. Terminal consoles, served in the browser, come first

Accepted December 2026. Issues: [#158](https://github.com/areed145/relay/issues/158),
[#138](https://github.com/areed145/relay/issues/138).

## Context

Each piece had two consoles to keep: a web page anyone could open from a link, and, in some, a keyboard console in
Textual that needed the package installed and a shell. Adam wants the Textual consoles to be the ones people open, on a
phone too, before more work goes into the web pages.

[textual-serve](https://github.com/Textualize/textual-serve) runs a Textual app on the server and draws it in a browser.
Its own server needs a second port and a fixed public address, and has no sign-in.

## Decision

- **Each piece serves its console at `/`, on the port it already has.** `terminal.py` uses textual-serve's process
  handling and its browser terminal inside the piece's own web server. There is one address to link to and no second
  service to run or put behind a proxy.
- **The web page moves to `/web`** and stays, for when the console can't run.
- **The console reads the piece's HTTP API, also when the piece serves it.** The served console, the one in a shell and
  one pointed at another machine are the same program.
- **A cookie signs a browser in,** because a page can't put a bearer token on a WebSocket. It is signed with the piece's
  token, opens that console and nothing else, and ends when the token changes. Shared sign-in
  ([#35](https://github.com/areed145/relay/issues/35)) will replace it.
- **A console opened without a sign-in only shows things,** in the pieces whose console can act, unless `http.console_act`
  is set. A page on the house's network says nothing about who is at it, and what they change would be recorded as the
  configured person's.
- **Every piece carries a copy of the same two files,** since pieces don't import each other's code.

## What it costs

- Each open page is a process of about 80 MB. The limit is a setting, and a closed page's process ends with it.
- A phone gets a terminal, not a page made for thumbs. Conn keeps `/m/` for what a page to someone's phone links to.
- It relies on parts of textual-serve that aren't documented as an API, so its version is pinned to 1.1.
