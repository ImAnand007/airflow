# Memory policy for local models

Default streaming speech, the selector and macOS Vision text recognition remain available in
every tier. Reading text from pixels does not require the optional icon pointer.

| Physical memory | Selector, trigger, speech startup | Local pointer | Additional hearings |
|---|---|---|---|
| Up to 8 GiB or unknown | Serial | Off | None |
| Above 8 through 18 GiB | Parallel | On demand | Small per-language models with torch |
| Above 18 GiB | Parallel | On demand | Configured second hearing and eligible Whisper fallback |

`runtime/capacity.py` multiplies the physical page count by the page size on first use. It caches
one immutable decision under a lock. Tests can supply a byte-count reader without touching the
process decision. Failed, invalid and nonpositive readings use the smallest tier. The thresholds
are policy choices, not estimates of available memory or guarantees against memory pressure.

On a 16 GiB Mac the pointer can use locally installed weights, but neither Whisper nor a second
Cohere model can load. Without torch this means no second hearing in that tier. A fixed choice
avoids relying on eviction: removing a cache entry cannot free weights still used by inference.
Pointer loads and inference share a lock. Whisper's idle timer only manages its own model.

The pointer uses local-only Transformers loads. Optional hearings resolve configured repository
names to cached directories with `local_files_only=True` before calling the model libraries.
Missing optional weights do not trigger an online retry. This policy does not provision the
default models or change how an explicitly selected primary speech engine is installed.

## Measuring a running process

`python -m benchmark.footprint --pid <pid>` passively samples a Freefall process the user
already started. It never launches the app or a model: it reads only the numeric resident column
of a fixed `ps` call (`-o rss= -p <pid>`) and the physical page count from the kernel, so the
process command line is never inspected and no other process is touched. Sampling is bounded by
`--interval` (0.05 to 60 seconds) and `--samples` (1 to 3600), and stops early when the process
disappears. The tool prints one JSON summary: `pid`, `samples`, `readable_samples`,
`interval_in_seconds`, `elapsed_in_seconds`, the measured `startup_in_mib`, `peak_in_mib` and
`end_in_mib`, the `physical_gib` of the Mac and the `capacity_tier` that `runtime/capacity.py`
chooses for it. Here `startup_in_mib` is the first reading (the process is already running when
sampling starts), `peak_in_mib` is the largest and `end_in_mib` the last. If a reading cannot be
taken the three footprint fields are `null` and `readable_samples` is below `samples`.

To compare two recordings, save each run's summary (`--pid ... > 8gib.json`) and pass both to
`python -m benchmark.footprint --compare 8gib.json 16gib.json`. The output is the physical memory
and capacity tier of each side with the peak and end differences in MiB, second minus first.

RSS is a resident-set figure, not the physical footprint. It counts resident pages and so counts
shared frameworks and the app's share of every mapped library, excludes pages that were swapped
or compressed, and leaves out wired memory and GPU allocations. A single number cannot identify
which models are loaded, and a sampling interval can miss a short peak. The reading is only
comparable between runs of the same process on the same build; it is not a measurement of
available memory or a guarantee about memory pressure. These limits are stated so no benchmark
number is read as more than it is.

## Verification

Current automated tests in `tests/inference/test_capacity.py` and `tests/inference/test_capacity_paths.py` cover fake
byte counts, probe failure, competing requests, serial startup, cache misses, and denied hearings
with and without torch. A clean interpreter check confirms that importing `runtime.capacity` does
not probe memory or import an inference backend. Run them with pytest and then run the full
suite.

Future hardware evaluation (not yet performed, so no measurements are reported here):

1. Use isolated 8, 16 and 24+ GiB Macs with matching software, local weights and networking
   disabled. Use synthetic audio, a fixture window and a dry-run executor. Check startup, default
   speech, selector decisions and OCR before optional requests.
2. Repeat cold starts and warm requests in both orders, including overlapping pointing and
   unrecognized speech, missing optional weights, and a repeat after the idle interval. Check
   actual model loads against the table, including absence of Whisper on 16 GiB. A footprint
   reading alone cannot identify which models loaded.
3. Compare peak and idle process physical footprint, system memory pressure and swap changes
   against the same workload on the prior build. Record hardware, versions, trial counts and
   variation, without storing audio, screenshots or transcripts.
