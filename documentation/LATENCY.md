# Latency and model selection

22 December 2026

This guide describes the cloud planner accounts supported by the runtime today and how to compare
them for voice latency. It records earlier observations as limited evidence, not benchmark results.
Use the same synthetic fixtures to collect the numbers before changing a default.

## What is enabled today

Cloud planning is opt-in. Local rules and the local selector run first. `data/providers.yaml` is
the single list of model vendors, and the runtime supports every vendor it lists
(`runtime/cloud.py`, `runtime/providers/`, `runtime/planner.py`):

| Account | Implementation | Default model |
| --- | --- | --- |
| `key` | OpenRouter | `deepseek/deepseek-v4.1-flash-1214:nitro` |
| `gemini` | Gemini API | `gemini-3.1-flash-lite` |
| `vercel` | Vercel AI Gateway | `google/gemini-3.1-flash-lite` |
| `anthropic` | Native Anthropic Messages API | `claude-opus-5-5`, low effort |
| `claude` | Authenticated `claude` CLI | `sonnet`, low effort, default in `data/planners.yaml` |
| `chatgpt` | Authenticated `codex` CLI | `gpt-reserve`, low effort, default in `data/planners.yaml` |

The remaining vendors (OpenAI, DeepSeek, Groq, xAI, Mistral, Together, Fireworks, Cerebras, NVIDIA,
Hugging Face, Compatible) and the loopback servers (Local, Ollama, LM Studio, vLLM) use the same
OpenAI-compatible wire. `auto` picks the first usable account among `key`, `claude` and `chatgpt`.
`none` disables the cloud planner. A shell key alone is not consent; keys live in the login
keychain.

For the subscription accounts, the authenticated CLI program controls which models are available.
Choose a model in [Account and model](INTELLIGENCE.md#model-and-priority) or leave it on
**Automatic** for the defaults above. [Quick models over recorded turns](#quick-models-over-recorded-turns)
compares the ones worth trying.

Looking at the screen is on and takes a picture on every turn (`data/fast.yaml: look.enabled`,
`look.always`). A cloud planner that accepts a picture receives the front window's pixels for each
turn of a task, not only a turn that cannot be resolved from control names. The picture is
unredacted: it is the whole window, or the page's drawing surface, one pixel per point, with
rulers. With `look.strict` off, the sensitive content check and
the on-picture text check do not block a capture, so a protected field or a
sensitive reading can be pictured and sent. The exact process, window and document are still
verified before capture and before each single-use send. `look.strict: true` restores the previous
gates. Cloud planning is still a separate consent, and the person can turn looking off in
settings; `AIRFLOW_LOOK=1` or `0` decides looking for one run, over the saved preference and the
shipped default.

A picture turn costs one capture and one encode. One capture is downscaled so its longest edge is
at most `frames.longest_edge` pixels and encoded as JPEG once at `frames.jpeg_quality`; an
unchanged window is not encoded again until `frames.heartbeat_s` has passed, and a change smaller
than `frames.change_threshold` is skipped (`runtime/frames/`). A model whose id starts with a
prefix in `frames.model_longest_edge` gets that longer edge instead. The picture allowance follows
the round budget: one picture per turn, at least `long_task.pictures` (16) for a short task and up
to the round count for a long one.

## Latency routing

Latency routing is optional and off by default. With OpenRouter as the primary account, the user
enables it with the boolean `latency_routing` in the Intelligence policy (`intelligence.json`),
edited while the app is closed. It has no switch in the settings window, is valid only for an
OpenRouter primary, and is cleared when the primary account changes. It does not itself enable cloud planning
or images.

`AIRFLOW_ROUTING` overrides the saved switch for that process. When it is set, a trimmed and
lowercased value equal to `latency` enables latency routing, while any other value, including lists
such as `latency,default`, keeps the default behavior. When it is unset, the saved
`latency_routing` boolean decides. A task that has to act in time asks for the fast tier by itself, at about
twice the price per turn, but only near the moment (the `live` route): while it is on watch, or right after a line that came
too late for the screen. Its other turns, which get things ready, keep the default route (`live_setup`).

When latency routing is active, each OpenRouter request sent to the default endpoint
(`runtime/planner.py`):

- sends `service_tier: "priority"`, so the fast endpoints of the model are tried first. A model without
  one is served by its other endpoints at their price;
- sends `provider: {"sort": "latency"}`, which orders the endpoints of each group;
- removes a terminal `:nitro` suffix from the model name on the wire; other model names stay
  unchanged.

A fast endpoint costs more: twice the price for the OpenAI models measured below.

All other request options stay the same, including `usage`, `reasoning`, `max_tokens`,
`temperature` and streaming. The change applies to every OpenRouter call on the default endpoint,
including selected or escalated models and picture turns.

Accounting keeps the configured model name: `Call.model`, session reports and usage logs retain the
original name, including `:nitro`, and only the request body uses the stripped name. Latency
routing does not affect Gemini, Vercel, Claude, ChatGPT or local requests, and it does not change
custom OpenRouter base URLs (`BASE_URL` or `AIRFLOW_BASE_URL`). It also does not enable cloud
planning; the explicit account and consent rules still apply.

## Routing facts

- [OpenRouter provider selection](https://learn.openrouter.ai/courses/control-routing/provider-selection)
  explains that `:nitro` ranks providers by throughput, while the `latency` provider sort aims at
  first token latency. Airflow's default OpenRouter model uses `:nitro`. Throughput is not time to
  first valid action: a provider can emit tokens quickly yet start late, and first-token routing
  does not measure the rest of the first valid action line or local execution.
- On 8 December 2026, Crusoe Fast advertised up to 1,000 output tokens per second for DeepSeek
  V4.1 Flash: [Crusoe Cloud announcement](https://www.crusoe.ai/resources/blog/deepseek-v4-1-flash-now-faster-on-crusoe-cloud).
  This is vendor advertising for that service. It is not evidence for DeepSeek V4.1 Flash 1214 and
  does not cover image latency.
- Public provider rankings for DeepSeek V4.1 Flash 1214 list Fireworks as a throughput candidate
  and Baseten as a first-token candidate on that exact model:
  [highest throughput](https://providerbench.ai/models/deepseek/deepseek-v4.1-flash-1214/highest-throughput/)
  and [lowest latency](https://providerbench.ai/models/deepseek/deepseek-v4.1-flash-1214/lowest-latency/).
  These rankings fluctuate, are not guaranteed, and measure provider throughput or first-token
  latency, not Airflow time to a valid action or picture latency.
- Evaluate [Gemini 3.5 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)
  and [Gemini 3.8 Flash](https://aistudio.google.com/docs/models/gemini-3.8-flash) on the same fixtures.
  Both are available as explicit choices for direct Gemini, OpenRouter and Vercel. The runtime currently selects Gemini 3.1 Flash-Lite directly and through Vercel:
  [Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) and
  [Gemini 3.5 Flash](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash).
- Vercel AI Gateway provider options are documented at
  [Vercel AI Gateway models and providers](https://vercel.com/docs/ai-gateway/models-and-providers/provider-options).

Provider selection can change which provider serves a request, so changing the ordering can change
the first response. It does not guarantee a faster first token, a valid first action line, task
success or lower cost: provider availability, load and request content vary, and the `latency` sort
targets first-token latency while `:nitro` ranks throughput.

Previous evidence is limited: in one 17 December 2026 comparison (8 runs per routing, round-robin),
the median time to the planner's first line was 548 ms on `:nitro` (minimum 450 ms), 557 ms on
default routing, 701 ms with `sort: latency`, and 761 to 2178 ms on single providers. The
`sort: latency` option was slower than `:nitro` in that small sample, and medians from one setup
are not a guarantee for other requests. DeepSeek V4.1 Flash on `:nitro` remains the default, and
latency routing stays off unless enabled.

### Measured on 22 December 2026

Recorded planner turns (about 6,000 input tokens and one picture) were sent again to OpenRouter in
pairs, in random order, on a kept connection. A line with a random number opened each user message, so
only the system instructions could come from the cache. Times are to the first action line, in
milliseconds.

| Model | Change | Pairs | Median | p90 | Faster in | Same first line |
| --- | --- | --- | --- | --- | --- | --- |
| `openai/gpt-6.2-sol` | default route to `sort: latency` alone | 12 | 1,024 to 2,138 | 1,813 to 2,825 | 1 | 11 |
| `openai/gpt-6.2-sol` | default route to the fast tier | 32 | 1,216 to 1,054 | 1,784 to 1,405 | 21 | 25 |
| `openai/gpt-6.3-astra` | default route to the fast tier | 10 | 1,677 to 1,302 | 2,282 to 1,509 | 10 | 9 |
| `deepseek/deepseek-v4.1-flash-1214` | `:nitro` to `sort: latency` alone | 16 | 648 to 620 | 888 to 1,260 | 8 | 13 |
| `deepseek/deepseek-v4.1-flash-1214` | `:nitro` to latency routing with the fast tier | 16 | 648 to 597 | 888 to 815 | 10 | 12 |
| `deepseek/deepseek-v4.1-flash-1214` | the same request twice | 24 | 682 to 546 | 912 to 734 | 17 | 18 |

`sort: latency` alone moved the OpenAI model to other hosts, which took twice as long. The last row is
the noise of the method: latency routing gives DeepSeek V4.1 Flash nothing that can be told from it. The
same first line is not always written for the same request either: 9 of 10 turns on
`openai/gpt-6.2-sol` when the default route was asked twice, 7 of 10 when the fast tier was. These counts
are too small to say that the fast tier chooses as well on that model.

What was measured and not kept, because its gain was within that noise or it changed the choices:

- a smaller picture (75 and 85 percent) and a lower JPEG quality;
- `detail: low`, which kept the first line on 7 of 12 turns, and no picture, which kept it on 4 of 12;
- the `ultrafast` tier, as fast as the fast one for one and a half times its price;
- `verbosity: low`, and one fixed host in place of the default route;
- asking in the instructions for more lines in each reply, which added 0.1 to 0.25 lines.

The instructions came from the cache in nearly every turn served by OpenAI, marked or not. GPT-6 models
also write the rest of every prompt to the cache, at a quarter more than its price, and no later turn
reads it, because each round sends one new message. Those requests now ask for only the marked
instructions to be written (`data/providers.yaml: caches_unasked`): 0.0107 to 0.0090 dollars a turn on
`openai/gpt-6.2-sol` (40 pairs), with no measurable change in time.

A model that is told what to cache also gets what is alike in every turn of a task as a first, marked part of its user
message: the learned skills, the names of what is known about the person and where the request started
(`runtime/standing.py`). Over 810 recorded turns that part was the same as in the turn before in 769 of 770 and holds
about 315 tokens. The command and how to stay on watch still close the message: moving them would keep some 600 tokens
more in the cache, but nobody has measured whether the model then decides as well.

A new connection costs 60 ms more than a kept one, and a kept one still worked after 100 s without use.
Upload and network take about 60 ms of a turn. The rest is the wait for the model.

## Timing metrics

The runtime records several clocks, and none is output throughput:

- `Call.ms_first_token`: milliseconds from the start of the planner request to the first non-empty
  content delta. The local usage database stores it as `first_ms` and uses it for model preference.
- `Call.ms_first_line`: milliseconds from the start of the planner request to the first complete
  action line accepted by the stream parser (`runtime/actions.py: LineStream`). It is recorded in
  the session report's `brain_calls`, local model metrics as `first_line_ms` when enabled,
  and in `logs/usage.jsonl` for calls that log usage. The line
  is syntactically valid, not necessarily right for the command, allowed by safety, or executed;
  blank and invalid lines do not count, and a reply with no valid line leaves it empty.
- `Call.ms_total`: request or program start to the end of the stream.
- `LiveReport.ms_first_action`: milliseconds from the end of speech to the start time of the first
  action whose result was `done` (excluding remembered actions). It includes actions from local
  rules, so it does not isolate planner latency. It is negative when the action started before the
  speaker finished, and `ms_done` is the end time of the last `done` action. A command with no
  completed action has no value.
- `judge_calls` and `judge_ms` (session report): how many questions the judge answered and how long
  it spent. `judge.timeout_ms` (1500) bounds one question and `judge.done_timeout_ms` (4000) the
  completion check; past either limit the local judge answers and the answer is treated as no
  answer. See [Checking results with a fast model](JUDGE.md).

Measure output throughput separately if needed: fast tokens per second can coexist with slow time to
first token, a late first valid line, or a long action. Do not report vendor throughput or
first-token rankings as Airflow latency.

## Usage log and offline report

Direct HTTP planner calls append one JSON object per line to `logs/usage.jsonl` (`AIRFLOW_LOGS`
moves the directory). The row keeps metadata only: provider, model, language, timings, tokens and
cost; never prompts, replies or image data.

Current rows include fields that older rows may not have:

- `routing`: effective route taken from the request body, one of `latency`, `nitro` or `default`.
  It is `latency` when OpenRouter receives `provider: {"sort": "latency"}`, `nitro` when the
  OpenRouter model ends with `:nitro`, and `default` otherwise, including other providers and
  custom OpenRouter endpoints.
- `picture`: boolean, true when that request carried a picture and false otherwise.
- `ms_first_token`: milliseconds to the first non-empty content delta, or null when no token came.
  `ms_first_line` is a separate field: milliseconds to the first complete action line accepted by
  the parser, or null when none came. A first token can arrive well before a complete line, and a
  reply with tokens but no valid action line has a first token and no first line.

Rows written before these fields existed can lack `routing`, `picture` or `ms_first_token`.
Do not infer them from the model name or other fields. The offline report shows missing `routing`
as `unknown` routing, missing or non-boolean `picture` as `unknown` modality, and counts a missing
`ms_first_token` as missing, never as zero or as `ms_first_line` or `ms_total`.

`benchmark.provider_latency` is an offline reader for an explicitly passed usage file:

```
python -m benchmark.provider_latency path/to/usage.jsonl
python -m benchmark.provider_latency path/to/usage.jsonl --json
```

The file argument is required. There is no default path: the command does not read
`logs/usage.jsonl` on its own. `--json` is optional; without it the report is a readable table.
Omitting the file makes argparse exit with status 2, and an unreadable path or directory exits with
`provider_latency: cannot read usage log`. It does not call a model or the network.

The report groups accepted rows by provider, model, routing and modality (`text` or `picture`) and
shows call counts plus p50 and p95 for `ms_first_token`, `ms_first_line` and `ms_total`. For each
metric it counts missing and invalid values separately; `no first line` counts rows whose
`ms_first_line` is missing. Invalid timings are non-numbers, booleans, negative or non-finite
values. Lines that are not JSON objects with string `provider` and `model`, and lines over 1 MiB,
are counted as `invalid lines` without being printed. Providers, models, routing names and
modalities outside the known values are shown as `unknown` rather than echoed, and language,
tokens and cost do not appear in the report.

The report summarizes logged planner timings; it does not measure action validity, task success or
picture preparation.

## Quick models over recorded turns

22 December 2026. 66 turns recorded on one Mac were sent again through OpenRouter with the planner's
own instructions, each with its picture when it had one. The first actions that count as right were
written down before any model was called. 41 turns are plain commands, 17 belong to a task with a
deadline and 8 stand guard while a task waits. Reasoning was off, or at low effort where a model
cannot turn it off. The turns came from the maintainers' own apps and pages, so they stay out of the
repository, and the numbers say nothing about other work. A model with few turns or a difference of
two or three turns is not better or worse than its neighbour.

| Model | Turns | Right | Commands | Deadline | Guard | First line, median and p90 | USD a turn |
| --- | --- | --- | --- | --- | --- | --- | --- |
| GPT-6.3 Astra | 66 | 98% | 40/41 | 17/17 | 8/8 | 1.91 s, 2.29 s | 0.0250 |
| GPT-6.2 Sol | 66 | 95% | 40/41 | 17/17 | 6/8 | 1.16 s, 1.46 s | 0.0094 |
| Mistral 5 Flash | 132 | 91% | 77/82 | 28/34 | 15/16 | 1.92 s, 5.23 s | 0.0004 |
| Qwen4 Max | 66 | 91% | 38/41 | 16/17 | 6/8 | 1.85 s, 2.67 s | 0.0064 |
| Claude Sonnet 5.6 | 33 | 91% | 20/21 | 7/9 | 3/3 | 2.69 s, 4.80 s | 0.0130 |
| Claude Sonnet 5.5 | 33 | 88% | 21/21 | 7/9 | 1/3 | 1.44 s, 3.80 s | 0.0107 |
| Gemini 4 Hydrogen | 66 | 86% | 33/41 | 16/17 | 8/8 | 3.68 s, 5.90 s | 0.0106 |
| Muse Ember 1.1 | 132 | 81% | 72/82 | 23/34 | 12/16 | 1.52 s, 2.08 s | 0.0002 |
| Hy4 Flash | 132 | 80% | 74/82 | 20/34 | 12/16 | 0.96 s, 1.44 s | 0.0002 |
| Gemini 3.5 Flash Lite | 66 | 80% | 35/41 | 13/17 | 5/8 | 1.90 s, 2.62 s | 0.0021 |
| DeepSeek V4.1 Flash 1214 | 66 | 79% | 35/41 | 10/17 | 7/8 | 0.66 s, 1.05 s | 0.0018 |
| Gemma 4 31B | 132 | 70% | 63/82 | 21/34 | 9/16 | 1.23 s, 2.56 s | 0.0008 |
| Step 3.7 Flash | 66 | 68% | 30/41 | 11/17 | 4/8 | 6.23 s, 12.33 s | 0.0014 |
| Gemini 3.1 Flash Lite | 66 | 67% | 27/41 | 13/17 | 4/8 | 1.47 s, 1.67 s | 0.0015 |
| Claude Haiku 5.5 | 132 | 64% | 60/82 | 14/34 | 10/16 | 1.09 s, 1.65 s | 0.0006 |
| Qwen4 35B A3B | 132 | 61% | 54/82 | 16/34 | 10/16 | 0.98 s, 1.48 s | 0.0002 |
| Gemma 4 26B A4B | 66 | 45% | 20/41 | 8/17 | 2/8 | 0.76 s, 1.08 s | 0.0003 |

DeepSeek, Mistral, Muse, Hy4, Gemma, Step and Qwen4 35B ran on `:nitro`. The right answers of
Mistral, Gemma, Step, Gemini 3.5 Flash Lite and Sonnet 5.5 are counted with the reading that ships
now, applied to the replies they had given: a place in thousandths of the picture becomes points
(`points_in_thousandths` in `data/providers.yaml`), and a number followed by the name of its control
is read. As they were first read, Mistral 5 Flash had 80%, Gemma 4 31B 63%, Step 59% and Gemma 4 26B
35%. One line more in the instructions, that a thought goes in a line that starts with `#`, or that
places are the numbers of the rulers, changed nothing beyond the noise, so neither was added.

What follows from it: the fast recommendation stays, since nothing else answers as soon and is no
less right. GPT-6.2 Sol replaces Claude Sonnet 5.5 as the balanced one: over the same 33 turns it was
right in 31 against 29, sooner and for a little less. GPT-6.3 Astra stays the precise one.

## What a task that has to act in time costs

23 December 2026. Four passes over ten tasks in a page, recorded the day before on `openai/gpt-6.3-astra` with the fast
tier in every turn, worked out again with what ships now. No model was asked anything, so the numbers take for granted
that it answers the same. Prices are the ones charged then (US$15.84 per million input tokens, 0.792 cached and 79.20
output) and half of them without the fast tier; for `openai/gpt-6.2-sol`, 3.92, 0.29 and 15.56, and 2.00, 0.20 and 10.00.

| Change | Turns of the strong model | Fresh and cached input tokens a turn | USD a pass of ten tasks |
| --- | --- | --- | --- |
| As recorded | 810 | 4,851 and 1,998 | 16.32 |
| Texts that flicker go to the fast model after four looks | 783 | 4,837 and 1,998 | 15.75 |
| The fast tier only on watch or after a line that came too late | 810 | 4,851 and 1,998 | 13.40 |
| What is alike in every turn goes in a cached part | 810 | 4,536 and 2,295 | 15.43 |
| The bar and menus of the browser with the first two turns only | 810 | 4,403 and 1,998 | 14.88 |
| All of them | 783 | 4,064 and 2,297 | 10.95 |
| All of them on the balanced model | 783 | 4,064 and 2,297 | 2.83 |

None of the 588 turns that acted or answered is among the 27 that move to the fast model, and none of the lines of those
replies named a control of the browser that is no longer sent. In other recorded tasks a few replies pressed the button that
loads the page again, up to turn 45, so that one is always told, and the whole bar on a turn that is told what to do in its
wait (45 of the recorded ones). Neither is in the table: together they add at most US$0.13 a pass, or 0.03 on the balanced
model. The 37 turns whose cost never came count as the mean turn.
What changes the most is the model, and it may also change the result: the one pass recorded on the balanced model
solved 3 of the 10 tasks for US$3.70, against 7, 4, 6 and 7 on the precise one. A single pass, on earlier code, says little,
but a task that must not fail is a reason to choose the Precision priority.

## Comparison method

Prioritize these measurements in order:

1. p50 and p95 time to the first action that is valid for the command and succeeds, on the same
   fixtures, plus the planner-side `ms_first_line` for the call. Do not substitute time to first
   token or output throughput.
2. End-to-end task success.
3. Cost per successful task or per call, using reported usage where available.

Run every candidate on the same synthetic fixtures: screens, commands, prompts and languages. Do
not use third-party user data, real screens, or real voice recordings. Measure image turns
separately when looking is enabled, and do not infer them from text-only throughput. Report the
model, account, routing options, sample count and failures alongside the results. Do not quote
vendor latency or throughput claims as Airflow results.
