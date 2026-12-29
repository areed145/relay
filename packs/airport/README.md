# Airport pack

What only an airport needs from Ops OS, kept out of the pieces' code ([#638](https://github.com/areed145/relay/issues/638)). So far that is
calculations for Seer.

| Method | Question it answers | Follows |
|---|---|---|
| `flight_recovery` | After a storm or a closed runway, when are flights back on time, and how many get canceled? | First come, first served; late from 15 minutes, as the US DOT counts |
| `fluid_lasts` | Will the deicing fluid last, and when must more be ordered? | What is left against what goes |

- **`flight_recovery`** was checked against the synthetic airport: asked half an hour into five storms, it was within 10 minutes of when flights were on time again, 2.5
  to 8.5 hours later, and right about every cancellation. It was given the simulator's own turnaround time and runway rate, and when the storm ended. A real airport's crews and swapped
  aircraft aren't in it. Set `ramp_closed` in lightning, when nobody may work at the gates either. Give `now`: a gate that is on time may have
  said nothing for hours.
- **`fluid_lasts`** learns how fast fluid goes from the tank since the icing began, and leaves out deliveries.

Neither commands anything, and neither stands in for a certified system.

## Use it

```bash
pip install ./packs/airport        # into Seer's own environment
```

```yaml
# Seer's config
methods:
  airfield: {packages: [ops-os-airport], without: [decline]}
```

To work on it, see the [oil and gas pack](../oil-and-gas/README.md#work-on-it), whose layout and checks it shares.
