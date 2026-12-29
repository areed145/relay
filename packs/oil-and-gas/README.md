# Oil and gas pack

What only oil and gas needs from Ops OS, kept out of the pieces' code ([#512](https://github.com/areed145/relay/issues/512)). So far that is
calculations for Seer. Its templates, processes and skills come here too.

| Method | Question it answers | Follows |
|---|---|---|
| `gas_decline` | What will this gas well make in all, and does it keep to its decline? | Arps, with a terminal decline |
| `liquid_loading` | Does it flow fast enough to lift its water? | Turner; Coleman |
| `choke_wear` | Is its choke worn or blocked? | IEC 60534-2-1 |
| `compressor_stage` | How efficient is a stage, and did that fall? | Ideal gas compression |
| `vibration_zone` | Is a machine's vibration acceptable? | ISO 20816-3 |
| `pipe_wall` | How long does a pipe's wall last, and when is the next survey? | ASME B31.8, API 570 |
| `co2_corrosion` | How fast can wet CO2 eat this line? | de Waard and Milliams |

Each has a worked example, says when it holds, and refuses when something is missing. They are tested on published examples, made-up data and the
[synthetic shale gas field](../../sim/northfield/README.md#what-seer-can-work-out-here), not on a real field's readings. **They screen; they don't replace an engineer.** Units are in each input's name or description.

`vibration_zone` isn't for reciprocating compressors, and `gas_decline` takes a few tenths of a second for each year of daily rates. For a well on gas lift, `liquid_loading` wants
the rate up the tubing, with the lift gas.

## Use it

Install it beside Seer, and say which projects it is for:

```bash
pip install ./packs/oil-and-gas        # into Seer's own environment
```

```yaml
# Seer's config
methods:
  field: {packages: [ops-os-oil-gas]}
```

The synthetic oilfield has it without installing: `packs:` in its `scenario.yaml`.

## Work on it

It uses `seer.methods`, so its checks run with Seer's environment (clone the repos side by side):

```bash
cd packs/oil-and-gas
../../../seer/.venv/bin/pytest
../../../seer/.venv/bin/ruff check .
../../../seer/.venv/bin/mypy
```

[Add a method](https://areed145.github.io/seer/how-to/add-a-method/) says how one is written.
