# Synthetic vision checks

`benchmark.macos_vision`, `benchmark.label_matrix`, `benchmark.label_scale`,
`benchmark.text_height`, `benchmark.point_ocr`, `benchmark.pointer_pixels`,
`benchmark.pointer_scale`, `benchmark.regions`, `benchmark.frame_diff` and
`benchmark.overlap` are optional offline checks that build deterministic images in memory. None
captures the screen, shows a window, launches an app, records audio, downloads a model, uses the
network or performs an action, and none is part of pytest. From the repository root run
`.venv/bin/python -m benchmark.<name>`. The first eight need macOS Vision, AppKit or Core
Graphics. `regions` also uses Pillow. `frame_diff` and `overlap` use Pillow and
the runtime picture renderer. Compare runs only on the same machine, OS, libraries, flags and run
count, record flags and date, and do not quote synthetic results as universal accuracy or latency.
Each section states its options, what its output means and what it does not cover.

## What the runtime uses now

- **Window text (`runtime/vision.py`).** For a window with fewer than six named controls (outside
  a dry run or isolated sheet or menu scope), when asked to look, and when no planner picture
  replaces the read, the runtime reads the front window with
  `runtime.host.recognition.read_text`. The default `ui` level runs `fast` first, then `accurate`
  only when `fast` finds no usable label. It requests `es-ES` and `en-US`, confidence at least 0.4,
  whole lines without individual word targets and no language correction. Local capture upscales a 1x
  window image to 2x with Lanczos when point-sized and within limits, else reads it unchanged.
  Read text becomes `seen` elements up to 120; tree text and repeated reads at the same place are
  left out.
- **Cloud picture authorization (`runtime/picturescreen.py: is_safe_text`).** While `look.strict`
  is true, before a captured window picture is authorized for a cloud planner, the runtime reads
  the same immutable capture with `accurate` first. It rejects the picture when that pass fails,
  finds no readable label or finds sensitive text. Only then it reads with `fast` and rejects when
  that pass fails, is malformed or finds sensitive text; empty `fast` labels do not by themselves
  reject. Both passes must pass, so this is an accurate-then-fast rejection check, not the local
  fast-first fallback, and recognition errors fail closed. With `look.strict` false as shipped,
  `is_safe_text` returns true without reading pixels, so those label and sensitivity checks are
  skipped.
- **Point clicks and drags (`runtime/pointwords.py`).** Before judging a point action, the runtime
  crops at most 240 by 84 points around the point and reads it with `accurate` directly, keeping
  each text whose box is within 14 points of the point, else using the accessibility name.
  Every check of a click captures the window again; `runtime/rereading.py` runs the recognizer again
  only when a pixel of that crop, its size, the languages or the level changed since the last read. A
  pass that gave no labels is never kept, since Vision answers the same when it fails, so the next check
  recognizes the crop again.
  `runtime/surfacewords.py` reads a page's drawing surface with `accurate` directly.
- **Previously authorized images (`runtime/host/recognition.py: recognize_lines`).** Whole lines
  with `accurate` only, `max_words_per_line=1`, no fallback pass.
- **Incremental local OCR (`runtime/incremental/`, `runtime/vision.py`, `runtime/session.py`).**
  One `NativeOcrCache` is built per task. A local vision turn uses it only when the snapshot has a
  pid, vision has not already run for it, looking is allowed, the snapshot is not in a scope or
  context menu, no sensitive snapshot is present, the capture came from the default native
  `localcapture.capture`, and the image was not replaced by 1x-to-2x scaling (`image is
  local.image`). The cache identity must match exactly: pid, bundle, window number, document
  string (page URL when bound, else empty), window frame, image pixel size, languages, minimum
  confidence, one word per line and `ui` level. On an identity match, exact RGB equality reuses
  cached labels with no OCR call. A localized change of at most 35 percent of the image re-reads
  only the changed 32-pixel tile box plus 24 pixels of padding, maps new labels to the full
  image, replaces labels intersecting the crop and keeps the rest. Otherwise the reader does a
  full read of the image. The engine falls back to that full read on a label crossing the crop
  boundary, a crop or size failure, malformed labels, or a new label touching an interior crop
  edge. `vision.augment` forgets the cache and calls its full `read_text` path when the cache is
  absent, its adapter conversion or identity fails, the capture is not the native one, or scaling
  changed the image. Resets are exact: a new task, every task exit, any turn that does not read
  pixels locally (a picture replaces the list, or traversal, dry run or a window that
  needs no local read), a scope or context menu, a sensitive snapshot or reading, denied
  permission, a failed or stale capture check, an identity or settings change and a malformed
  full reading. A crop or size failure and a malformed partial reading fall back to a full read.
  A sensitive full or merged reading is returned once, filtered as before, and clears the cache.
  Cached labels are only local `seen` text and are never used for safety or to authorize a cloud
  picture.
- **Safety readers stay separate.** Cloud picture authorization
  (`runtime/picturescreen.py: is_safe_text`), while `look.strict` is true, reads the immutable
  capture with `accurate` then `fast`; point and drag judgement (`runtime/pointrules.py`,
  `runtime/pointwords.py: words_at`) reads the current crop at the point with `accurate`, or gives
  again the labels that pass found in a crop with exactly the same pixels, never an empty or failed
  pass; surface word lookup (`runtime/surfacewords.py`) reads fresh with `accurate`; and previously
  authorized images use `recognize_lines` with `accurate`. Incremental labels, cached or partial, can
  come from an earlier frame or crop and are not keyed to a safety decision, so safety never consumes
  them and fails closed on recognition errors. The incremental cache does not replace, skip or alter
  any of these checks.
- **Planner click feedback (`runtime/clickmark.py`, `runtime/look.py`,
  `runtime/pictureencoding.py`).** One successful point click (`press`, `open` or `menu` with a
  point; not `drag` or an element press) is remembered as the latest click, bound to its picture
  context and window-relative point. On the next planner picture, `PictureRequest.for_planner`,
  called by `Session` before planning, returns a new copy with a 12-pixel high-contrast ring and
  the note hint "The ring marks where the last click landed." only when `take_context` still
  matches the exact pid, bundle, window and binding, and the window frame and scale still match
  and the point maps inside the crop.
  The pending mark is consumed by one planner copy, replaced by a later click and cleared when
  the request closes. The local original, its preview, change detection and safety OCR keep the
  unmarked pixels, and no capture is retaken for the ring. In both modes the exact process,
  window, document, frame and scale must match. The ring changes no safety policy or action line. The ring and
  short hint are visual feedback on that copy only; they do not confirm that an action succeeded
  or prove what lies under the point.

Pixel-read words are untrusted. Local planning can receive `seen` text; with cloud planning enabled
by consent, `cloud_sees: content` can send it to a planner; `cloud_sees: controls` omits `seen`
elements (`runtime/snapshot.py: serialize(private=True)`). Looking is on by default
(`data/fast.yaml: look.enabled`, `look.always`): a picture of the window in front goes only to the
content-mode planner the person connected, when it accepts pictures, never to a subscription CLI
planner, a controls-only request or a dry run. A planner on a server of this Mac can be given it
too, and that picture does not leave the Mac. With `look.strict: false` as shipped the
capture gate skips the sensitive-content and sensitive-pixel checks. Setting `look.strict: true`
restores both checks. The app name or site alone does not block capture.
The exact process, window and document are verified and rechecked before sending in both modes.
`runtime/pointrules.py` judges a point click or drag from the local read above or the
accessibility name; unreadable or unnamed points are refused or ask first (a page's own drawing
surface keeps its rule), a drag is judged at its destination and a point is read again after a
yes. `runtime/safety.py` still decides confirmation, never a model; picture rules for looking at
the screen are unchanged.

## `benchmark.macos_vision`

Draws a 1512 by 982 point Retina window (3024 by 1964 pixels at 2x) with eight English and
Spanish labels in SF Pro. After one warm-up it runs `--runs` measured repetitions (default 10) in
two paths: sequential prepares the picture with `runtime.look._picture` (crop, resize, rulers,
grid, JPEG quality 70) then OCRs; parallel prepares it via `runtime.pipeline.overlap` while OCR
runs on the calling thread. Vision reads the source at `es-ES` and `en-US`, confidence at least
0.4, at most 8 words per line, language correction off, at the selected level. Flags: `--runs N`
(at least 1), `--level fast|accurate` (default `accurate`), `--font-size POINTS` (11 to 40,
default 17), `--dark` (light by default), `--json`; otherwise short text lines. JSON:
`warm_up_runs`, `measured_runs`, `level`, `font_size_in_points`, `contrast`, `scale`,
`image_width`, `image_height`, `picture_width`, `picture_height`, `languages`, `expected_labels`,
`recognized_labels`, `parallel_recognized_labels`, `recognized_labels_equal`, `missing_labels`,
`expected_label_count`, `matched_label_count`, `label_accuracy`, `sequential_p50_ms`,
`sequential_p95_ms`, `parallel_p50_ms`, `parallel_p95_ms`, `ocr_p50_ms`, `ocr_p95_ms`,
`picture_preparation_p50_ms`, `picture_preparation_p95_ms`, `sequential_digest`,
`parallel_digest`, `digests_equal`. `label_accuracy` compares exact labels (outer spaces stripped,
case and accents preserved) from the last sequential run; equality checks labels and picture
digest. OCR reads the source, not the prepared JPEG; timings exclude capture, permissions, privacy
checks, planning and actions. One font size, contrast and eight labels per run; Vision loads on
first use, so compare repeated runs on the same setup.

## `benchmark.label_matrix`

Draws 1460 by 1040 points at 2x (2920 by 2080 pixels) with 48 unique labels in 12 rows of four:
font sizes 12 to 17 points twice, once at normal light contrast and once at mild contrast. Labels
include English and Spanish, accents, mixed case, short words, multi-word phrases and brand
names. One warm-up per mode precedes `--runs` measured reads (default 5) in `accurate` and `fast`
on the same image, using `es-ES` and `en-US`, confidence at least 0.4, at most 8 words per line
and language correction off. `--runs N` must be at least 1; `--json` is accepted and ignored
because it always prints one JSON object.
JSON: `measured_runs`, `warm_up_runs`, `label_count`, `scale`, `image_width`, `image_height`,
`languages`, `modes`; `modes.accurate` and `modes.fast` each report `exact_recall`,
`folded_recall`, `unexpected_tokens`, `median_ms` and `p95_ms`. Recall compares whole entries
after collapsing whitespace: `exact_recall` requires exact case, accents, punctuation and
spelling; `folded_recall` matches after `runtime.lang.fold`, which case-folds and removes
combining accents (`Si` matches `Sí`; `Gardar` does not match `Guardar`). `unexpected_tokens` is
the count of distinct folded word tokens read anywhere that are absent from every expected label
token, repeats once; `read_text` also emits individual words of short multi-word lines, which
count as tokens but do not by themselves satisfy the entry. Exact recall can fall while folded
recall stays high when Vision drops accents or changes case; unexpected tokens are not a
per-label false-positive rate. The matrix is one fixed synthetic layout with light or mild
contrast only, no dark palette; it does not cover real windows, occlusion, scaling, animation,
cursor overlap, icons without text, wrapping, privacy filtering, capture cost or JPEG artifacts.

## `benchmark.label_scale`

Uses the same 48-label matrix as `label_matrix` (1460 by 1040 points at 2x, 2920 by 2080 pixels)
and measures `fast` OCR on copies scaled with high-interpolation Core Graphics into an 8-bit RGBA
bitmap at factors 2.0, 1.5 and 1.0: 2920 by 2080, 2190 by 1560 and 1460 by 1040 pixels. For each
scale it runs `label_matrix.WARM_UP_RUNS` warm-ups (1) and `--runs` measured iterations (default
5, at least 1); `--json` is accepted and ignored because it always prints compact JSON. Each
measured iteration times scaling, then `runtime.host.recognition.read_text` at `fast` with
`es-ES` and `en-US`, confidence at least 0.4, at most 8 words per line and language correction
off, and reports the per-run scaling plus OCR sum as total. Scoring uses the same rules as
`label_matrix`. JSON: `measured_runs`, `warm_up_runs`, `label_count`, `source_width`,
`source_height`, `level`, `scales`; `scales` has keys `2x`, `1.5x` and `1x`, each with
`width_pixels`, `height_pixels`, `exact_recall`, `folded_recall`, `unexpected_tokens`,
`scaling_p50_ms`, `scaling_p95_ms`, `ocr_p50_ms`, `ocr_p95_ms`, `total_p50_ms` and
`total_p95_ms`. Scaling and OCR are timed separately and total is the per-run sum; it excludes
capture, JPEG encoding, planning and actions. It covers only the fixed matrix at three scales with
`fast` OCR, not real windows or `accurate` OCR.

## `benchmark.text_height`

Uses the same 48-label matrix as `label_matrix` (1460 by 1040 points at 2x) and evaluates
`accurate` and `fast` across `minimumTextHeight` values `None` (leave Vision's default unset),
0.03125, 0.016, 0.01 and 0.005. It calls Vision directly rather than
`runtime.host.recognition.read_text`, with `es-ES` and `en-US`, language correction off,
confidence at least 0.4, at most 8 words per line and the same line, word and label scoring as
`label_matrix`. One warm-up and `--runs` measured reads run per mode and height (default 5).
`--runs N` must be at least 1; `--json` is accepted and ignored because it always prints compact
JSON. JSON: `measured_runs`, `warm_up_runs`, `label_count`, `scale`, `image_width`,
`image_height`, `languages`, `minimum_text_heights`, `modes`; `modes.accurate` and
`modes.fast` are arrays in height order, each row with `minimum_text_height`, `exact_recall`,
`folded_recall`, `unexpected_tokens`, `median_ms` and `p95_ms`. The matrix limits are the same
as for `label_matrix`. A sweep runs 2 modes by 5 heights by runs measured reads plus warm-ups and
reports aggregate recall and timing per height, not per-label failures. A `null` minimum height
leaves the platform default rather than disabling the filter.

## `benchmark.point_ocr`

Draws `Enviar` at 15 points in memory at 2x, centered at point (200, 100) in a 400 by 200 point
window, then calls `runtime.pointwords.words_at` with `accurate` and the production point
region. It has no options, prints `'Enviar': '<read>'`, exits 0 when the word is read exactly and
1 otherwise. It captures no screen, measures no latency and covers one word in one position.

## `benchmark.pointer_pixels`

Compares two picture paths at 1x and 2x on a synthetic Core Graphics window, 640 by 400 points by
default: a reference path converts the full window to Pillow and resizes to window points; a
candidate path uses the production pointer image path (`runtime.pointerimage.at_points` through
`runtime.host.pointer.pointer_picture`), which crops and scales inside Core Graphics
(`crop_in_points`) then converts to RGB Pillow; an already point-sized Pillow picture is kept as
is. The scene has two flat panels, four colored markers off center and five Helvetica labels
across English and Spanish down to 12 points. Flags: `--runs N` (default 12, at least 1),
`--warm-up N` (default 2, at least 0), `--width POINTS` and `--height POINTS` (defaults 640 and
400, positive integers). Other sizes scale the same scene proportionally: shape and marker
frames and label positions by width over 640 and height over 400, label font sizes by the
smaller ratio, with the same colors, marker names and labels. Invalid counts or dimensions exit
2. Output is always JSON, and the exit status is 0 when every case matches sizes and markers, 1
otherwise. JSON: `measured_runs`, `warm_up_runs`, `scales`, `labels`, `cases`. Each case has
`scale`, `reference_size`, `candidate_size`, `size_matches`, `orientation_matches`,
`marker_checks` (`name`, `expected_color`, `reference_color`, `candidate_color`, `matches`),
`difference_red`, `difference_green`, `difference_blue`, `difference_overall`,
`reference_median_ms`, `reference_p95_ms`, `candidate_median_ms`, `candidate_p95_ms`,
`median_speedup` and `p95_speedup`. `size_matches` requires both outputs to equal the point size;
`orientation_matches` requires all four marker centers within 40 per RGB channel of the expected
and reference colors. `difference_*` are mean absolute RGB differences on a 0 to 255 channel
scale, not perceptual or OCR accuracy, and speedups are measured reference-to-candidate ratios on
the same machine. Only this fixed scene, two scales, flat colors and one font are covered, not
general picture quality, model inference or a screen capture.

## `benchmark.pointer_scale`

Draws a 1512 by 982 point Retina window (3024 by 1964 pixels at 2x) with the shapes and markers
from `pointer_pixels` and five small English and Spanish labels from 8 to 11 points. It compares
two picture paths at pointer side 1024, target 1024 by 665 pixels: `current` prepares the
point-sized picture with `runtime.pointerimage.at_points` (crop and scale inside Core Graphics to
one pixel a point, then Pillow RGB decode) and resizes it to the target with `fit_to_side`;
`direct` draws the whole Core Graphics window image straight into a new 1024 by 665 RGB bitmap
with `runtime.pixels.draw_window_picture` using high interpolation. In production,
`runtime.vision.point_at` routes a captured window through
`runtime.pointerimage.at_fitted_points`: for an image without a `size` attribute (not already an
in-memory picture) and an integer point frame, it calls the host `pointer_fitted_picture` and
`runtime.pixels.fitted_window_picture`, which draws directly only when the backing pixels are an
exact integer multiple of the point size at one uniform scale (1x, 2x or another equal integer
scale). Otherwise, and when the direct result is missing, mis-sized, or fails, it falls back to
the previous point-size `at_points` path.

After `--warm-up N` warm-up runs (default 2, at least 0), `--runs N` measured runs (default 12, at
least 1) alternate which path goes first: even runs time `current` then `direct`, odd runs time
`direct` then `current`. Always prints one JSON object; invalid counts exit 2. Output JSON:
`measured_runs`, `warm_up_runs`, `window_width_points`, `window_height_points`, `source_scale`,
`source_width`, `source_height`, `pointer_side`, `target_width`, `target_height`, `current_size`,
`direct_size`, `size_matches`, `orientation_matches`, `marker_checks`, `small_text_checks`,
`small_text_matches`, `difference_red`, `difference_green`, `difference_blue`,
`difference_overall`, `current_p50_ms`, `current_p95_ms`, `direct_p50_ms`, `direct_p95_ms`.
`size_matches` requires both pictures to equal the target size. Marker checks compare expected,
current and direct channel values within 40 per RGB channel, and `orientation_matches` requires
all marker checks to pass. Each small-text check compares text-box luma contrast against
thresholds of at least 0.05 in both pictures and at least 0.8 of the current picture's contrast
in the direct one; `small_text_matches` requires all of them. `difference_*` are mean absolute
RGB differences between current and direct on a 0 to 255 channel scale, not OCR accuracy. The
exit status is 0 when size, orientation, marker and small-text checks all pass, and 1 otherwise.
Timings cover rendering alone, excluding capture, model inference, IPC, planning and decision
accuracy.

## `benchmark.regions`

Run `.venv/bin/python -m benchmark.regions --runs 24 --warmup 1` on macOS. The defaults give
each of eight controls a new label, an unchanged label and a deletion at both 1x and 2x.
Each edit starts from the same generated window. The two paths alternate which runs first.

- The full path times recognition and translation into screen coordinates.
- The regional path crops one known control with 16 points of padding, converts the pixels,
  recognizes the text and replaces labels centered in that area of an earlier full reading.

Both use production scaling and whole lines in English and Spanish at confidence 0.4 or higher.
The JSON entries under `scales` report median and p95 times. Strict parity requires nonempty
readings, matching label counts by text and centers within three points. Both paths can miss
the same label. Check new label hits and `deleted_band_output_labels` separately.
`old_text_retained` counts extra copies of the original text compared with the full reading.

The experiment uses a generated change rectangle and does not measure the runtime incremental
cache or its fallbacks. The runtime derives changed 32-pixel tiles from exact frame differences
and discards or resets cached readings as described above. Always run the full privacy checks
before sending a picture to a cloud planner.

## `benchmark.frame_diff`

Takes no arguments and prints pretty JSON. It uses whole-window synthetic frames (1512 by 982
points) at 1x and 2x in three variants: `identical` (copy), `one-change` (16 by 16 point black
square centered) and `resized` (75 percent Lanczos). Three warm-ups and 20 measured iterations
time exact frame equality (`frames_are_equal`: same size, mode and raw `tobytes()` bytes;
`equality_method` is `pillow-tobytes-bytes-equality`) and full production rendering with
`runtime.look._picture`. `saved_median_ms` is the median of rendering minus reuse, where reuse
adds rendering only when frames differ: positive for `identical`, negative for changed frames.
JSON: `warm_up_runs`, `measured_runs`, `equality_method`, `cases`. Each case has `name`,
`variant`, `scale`, `reference_width`, `reference_height`, `candidate_width`, `candidate_height`,
`frames_equal`, `renders_equal`, `equality_median_ms`, `equality_p95_ms`, `rendering_median_ms`,
`rendering_p95_ms`, `reuse_median_ms`, `saved_median_ms`, and the raw per-run lists
`equality_runs_ms`, `rendering_runs_ms` and `reuse_runs_ms`. Equality is exact byte comparison
with no tolerance for compression noise or visual similarity; `renders_equal` compares the
rendered `data_url`, and reuse avoids the render only when pixels are identical. The six synthetic
whole-window cases do not cover surface crops, capture, OCR, planning, real windows, animations
or frame rates; `saved_median_ms` is a measured per-case difference, not a universal saving.

## `benchmark.overlap`

Takes no arguments and prints pretty JSON. It uses whole-window synthetic frames at 1x and 2x
(`window-1x`, `window-2x`), three warm-ups and 20 iterations comparing sequential picture
preparation (`runtime.look._picture` then the fixed 65 ms wait) with `runtime.pipeline.overlap`
preparing on a worker while simulated OCR runs on the calling thread.
JSON: `warm_up_runs`, `measured_runs`, `simulated_ocr_ms`, `cases`. Each case has `name`,
`scale`, `image_width`, `image_height`, `picture_width`, `picture_height`, `simulated_ocr_ms`,
`frame_p50_ms`, `frame_p95_ms` (preparation from sequential runs), `sequential_p50_ms`,
`sequential_p95_ms`, `overlap_p50_ms`, `overlap_p95_ms`, `sequential_runs_ms`, `overlap_runs_ms`,
`sequential_digest`, `overlap_digest` and `digests_equal`. The 65 ms delay is a fixed
simulation, not measured Vision, model or network time, and timings include it. Parity checks
SHA-256 digests of the encoded picture. Results cover only synthetic whole-window frames and
preparation/thread overlap, not capture scheduling, real OCR, real windows or end-to-end latency.

## Local synthetic measurements

Verified on 19 Dec 2026 on a local Apple silicon machine. All runs used the synthetic images
above; exact flags, machine, OS, libraries and run counts are listed because results are only
comparable under the same setup.

- `benchmark.label_matrix --runs 12`, 48 labels on the 2920 by 2080 matrix: default `accurate`
  matched 10 of 48 labels exactly, median 106.3 ms, p95 115.4 ms; `fast` matched 41 of 48 exactly
  and 44 of 48 folded, with 2 unexpected tokens, median 22.8 ms, p95 24.5 ms.
- `benchmark.label_scale --runs 30`, `fast` total median: 2x scale 26.2 ms and 41 of 48 exact;
  1.5x scale 20.3 ms and 39 of 48 exact; 1x scale 16.6 ms and 22 of 48 exact.
- `benchmark.pointer_pixels --runs 30 --width 1512 --height 982`, 2x case: full-resize reference
  median 153.921 ms, direct production path median 2.039 ms; all marker checks matched;
  `difference_overall` was 0.122 on a 0 to 255 scale. This times picture preparation only, not
  model or inference.
- `benchmark.pointer_scale --runs 120` (2 warm-up runs, alternating paths), local Mac synthetic
  1512 by 982 point window at 2x, target side 1024 (1024 by 665): prior two-stage `current` path
  p50 11.276 ms, p95 11.651 ms; direct full-window `direct` path p50 0.839 ms, p95 0.991 ms.
  Sizes matched; orientation, marker and small-text contrast checks passed; mean absolute RGB
  difference 0.032 on a 0 to 255 scale. This measures rendering alone, excluding model, capture,
  IPC or decision accuracy.

These are synthetic measurements from one machine, not promises of accuracy or latency on real
windows, other hardware or other inputs. They exclude screen capture, planning and actions;
`label_scale`, `pointer_pixels` and `pointer_scale` cover only the fixed images and paths
described above.
