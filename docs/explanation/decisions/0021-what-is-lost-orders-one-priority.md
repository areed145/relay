# 21. What is lost orders cases of one priority

Accepted December 2026. Issue: [#350](https://github.com/areed145/relay/issues/350).

## Context

At a house four priorities say what comes first. On a bad morning at a field, thirty wells are down at one priority, and the operator should go to
the one that loses the most production. A case knew what it affects, but not how much that is worth: one well and twenty-four counted the same.

## Decision

- **The alarm record says what is lost while its alarm stands**: `loss`, a number and a unit that the site chooses, such as 90 bbl/d, with another number
  for each asset that isn't like the rest. The record is where a site writes down what an alarm means already.
- **One unit a site.** Sigint refuses a site's records with two, since nobody could say which is more.
- **The alert carries it, and Dispatch adds it up.** A case is losing the sum over the things its open alerts are about. Two alarms about one well count
  once, as the larger. The sum follows the wells: it falls as they come back.
- **Priority comes first, always.** Conn lists cases by priority, and those of one priority by what they are losing. So production never outranks safety,
  and a loss never changes who is paged.

## Consequences

- Somebody has to write the numbers down, and keep them right. A wrong one puts a case in the wrong place within its priority, and no further.
- The loss belongs on what is lost, the wells, and not on what causes it, the compressor. On both it counts twice.
- What is lost is what the site said, not what was measured. A well that still makes half counts whole.
- Cases in two units, on a screen over several sites, aren't compared: only those in the unit that most of them have are ordered by it.
- A site that gives no numbers sees nothing new but the order by priority.

## Alternatives

- **Work it out from readings**, such as the average rate of the day before. It would be right without anyone writing numbers, but few wells have a rate of their
  own to read, and a rate that isn't there would look like no loss. It can fill the same field later.
- **Keep it in Lattice, as an attribute of the well.** Rates change over time, and Lattice holds nothing that does.
- **Raise the priority by what is lost.** Then a big producer with low pressure would ring before a small leak.
- **Count what a case affects.** Lattice knows how many wells, not what each makes, and lists 500 at most.
