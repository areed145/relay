# Alarm philosophy

What an alarm is for, who decides that there is one, and how anyone can tell whether the alarms are any good. ISA-18.2, the
process industries' standard for alarms, asks every site to write this down before it writes alarms. This is the one a site gets with
Ops OS. A site that needs other numbers changes them, and says so in its own setup.

The numbers under [What is good enough](#what-is-good-enough) are proposals: they come from the standards and from what one person can
answer, not from a year of measuring. Expect to change them once there is a month to look at.

## What an alarm is

**An alarm asks a person to do something, and tells them in time to do it.** If nobody would do anything, it isn't an alarm. That is
the only test, and it is asked before the alarm exists:

1. What goes wrong if nobody acts? That is its *consequence*.
2. What should the person do? That is its *response*. "Look at it" is a response only when what they then decide is written down too.
3. How long do they have? That is its *time to respond*.

One that can't answer all three should be something quieter. Sigint insists on the response, and takes a missing time as a long one, so
the rest is up to whoever writes the record:

| It is | When | What happens |
|---|---|---|
| **alarm** | Somebody must act | A case opens, and the phone of whoever is on call for it rings |
| **notice** | Worth seeing, nothing to do | It shows on a screen, and may send a page without a sound |
| **log entry** | Worth keeping | It is on record |

An alarm is never the only thing between a fault and harm. Reflexes and safety stay in the control system, or in Home Assistant and
the device at home, and work with Ops OS switched off.

## Priority

Priority says which alarm to answer first. It comes from the consequence and the time to respond, never from how far past a limit a
value went, and Sigint works it out from the [alarm record](glossary.md#sigint-behavior), so that nobody argues their own alarm up:

| Consequence | 15 minutes or less | Up to 1 hour | Up to 8 hours | Longer |
|---|---|---|---|---|
| **severe**: someone could be hurt, or a loss that can't be made good | urgent | urgent | high | normal |
| **major**: real damage or cost | high | high | normal | low |
| **minor**: a nuisance, or a small cost | normal | low | low | low |

If everything is urgent, nothing is. Of a site's alarms, about 80 % should be low, 15 % normal, and 5 % high or urgent.

## Who decides

- **Anyone may ask for an alarm.** An agent may draft one, and never turns one on.
- **A person who would answer it writes its record**, or agrees to it. An alarm for a phone that its owner hasn't agreed to is noise.
- **It is tried first**: on the past in Conn, and then as a trial that tells nobody, until it goes off when it should and not otherwise.
- **A change is a person's too**, and is kept with their name beside the site's setup, which can always be restored.
- **An alarm that doesn't apply in a mode is held back by that mode**, such as a pump at a well in workover. That is written down in the
  record, not done by hand on the day.

## When one goes off

1. It opens a case, and the case has one owner. Knock-ons join their cause's case rather than opening more.
2. Someone **accepts** it, **declines** it as false or **merges** it with another. Sigint hears which.
3. If nobody does in time, the next person is asked.
4. The person does the response, or decides otherwise and says why.
5. The alarm clears when the reading is back to normal, not when someone has seen it. Its case ends then, or once its steps are done.

**A known fault is shelved, not ignored.** A person shelves the alarm for a while, with a reason, or puts the
repair off to a date and says what must hold until then. It comes back by itself when the time is up. One that has no case is put off until a day in the same way, from its own page. Nobody turns an alarm off because it is in the way: shelving
the same one again and again says that its repair, or its record, is overdue.

**An alarm still on is heard again.** Closing a case doesn't clear its alarm. Whoever closes one is told that the alarm is still on and can shelve it instead.
If it is on an hour later, a case opens again and pages as the first did, unless they said why it stays closed ([Dispatch 153](https://github.com/areed145/dispatch/issues/153)).

## What is good enough

Conn shows each number beside its target at **How alarms are handled**, for the last day, week or month. Sigint counts the alarms,
Dispatch what people did about them, and Helm the commands. A site that works its own cases counts them itself, so a hub's page doesn't have them. The targets are `measures` in Conn's config:

| Measure | Target | Why |
|---|---|---|
| Alarms a day | 10 or fewer | EEMUA 191 allows about 150 for an operator whose job it is. Someone at home, or on call, has other things to do |
| Most in 10 minutes | 10 or fewer | More is a flood by ISA-18.2: nobody can read them, let alone act |
| Time in a flood | 1 % or less | ISA-18.2 |
| On for more than a day | none | One that is always on hides the next one. Fix it, or fix the alarm |
| Coming and going (3 times or more within a day) | none | Its limit or its delay is wrong, or the equipment is. Sigint counts one that comes back within the hour as the same alarm, so one that flaps faster than that shows as one long alarm |
| Time to accept: urgent, high, normal, low | 5 minutes, 15 minutes, 2 hours, 1 day | Accepting has to leave time for the response. Half of them should be this quick, and none should still be waiting after it |
| Cases closed with no decision | none | Nobody can learn from it |
| Steps that ran late | none | |
| Pages that reached nobody | none | |
| Handovers with a note | all | |
| Commands not seen to work | none | A command is done when the world shows it |
| Commands nobody approved in time | none | |

## Looking back

**Every month**, someone who answers the alarms spends half an hour on that page and does one thing about each number that misses its
target:

- An alarm that comes and goes gets a longer delay, a wider dead band or a repair.
- One that was declined as false most of the time is changed, or removed.
- One that nobody ever acted on becomes a notice.
- One that was accepted too late to matter gets an earlier warning, or another person.
- A target that turned out wrong is changed here or in the site's config, with the reason.

**After a big case**, whoever writes its retrospective asks whether an alarm was missing, late or misunderstood.

**Every year**, each alarm's record is read again by whoever answers it: is the consequence still true, and is the response still what
you'd do?

The one change not to make is loosening a target so that a number looks better.

## Read on

- [Classes and priorities in Sigint](https://areed145.github.io/sigint/explanation/alerts/), and how it counts
- [How alarms are handled, in Conn](https://areed145.github.io/conn/explanation/measures/), and how to change a target
- [Lessons](lessons.md): where these rules come from
