# Speed benchmark: the loop's own cost, offline

This benchmark answers one question: how long does Airflow itself take, from the end of speech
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

The second table is Airflow's own overhead: the same two clocks with the simulated model time
and app delay removed. Its `done` column for the scenarios that span more than one turn is the
loop's own settling between turns (`runtime/settling.py`): after an action the cheap screen
signature is read again and again until it has changed and then held still, or the settle budget
(`settle_s`, `chain_settle_s` plus `chain_confirm_s`) runs out. An action the executor already
read back is not waited for at all.

## One run on this machine

Apple silicon Mac, macOS, `/Users/galfrevn/Documents/ideas/airflow/.venv/bin/python`,
`python -m benchmark.speed --runs 30 --seed 1 --first-line-ms 600 --line-gap-ms 40 --app-delay-ms 20`:

    scenario                 first p50 first p95  done p50  done p95 calls  acts    ok
    one-line                     617.1     688.7     672.9     753.3     1     1  1.00
    three-lines-one-reply        616.8     680.7     837.0     919.9     1     3  1.00
    two-rounds                   610.6     681.5    1340.8    1475.1     2     2  1.00
    eight-strokes                611.2     683.3    1090.6    1180.3     1     8  1.00
    ends-with-done               581.8     671.9     639.5     731.8     1     1  1.00
    app-reports-late             638.2     674.5    1515.8    1594.3     2     2  1.00

    overhead, the simulated model and app time removed (ms)
    scenario                 first p50 first p95  done p50  done p95
    one-line                       0.1       0.3       0.2       0.4
    three-lines-one-reply          0.2       0.2      50.7      60.7
    two-rounds                     0.2       0.3      40.6      41.3
    eight-strokes                  0.2       0.2       0.3       0.4
    ends-with-done                 0.1       0.2       0.2       0.3
    app-reports-late               0.2       0.2     160.6     160.8

The first-action overhead is a fraction of a millisecond in every scenario: the loop adds nothing
measurable between the model's first line and the action. The adaptive settle cut the multi-turn
`done` overhead well below 100 ms: `three-lines-one-reply` went from about 390 ms to about 51 ms
and `two-rounds` from about 350 ms to about 41 ms. `app-reports-late` is the deliberate slow case:
its app shows what came of an action only after 120 ms, so the loop waits for that change instead
of a fixed time, at about 161 ms and no more.

## The scenarios

- `one-line`: one `open_app` followed by `done`.
- `three-lines-one-reply`: `open_app`, then `key cmd+s` and `type` in the same reply, chained.
- `two-rounds`: a `press` the app reacts to, then a second round with another `press`.
- `eight-strokes`: eight `draw text` strokes on one surface in one reply.
- `ends-with-done`: a `press` whose reply ends with `done`.
- `app-reports-late`: two rounds on an app that shows its change only after `report_delay_ms`
  (120 ms here): the settle has to wait for the app, and stops as soon as the change has held.

## The regression guard

`tests/benchmarks/test_speed_loop.py` runs each scenario once and asserts that it succeeds and
that both overhead clocks stay under `OVERHEAD_BOUND_MS` (a generous bound, named in `run.py`).
A change that makes the loop do extra work between the model's first line and the action, or
between turns, moves those numbers.

## Rounds on a page

`rounds.py` measures what the loop spends between planner turns on a browser page, where every walk
of the tree has a price (100 ms, what the live logs show for Safari) and the planner is a cloud one.
`own` is the time outside the simulated model and app.

- `press-then-wait`: three replies of `press` and `wait`, each press with a visible effect at once.
- `keys-that-stay-used`: four presses of keys that the page disables for good, like the letters of a
  word game.
- `press-while-the-reply-goes-on`: three presses, each with 250 ms of reply left after it.
- `press-on-a-page-that-never-rests`: three presses on a page that says something changed while it is
  read. A question about one control has its price too, 1 ms (`restless.py`).

Median of 11 runs on this machine:

| scenario | own ms | tree walks |
|---|---|---|
| `press-then-wait` | 1951 (2253 with every turn read anew) | 10 (13) |
| `keys-that-stay-used` | 1707 (5429 with the whole wait for the first used key and every turn read anew) | 9 (21) |
| `press-while-the-reply-goes-on` | 886 (1189) | 7 (10) |
| `press-on-a-page-that-never-rests` | 1518 (1813 with a second read of the window) | 13 (16) |

`tests/benchmarks/test_speed_rounds.py` keeps each one under its bound and to its number of tree walks:

    .venv/bin/python -m pytest -q -s tests/benchmarks/test_speed_rounds.py

## Incremental recognition benchmark

`recognition.py` measures deterministic OCR work of `runtime.incremental.IncrementalOcr`
against full-frame reads on synthetic marker windows at 1x (320x200) and 2x (640x400). Its five
variants cover identical frames (no change), localized changes (small padded crop), remote
changes and crop-seam labels (full-image fallback), and scrolled markers (padded crop). It
counts OCR calls, full reads, crop reads, crop attempts and input pixels, and checks label
parity with the full read. Run the offline regression with:

    .venv/bin/python -m pytest -q tests/benchmarks/test_recognition.py
