# 14. Conn's notifications are a channel of Relay's

Accepted December 2026. Issue: [#262](https://github.com/areed145/relay/issues/262). Builds on
[decision 10](0010-a-person-has-several-channels.md).

## Context

A page reached a phone through another app, and a tap then opened Conn. Conn is a web page, and a browser can show
notifications for one, on an iPhone too once it is on the Home Screen. Something has to keep each browser's subscription and send to it.

## Decision

- **Relay keeps the subscription and sends.** It is an address on a channel, so it is a way to reach a person like any other: chosen in
  Conn, tested, retried, and shown as failing. Conn asks the browser for it, hands it on and keeps nothing.
- **A subscription is one line of text:** the push service's URL, with the browser's keys and a name after a `#`. Nothing else in Relay had
  to learn what a browser is. It is a secret like a topic's name, and only its person is shown it.
- **Relay sends only to the push services of the browser makers.** The address comes from a person, and must not make Relay call
  something inside the site.
- **The keys come from one secret in the environment**, not from the store, so a lost store or a second hub needs no new subscriptions.
- **The encryption is done here**, in forty lines on `cryptography` and checked against the standard's own example. The usual library
  brings two more HTTP clients.
- **No page is a critical alert.** Browsers can't send one. Someone who has to be woken needs another channel too.

## Consequences

Answering stays in Conn, as decision 10 says. A button on a notification, if there is one some day, runs in Conn's own page, as whoever is signed in there, so
there is still no credential in a page.
