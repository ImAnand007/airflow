# Accounts, budgets and usage

## Which model runs, and what it costs

Most everyday commands run by rules on your Mac: no model, no account, no cost. The rest goes to the
account you connect. With **Model** on **Automatic** and **Priority** on **Balanced**, Airflow picks
the fast or the balanced recommendation of that account for each turn. On OpenRouter the three are:

| Recommendation | Model | When it runs | Right | First line | US$ a turn |
| --- | --- | --- | ---: | ---: | ---: |
| Fast | DeepSeek V4.1 Flash | Commands and tasks. It also keeps watch while a task waits for something, and chooses among the places and shots your Mac worked out. | 79% | 0.7 s | 0.002 |
| Balanced | GPT-6.2 Sol | A request that has to act in time, except while it waits and nothing new shows, open-ended activities, and a task that got stuck | 95% | 1.2 s | 0.009 |
| Precise | GPT-6.3 Astra | Commands, tasks and requests that have to act in time, once you set **Priority** to **Precision** | 98% | 1.9 s | 0.025 |

A request that has to act in time (“if”, “when”, “until”, “before 5:00”) goes to the balanced model,
GPT-6.2 Sol, because there may be no second try. Only while it waits and nothing new shows does the
fast one keep watch. The words are matched broadly, so an ordinary request with “before” in it can take
this route too.
[Route by kind and account](#route-by-kind-and-account) has the exact rules. Such turns can ask
OpenRouter for the faster tier, at about twice the price.

The numbers come from [66 recorded turns](LATENCY.md#quick-models-over-recorded-turns): the first line
is a median, **Right** is the share of turns with a right answer, and the price is the normal one. A
task is many turns, so what you pay depends mostly on the model and on how long the task goes on:

- Ten live web tasks on the precise model cost [about US$16](BENCHMARKS.md#fifteen-live-tasks), from
  US$0.05 to US$5.57 each. The same ten on the balanced model cost US$3.68, and fewer were solved: 3
  of 10 against 4 to 7.
- A short game won on the fast model cost about US$0.01.

To spend less:

- Set **Priority** to **Speed**, or choose one **Model** in **Settings > Account and model**. The
  menu also has open models, such as Gemma 4 and Qwen4 35B, at less than US$0.001 a turn. They were
  right less often: 70% and 61%.
- Use a server on your own Mac, with no charge per turn. We have no live results with one yet.
- Keep the limits. One request stops at US$10 unless you change it in **Settings > Behavior**, and
  you can set a [monthly budget](#set-a-monthly-api-budget).

## Connect a planner

Open **Settings > Providers**. Click a connected subscription or a provider with a saved key to
switch accounts. If the provider has no default model, choose a model the first time. Airflow
remembers that choice on the Mac. Right-click a provider to manage its connection. For a separate
voice session, see [Live conversation](CONVERSATION.md).

To use a local planner, start the server and load a model. Click its name in **Providers** and
pick one of the models it reports. If the list is empty, check the server and retry. The server
must expose the OpenAI-compatible `/v1/models` and `/v1/chat/completions` paths on `127.0.0.1`.
The default ports are 8177 for llama.cpp, 11434 for Ollama, 1234 for LM Studio and 8000 for vLLM.
Choosing a local planner leaves the separate live conversation setting unchanged. To try the
local planner with normal voice commands, turn **Live conversation** off. A verified local
server on this Mac can still handle requests when the monthly API budget is exhausted. Your
saved limit applies again when you switch back to a metered API.

A model trained to call tools may call Airflow's verbs as if they were its own tools, and then
nothing runs. With llama.cpp (the **Local** account) Airflow prevents it: before each request it
asks the server how the loaded model writes an answer (`/apply-template`, with fixed words and
nothing of yours) and sends a grammar that only allows action lines, after a thought when the
model writes one (`runtime/replyframe.py`, `runtime/linegrammar.py`, `grammar` in
`data/providers.yaml`). The reply goes through the same parser and safety checks as any other. The
grammar fixes the form of the reply, not what the model decides. The other local servers get the
request without it. A server that says its model reads no pictures gets the turn again without the
picture, and that model is no longer told to look.

An open model that can think, such as Gemma 4 or Qwen4, does it on every turn unless it is told not
to, and the thought takes the time and the room of the answer. Airflow tells the server to answer at
once (`without_thought` in `data/providers.yaml`) except on a turn that has something to work out. A
server that refuses that is asked again without it, and a thought that a server leaves in the answer
is taken out before the lines are read (`runtime/replythought.py`). LM Studio does not document how to
turn a thought off in a request: if the model still thinks, turn it off in the settings of the model.

A turn with its picture is 5,000 to 8,000 tokens, more than the context some servers load a model
with. Load it with at least 16,384: `-c 16384` in llama.cpp, `OLLAMA_CONTEXT_LENGTH=16384` for
Ollama, or the context length of the model in LM Studio. Ollama may cut a request that is too long
without saying so. A server that does say so gets the turn once more without the picture, and the
model still gets the picture of the next turn.

A server of MLX works in the **vLLM** account when it listens on its port, for example
`mlx_vlm.server --port 8000`. Some versions of `mlx_lm.server` read no pictures.

`data/providers.yaml` is the single list of model vendors: adding a vendor is one entry there and
no code. The settings menu offers every vendor the file lists, plus the two subscription programs:

| Account | What you need | How to connect |
| --- | --- | --- |
| ChatGPT | [Codex CLI](https://developers.openai.com/codex/cli/) and an eligible plan | Use an existing ChatGPT session or continue in the browser. |
| Claude | [Claude Code](https://code.claude.com/docs/en/setup) and an eligible plan | Use an existing subscription session or continue in the browser. |
| OpenRouter | An OpenRouter account | Continue in the browser or paste an [API key](https://openrouter.ai/settings/keys). |
| Gemini | A [Google AI Studio key](https://aistudio.google.com/apikey) | Paste and verify the key. Gemini app subscriptions do not cover this connection. |
| Vercel AI Gateway | An [AI Gateway key](https://vercel.com/dashboard/ai-gateway) | Paste and verify the key. |
| Anthropic, OpenAI, DeepSeek, Groq, xAI, Mistral, Together, Fireworks, Cerebras, Hugging Face | An API key for that vendor | Paste and verify the key. All but Anthropic then ask for the model. A restricted key that may not list models is kept too, and a wrong one is refused. |
| NVIDIA | An API key | Paste the key and choose the model. NVIDIA has no free way to check a key, so a wrong one shows with the first request. |
| Compatible | A base URL and key for an OpenAI-compatible endpoint | The app has no field for the address: write `custom_base_url` and `custom_model` in `settings.json` and store the key with `python -m runtime.secrets COMPATIBLE_API_KEY`. The app lists it once its key is stored. |
| Local, Ollama, LM Studio, vLLM | A server running on this Mac | Point Airflow at the loopback endpoint; no key is needed. |

The subscription programs manage their own sign-in. Airflow checks their reported status and never
reads their credential files. Disconnecting from Airflow leaves their sessions signed in. Key
verification uses provider metadata; a successful check does not guarantee model access or
remaining credits. See [Privacy](PRIVACY.md) for what can leave the Mac.

The `anthropic` vendor is a direct streaming call to the Anthropic Messages API, not the installed
program; the `claude` account runs the `claude` program the person is already signed in to. A
client can store a key with the `key_set` message (the value is never echoed back). The Mac app checks
the key first and stores it itself, through the same system tool the core reads it with
(`/usr/bin/security`): macOS asks for the login password when another program reads a key an app
stored on its own. A client asks for a
vendor's model list with `models_list` and receives it as `models`, and is told which accounts are
usable with `accounts` (each entry carries the vendor name, its key variable, whether it is local,
and whether it is usable without further credentials). A fixed model choice is a `vendor:model` spec, for example
`openrouter:deepseek/deepseek-v4.1-flash-1214:nitro`.

For an optional text-only connection to Gemini, see [Live planning](LIVE_PLANNING.md).

## Model and priority

Choose a provider, open **Settings > Account and model** and pick a **Model**; the choice is saved
at once. **Recommended** groups three starting points by speed, balance, and precision. These
suggestions reflect provider guidance. Results depend on the task, account, and service load.
**Other models** lists the remaining choices. This page has these menus for OpenRouter, Gemini,
Vercel AI Gateway, Claude and ChatGPT. For another provider with a saved key, right-click it in
**Settings > Providers** and pick **Choose model**. Anthropic has no model menu in the app: it uses
the `default_model` of `data/providers.yaml`.

For Claude and ChatGPT, Airflow passes the selection to the installed program. Access depends
on your plan and CLI version. Claude's `haiku`, `sonnet`, and `opus` aliases follow the CLI's
current choices. Select an explicit version to keep requesting that version. Both subscription
connections receive text only.

The app and runtime share `data/model_menu.json`, and the picker can ask the vendor for its own
model list. Airflow asks a local server for a fresh list each time you open its model picker.
A remote listing is kept for a day in Airflow's support folder, so opening the menu again
makes no request, and the shipped menu is used when the vendor cannot be reached. A model that
rejects temperature is sent without it, and a model that rejects a request that disables reasoning
is sent with reasoning at low effort and remembered for the session once the retry is accepted
(`data/providers.yaml` quirks), so a request does not fail on an option the model does not take.
A reply the model cut at its token limit before any action line is retried once with the larger token
room the reasoning path uses, and only when that room is really larger; a reply the provider filtered,
and a turn that already had that room, is an error, not a silent success. Every request
of a turn is charged to the turn, so a retried turn counts both.
A reply that cannot be read (a damaged stream, a page of a network's own instead of the answer, or a
stream that closed before any action line) is asked for once more, only before any action has run.
If the second one cannot be read either, Airflow says that the model did not answer.
**Automatic** preserves the provider defaults independently of recommendation labels. **Priority**
applies while **Model** is **Automatic**. **Balanced** can use recorded successful calls to prefer a
faster model in the same family when its observed average cost is no higher. It compares time to the first complete action
line over at least five successful text calls per model. If there are no such timings in the
family, it can use older time-to-first-token measurements. The two measures are never mixed.

Local estimates use the date of the call. The published rates for
[Gemini 3.6 Flash](https://aistudio.google.com/docs/models/gemini-3.6-flash#pricing) and
[Gemini 3.8 Flash](https://aistudio.google.com/docs/models/gemini-3.8-flash#pricing) change on
January 1, 2027.

An optional backup account can send a request once when the primary returns HTTP 402 (quota) or
429 (rate limit) before any action has run. The backup is given a fresh exchange, and the picture
only when it reads pictures; a retry that would expose additional window content is still refused.
Without a backup, a rate limit of an API is waited out like a lost connection, for about 15 seconds
and only before any action has run. A quota that ran out and a subscription at its limit are not
sent again.

## Route by kind and account

Every account with recommendations in `data/model_menu.json` plans a task and a command on its fast
recommendation, whatever the vendor, and a turn with a picture keeps its tier too. A request that
names an open-ended activity (`runtime/routing.py: activity_like`, the same classification that
makes it a long task) is the one exception: it plans on the account's balanced recommendation with
low reasoning from its first round, the route the stuck-task rescue uses, without spending the
rescue's bounded rounds. Every other task never switches to a slower model by itself: the account's
balanced recommendation is the stuck-task recovery only. A connected account is used even when no
primary was saved, so the tier follows the account that is actually planning. An explicit choice
wins in a fixed order: a pinned model first, then a stuck-task recovery, then the picture model,
then the complex route, and otherwise the request's own. An activity's own model is the account's
balanced one and it does not take the complex route unless a complex model is pinned for the task
tier; a pinned model, a chosen picture model and the precise priority still win for it. The tier
travels with each request, so a draft made while the user is still speaking keeps its own kind.
Claude's short catalog names (`haiku`, `sonnet`, `opus`) are resolved to real model ids through
`data/model_names.yaml`.

The tier chooses the model only: a task round is not asked to think, except an activity, which asks
for low reasoning from its first round. Reasoning is requested otherwise only when the `reasoning`
option below asks for it, on a recovery round, or on a turn that has something to work out: its last
step came to nothing, its picture shows what earlier clicks uncovered, it looks at what it just wrote,
or an open menu asks for one of its choices (`runtime/afterthought.py`).
A measured task round on a thinking model spent 400 to 1150 reasoning tokens and 4 to 13 seconds to
produce one action line; the same model answers in about a second without reasoning.

An Anthropic key follows the same rule on its own API. A turn that needs to think is sent with
`thinking_effort` instead of `effort` (`data/anthropic.yaml`), and every other turn has thinking off
on the models that allow it. How each family is told is in `data/providers.yaml` (`thinking`). That
account has no models by tier in the menu, so every turn keeps the model you chose. A Claude or
ChatGPT subscription keeps its model too, and runs its program with the `thinking_effort` of
`data/planners.yaml` on a turn whose last step came to nothing. The extra quality and time of these
turns have not been measured against either service.

The **Speed** and **Precision** priorities pick the catalog's fast and precise recommendations for a
command; a task uses the fast one unless the priority is **Precision**, which uses the precise one for
tasks too.

A request that has to act in time ("if Ana declines, call Luis", "before 9:00") is the other exception:
its turns take the balanced recommendation, or the precise one with **Precision**, and with **Speed** the
fast one like every other request. So the dearest model of an account is only used by the person who asked
for it. While such a task waits and nothing new shows, its turns stay with the fast model
(`runtime/intelligence/sentinel.py`), which is never asked to think. What it would do instead of waiting is
worked out by the model of the task. When it gives no line at all the task waits on, and the model of the task
takes the next such turn.

## Route difficult OpenRouter tasks

With **OpenRouter** selected, open **Settings > Account and model**, set **Model** to **Automatic**,
and choose **Balanced** under **Priority**. DeepSeek V4.1 Flash remains the default. The settings
window has the first three options of the table. The last two have no switch there: with the app
closed, set `"reasoning": true` or `"adaptive": true` in
`~/Library/Application Support/Airflow/intelligence.json`, which the app writes the first time you
change something on that page.

A fixed model or a different priority suspends these routing preferences. Switching accounts clears
them while preserving the monthly limit and warning percentage. With cloud planning off, none of
these options starts a remote planner.

| Option | When it applies |
| --- | --- |
| Complex tasks | A task phrase, multiple clauses, a difficult control named in the request or on screen, or a goal phrase, in Spanish or English. A task with a chosen complex model uses it even when the request is not complex. |
| Tasks with an image | Only a turn that already has permission to send an image. Selecting a model never enables images. |
| Switch model when stuck | Once per task after two ineffective steps or a detected loop, and only for at most `data/fast.yaml: escalation.rounds` (2) rounds, counted only for the rounds the rescue really plans. A rescue round that changed the screen hands the task back to its own fast model, with the rescue's plan in the history; rounds that change nothing end the task as stuck, and so does a read that cannot be verified, which no rescue may overrule. A loop found while the lines are running reaches the rescue too. Recovery applies to every turn, including one with a picture, and only to a model that reads pictures and is no weaker than the one in use. When the recovery model is the model in use, or a weaker one, the round stays on that model and is sent with reasoning: being stuck is answered by thinking, not by a worse model. |
| Low reasoning effort (`reasoning`) | Requests low effort for every request. Without it, only an activity, a recovery round and a turn that has something to work out ask for it. Support and charges depend on the provider. A model family that cannot disable reasoning keeps its own minimum, as `data/providers.yaml` says. |
| Learn from verified results (`adaptive`) | Compares the role's model with the default DeepSeek V4.1 Flash route using local metrics. |

The picker offers the models listed for OpenRouter in `data/model_menu.json`. Some models are
text-only, and a fixed text-only choice rejects picture requests. Automatic recovery uses the
account's balanced recommendation by default; you can turn recovery off, or name another model as
`recovery_model` in `intelligence.json`. A recovery model is distinct from the backup account used
for quota errors.

Choosing a model authorizes its provider to process the existing planner request for that role. A
switch starts a fresh conversation containing the current request, relevant action history, and
permitted window context. All proposed actions still pass through the same local safety checks.
Reasoning and learning are off by default, and no trial calls are made to collect samples.

With learning and usage recording enabled, Airflow keeps verified successes over
scored attempts by model and role. Only a visible goal can confirm success. A stalled loop or
unverified effect counts as failure. Cancellation, refusal, and a planner's unsupported claim of
success are never counted as success. Only the final uninterrupted model and role phase receives
credit. Each role keeps at most 100 results per model, and each candidate needs five observations
before a switch. A 10 percentage-point difference in success rate takes priority; cost and model
latency break close ties. Try different choices to build history. Pausing usage recording suspends
learning, and clearing recorded metrics deletes these samples without resetting the monthly
allowance.

When the command stays on a complex route, a control disappearing from the next screen no longer
forces a model change.

## OpenRouter latency routing

With OpenRouter as the primary account, latency routing can be turned on with the boolean
`latency_routing` in the Intelligence policy (`intelligence.json`), edited while the app is closed.
It is optional, off unless enabled, and has no switch in the settings window. It is valid only for
an OpenRouter primary, and switching accounts clears it with the other routing choices. Turning it on does not enable cloud
planning or images.

When on, OpenRouter requests to the default endpoint ask for the fast tier of the model, sort
providers by latency and drop a trailing `:nitro` from the model name on the wire. The fast tier costs
more, twice the price for the OpenAI models, and a model without one keeps its normal price. Selected or escalated models and picture turns on that
endpoint follow the same option; accounting keeps the configured model name, and other request
options, safety checks, accounts and custom endpoints are unchanged.
[Latency and model selection](LATENCY.md) gives the exact request changes, the `AIRFLOW_ROUTING`
environment override, timing definitions and previous measurements.

Provider selection can change which provider answers and therefore the first response, but it
offers no latency or success guarantee. Live provider availability and load vary, and the sort
targets first-token latency, not the first valid action or task completion. In the previous
17 December 2026 comparison in [Latency and model selection](LATENCY.md), `sort: latency` had a
higher median time to the first planner line than both `:nitro` and default routing. With the fast
tier, on 22 December 2026, the median first line came 13 percent sooner on `openai/gpt-6.2-sol` and 22
percent sooner on `openai/gpt-6.3-astra`, and no sooner on the default model. DeepSeek V4.1
Flash on `:nitro` remains the default, with latency routing off unless enabled.

## Read usage

Open **Settings > Usage and metrics** and select a time range. A
single command can involve multiple model calls, including speculative attempts. Cached input and
reasoning tokens are included in their corresponding totals where reported. Speech duration
includes captured silence. Missing counts and prices can make totals incomplete. Subscription
calls have no assigned API charge.

The dashboard reads local records from `~/Library/Application Support/Airflow/usage.sqlite3`.
They contain route, provider, and model identifiers, timestamps, counts, durations, outcomes, and
costs. They exclude audio, transcripts, window contents, image data, and credentials. Export an
aggregate CSV, pause recording, or clear recorded metrics from this screen.

Direct HTTP planner runs also append metadata-only rows to `logs/usage.jsonl` (`AIRFLOW_LOGS`
changes the folder), with the same fields and no prompts or replies. Pausing recording stops those
rows as well as the database events. Clearing recorded metrics must remove this file and its
rotations, not only the database: the core exposes `runtime.usage_log.clear()` for that.

## Set a monthly API budget

Under **Monthly API budget** in **Settings > Account and model**, set a USD amount and a warning
percentage. The same card shows what the month has used. Zero disables the limit. The budget counts
metered API calls made through Airflow while enabled, starting at activation. It uses reported costs where
available and estimates the rest from tokens, for the models whose prices it knows. Provider invoices can differ.

Airflow checks the limit before each metered API call. One call can take the total over the limit.
A pending call or unknown charge pauses further API calls while a limit is set. A call that never
reached the service, or that it refused, counts as no charge and pauses nothing. A reply that was
stopped, or lost, before its usage came counts as the most that request could have cost, so the
limit holds and the planner keeps working: every byte sent counts as a token, a picture as 2,240
tokens (the most Gemini documents for one) and the reply as its whole token limit. A request on the
fast tier counts twice. Airflow can do this only for the models whose prices it knows: Gemini, directly
or through Vercel AI Gateway or OpenRouter, the models of those two gateways it lists
(`runtime/intelligence/pricing.py`), among them the ones recommended for OpenRouter, and Claude and
GPT-6 on the API of their own maker (`runtime/intelligence/makerrates.py`). With any other model the
charge stays unknown and pauses the calls. The counter resets at the start of the next local calendar month. Clearing or pausing
usage history leaves this separate monthly total intact. Nonsecret policy preferences live in
`intelligence.json` beside the database, including `latency_routing`.

**Spending limit per request**, in **Settings > Behavior**, is separate: US$10 as shipped, and a request
that reaches it stops. It counts the same way: the dollars the provider reports, or an estimate from its
tokens when it reports none. A model whose price is unknown counts as nothing there, so the limit cannot
stop it, and the panel says "cost unknown" after the request.
