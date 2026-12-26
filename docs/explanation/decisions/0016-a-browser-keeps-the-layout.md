# 16. A browser keeps how a person arranged a console

Accepted December 2026. Issue: [#339](https://github.com/areed145/relay/issues/339).

## Context

Conn's terminal console has a tab of charts that each person picks and orders. That has to be there again tomorrow, and Conn has no
database: if it were deleted, nothing would be lost but the screen. In the browser the console runs on the server, in a program that
ends with the page, so it can't keep anything itself.

## Decision

- **The browser keeps it.** The console hands its page one line of text, the page puts it in the browser's own storage, and the
  next console opened there starts with it. The files every piece's console shares do this, so any piece can.
- **In a shell, a file of the person's own** under `~/.config` keeps it.
- **A piece's config can say what a person starts with** who has arranged nothing.
- **At most 6000 characters, never a secret, and never anything a piece should know.** The console checks what it gets back, because
  anyone can write in their own browser.

## What it costs

- A phone and a computer each have a layout of their own, and clearing the browser's data clears it.
- Nobody can share a layout, except as the config's start.

## What else could have been

- **A table in Conn.** The first data of its own, with a backup and migrations, for the order of some panels.
- **A setting in Dispatch,** which knows people. It would then hold something that isn't about work.

## Changing it later

If people want one layout on every device, it belongs with whatever knows who they are, and the browser's copy is its start.
