# Accounts, budgets and usage

## Connect a planner

Open **Settings > Intelligence**, choose a provider, and authorize it. The next command uses that
account for requests that need cloud planning. **Only on this Mac** keeps saved connections
available for later while preventing remote planning. Choosing another primary clears the previous
backup, model, and routing choices (including latency routing) while preserving the monthly limit
and warning percentage.

| Account | What you need | How to connect |
| --- | --- | --- |
| ChatGPT | [Codex CLI](https://developers.openai.com/codex/cli/) and an eligible plan | Use an existing ChatGPT session or continue in the browser. |
| Claude | [Claude Code](https://code.claude.com/docs/en/setup) and an eligible plan | Use an existing subscription session or continue in the browser. |
| OpenRouter | An OpenRouter account | Continue in the browser or paste an [API key](https://openrouter.ai/settings/keys). |
| Gemini | A [Google AI Studio key](https://aistudio.google.com/apikey) | Paste and verify the key. Gemini app subscriptions do not cover this connection. |
| Vercel AI Gateway | An [AI Gateway key](https://vercel.com/dashboard/ai-gateway) | Paste and verify the key. |

The subscription programs manage their own sign-in. Freefall checks their reported status and never
reads their credential files. Disconnecting from Freefall leaves their sessions signed in. Key
verification uses provider metadata; a successful check does not guarantee model access or
remaining credits. See [Privacy](PRIVACY.md) for what can leave the Mac.

For an optional text-only connection to Gemini, see [Live planning](LIVE_PLANNING.md).

## Advanced options

For a key-based account, **Advanced options** lets you choose an API model or, with **Model** set
to **Automatic**, a priority. **Balanced** can use recorded successful calls to prefer a faster
model in the same family when its observed average cost is no higher. It compares time to the
first complete action line over at least five successful text calls per model. If there are no
such timings in the family, it can use older time-to-first-token measurements. The two measures
are never mixed.

Gemini 3.5 Flash-Lite and Gemini 3.8 Flash are available in the model picker for Gemini, OpenRouter
and Vercel AI Gateway. Existing defaults are unchanged. The [published 3.8 Flash rates](https://aistudio.google.com/docs/models/gemini-3.8-flash#pricing)
change on January 1, 2027. Local estimates use the date of the call.

An optional backup account can send a request once when the primary returns a quota or rate limit
error before any action has run. Freefall skips this retry for pictures, custom system
instructions, and ongoing conversations, and refuses a retry that would expose additional window
content.

## Route difficult OpenRouter tasks

With **OpenRouter** selected, open **Advanced options**, set **Model** to **Automatic**, and choose
**Balanced** under **Priority**. DeepSeek V4.1 Flash remains the default.

A fixed model or a different priority suspends these routing preferences. Switching accounts clears
them while preserving the monthly limit and warning percentage. With **Only on this Mac**, none of
these options starts a remote planner.

| Option | When it applies |
| --- | --- |
| Complex tasks | A task phrase, multiple clauses, a difficult control named in the request or on screen, or a goal phrase, in Spanish or English. |
| Authorized images | Only a turn that already has permission to send an image. Selecting a model never enables images. |
| Switch when stuck | Once per task after two ineffective steps or a detected loop. Recovery applies to text turns. |
| Low reasoning effort | Requests low effort on these routes. Support and charges depend on the provider. |
| Learn from verified results | Compares the role's model with the default DeepSeek V4.1 Flash route using local metrics. |

Available choices include DeepSeek V4.1 Flash with either provider ordering, GPT-6.1 Terra, Claude
Sonnet 5, Gemini 3.5 Flash, Gemini 3.5 Flash-Lite and Gemini 3.8 Flash. DeepSeek V4 Pro is text only: a fixed V4 Pro choice rejects picture
requests. Automatic recovery uses DeepSeek V4 Pro by default; you can choose another recovery model
or turn recovery off. A recovery model is distinct from the backup account used for quota errors.

Choosing a model authorizes its provider to process the existing planner request for that role. A
switch starts a fresh conversation containing the current request, relevant action history, and
permitted window context. All proposed actions still pass through the same local safety checks.
Reasoning and learning are off by default, and no trial calls are made to collect samples.

With learning and usage recording enabled, **Usage & metrics** shows verified successes over
scored attempts by model and role. Only a visible goal can confirm success. A stalled loop or
unverified effect counts as failure. Cancellation, refusal, and a planner's unsupported claim of
success are never counted as success. Only the final uninterrupted model and role phase receives
credit. Each role keeps at most 100 results per model, and each candidate needs five observations
before a switch. A 10 percentage-point difference in success rate takes priority; cost and model
latency break close ties. Try different choices to build history. Pausing usage recording suspends
learning, and clearing recorded metrics deletes these samples without resetting the monthly
allowance.

Web research that writes to Notes uses the complex route when configured. After two consecutive
public planning corrections the existing recovery option can switch models once. The rejection
limit still applies. Freefall checks the inserted body locally before recording success. A title
alone, a private turn or an unverified write cannot earn credit. When the command stays on a
complex route, a control disappearing from the next screen no longer forces a model change.

## OpenRouter latency routing

With OpenRouter as the primary account, **Advanced options** lets you turn latency routing on or
off. It is optional, off unless enabled, and saved as the boolean `latency_routing` in the
Intelligence policy (`intelligence.json`). It is valid only for an OpenRouter primary, and
switching accounts clears it with the other routing choices. Turning it on does not enable cloud
planning or images.

When on, OpenRouter requests to the default endpoint sort providers by latency and drop a trailing
`:nitro` from the model name on the wire. Selected or escalated models and picture turns on that
endpoint follow the same option; accounting keeps the configured model name, and other request
options, safety checks, accounts and custom endpoints are unchanged.
[Latency and model selection](LATENCY.md) gives the exact request changes, the `FREEFALL_ROUTING`
environment override, timing definitions and previous measurements.

Provider selection can change which provider answers and therefore the first response, but it
offers no latency or success guarantee. Live provider availability and load vary, and the sort
targets first-token latency, not the first valid action or task completion. In the previous
17 December 2026 comparison in [Latency and model selection](LATENCY.md), `sort: latency` had a
higher median time to the first planner line than both `:nitro` and default routing. DeepSeek V4.1
Flash on `:nitro` remains the default, with latency routing off unless enabled.

## Read usage

Open **Settings > Usage & metrics** and select a time range. Refresh to include recent commands. A
single command can involve multiple model calls, including speculative attempts. Cached input and
reasoning tokens are included in their corresponding totals where reported. Speech duration
includes captured silence. Missing counts and prices can make totals incomplete. Subscription
calls have no assigned API charge.

The dashboard reads local records from `~/Library/Application Support/Freefall/usage.sqlite3`.
They contain route, provider, and model identifiers, timestamps, counts, durations, outcomes, and
costs. They exclude audio, transcripts, window contents, image data, and credentials. Export an
aggregate CSV, pause recording, or clear recorded metrics from this screen.

## Set a monthly API budget

Set a USD amount and a warning percentage under **Advanced options**. Warnings appear in
**Intelligence** and **Usage & metrics**. Zero disables the limit. The budget counts metered API
calls made through Freefall while enabled, starting at activation. It uses reported costs where
available and estimates supported Gemini prices from tokens. Provider invoices can differ.

Freefall checks the limit before each metered API call. One call can take the total over the limit.
A pending call or unknown charge pauses further API calls while a limit is set. The counter resets
at the start of the next local calendar month. Clearing or pausing usage history leaves this
separate monthly total intact. Nonsecret policy preferences live in `intelligence.json` beside the
database, including `latency_routing`.
