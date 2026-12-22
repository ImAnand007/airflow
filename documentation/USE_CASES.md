# Use cases: what people say, and what the rules hear

This is the catalogue of spoken commands behind `data/eval/phrases.es.jsonl` and
`data/eval/phrases.en.jsonl`, and the current coverage of the fast path. It exists so that
"what should Freefall do?" is a file of sentences, not a guess.

- **The catalogue** (`data/eval/phrases.<lang>.jsonl`): one command per line, written the way a
  speech recogniser writes it (lowercase, missing accents, `che`/`dale`/`hey` fillers, voseo and
  tuteo and infinitives). Each line carries the steps `Router().parse` should return.
- **The test** (`tests/routing/test_phrases.py`): one pytest case per command, run through fakes only
  (the installed-app index, the fuzzy resolver and the default browser are replaced); folder
  commands whose folder is absent on the current Mac are skipped, not failed. A command the
  rules get wrong carries an `"xfail"` reason and is marked `xfail(strict=True)`: the suite stays
  green, the gap is visible, and the day the runtime is fixed the test turns red and the mark
  must go.
- **This document**: what works today, by group, and any remaining gaps.

Run it:

```sh
.venv/bin/python -m pytest tests/routing/test_phrases.py -q
```

## Totals

| | Spanish | English | both |
|---|---:|---:|---:|
| commands | 224 | 178 | 402 |
| understood today | 224 | 178 | 402 |
| xfail (known gap) | 0 | 0 | 0 |

`Router().parse(text, lang, final=True, site=...)` returns one `Step` per clause. A `ready` step
is resolved by the rules: it carries the action line, or a `recipe` of action lines to run in
order. A `brain` step is left to the selector or the planner (and, for anything risky, to
`runtime/safety.py`). `ordinal` is the nth result of the page in front (`1`, `2`, …, `-1` for
the last).

## What the agent understands today

### Opening apps (es 53 / en 37)

One verb and a name from the installed apps. Voseo, tuteo, the infinitive, fillers and articles
all work; the localized name resolves through the bundle.

| say | steps |
|---|---|
| `abrime las notas` | `open_app "Notes"` |
| `che, abrime las notas` | `open_app "Notes"` |
| `andá a mapas` | `open_app "Maps"` |
| `open notes` | `open_app "Notes"` |
| `show me the calendar` | `open_app "Calendar"` |
| `launch Safari` | `open_app "Safari"` |

### Folders (es 14 / en 12)

`carpeta`/`folder` is optional; the folder word alone is enough.

| say | steps |
|---|---|
| `abrí la carpeta de descargas` | `open_path "~/Downloads"` |
| `abrime documentos` | `open_path "~/Documents"` |
| `andá a la carpeta de documentos` | `open_path "~/Documents"` |
| `open the downloads folder` | `open_path "~/Downloads"` |
| `open downloads` | `open_path "~/Downloads"` |
| `go to the applications folder` | `open_path "/Applications"` |

### Known sites (es 31 / en 26)

A closed set from `data/fast.yaml`, with or without an article, plus `navegador`/`browser`.

| say | steps |
|---|---|
| `andá a Wikipedia` | `open_url "https://www.wikipedia.org"` |
| `abrime Mercado Libre` | `open_url "https://www.mercadolibre.com.ar"` |
| `abrime Hugging Face` | `open_url "https://huggingface.co"` |
| `open GitHub` | `open_url "https://github.com"` |
| `go to YouTube` | `open_url "https://www.youtube.com"` |
| `take me to YouTube` | `open_url "https://www.youtube.com"` |

### Web search (es 19 / en 15)

The verb comes first; the text after it is the query, with leading articles dropped, and the
search goes to Google.

A paper, a message or a file of the user ("find my tax return", "buscá mi pasaporte") is `brain`
instead, unless the request names the web or a site with its own search. The packs list them in
`own_things`; what is not listed is searched.

| say | steps |
|---|---|
| `buscá vuelos a Bariloche` | `open_url "https://www.google.com/search?q=vuelos+a+Bariloche"` |
| `buscame una licuadora` | `open_url "https://www.google.com/search?q=licuadora"` |
| `buscá cómo abrir un archivo zip` | `open_url "https://www.google.com/search?q=c%C3%B3mo+abrir+un+archivo+zip"` |
| `search for flights to Bariloche` | `open_url "https://www.google.com/search?q=flights+to+Bariloche"` |
| `look up flights to Bariloche` | `open_url "https://www.google.com/search?q=flights+to+Bariloche"` |
| `search for a blender` | `open_url "https://www.google.com/search?q=blender"` |

### Search inside the site in front (`site` set) (es 18 / en 15)

When a site with a `site_search` template is open, a search goes straight to its results. For a
site we do not know how to search (Instagram, Hacker News), the step is left to the brain.

| say (site) | steps |
|---|---|
| `buscá Spinetta` (YouTube) | `open_url "https://www.youtube.com/results?search_query=Spinetta"` |
| `buscame una licuadora` (Mercado Libre) | `open_url "https://listado.mercadolibre.com.ar/licuadora"` |
| `buscá whisper` (GitHub) | `open_url "https://github.com/search?q=whisper"` |
| `search for a blender` (Mercado Libre) | `open_url "https://listado.mercadolibre.com.ar/blender"` |
| `search for Spinetta` (YouTube) | `open_url "https://www.youtube.com/results?search_query=Spinetta"` |
| `search for sneakers` (Amazon) | `open_url "https://www.amazon.com/s?k=sneakers"` |

### Two sentences in a row (es 20 / en 13)

Split at `y`/`and`/`después`/`then` and at a full stop followed by a verb. A later clause acts
inside the site an earlier one opened.

| say | steps |
|---|---|
| `abrí Safari y andá a Wikipedia` | `open_app "Safari"`, `open_url "https://www.wikipedia.org"` |
| `Abrí YouTube y buscá Spinetta.` | `open_url "https://www.youtube.com"`, `open_url ".../results?search_query=Spinetta"` |
| `abrime las notas y después abrime el calendario` | `open_app "Notes"`, `open_app "Calendar"` |
| `open Safari and go to Wikipedia` | `open_app "Safari"`, `open_url "https://www.wikipedia.org"` |
| `open GitHub and search for llama.cpp` | `open_url "https://github.com"`, `open_url "https://github.com/search?q=llama.cpp"` |
| `open YouTube. Search for Spinetta.` | `open_url "https://www.youtube.com"`, `open_url ".../results?search_query=Spinetta"` |

### Three sentences in a row (es 12 / en 10)

| say | steps |
|---|---|
| `abrime Safari. Andá a YouTube. Buscá Spinetta.` | Safari, YouTube, YouTube results for Spinetta |
| `abrí YouTube, buscá Spinetta y poné el primero` | YouTube, YouTube results, `brain` ordinal 1 |
| `abrime Mercado Libre. Buscame una licuadora. Entrá a la primera.` | Mercado Libre, listado, `brain` ordinal 1 |
| `open Safari, go to YouTube and search for Spinetta` | Safari, YouTube, YouTube results for Spinetta |
| `open YouTube and search for Spinetta and play the first one` | YouTube, YouTube results, `brain` ordinal 1 |
| `open Wikipedia, search for Bariloche and click the first result` | Wikipedia, search, `brain` ordinal 1 |

### "The first one" / "el segundo" (es 14 / en 12)

An ordinal on a `brain` step tells the selector which result of the page in front to use.

| say | steps |
|---|---|
| `entrá a la primera` | `brain` ordinal 1 |
| `poné el segundo` | `brain` ordinal 2 |
| `abrime el último video` | `brain` ordinal -1 |
| `play the first one` | `brain` ordinal 1 |
| `open the third result` | `brain` ordinal 3 |
| `select the second option` | `brain` ordinal 2 |

### Left to the selector (`brain`) (es 16 / en 16)

Everything with a verb the pack knows but no closed-set target: the selector presses what is on
screen. Local rules classify risky effects. Actions run without confirmation by default.

| say | steps |
|---|---|
| `tocá ofertas` | `brain` |
| `escribí hola en el buscador` | `brain` |
| `enviá el mensaje` | `brain` |
| `click the login button` | `brain` |
| `type hello in the search box` | `brain` |
| `send the message` | `brain` |

### Open-ended activities (a long task)

A phrase that names an activity rather than one control routes whole to the planner as a long task
(`runtime/routing.py: activity_like`, the pack's `activity` block): the activity verbs (`play`,
`draw`, `write`, `compose`, `organize`, `solve`, `finish`) and the nouns of what is made (a song, a
story, a diagram, a crossword). The decision is made from the words before any model runs. Without a
cloud planner the pack's `activity.needs_planner` line is shown instead. These are not in the
catalogue above; they are a `brain` clause the caller sends whole to the planner rather than one
control at a time.

| say | steps |
|---|---|
| `dibujá un gato` | `brain` (task, sent whole) |
| `escribime una canción` | `brain` (task, sent whole) |
| `resolvé el crucigrama` | `brain` (task, sent whole) |
| `draw a cat` | `brain` (task, sent whole) |
| `write me a song` | `brain` (task, sent whole) |
| `solve the crossword` | `brain` (task, sent whole) |

### Media keys (es 2 / en 2)

Known recipes for playback and volume send the Mac's top-row media and volume keys, with fixed
action lines and nothing for the model to decide.

| say | steps |
|---|---|
| `pausá la música` | `ready` (recipe `key playpause`) |
| `subí el volumen` | `ready` (recipe `key volumeup` twice) |
| `pause the music` | `ready` (recipe `key playpause`) |
| `turn up the volume` | `ready` (recipe `key volumeup` twice) |

### Things that must not fire (es 25 / en 20)

Questions, negations, fillers alone, a verb with nothing after it, and a verb with a target that
is not an app, folder or site: nothing becomes `ready`.

| say | steps |
|---|---|
| `che, ¿cómo estás?` | `brain` |
| `no abras Safari` | `brain` |
| `abrime el libro` | `brain` |
| `hey, how are you?` | `brain` |
| `don't open Safari` | `brain` |
| `open the door` | `brain` |

## The gaps

None. Every command of the catalogue is understood: `tests/routing/test_phrases.py` runs all 402 with no
`xfail`. The edge cases the rules cover:

1. **Polite and modal requests**: the request phrase plus the verb are open verbs (`quiero abrir`,
   `podés abrir`, `me abrís`, `fijate`; `can you open`, `I'd like to open`, `let's go to`), so the
   phrase leaves a clean target.
2. **A search that names its site**: `Router._named_site_search` finds a known site joined by a
   search particle anywhere in the clause, drops the site and particle from the query and searches
   inside the site (`site_search_url`).
3. **Noise words in an open target**: the packs' `app_words` (`app`, `application`, `aplicación`,
   `página`, `sitio`, `page`, `site`, `website`) are dropped from the target like `folder_words`.
4. **Missing search verbs**: `averiguá`, `averiguar`, `consultá`, `consultar`; `find`, `look for`.
5. **System Settings aliases**: `ajustes`; `settings`, `system preferences`.
6. **A search right after the browser**: the router remembers that the opened app was a browser,
   so a following search is a web search (Google), not `brain`. After another app it stays `brain`.
7. **A trailing filler of two words**: `Router._clean` strips whole filler phrases (`por favor`)
   from the end, not one token at a time.
8. **A spoken domain**: `youtube punto com` (`punto`/`dot`) folds to the known site `youtube`.
9. **A bare `on` in YAML**: quoted, so the ordinal of `open the first item on the list` survives.

The catalogue is the source of truth: add a command to `data/eval/phrases.<lang>.jsonl` and the
test turns red until the rules understand it.
