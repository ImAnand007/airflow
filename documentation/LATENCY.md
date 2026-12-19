# Latency and model selection

19 December 2026

This guide describes the cloud planner accounts supported by the runtime today and how to compare
them for voice latency. It records earlier observations as limited evidence, not benchmark results.
Use the same synthetic fixtures to collect the numbers before changing a default.

## What is enabled today

Cloud planning is opt-in. Local rules and the local selector run first, and private apps and sites
never go to a cloud planner. The runtime supports these accounts (`runtime/cloud.py`,
`runtime/providers/`, `runtime/planner.py`):

| Account | Implementation | Default model |
| --- | --- | --- |
| `key` | OpenRouter | `deepseek/deepseek-v4.1-flash-1214:nitro` |
| `gemini` | Gemini API | `gemini-3.1-flash-lite` |
| `vercel` | Vercel AI Gateway | `google/gemini-3.1-flash-lite` |
| `claude` | Authenticated `claude` CLI | `sonnet`, low effort, pinned in `data/planners.yaml` |
| `chatgpt` | Authenticated `codex` CLI | `gpt-reserve`, low effort, pinned in `data/planners.yaml` |

`auto` picks the first usable account among `key`, `claude` and `chatgpt`. `none` disables the
cloud planner. A shell key alone is not consent; keys live in the login keychain.

For the subscription accounts, the authenticated CLI program controls which models are available.
The runtime pins the model and effort, and the user selects only the account. Claude Haiku 5.5 and
OpenAI GPT-6 Luna are possible comparison candidates only, not current defaults:

- [Claude Haiku 5.5](https://platform.claude.com/docs/en/models/haiku-5-5/overview)
- [OpenAI GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)

Looking at the screen is off by default (`data/fast.yaml: look.enabled`). When the user opts in
(`FREEFALL_LOOK=1` or the setting), the planner can receive a picture for a turn that cannot be
resolved from control names. This is one-shot and opt-in, not a continuous desktop feed. OpenAI
Skydive uses a continuous desktop video feed: [Meet Skydive](https://openai.com/index/meet-skydive/).

## Latency routing

Latency routing is optional and off by default. With OpenRouter as the primary account,
**Settings > Intelligence > Advanced options** lets the user enable it. The boolean is saved as
`latency_routing` in the Intelligence policy (`intelligence.json`), is valid only for an OpenRouter
primary, and is cleared when the primary account changes. It does not itself enable cloud planning
or images.

`FREEFALL_ROUTING` overrides the saved switch for that process. When it is set, a trimmed and
lowercased value equal to `latency` enables latency routing, while any other value, including lists
such as `latency,default`, keeps the default behavior. When it is unset, the saved
`latency_routing` boolean decides.

When latency routing is active, each OpenRouter request sent to the default endpoint
(`runtime/planner.py`):

- sends `provider: {"sort": "latency"}`;
- removes a terminal `:nitro` suffix from the model name on the wire; other model names stay
  unchanged.

All other request options stay the same, including `usage`, `reasoning`, `max_tokens`,
`temperature` and streaming. The change applies to every OpenRouter call on the default endpoint,
including selected or escalated models and picture turns.

Accounting keeps the configured model name: `Call.model`, session reports and usage logs retain the
original name, including `:nitro`, and only the request body uses the stripped name. Latency
routing does not affect Gemini, Vercel, Claude, ChatGPT or local requests, and it does not change
custom OpenRouter base URLs (`BASE_URL` or `FREEFALL_BASE_URL`). It also does not enable cloud
planning; the explicit account and consent rules still apply.

## Routing facts

- [OpenRouter provider selection](https://learn.openrouter.ai/courses/control-routing/provider-selection)
  explains that `:nitro` ranks providers by throughput, while the `latency` provider sort aims at
  first token latency. Freefall's default OpenRouter model uses `:nitro`. Throughput is not time to
  first valid action: a provider can emit tokens quickly yet start late, and first-token routing
  does not measure the rest of the first valid action line or local execution.
- On 8 December 2026, Crusoe Fast advertised up to 1,000 output tokens per second for DeepSeek
  V4.1 Flash: [Crusoe Cloud announcement](https://www.crusoe.ai/resources/blog/deepseek-v4-1-flash-now-faster-on-crusoe-cloud).
  This is vendor advertising for that service. It is not evidence for DeepSeek V4.1 Flash 1214 and
  does not cover image latency.
- Compare Gemini 3.1 Flash-Lite and Gemini 3.5 Flash for speed versus grounding on the same
  fixtures. The runtime currently selects Gemini 3.1 Flash-Lite directly and through Vercel:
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

## Timing metrics

The runtime records several clocks, and none is output throughput:

- `Call.ms_first_token`: milliseconds from the start of the planner request to the first non-empty
  content delta. The local usage database stores it as `first_ms` and uses it for model preference.
- `Call.ms_first_line`: milliseconds from the start of the planner request to the first complete
  action line accepted by the stream parser (`runtime/actions.py: LineStream`). It is recorded in
  the session report's `brain_calls` and, for calls that log usage, in `logs/usage.jsonl`. The line
  is syntactically valid, not necessarily right for the command, allowed by safety, or executed;
  blank and invalid lines do not count, and a reply with no valid line leaves it empty.
- `Call.ms_total`: request or program start to the end of the stream.
- `LiveReport.ms_first_action`: milliseconds from the end of speech to the start time of the first
  action whose result was `done` (excluding remembered actions). It includes actions from local
  rules, so it does not isolate planner latency. It is negative when the action started before the
  speaker finished, and `ms_done` is the end time of the last `done` action. A command with no
  completed action has no value.

Measure output throughput separately if needed: fast tokens per second can coexist with slow time to
first token, a late first valid line, or a long action. Do not report vendor throughput or
first-token rankings as Freefall latency.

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
vendor latency or throughput claims as Freefall results.
