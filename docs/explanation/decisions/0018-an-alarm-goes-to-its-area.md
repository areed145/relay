# 18. An alarm goes to whoever has the place it happened in

Accepted December 2026. Issue: [#343](https://github.com/areed145/relay/issues/343).

## Context

At a house, the kind of alarm says who should hear. At a field, forty wells have the same alarm and four pumpers each have ten of
them. A rule per well would work, and nobody would keep it up: a well added next month would ring no one, or the wrong one.

## Decision

- **Lattice says where a thing is, and Dispatch says who has that place.** A trigger's `areas` name a hierarchy in Lattice and the role
  that has each place in it. The thing's own place decides, or else the nearest above it. A well put on a route is covered, with nothing changed in
  Dispatch.
- **The place decides only who is rung first.** How a case is worked, its time limits and its escalation stay its process's.
- **What a person chose for one alarm goes first.** A recipient rule names that alarm. An area is about everything in a place.
- **An alarm is never lost for want of an answer.** A thing in no area, a place nobody has, and a Lattice that is down or slow all leave
  the case with the role its process names, and the case says why. Dispatch's health check also names a place Lattice doesn't have and
  a role nobody holds.
- **An open case stays with whoever has it** when a thing moves to another route. The next one goes to the new place's role.

## Consequences

A trigger without `areas` never asks Lattice where a thing is, so a house works as it did. A field has to keep its routes in Lattice, and its process has
to name a role that somebody always holds.

## Alternatives

- **The alert carries its area.** Sigint would have to know places that mean nothing to how a thing behaves, and say them for good.
- **A copy of the routes in Dispatch.** It works while Lattice is down, and is wrong after the first change to a route.
