# 13. A site's operating mode is a reading, and each piece decides what follows

Accepted December 2026. Issue: [#48](https://github.com/areed145/relay/issues/48).

## Context

Motion in an empty house is news; motion at breakfast isn't. State-based alarming (ISA-18.2) is the biggest single cut to
nuisance alarms, and it needs the state said out loud: home, away or asleep; normal or shutdown. Home Assistant or the plant's
control system already knows it, and its own automations use it, so a second copy that a person sets in Ops OS would drift.

## Decision

- **The control layer owns the mode.** At home it is a Home Assistant `input_select`. It keeps working when Ops OS is down.
- **The hub's config names which reading it is** (`modes`), and the hub publishes `relay.<hub>.mode.changed`, stored, for
  every site. The names are the source's own, and the list it chooses from goes along. No piece has a mode's name in its code.
- **Each piece decides what a mode means to it.** Sigint holds back an alarm whose record lists other modes, and keeps the event
  with the mode that held it back. Relay says only what the mode is.
- **When in doubt, an alarm goes off.** A mode never heard, one Relay hasn't said again for two days, one the source took away, or
  a name the site doesn't have holds nothing back.
- **What an alarm finds is judged by the mode it happened in**, not the one when Sigint looks. Coming home silences nothing that
  went on while the house was empty.
- **A source that restarts doesn't change the mode.** Home Assistant says `unavailable` for a minute then, and taking that for
  "unknown" would page for everything held back.
- **An alert somebody was told of isn't taken back** when the mode changes. It closes when what is wrong ends.

## One thing's own mode

Added December 2026, for [#344](https://github.com/areed145/relay/issues/344). One well is in workover while the rest of the field runs.

- **It is a kind of its own**, `relay.<hub>.entity_mode.changed`. A reader from before it would take a well's mode for its site's, and
  silence the field.
- **An alarm goes by the nearest mode that has the names it lists**: its own thing's, else that of what the thing is part of in
  Lattice, else its site's. A well's mode doesn't answer whether anyone is home.
- **In doubt it still goes off.** Of two things as near, neither silences what the other doesn't. A source that doesn't say its names
  holds nothing back. When a reading is no longer a thing's mode, the mode is unknown for a day before the thing has none.

Changing the mode is done where it lives. Changing it from Ops OS is a command, so it waits for Helm.

## Consequences

A mode set by hand is forgotten by hand: away that nobody ends holds back the alarms of an occupied house. Who sets it is the
control layer's to solve, such as an automation on who is home. An alarm that must always go off lists no modes.
