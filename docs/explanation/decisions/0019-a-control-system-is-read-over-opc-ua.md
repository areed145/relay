# 19. A control system is read over OPC UA

Accepted December 2026. Issue: [#346](https://github.com/areed145/relay/issues/346).

## Context

A field's readings are in its control system. Relay could read Home Assistant and plain MQTT, and neither is what a field has. The two open
protocols in question are OPC UA and MQTT with Sparkplug B. Links are slow and drop, devices go bad, and values arrive late.

## Decision

- **OPC UA first.** Control systems from most makers can serve it, so one bridge reads the most fields. Its protocol has everything a field needs
  shown: a quality on every value, the device's own time, and a history to catch up from. In
  [a survey of industrial companies in 2025](https://www.hivemq.com/blog/expanding-industrial-iot-in-2025-survey-reveals-growth/), OPC UA and
  Modbus were the preferred ways to talk to machines, and Sparkplug grew only a little. Modbus has no quality and no time.
- **It only reads.** The bridge has no code that writes, and the drill counts writes at the simulated server: none. Its sign-in should be
  unable to write, and the bridge warns when it could. Changing equipment is Helm's.
- **One kind for any protocol.** `scada.tag.changed` says nothing of OPC UA but the status word. Sparkplug B will use it too, so last values,
  the historian and Conn don't care how a tag was read.
- **A bad value is null.** A dead transmitter's last number looks like a reading to anyone who forgets the quality.
- **The control system's history fills the gaps.** Relay asks for what it missed, from the last value that went out, and puts each at its own
  time. The source is online once it has caught up. A tag whose history still fails after three tries doesn't hold up the others: it goes on
  live, the log says so, and that stretch is tried again. History is read over a connection of its own, so a slow answer holds up nothing live.
- **It runs at the site.** The site's own Relay keeps what it read while the link to the hub is down
  ([decision 17](0017-a-site-owns-its-cases.md)).
- **Lattice isn't filled from it.** The bridge looks up a tag's id and creates nothing. Tags get into Lattice from the asset register.

## Consequences

A server without history loses what happened during a dropped link. Most values are said again only every half hour when they don't
change, so a tag's age can be that long and still be right.

## Alternatives

- **Sparkplug B first.** Its birth and death certificates show well what is alive. But a bridge that starts late has to ask the edge node to
  introduce itself again, and that is a command message to the control system's side. Planned as [#377](https://github.com/areed145/relay/issues/377).
- **Read the historian.** Sigint does that for its alarms. It says nothing of what is alive now, and arrives later.
- **Keep a subscription alive on the server through a drop.** It covers minutes, and only as many values as the server will queue. History covers
  a day.
