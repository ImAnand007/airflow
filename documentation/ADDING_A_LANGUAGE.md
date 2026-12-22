# Adding a language

Adding a language requires no code changes: it is a set of data files plus training data.

1. **Language pack.** Copy `data/lang/en.yaml` to `data/lang/<code>.yaml` and translate every
   section:
   - `code`, `name`: the language code and its display name.
   - `stt`: the small streaming model for the language, used by `--stt per_language`. Either
     `engine: earlybird` with the released `sahilmahendrakar/Earlybird-29M`, or
     `engine: moonshine_stream` with a Moonshine streaming checkpoint (for example
     `moonshine-ai/moonshine-streaming-tiny-es`). `guess` is how many next words the model was
     trained to guess. The default multilingual model (Parakeet TDT 0.6B v3) already covers 25
     European languages.
   - `confirm`: the yes and no phrases, the dialog title and buttons, the detail line and the
     question templates for each risk kind (`send`, `delete`, `install`, `pay`, `credentials`,
     `account`, `terminal`, `unseen`, `model`).
   - `risk_labels`: interface words that mark sending, deleting, paying and account creation or
     sign-in in that language. The safety gate reads them from every pack because the interface
     language can differ from the spoken one; `account` labels are treated as `credentials`.
   - `fast`: `conjunctions`, `fillers`, `articles`, `verbs` (`open`, `search`, `ask`, `play`,
     `other`), `folder_words`, `folders`, `aliases`, `ordinals`, `result_words`, `templates.row`,
     `teacher_styles`, `scroll_ways`, `scroll_patterns`, and the other fields read by the fast
     path. Spanish includes Rioplatense forms (voseo: "abrí", "bajá", "mostrame") and the
     infinitive ("abrir"), which is how the speech model often writes voseo.
   - `langid_words`: frequent words used to tell the language of a transcript; the detector also
     reads the pack's verbs, articles, fillers, conjunctions and folder words.
   - `stop_phrases`: short spoken phrases (at most six words) that, said on their own with fillers
     aside, stop a running long task. `stop_names` (in the Spanish and English packs, for every
     language) is how the product name may be written right before one of them ("Freefall, stop").
2. **Scroll phrases.** Add the language's ways of asking for a scroll to `data/scroll.yaml` under
   `<code>`, with `down`, `up`, `top` and `bottom` lists. The router matches a whole clause
   against them after dropping the pack's fillers and articles. A clause that moves the viewport
   but names no direction is matched by the pack's `scroll_patterns` and goes the way
   `data/fast.yaml: scroll.default_direction` says, with no model.
3. **Memory phrases.** Add the language's `teach` and `forget` phrases to `data/memory.yaml`
   under `<code>`, with the `{name}` and `{target}` placeholders.
4. **Eval set.** Write `data/eval/<set>.<code>.jsonl` (same fields as the existing sets), add
   system voices to `data/eval/voices.yaml`, and record human audio as `data/eval/audio/<id>.wav`
   when available. Human audio takes priority over synthetic voices.
5. **Training data.** From saved screens on the Mac:
   - `python -m training.capture` walks the apps and pages in `data/capture_plan.yaml` and saves
     their accessibility trees.
   - `python -m training.generate --lang <code>` has the teacher model (DeepSeek through
     OpenRouter by default, using `OPENROUTER_API_KEY`) write commands for those screens;
     everything it returns is validated against the screen.
   - `python -m training.build` turns the validated commands into selector and trigger examples.
   - `python -m training.public` writes the audited copy (`data/public/`) that may leave the Mac.
   - `python -m training.train_prefilter`, `python -m training.train_selector` and
     `python -m training.train_trigger` train the prefilter, the selector and the trigger.
   - `python -m training.eval_selector --limit 600` scores the selector on the held-out screens
     (600 commands per language).
   - On a rented GPU, `training/remote/` trains the selector with PyTorch (see
     [training/remote/README.md](../training/remote/README.md)), and
     `python -m training.remote.to_mlx` merges and converts the adapter back on the Mac.
6. **Check.** Run `.venv/bin/python -m pytest -q` and
   `.venv/bin/python -m benchmark.run --lang <code>`.
