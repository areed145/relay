# Consoles

Mockups of the [terminal console](../conventions.md#terminal-console) of each of the seven pieces. All seven ship one
today; the mockups show the direction, not every detail. Helm's real console
[only shows things](https://areed145.github.io/helm/reference/console/): the keys its mockup has for approving and
rejecting aren't in it. The mockups are real
[Textual](https://textual.textualize.io) apps with sample data, kept in `tools/console_mockups/`. Every key only
reports on the status line.

All seven tell one story, frozen at 05:02 at the `wolfcamp` site: a **gas lift compressor starvation cascade**.
At 04:38 makeup gas valve FCV-305 drifts closed after a positioner fault. Compressor GLC-301 loses suction, lift gas
to header GLH-3 falls, the six wells on it make less formation gas, and the loop starves itself.

## The banners

Each piece's splash: its terminal logo mark beside its name, the only place brand colors appear.

![The seven splash banners](../assets/console-mockups/all-banners.png)

## Sigint: the alarm

GLC-301's alert, charted and explained: the contributing tags, the time to the low-suction trip and the matching
signature. `t`, `f` and `k` label it.

![Sigint alerts](../assets/console-mockups/sigint-1-alerts.png)
![Sigint home](../assets/console-mockups/sigint-2-home.png)

## Dispatch: the case

The work waiting on the control room, and case 2291 step by step, with the five alerts it counted as occurrences.

![Dispatch home](../assets/console-mockups/dispatch-1-home.png)
![Dispatch cases](../assets/console-mockups/dispatch-2-cases.png)

## Seer: the diagnosis

Seer works the Diagnose task: the answer, the lesson it cited, its tool calls on each neighbor, and the Helm request
it made. It may request, never approve.

![Seer answers](../assets/console-mockups/seer-1-answers.png)
![Seer lessons](../assets/console-mockups/seer-2-lessons.png)

## Helm: the command

Command 418 (reopen FCV-305 to 40%) waits for an approver, with its limits, interlocks and a preview. The audit log
shows a blocked choke command beside it.

![Helm home](../assets/console-mockups/helm-1-home.png)
![Helm audit log](../assets/console-mockups/helm-2-audit.png)

## Relay: the messages

Every message in the story under one correlation, the first message's envelope, and who it was delivered to.

![Relay messages](../assets/console-mockups/relay-1-messages.png)
![Relay home](../assets/console-mockups/relay-2-home.png)

## Lattice: the entities

What GLC-301 is and what it connects to, and a suggestion that touches the open case: the valve positioner's SCADA
record.

![Lattice neighbors](../assets/console-mockups/lattice-1-neighbors.png)
![Lattice queue](../assets/console-mockups/lattice-2-queue.png)

## Conn: one screen

Six panels, each from its owner, and a person's approve forwarded to Helm unchanged.

![Conn overview](../assets/console-mockups/conn-1-overview.png)
![Conn commands](../assets/console-mockups/conn-2-control.png)

## Running them

```bash
pip install textual pyfiglet
cd tools/console_mockups
python -m mock.helm_mock           # any piece: sigint, lattice, relay, dispatch, helm, seer, conn
python shoot.py                    # SVG screenshots into out/
node svg2png.js out/*.svg          # PNGs, with Playwright
```
