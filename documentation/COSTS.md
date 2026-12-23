# Costs

Project budget: about US$100 in total. Ask before any single spend above US$5. Amounts cover paid
API calls and rented GPUs.

| Date | Item | Amount (US$) | Running total (US$) |
|---|---|---:|---:|
| 2026-12-16 | Research and local runtime. No paid API calls and no rented GPU. | 0.00 | 0.00 |
| 2026-12-16 | OpenRouter, DeepSeek V4.1 Flash 1214: one benchmark run (18 commands) and two test calls. | 0.01 | 0.01 |
| 2026-12-16 | OpenRouter: benchmark runs with the planner as fallback (about 250 calls). | 0.03 | 0.04 |
| 2026-12-16 | OpenRouter: 960 teacher calls that generated 21,945 validated commands (`training.generate`). | 0.32 | 0.36 |
| 2026-12-16 | Runpod: two RTX 4090 pods at US$0.89 per hour (about 25 minutes with no successful run; about 45 minutes for the training run). Both terminated. Amount from the account balance: US$10.00 loaded, US$9.16 left. | 0.84 | 1.20 |
| 2026-12-16 | OpenRouter, agent swarm on the code: 16 DeepSeek V4.1 Flash workers, US$0.86; one read-only audit by GPT-6.3 Astra, US$1.61 ([AUDIT.md](AUDIT.md)); four automatic reviews by DeepSeek V4 Pro that hung and returned nothing, US$0.81. | 3.28 | 4.48 |
| 2026-12-16 | OpenRouter: teacher commands for 354 new screens (1,784 calls, US$0.57), model comparison and local/cloud threshold measurements (US$0.13), and three more workers (US$0.14). | 0.84 | 5.32 |
| 2026-12-16 | Runpod: one H100 80 GB pod at US$4.39 per hour, about 1 h 50 min for the 1.7B selector, the 0.6B selector, and the 0.6B on every screen. Balance fell from US$9.16 to US$2.04. | 7.12 | 12.44 |
| 2026-12-17 | OpenRouter, night of 16 to 17 December: planner calls made by the runtime in the task benchmark, live runs and manual tests, 1,328 calls, US$1.85 (local `logs/usage.jsonl`); four DeepSeek workers on the code (plan memory, the coding-agent planner, the tree diff, the READMEs), US$0.21 (`swarm-opencode` ledger). No GPU rented. | 2.06 | 14.50 |

The table ends on 17 December 2026. Later spending is not listed here.

## Notes

Cloud calls made by the runtime and `training.generate` record their costs in the local, untracked
`logs/usage.jsonl`. Add new entries to the table as spending is recorded.

GPU amounts in the table come from the provider account balance rather than hourly rate times
elapsed time, so they can differ from an estimate based on the listed rate and duration.

See [BENCHMARKS.md](BENCHMARKS.md) for benchmark methodology, [AUDIT.md](AUDIT.md) for the code
audit, and [INTELLIGENCE.md](INTELLIGENCE.md) for the user-facing monthly API budget.
