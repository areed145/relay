# Ops OS gaps

What the design doesn't cover yet. Each one is either a seam between pieces or a job no piece owns. The first
four are what it takes for [one alert, end to end](../ops-os.md#one-alert-end-to-end) to actually run.

## Seams between pieces

1. **The main flow doesn't run end to end yet.** ([#9](https://github.com/areed145/relay/issues/9) and [#10](https://github.com/areed145/relay/issues/10)) Lattice and Sigint don't publish on Relay, so a Sigint alert can't
   open a Dispatch case. This is phase 2.
2. **No home for schemas.** ([#11](https://github.com/areed145/relay/issues/11)) Pieces don't import each other's code, but nothing says where a consumer gets a
   producer's message shapes. Relay's registry could serve them over HTTP.
3. **No rule for passing `correlation` along.** ([#12](https://github.com/areed145/relay/issues/12)) The envelope has the field, but nothing requires Dispatch and Helm to
   copy it from the alert to the case and the command.
4. **Nothing runs all seven together.** ([#13](https://github.com/areed145/relay/issues/13)) Each repo tests against fakes. A stack repo with one compose file and an
   end-to-end test of the alert flow would catch a broken seam.
5. **No shared sign-in.** ([#35](https://github.com/areed145/relay/issues/35)) Every piece has its own tokens, and Dispatch roles and Helm approvers don't come from one
   place. That matters most for approving commands.
6. **No version rules between pieces.** ([#14](https://github.com/areed145/relay/issues/14)) Nothing says which envelope and schema versions each piece accepts.

## Jobs no piece owns

7. **Getting a person's attention.** ([#36](https://github.com/areed145/relay/issues/36)) Dispatch escalates, but nothing sends the page, text or Teams message.
8. **Watching Ops OS itself.** ([#37](https://github.com/areed145/relay/issues/37)) Conn shows each piece's health, but nothing raises an alarm when one goes down.
9. **Readings into the historian at home.** ([#38](https://github.com/areed145/relay/issues/38)) Relay carries readings but doesn't keep them, and no bridge writes them
   to InfluxDB or TimescaleDB.
10. **Systems of record.** ([#39](https://github.com/areed145/relay/issues/39)) Raising SAP notifications and shift logs is planned as a Dispatch step through a connector,
    but no connector exists.

## Before Helm writes anything at work

11. **The safety line isn't written down.** ([#24](https://github.com/areed145/relay/issues/24)) Helm should state that it never replaces safety instrumented systems or
    management of change, and that writes stay inside the approved network zones. Shared sign-in (5) and paging (7)
    come first too.

Each piece's own gaps, the ones inside its scope, are on its Project pages:
[Lattice](https://areed145.github.io/lattice/project/gaps/), [Relay](../project/gaps.md),
[Sigint](https://areed145.github.io/sigint/project/gaps/), [Dispatch](https://areed145.github.io/dispatch/project/gaps/),
[Helm](https://areed145.github.io/helm/project/gaps/), [Seer](https://areed145.github.io/seer/project/gaps/) and
[Conn](https://areed145.github.io/conn/project/gaps/).
