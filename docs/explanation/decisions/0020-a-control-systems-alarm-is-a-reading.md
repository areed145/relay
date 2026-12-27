# 20. A control system's alarm is a reading

Accepted December 2026. Issue: [#347](https://github.com/areed145/relay/issues/347).

## Context

A house has no alarm system but Ops OS. A field has one in its SCADA or DCS, and operators who already answer it. A webhook and a
trigger in Dispatch could open a case from one of its alarms, but only Sigint marks knock-ons
([decision 2](0002-one-failure-one-case.md)). So a trip would again be a case per well, and an alarm that both systems raise would be two cases.

## Decision

- **An alarm of the control system comes in as a tag that is true while it stands.** Relay reads it as it reads the pressures, over
  [OPC UA](0019-a-control-system-is-read-over-opc-ua.md), with its quality, its own time and the history of a dropped link. The historian keeps it as 1
  and 0. There is no new kind of message.
- **Sigint makes the alert.** The tag belongs to its unit or its well in Lattice, and Sigint has a limit on it. So the alarm is marked, held back in a
  workover, labeled by triage and counted like any other.
- **Ops OS takes those that somebody has written a record for.** The alarm record says what the alarm means and what to do. Without one, an alarm is a log
  entry and reaches nobody. A control system has thousands of alarms, and its operators see them there already.
- **Sigint marks the knock-ons, whoever raised them.** A trip that the control system raises is the root of the low wells that Sigint finds, and the
  other way around.
- **An alarm that both raise is one alarm when its record lists both.** `match: {monitor: ["limits:trip", "limits:speed"]}` is two ways to see one
  trip. The second to alert carries `same_as`, the first one's id, and Dispatch puts it in that one's open case, however old the case is, with no page. The case
  closes when both have cleared.
- **Acknowledging in Conn doesn't acknowledge at the source.** The two mean different things: accepting a case says who works on it, and an
  acknowledgment tells the control room's system that an operator has seen it. Relay can't write there either. Nor does an
  acknowledgment there accept the case here.

## Consequences

- An alarm waits for Sigint's next run, up to 15 minutes unless `--every` is shorter. The control system's own screen and horn come first, and
  nobody should rely on Ops OS for an alarm that has to be answered in a minute or two.
- An operator who works in both acknowledges twice.
- Someone has to say which two are the same. A person who knows the field writes it in the record. Nothing guesses it from the names.
- When the link to the control system is down, its alarms stay as they last were. A bad value neither raises nor clears one.
- When the first has cleared and its case has closed before the second alerts, such as a trip that the control system holds until
  somebody resets it, the second opens a case of its own. The alarm still stands, and nobody has it.
- Two alarms on one well that share a record and were raised by both systems for different reasons would be taken for one.

## Alternatives

- **A message kind of its own, from Relay to Dispatch.** Dispatch would have to work out what is upstream, and there would be two places that mark
  knock-ons and two sets of alarm records.
- **A message kind of its own, that Sigint reads from Relay.** It saves the wait for a run. But Sigint would then have to do again what the bridge, the
  historian and its runs do already: catch up after a drop, and put causes before consequences when a backlog arrives.
- **OPC UA's alarms and conditions.** They carry the priority and the acknowledgment, which nothing here needs, and most servers keep no history of
  them. A control system that has its alarms in no other form needs them: [#412](https://github.com/areed145/relay/issues/412).
- **Let Dispatch match the two by thing and time.** Two alarms on one well at one time are often two problems.
- **Acknowledge at the source through Helm.** Possible later, as a command with a policy. Until someone asks for it, two systems that each say
  what they mean are easier to trust.
