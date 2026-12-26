# Ops OS gaps

What the design doesn't cover yet. Each one is either a seam between pieces or a job no piece owns. The first
four are what it takes for [one alert, end to end](../ops-os.md#one-alert-end-to-end) to actually run. Gaps 12 to 22
come from [what proven operations centers do](lessons.md) that Ops OS doesn't yet.

## Seams between pieces

1. **The main flow doesn't run end to end yet.** ([#9](https://github.com/areed145/relay/issues/9) and [#10](https://github.com/areed145/relay/issues/10)) Lattice and Sigint don't publish on Relay, so a Sigint alert can't
   open a Dispatch case. This is phase 2.
2. **No home for schemas.** ([#11](https://github.com/areed145/relay/issues/11)) Pieces don't import each other's code, but nothing says where a consumer gets a
   producer's message shapes. Relay's registry could serve them over HTTP.
3. **No rule for passing `correlation` along.** ([#12](https://github.com/areed145/relay/issues/12)) The envelope has the field, but nothing requires Dispatch and Helm to
   copy it from the alert to the case and the command.
4. **Nothing runs all seven together.** ([#13](https://github.com/areed145/relay/issues/13)) Each repo tests against fakes. A stack repo with one compose file and an
   end-to-end test of the alert flow would catch a broken seam.
5. **No shared sign-in.** ([#35](https://github.com/areed145/relay/issues/35)) People can sign in to Conn, and Helm and Dispatch check
   who is asking; the other pieces still believe the name a request gives, and Dispatch pages people by its config.
6. **No version rules between pieces.** ([#14](https://github.com/areed145/relay/issues/14)) Nothing says which envelope and schema versions each piece accepts.

## Jobs no piece owns

7. **Getting a person's attention.** ([#36](https://github.com/areed145/relay/issues/36)) Dispatch pages whoever is on call and Relay delivers through ntfy, Teams, email, Home Assistant or a webhook, with a fallback when one fails ([decision 10](../explanation/decisions/0010-a-person-has-several-channels.md)). Texts and voice calls need a paid provider, and status updates to others are still open.
8. **Watching Ops OS itself.** ([#37](https://github.com/areed145/relay/issues/37)) Closed for a piece that stops: Relay watches each one, Dispatch opens a case, Relay pages itself when Dispatch or NATS is what stopped, and another site watches the hub ([decision 15](../explanation/decisions/0015-who-says-a-piece-stopped.md)). A piece that runs but falls behind raises nothing yet.
9. **Readings into the historian at home.** ([#38](https://github.com/areed145/relay/issues/38)) Relay carries readings but doesn't keep them, and no bridge writes them
   to InfluxDB or TimescaleDB.
10. **Systems of record.** ([#39](https://github.com/areed145/relay/issues/39)) Raising SAP notifications and shift logs is planned as a Dispatch step through a connector,
    but no connector exists.

## Before Helm writes anything at work

11. **The safety line isn't written down.** ([#24](https://github.com/areed145/relay/issues/24)) Helm should state that it never replaces safety instrumented systems or
    management of change, and that writes stay inside the approved network zones. Shared sign-in (5) and paging (7)
    come first too.

## What proven operations centers have that Ops OS doesn't

12. **No one can tell stale data from fresh.** ([#44](https://github.com/areed145/relay/issues/44) and [#45](https://github.com/areed145/relay/issues/45)) Values carry no quality and sources don't say
    when they go quiet, so a decision can rest on a reading hours old. SCADA marks every value good, uncertain or bad,
    and Sparkplug announces when a source goes offline.
13. **No operating mode.** ([#48](https://github.com/areed145/relay/issues/48)) Alarms, routing and permissions can't change with home, away or shutdown.
    The proposal: the mode lives in the control layer, is changed through Helm and travels on Relay.
14. **No one is on watch.** Closed ([#49](https://github.com/areed145/relay/issues/49), [#50](https://github.com/areed145/relay/issues/50) and [#51](https://github.com/areed145/relay/issues/51)): Dispatch keeps rotas and pages whoever is on call,
    and work changes hands only when the next person accepts it ([decision 7](../explanation/decisions/0007-a-handover-is-an-offer.md)).
15. **Decisions leave no record.** ([#52](https://github.com/areed145/relay/issues/52) and [#53](https://github.com/areed145/relay/issues/53)) A case closed with an outcome, not with what was decided, on
    what evidence, by whom, or which playbook it followed. Dispatch now keeps each decision, and a process can require one before
    its case is closed.
16. **Actions aren't confirmed.** ([#56](https://github.com/areed145/relay/issues/56), [#57](https://github.com/areed145/relay/issues/57) and [#69](https://github.com/areed145/relay/issues/69)) A command counts as done when its adapter returns,
    not when the world changed, and no one can stop everything with one hold.
17. **No one measures the loop.** ([#63](https://github.com/areed145/relay/issues/63) and [#64](https://github.com/areed145/relay/issues/64)) There is no alarm philosophy, no targets for alarm rate,
    time to acknowledge or handover, and no simulation site to drill on.

18. **Verbs aren't typed, and the ontology isn't assembled anywhere.** ([#75](https://github.com/areed145/relay/issues/75), [#76](https://github.com/areed145/relay/issues/76), [#81](https://github.com/areed145/relay/issues/81) and [#32](https://github.com/areed145/relay/issues/32))
    Each piece has its own operations, but nothing declares them as typed, checked, logged verbs per interface,
    and no screen shows one entity from every owner.
19. **Agents have no identity of their own.** ([#80](https://github.com/areed145/relay/issues/80) and [#79](https://github.com/areed145/relay/issues/79)) Helm can give Seer a token of its own that never approves; the
    other pieces can't yet, and its proposals have nowhere to wait for a person.
20. **Triage teaches nothing.** ([#84](https://github.com/areed145/relay/issues/84) and [#85](https://github.com/areed145/relay/issues/85)) A case can't be declined or merged, so false alarms never
    reach Sigint, and nothing holds a case open until its review is done.
21. **One hub, and pieces that assume a link.** ([#88](https://github.com/areed145/relay/issues/88) and [#89](https://github.com/areed145/relay/issues/89)) Relay buffers through a link drop, but
    sites can't reach each other without the hub, and Dispatch, Helm and Conn assume they can reach theirs.
22. **Live state never expires, and work has no shared status words.** ([#87](https://github.com/areed145/relay/issues/87) and [#90](https://github.com/areed145/relay/issues/90)) A value with no
    refresh looks current forever, and a person's task and a machine's command report progress differently.

Open question: who owns an alarm's acknowledged and shelved state? The proposal is Dispatch, since acknowledging is
claiming the work, with Sigint unchanged ([#54](https://github.com/areed145/relay/issues/54)).

Each piece's own gaps, the ones inside its scope, are on its Project pages:
[Lattice](https://areed145.github.io/lattice/project/gaps/), [Relay](../project/gaps.md),
[Sigint](https://areed145.github.io/sigint/project/gaps/), [Dispatch](https://areed145.github.io/dispatch/project/gaps/),
[Helm](https://areed145.github.io/helm/project/gaps/), [Seer](https://areed145.github.io/seer/project/gaps/) and
[Conn](https://areed145.github.io/conn/project/gaps/).
