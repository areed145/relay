# 26. The site says what its options cost, and tested code compares them

Accepted December 2026. Issues: [#635](https://github.com/areed145/relay/issues/635), [#671](https://github.com/areed145/relay/issues/671).

## Context

A step that asks for a decision lists its options, and the person had only their names. What to do about a tripped compressor turns on what a rented unit
costs, how often a restart holds, and how much is lost each hour. Whoever gets the page at night has to know all of that by heart.

## Decision

- **The site writes the estimates down, on the step in Dispatch**: how long an option takes, at the least and at the most, what it costs, how often it works, and
  which option it falls back on. The step also says what the loss is worth, and what such a case usually loses until the case's own alarms say.
- **Seer adds them up, with a method** (`compare_options`, [decision 25](0025-seer-holds-the-methods.md)). No model takes part, and its inputs are
  shown with the answer. Dispatch adds nothing up, and Conn does no math.
- **It says which option costs least, and doesn't recommend it.** Money isn't everything: an option's risk is shown in words beside it. When two are within a
  tenth of each other, it says that they are too close to call.
- **What isn't safe now has no price.** The step says which alarms make an option unsafe, and why. While one of them is on anywhere at the site, the reason
  stands where the price was, nothing that falls back on it has a price either, and Dispatch takes it only with a reason. Dispatch judges that, since it
  knows which alarms are on.
- **The person decides, and the comparison is kept as evidence** on the decision, as it read at the time.
- **An option can open a later step**, so the case follows what was decided. A command still goes through Helm and its approvals.

## Consequences

- An estimate is only as good as whoever wrote it. What a case really took is on the case, and nothing compares the two yet.
- A step without estimates looks and works as it did.
- Without Seer the estimates still show, with no totals, and so does what isn't safe.
- An alarm counts for the whole site, since Dispatch doesn't know how far gas reaches. So a restart at one station has no price while there is gas at another.
- Helm's own checks, such as a hold on the thing, don't take a price away yet ([#672](https://github.com/areed145/relay/issues/672)). Helm still refuses the command.
- Deciding otherwise after the step is done is recorded, and the case doesn't go back.
- An option that ends only part of the loss counts as ending all of it.

## Alternatives

- **Put a price on danger**, so that an unsafe option costs a lot. Somebody would have to say what a life costs, and a large enough loss would still win.
- **Take an unsafe option off the list.** Then nobody reads why, and somebody who knows that the detector is broken can't say so.
- **A model that estimates the costs.** It would work without anyone writing numbers, and nobody could check them.
- **Do the math in Dispatch.** It has all the inputs, but the next calculation would follow, and Seer holds those.
- **Keep the estimates in Seer.** Then the options are in one piece and their costs in another, and they drift apart.
