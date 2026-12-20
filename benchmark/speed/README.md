# Speed benchmark: the loop's own cost, offline

This benchmark answers one question: how long does Freefall itself take, from the end of speech
to the first action and to done, when the parts that are slow and outside our code are simulated?

It runs the real loop (`runtime/session.py: Session`), the real action parser
(`runtime/actions.py`), and the real safety rules (`runtime/safety.py`). Only three things are
stand-ins:

- a fake planner that streams scripted action lines with a configurable time to the first line and
  a gap between lines (`fakes.py: SimulatedBrain`),
- a fake accessibility reader over a small app that reacts after a configurable delay
  (`fakes.py: SimulatedApp`, `SimulatedReader`),
- a fake executor that runs no action, classifies the risk locally and spends the app's delay
  (`fakes.py: SimulatedExecutor`).

No Mac is driven, no model is called, no network is used, and nothing is written outside
`benchmark/out/`. A run of the whole table takes well under a second.

## How to run

    python -m benchmark.speed --runs 30 --seed 1 --first-line-ms 600 --line-gap-ms 40 --app-delay-ms 20

Every option has a default, so `python -m benchmark.speed` is enough. `--out` chooses the JSON file
with the raw runs (default `benchmark/out/speed.json`).

The simulated waits do not block: `clock.py` gives the fake planner and app a clock whose sleep
advances an offset instead of sleeping. Real work (parsing, safety, the loop itself) still takes
real time, so the clock a run measures is the real cost plus every simulated wait. `--seed` makes
the simulated timings repeat exactly, run for run.

## How to read the two tables

Times are milliseconds. `p50` is the median over the runs, `p95` the 95th percentile. `calls` is
how many times the planner was called, `acts` how many actions the executor ran, `ok` the share of
runs that finished without an error.

The first table is what the loop saw, before any subtraction:

- `first`: from the end of speech to the first action the executor ran.
- `done`: from the end of speech until the loop returned.

The second table is Freefall's own overhead: the same two clocks with the simulated model time
and app delay removed. Its `done` column for the scenarios that span more than one turn is not
near zero: it includes the loop's own settle waits between turns (`settle_s`, `chain_settle_s`,
`chain_confirm_s`), which are part of the product's latency and not the model's.

## One run on this machine

Apple silicon Mac, macOS, `/Users/galfrevn/Documents/ideas/freefall/.venv/bin/python`,
`python -m benchmark.speed --runs 30 --seed 1 --first-line-ms 600 --line-gap-ms 40 --app-delay-ms 20`:

    scenario                 first p50 first p95  done p50  done p95 calls  acts    ok
    one-line                     617.1     688.6     672.9     753.2     1     1  1.00
    three-lines-one-reply        616.8     680.6    1177.1    1253.6     1     3  1.00
    two-rounds                   610.6     681.4    1650.6    1789.4     2     2  1.00
    eight-strokes                611.2     683.2    1090.6    1180.2     1     8  1.00
    ends-with-done               581.8     671.9     639.5     731.8     1     1  1.00

    overhead, the simulated model and app time removed (ms)
    scenario                 first p50 first p95  done p50  done p95
    one-line                       0.1       0.2       0.2       0.3
    three-lines-one-reply          0.1       0.2     390.6     390.7
    two-rounds                     0.1       0.2     350.3     350.4
    eight-strokes                  0.1       0.2       0.2       0.3
    ends-with-done                 0.1       0.2       0.2       0.2

The first-action overhead is a fraction of a millisecond in every scenario: the loop adds nothing
measurable between the model's first line and the action. What shows up in the `done` column is
the loop's own waiting between turns.

## The scenarios

- `one-line`: one `open_app` followed by `done`.
- `three-lines-one-reply`: `open_app`, then `key cmd+s` and `type` in the same reply, chained.
- `two-rounds`: a `press` the app reacts to, then a second round with another `press`.
- `eight-strokes`: eight `draw text` strokes on one surface in one reply.
- `ends-with-done`: a `press` whose reply ends with `done`.

## The regression guard

`tests/benchmarks/test_speed_loop.py` runs each scenario once and asserts that it succeeds and
that both overhead clocks stay under `OVERHEAD_BOUND_MS` (a generous bound, named in `run.py`).
A change that makes the loop do extra work between the model's first line and the action, or
between turns, moves those numbers.
