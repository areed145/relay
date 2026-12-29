# Homes pack

What only a house needs from Ops OS, kept out of the pieces' code ([#637](https://github.com/areed145/relay/issues/637)). So far that is
calculations for Seer.

| Method | Question it answers | Follows |
|---|---|---|
| `freeze_time` | With the heat off, how long until the pipes are at risk? | Newton's law of cooling, fitted to the house |
| `heating_need` | Does the heating or cooling run longer than it used to in the same weather? | ASHRAE Guideline 14, change-point model |
| `watering_need` | Does this zone need water, or did the rain do it? | FAO-56 |

Each refuses when something is missing. They are tested on worked examples and made-up houses, not yet on a real one.

Home Assistant sends a reading only when it changes. So an hour without one still has the last value, for up to 18 hours, and a day on which
a counter says nothing counts as 0.

- **`freeze_time`** learns only from night hours when the heat was off, and is on the early side. Keep what it finds on an ordinary cold night, and give it as
  `earlier_loss_pct` when the heat has just failed. Read `heating` over 3 days at most: over a month, Sigint gives a reading
  every 45 minutes, which can miss a run. It is about a room. **A pipe in an attic or an outside wall freezes sooner.**
- **`heating_need`** takes the hours run so far today, as Home Assistant's `history_stats` counts them. A historian gives a month at once, so to compare with last year, keep
  what the method found then and give it as `earlier`.
- **`watering_need`** needs each zone's rate once: set out cups, run the zone for 15 minutes, and measure what they catch. `sprinkled` counts minutes so far **today**:
  a counter for the week gives a wrong answer.

## Use it

```bash
pip install ./packs/homes        # into Seer's own environment
```

```yaml
# Seer's config
methods:
  home: {packages: [ops-os-homes], without: [decline]}
```

To work on it, see the [oil and gas pack](../oil-and-gas/README.md#work-on-it), whose layout and checks it shares.
