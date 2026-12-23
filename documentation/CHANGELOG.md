# Changelog

All notable changes to Airflow are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions use
[Semantic Versioning](https://semver.org/). Third-party assets and licenses are listed in
[documentation/THIRD_PARTY.md](THIRD_PARTY.md).

## [Unreleased]

### A form that tells below itself that it was sent (2026-12-23)

- What a step wrote in a part of the page that is scrolled out of view is told to the planner with that step. A form
  that confirmed below the window was sent again, up to four times, because nothing new showed.
- A box or a switch that its page draws anew when it changes is known by its name and its kind. The change was made, and
  then Airflow said that it could not finish.
- A question that was answered no longer ends with an error beside its answer.
- In a page of cards, such as a shop, each "Add to cart" says which product it is of, also when part of the page is out
  of view and when the browser gives the cards with nothing that holds them.
- A press says when its control went away with it, so the one that took its number is not pressed next.
- "Close it without saving" ends well once the window is gone.

### Everyday speed (2026-12-23)

- A spoken task that needs the cloud planner starts about 0.18 s sooner: the planner is asked in the short silence at the
  end of the sentence, and nothing it says runs before the sentence has ended.
- A scroll said by voice starts moving the page sooner: where to aim is found from the window's frame and the place
  of its page, without reading what the page holds. On one Mac the action went from 390 to 930 ms down to 32 to 200 ms.
- While Airflow steers, places or waits for something that moves, each look compares two pictures about 8 times faster.
- A picture of the window that macOS holds back, because another program takes pictures the same way at the same time,
  no longer stops a task for 30 seconds: after 2 seconds the task goes on with what the window says in text.

### First steps in the terminal (2026-12-23)

- `--dry-run` prints the lines of a known task (volume, tabs, zoom, a control by its name) and no longer says that such a
  request needs a model.
- `--doctor` and a typed command name the permission to use other apps as each macOS does: Accessibility, Device Control
  and Data Access, or System & App Protection Override since 27.3.
- A request that needed a model says which command tells how to connect one.
- The answer of a command typed with `--text` is printed. Before, nothing showed it.
- A command typed with `--text` starts from the site in front and may do all that a spoken one may.
- An empty `--text` no longer opens the microphone, an unknown `--lang` is told with the ones there are, and a `--brain`
  that is not there ends with its reason and no traceback.
- In Guide mode, a known command says that Airflow is only guiding, instead of a failed step or nothing.

### Public documents (2026-12-23)

- The README says what Airflow can do now, how to start it, its numbers with their method, and its limits.
- [Benchmarks](BENCHMARKS.md#fifteen-live-tasks) has every pass over 15 live tasks of a public benchmark, task by task, with
  time and cost, and the runs that went worse.
- [Accounts and usage](INTELLIGENCE.md#which-model-runs-and-what-it-costs) starts with which model runs when and what it
  costs.
- GitHub shows how to contribute, the conduct rules and how to report a vulnerability in private.
- The site shows the new numbers, and a shared link to it has a picture. It says that the small local model is not
  published yet.
- The README and the site say that the web pages of those passes ran on the strongest model, which is not the default, and
  what the balanced one solved.

### Launch fixes (2026-12-22)

Starting on a new Mac:

- Airflow starts without the model packs trained for it: everyday commands run by rules, the rest goes to the account you
  chose, and it says once what is missing and what works. Before, it refused to start even with an account set.
- A request that needs a model, with no account and no local model, says so instead of ending in silence.
- The first start says that it is downloading the public speech model. If that fails, also when the network drops
  halfway or the disk is full, it says why and typed commands still work.
- `python -m runtime --doctor` tells whether the local selector, the speech model and the account are ready, and ends with the
  next step, which for an account that runs through a program is to install it, not to store a key.
- A command typed with `--text` may use the account you chose, as a spoken one does.
- `tools/scripts/setup_models.sh` downloads the public models although the trained packs are not published. It stopped
  before, and failed on the languages without a small speech model.
- The offline image no longer carries the names of the folders it was built in.

Spreadsheets and documents:

- Text, formulas and pastes go into the cells of a spreadsheet, in an app or in a page, and a whole table is typed in
  one action.
- Text goes wherever the keyboard is: a list, a drawn surface or a page that reads single keys, not only a text field.
- A text that takes the place of a selected one in the window in front is typed with real keys, which an app applies
  where it may only show a text written through accessibility.
- The planner is told to write the formulas of a sheet with the decimal mark and the argument separator of the system, and
  to use the other marks if the cells show an error. It fills the cells of a column with one line.
- A document is opened by its path.
- A drawn document, sheet or slide of a page takes clicks and text, and a cell is reached by its address.
- A click that was refused because the page moved is run when it looks the same or is asked for again.
- A menu on a drawn place opens right after the click that redraws it. While it is open the planner sees which place it
  is of, and it is told that an item was chosen, so a menu is not closed to look and an item is not chosen twice.
- A reply runs up to 24 lines, and the planner is told which line was left out.
- A sheet, such as the one to save or export, is pictured for the planner, and what a window only draws as selected can
  be deleted.
- A window that floats over the others, such as an offer, is seen while it has the focus.
- A request with an amount, such as "cut the video at 5 seconds", is planned instead of pressing the nearest name.
- With a drawn document, sheet or slide in front, a request that says more than the name of a tool, such as "change the
  title to Our mission" or "delete the shape", is planned with the picture instead of writing in the field or pressing
  the tool with the nearest name. "Click on share" still runs without the planner.
- A format said with the text it is for, such as "make the title bold", is planned: the text is selected first, also one
  word of a drawn document. A press of the format alone is not taken for done, learned or run again.
- Words of a text document that is only drawn are selected with the find of the document before they are erased,
  replaced or formatted, instead of by a point that may take the line beside. A change that ran is compared with the
  picture before anything else is done to the document.
- To move a selected text box of a drawn document, the planner is told to take its outline and not its inside or a handle.
- An erase in the text of a page runs although a tab or a row of that page is selected, and the planner is told when one
  was held back and erased nothing.

What moves by itself (a video, a live map, a game):

- Keys and clicks no longer wait for the window to be still, and the next picture is taken right away.
- A reply can say when each line runs, such as `wait 0.8` between two keys.
- The planner is told that the window goes on moving, how long a reply takes there and how it looked moments before, so
  it plans a short series ahead instead of one key at a time.
- What goes steadily from place to place is measured on the Mac, and the planner is told where it will be when its answer
  runs instead of having to work it out.
- Something that goes along by itself and turns with the arrow keys is steered by the Mac: the planner only names the
  points to take it to, and the turns, the way around walls and the time each key needs are worked out on the Mac many
  times a second. Between two answers of the planner it is kept off what is in its way.
- Things that come down in steps onto a pile are turned, brought to their place and let go by the Mac. It reads the columns,
  the pile and the shapes off the drawing, tells the planner where they fit, and the planner names the place for this one
  and the next. What would land before an answer comes is placed where it leaves the pile lowest and most level.
- Something that points somewhere and turns with the arrow keys is aimed by the Mac: the planner names the point it turns
  around and the point to aim at. After that the planner is told the best ways for what it holds and for what comes next, and
  sends both shots in one reply; the Mac looks again before each and takes a better way if that one is no longer open. Two
  clicks on a drawing that get nowhere are followed by the advice to try the keys.
- "Click the targets as they appear" and "when it turns green, click" are done by the Mac itself: the planner names one
  example, or the surface and its color, and the Mac clicks each one as soon as a look at the window shows it, and tells how
  many it clicked and how fast. Something that looks the same and stays after a click may be clicked once more.
- A reply can wait for a place: "when the light turns on, press the space bar" is prepared ahead, and the key goes out as
  soon as that point of the window changes.
- A reply can wait for words: "as soon as the parcel is delivered, press sign" is prepared ahead, and the button is
  pressed as soon as a new text that says it shows, with no planner turn in between.

How long a step takes:

- On a page that never stops changing, a click, a text or a key goes out after one look at the window instead of two:
  about a tenth of a second sooner, and most of a second on a page that is slow to read.
- The next step after one that changed the window starts about a tenth of a second sooner, and up to a third of a second
  sooner after a key or a click on a drawing.
- The used letters of a word game, or of any keypad whose keys go off, no longer hold the next letter for up to 3 seconds.
- From about half a second after a start, the first command and the first click on a point no longer wait for what they
  need to load.
What you are told at the end:

- The answer the planner has ready is told when the quick check ends the task before the planner says done. It was left
  out, and then nothing was said, or a second request that could not see the screen said it could not confirm it.
- The quick check does not end a question, or a request to be told something, before there is an answer, as it did when
  the page opened. Only the planner can end it with none.
- An answer that came with a "done" the check sent back, such as "I do not see it", is not what you are told once more
  work was done. An answer given before the last step ("read the last email and archive it") is told at the end, and a
  long task that went on after one ends with words of its own when the planner gives them.
- The check of the end is told what each step changed and what went away, also when a menu or a question asked first, so
  what was deleted or closed can be told from what was never done. When it sends a task back it says which part it did
  not see.

Listening and speaking:

- "Stop" is heard when it follows the wake phrase or the greeting, and "cancel" stops a task too.
- Saying "stop" also ends a command that was typed.
- A request said after the greeting while holding the key runs without asking the planner.
- A sentence still being said when a task ends is heard from its first word.

Understanding a request:

- Most everyday commands (tabs, windows, reload, copy and paste, zoom, brightness, screenshots, video controls, dictated
  text, a control by its name or its place) are carried out by local rules with no model, many while the person is still
  speaking. On commands the rules were not written for, from about 35 % to more than 80 % of them.
- A password said together with its field ("type X in the password field") is hidden from the planner, logs and history.
- More requests for what only you have, such as your mail or your files, are no longer looked up on the web.
- A search said over an app that has its own search field, such as a map or a font manager, is planned: it is made in
  that app when that is where it belongs, and on the web when it is not.
- What is asked after a search is carried out instead of becoming part of the search, also when it is told only by its
  shape: "search hotels in Rome and book it", "find a flight and buy two tickets". "Salt and pepper" stays whole,
  and so does "apps to record and share my screen".
- "Play the video", "play the presentation" and "play it from the start" play what is in front: with its only play button,
  with the key of a page that plays videos, or as the planner finds. They no longer open a video site over your work, nor
  stop with an error when an app names no play button.
- A site inside another one is searched by its own address.
- A note leaves out the words that introduce it, and words that only say what it is about are not typed.
- Polite and everyday English requests open apps and sites and press the volume and playback keys with
  no model.

Acting on the screen:

- A page inside a sheet or a scrolled list can be acted on.
- After a click on something small or drawn that did nothing, the planner can ask to see that part of the window larger,
  with all the detail of the screen, and click a place it finds there (`look #N x1 y1 x2 y2`).
- Controls whose names carry invisible direction marks can be acted on.
- An app that stops answering no longer holds a read past its time.
- A file shown as an icon opens instead of only being selected.
- In a window behind another app, an item of a list is selected instead of opened, typing in a named field
  replaces what it holds, and keys go one by one where the window reads them so.
- A control behind another app is clicked only where the app shows it at that moment, and a press
  never opens its context menu.
- `paste` works with a picture or a file in the clipboard.

Files:

- Files and folders are renamed, moved, copied, made and put in the trash by their path, without
  driving the window of the file browser: a reply does many at once. Nothing is replaced, what is
  deleted goes to the Trash, and each result is read back from the disk. Only what is in your own
  folder can be touched, and not what is hidden or what the system and the apps keep in Library.
- "Undo that" right after takes back what the last request did with files, when Airflow did nothing
  else since and you are still in the same app or looking at the files. What cannot go back is
  said, and stays for another undo.
- The planner can see what is in a folder, with sizes and dates, without opening it.

Tasks:

- A fault inside Airflow no longer ends a task or the command. It costs the line it happened in, the planner is told and goes
  on; a request whose turn breaks goes on once from what was done, told and spent. What broke is kept in the private
  `failures.jsonl` log, as places in the code and with nothing of the screen, and `--doctor` tells the last one.
- What steers, places, aims or clicks by itself and breaks is not used again in that task, and the planner sends the keys
  and clicks instead.
- "Stop" ends a line that steers, places or aims at once, also while the app in front is slow to answer.
- The planner writes down on one screen what it needs on the next (`remember "..."`), and what a section said is kept when
  the task comes back to it: it no longer goes back and forth to look again.
- A request that has to act in time, such as "if Ana declines, call Luis", is decided by the account's balanced
  model, or by the precise one with the Precision priority, while the fast model keeps watch for as long as nothing new
  shows. It is not given up after a few failed steps.
- A request that depends on something that has not happened yet, such as "if Ana declines, write to Juan" or "tell me
  when the download finishes", goes on until it happens instead of ending with "it has not happened". The planner says
  what it waits for with `wait "..."`, the screen is read on the Mac meanwhile, and the planner is asked as soon as more
  than a figure changes, with a short list of what came and went. A question about how things are now is answered at once.
- A task that fails no longer says the success it had told ahead.
- A paste by its shortcut or its menu item counts as having written.
- A question ends as soon as the planner gives the same answer twice with no action in between. When the check could not
  see the answer, looking once more is not taken for a success: the planner gives the answer again or declares it done.
- A task is no longer given up because the planner wrapped its action lines in a tag: the lines run.
- A panel, a menu or a view that is opened again is no longer taken for a hidden place, such as a card, so the planner is
  not told to keep opening the rest without waiting.
- A task that opens and cancels the same panel again and again is told so, also when the app builds the panel anew.
- A task that goes round the same places of a page with a clock, a countdown or ages is told so, with the places it has
  already opened, and the stuck-task rescue takes over. A score, a quantity or a page number that the steps move is not
  a circle.
- A task that waits between the rounds of a loop is no longer ended for repeating itself. One button that did nothing
  twice, with a wait after each press, is not pressed again: the planner is told, and does something else. A number of
  times that you ask for ("click it five times") is carried out first.
- A key or a scroll line may say how many times: `key down x5` sends the five at once, with a stop heard between any two,
  and tells how many ran when not all did.
- An item of a menu that was not open yet is found by its name: the Mac opens the menu it most likely is in and presses it,
  or leaves that menu open for the planner to choose.
- The planner thinks when it looks at what it just wrote, so work that is done is not written again as often.
- Choosing something in a place no longer waits for a menu with the name of that place.
- A slider named in Spanish with a preposition before its name is found.
- More buttons count as risky, such as those that place an order, make a payment or a transfer, empty the
  trash or create an account.

Planner and cost:

- The spending limit per request also counts an API that reports tokens and no dollars, such as Claude, GPT-6 or Gemini
  used from their own maker: until now it never stopped one of those. The monthly budget counts Claude and GPT-6 the same
  way instead of pausing after the first call. A model whose price is not known is still counted as nothing per request.
- A task that has to act in time costs less. Only the Precision priority uses the most expensive model of the account,
  the fast tier (twice the price) is asked for only while the task is on watch or after a line that came too late, and
  texts of a busy page that only flicker are soon left to the fast model.
- The buttons and menus of a browser are told to the planner on its first two turns there in a request, and again after a
  step that came to nothing, when the request names one of them or now and then in a long wait, instead of on every turn.
  The one that loads the page again is always told.
- What is the same in every turn of a task goes first and is read from the cache by the models that need to be told so.
- A reply that is cut counts against the monthly budget for the models Airflow picks by itself on OpenRouter and Gemini,
  and no longer blocks the budget on OpenRouter.
- The balanced recommendation of OpenRouter and Vercel is GPT-6.2 Sol, and the menu offers Qwen4, Gemma 4, Mistral 5
  Flash, Hy4 Flash, Muse Ember 1.1, Gemini 4 Hydrogen and Claude Sonnet 5.6, measured over recorded turns.
- A click of a model that gives places in thousandths of the picture (Mistral 5, Gemma 4, Step 3.7, Gemini 3.5 Flash
  Lite) lands where the model meant.
- A server on this Mac is told to answer without a thought, a thought left in the answer is taken out, and a request
  too long for the context of the server no longer makes its model count as one that reads no pictures.
- A line that names its control after the number, or copies its name with the marks of the request, runs.
- A request that the service limits for a moment is sent again.
- A refused account, one with no credit, a limited one and a reached monthly budget are told in your
  language.
- A request the service never took no longer blocks the monthly limit.
- The menu item a request names stays listed on a page and on later turns, and the history of a browser
  with no page open is not sent.
- Turns do less local work: labels are scored once per command, the controls of two reads are compared
  faster, and the words at a clicked point are read again only when its pixels changed.

Live conversation:

- A session that drops is reported and the command loop takes over.
- The queued reply is silenced when the conversation ends, and a long reply plays whole.
- The conversation stays open while a task you stopped winds down.

Learned skills:

- A `world.yaml` that names an entry twice is kept aside instead of losing one of them.
- A name you said stays out of `world.yaml` also when the words of the request are not kept.

Another agent over MCP:

- A task whose action did not happen is reported as failed, unless its planner finished it.
- Actions sent after `airflow_stop` run; a stop of yours stays.
- A task is read in the language it is written in, and a language with no pack is rejected.
- When Airflow cannot start, the error says what is missing.

Mac app and settings:

- The settings say what is true: a single choice says when the model gets a picture (every turn, only when needed, never),
  the privacy page follows the account (a server of this Mac gets nothing out, a subscription gets no picture), a month
  without a budget reads "No limit", the model in use is named, and the Routines page says that saving a task by its
  name is turned off.
- The last page of the guide connects a model: OpenRouter with the browser, another account, or only on this Mac.
- A request that needs a model with none connected says so with an **Open Providers** button, on the screen and in the
  panel, instead of an internal message that went away in six seconds.
- Every known error of the core is written in English for a person, as it was in Spanish, and the panel no longer says
  "Done" of a request that failed. It says "Stopped after" with the model and the cost, also of a request that reached
  its spending limit.
- The guide and the settings name the pane where each macOS keeps the permission to read and use other apps. Since 27.3
  it is "System & App Protection Override", and not the separate "Accessibility"; they say how to allow Airflow there and
  why macOS warns.
- Screen Recording is read by the app itself, so its row no longer waits for the core, and **Reopen Airflow** is offered
  when macOS will apply a permission only then.
- "Verify and use" does both for every provider with a key: it checks the key with a free request, puts the account to use
  or asks for its model right away, and says first what is sent to that provider. It did so for three of fifteen. A
  restricted key that may not list models is kept and used without that check.
- A key saved in the app is read by the core without macOS asking for the login password.
- The list of models of Together is read.
- After a task the panel says how long it took, which cloud model did it and what it cost, as far as the provider tells
  or its prices are known. It no longer says "without a model" after a cloud task that ended without an answer.
- The privacy page lists your voice among what leaves the Mac while a live conversation is on.
- The panel says how a command ended in the interface language.
- Start and stop stay in reach while a model downloads, and Start is offered when a live conversation is
  saved and the core is stopped.
- Airflow asks macOS for Screen Recording, so System Settings lists it.
- The guide comes back when macOS reopens the app before you closed it.
- What an interrupted installation left on disk is removed by the next one.
- A setting changed after a stopped command applies, a saved account this version does not know shows as
  none, and warnings found while Airflow starts reach the app.

### Learned skills and a steadier loop (2026-12-21)

- **Airflow learns from what it finishes.** A task that ended well leaves a program made of its
  steps, with the values you said as parameters. The same request runs again with no planner turn,
  and a different one that needs the same steps takes one. It works in any app and with any planner,
  cloud or local, and `world.yaml` can be read and edited. See [MEMORY.md](MEMORY.md).
- **It also learns from a task that failed.** The steps that were seen to work stay on trial: the planner
  may use them, and they never run by themselves until a task that uses them ends well.
- **It can come knowing how.** Skills verified before a release ship in `data/world/`, under what your Mac
  learns: yours come first, and one that you used, corrected or deleted is up to you from then on.
  Settings > Learned counts them apart from yours and switches them off (`shipped_skills`) without a
  relaunch. The first ones cover Finder, TextEdit, Safari, Calculator and System Settings: rename, duplicate or
  compress a file, change the view, format or replace text, zoom a page. See
  [MEMORY.md](MEMORY.md#skills-that-come-with-airflow).
- **"Learn this app"** visits the tabs of the app in front, its sidebar and the tabs inside each, and
  records what each tab shows and the menu items that have a shortcut, without opening a menu.
- **Rules from what you say.** "No, always save it in Downloads" or "acá usá siempre la pestaña
  Compacto" is kept as a rule of the app in front and given to the planner there; "forget that rule"
  takes it back. See [MEMORY.md](MEMORY.md#app-notes).
- **Fewer discarded steps.** A step planned before the screen changed runs when a new read shows the
  same control or keyboard focus, and is still dropped when it does not.
- **Inline editors are visible.** The text field that has the keyboard is read even when its window
  does not list it.
- **A window that replaces another is followed**, so a chooser that opens a document no longer ends
  the command.
- **A list is scrolled to the row a skill names**, by its page action or, when it refuses it, by its
  scroll bar.
- **`again` repeats the last item with other values** in the same reply, for a list of similar things.
- **A skill that breaks is repaired** with the steps that worked in its place, or retired after a few
  failures. Saying that the result was wrong takes back what the task taught.
- **A reply goes on past a screen change** when the next control is predictable, and names it by kind
  and name instead of waiting for another turn.
- **What a control showed is remembered.** Something that a press uncovers and that is covered again later,
  such as a card or an answer, goes with the next picture, also when the control was pressed by its name.
- **Games and boards.** The squares of a grid with repeated names carry their position, a move and the
  wait for the other side go in one reply, and a page that draws without telling the browser is
  pictured again.
- **No app or site is private to a command.** A request in a terminal, a password manager, a bank or a
  government site works as in any other window, so with a cloud planner its text and picture go to that
  provider. The lists of private apps and sites and their settings are gone. Secure fields are still never
  read or sent. See [PRIVACY.md](PRIVACY.md#what-can-leave-and-when).
- **Shorter turns.** The menu bar is listed only while it helps, which halves the prompt of a turn, and
  once another side answers the moves of a task, it is waited for without asking the planner.
- **A reply that starts its plan over** does each part once, and one cut before its first action is
  asked for again instead of ending the task.
- **A press that works and answers an error** is read back instead of being reported as failed, and a
  document saved with a name alone goes to the documents folder.
- **A request across several apps is learned whole**, also when a value is part of a name, such as the
  place in "plan the trip to Lima". What a cloud planner taught runs with a local model too.
- **A learned request is known in other words.** "Can you make me a folder called Trips, please?" runs what
  "create a folder named Taxes" taught, and a dictated text ("a note that says ...") is one more value.
  So is the name of a file in a common folder: "save it as groceries in Documents" also serves the next file.
- **What was learned can be shared.** Settings > Learned and `python -m runtime.world export` and `import`
  give another person the skills that worked, without your data. See [MEMORY.md](MEMORY.md#sharing-what-was-learned).
- **A request with a condition is carried out.** "Fill in the form and don't send it", "find all the pairs" and
  "set the dark theme without changing anything else" go to the planner whole instead of ending with
  "I did nothing" or one press, and an app is never opened on a local guess the request does not name.
- **Text with no place named goes to the page**, not to the address field above it.
- **The spending limit of a request is a setting.** One request may spend US$10 instead of US$1 as shipped, and
  Settings > Behavior changes the amount or removes the limit (`most_usd`) without a relaunch.
- **Clearer refusals.** Text for an app with no window is refused with the way to open one, a key combo
  whose command is disabled says so, and a planner that only goes between open apps is told what is
  left.
- **Sliders, steppers and dates take their value in one line.** `type #N "30"` sets the control and reads it
  back, a number out of its range is refused, and a control with a value and no name is listed with its
  value and its range. A date control shows the date it holds.
- **A text of several lines, or a table, is written in one line.** In `type` and `copy`, `\n` breaks the line
  and `\t` goes to the next cell. Where Enter would send or submit, nothing is typed and the planner is told
  to copy the text and paste it.
- **The question a save panel asks about the extension is answered** with the button that keeps the one asked
  for. Any other question is closed and told to the planner, which can change the format and save again.
- **A local model that calls tools answers with action lines.** With llama.cpp the request carries a grammar
  that only allows them, so a model that used to call the verbs as its own tools can work as the planner.
  A server on this Mac also gets up to two minutes to read the screen, and one that reads no pictures gets
  the turn without them. See [INTELLIGENCE.md](INTELLIGENCE.md#connect-a-planner).
- **A picture in a list is really selected.** Some lists accept a press on an icon and do nothing with it; the
  list itself now selects it, and what was learned on a row is found when the same list shows icons.
- **Columns and collections are read as items.** What a column of a browser or a collection holds is listed by
  name with the chosen one marked, instead of as nameless fields or loose text. A field with a label stays a
  field, and a card with controls inside is read by its controls.
- **A known request is done once.** One with nothing to check on screen no longer goes on to a second model that
  repeated its last step, which could undo it.
- **Keys by name.** `cmd+plus`, `cmd++`, `cmd+minus` and `cmd+comma` are keys, and `menu` on an item of the menu
  bar presses it instead of failing.
- **"Open a new tab" opens one** in Spanish too, instead of looking for a tab with that name.
- **A text planned for a search box that just opened** no longer lands in the document under it.
- **A benchmark any desktop agent can be measured with.** Eighteen local pages, ten games and eight pieces
  of software, judge their own result and write it in the window's title. See [BENCHMARK_PAGES.md](BENCHMARK_PAGES.md).

### Looking on every turn, frames, judge and providers (2026-12-20)

- **Looking is on as shipped.** `data/fast.yaml` sets `look.enabled: true` and `look.always: true`,
  so a picture of the window in front is attached to every turn of a picture-capable cloud planner,
  not only a turn with no names, when the planner asks, or after a point click. The capture-level
  privacy gates are suspended (`look.strict: false`): a read with protected fields, card-like
  numbers or sensitive phrases no longer blocks the capture, and the pixels are not read for a
  sensitive-word check before sending; an unredacted picture of such a window can leave. The exact
  app, window and document are still verified and the picture is rechecked before sending, and the
  allowance is one picture per turn shared with sight drafts (`data/fast.yaml: long_task.pictures`).
  Setting `look.strict: true` restores the sensitive-content and pixel checks. This is an owner
  decision for this phase, stated plainly in [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md).
- **The picture pipeline (frames).** `runtime/frames/` downscales one capture to a longest edge of
  1024 pixels (1568 for a model named in `model_longest_edge`), encodes it as JPEG once at quality
  70 and caches it; a change smaller than a mean absolute difference of 2.0 on a coarse grayscale
  grid is skipped, and an unchanged window is not encoded again for 2.5 s. The offline pipeline
  (`python3 tools/checks/frames.py`, 50 runs) takes a median of 15.2 ms in total for a 1512x982
  window and 45.0 ms for 3024x1964.
- **The judge.** `runtime/judge/` and `runtime/judging/` ask a fast model typed questions about the
  screen (task done, step done, plan stale) with a time limit and a deterministic local fallback
  (`judge.enabled` on, `timeout_ms` 400, completion check 2500 ms). A private planner and a disabled
  judge are never asked. Unit tested with fakes.
- **One list of model vendors.** `data/providers.yaml` with `runtime/providers/` is every vendor
  Airflow can plan with: registry, the `vendor:model` spec, model discovery with a one-day cache, a
  native Anthropic Messages API brain and the request quirks each vendor needs. An account names any
  vendor there, so adding a vendor is an entry and no code. The vendors beyond the three already in
  use are implemented and unit tested with fakes; live verification against them is pending.
- **Background work is on by default** (`background.enabled: true`): actions are delivered inside
  the target process (accessibility first, then events to that process, with a read-back), and a
  click, drag, right click, wheel scroll or window move brings its window forward for that action or
  fails with "this needs the window in front". A system-owned shortcut is refused instead.
- **A live conversation and spoken replies.** `runtime/realtime/` is an opt-in audio session
  (`conversation`: `gemini` or `openai`): an agent with tools, a target resolver, barge-in, a
  runner, the Gemini Live and OpenAI Realtime backends and a host WebSocket. While its `look_always`
  setting is on (the default) it sends the provider pictures of the front window, it sends the short
  answers its tools return about the screen, and it plays the provider's spoken audio through the
  new host `Voice` capability (`runtime/host/speech.py`). A turn-based reply has a spoken-reply
  policy (`runtime/speak.py`, `data/fast.yaml: speech`, `speak_replies`). Both backends and the
  policy are unit tested with fakes; live verification against the services is pending.
- **Guide mode.** `runtime/guide/` and `data/prompts/guide.txt` are a session that explains and
  points instead of acting: only the showing lines (draw, note, erase, read, answer, look, wait,
  done) run and every other line is refused with a reason. The MCP server also exposes guide as an
  action mode that carries out no action.
- **Open-ended activities route as long tasks.** A phrase naming an activity (`play`, `draw`,
  `write`, `solve`, `organize` and the nouns of the activity, every pack's `activity` block) goes
  whole to the planner as a long task (`runtime/routing.py: activity_like`); without a cloud planner
  the user is told it needs one.
- **App notes.** `runtime/appnotes/` keeps short per-app notes the user writes (`app-notes.json` in
  Application Support, owner-only, at most 10 apps and 5 notes each) and gives them to the planner
  when that app is in front.
- **MCP server.** Airflow can be served over the Model Context Protocol (`python -m runtime.mcp`,
  [MCP.md](MCP.md)): another agent observes the screen, starts a task, sends action lines, asks the
  screen a question and stops, on the same executor and local safety rules. Without `--live` nothing
  acts. Unit tested with fakes.
- **Capture self-test.** `python -m runtime --doctor` captures the front window once and reports the
  result and its time, and a running service with looking on re-runs the same check every 60 s and
  warns once, in the user's language, when the screen cannot be captured
  (`runtime/captureprobe.py`). Screen Recording is tied to the app build, so a rebuild can need it
  granted again.
- **Offline speed benchmark.** `benchmark/speed/` measures the loop's own cost with a fake planner,
  app and executor, subtracting the simulated model and app time. On this Mac the first-action
  overhead is 0.1 ms p50 in every scenario; a multi-turn `done` overhead is the loop's own settle
  waits (about 350 to 391 ms p50), not the model's.
- **Protocol.** The client protocol adds `mode`, `speak_replies`, `conversation` and `look_always`
  to settings, `vendors` to the accounts record, and `key_set`, `models_list`, `models` and
  `accounts` messages, so a client names a vendor, stores its key and lists its models
  (`protocol/airflow-protocol.v1.json`, `runtime/vendors.py`).
- **Language packs.** Every pack (all 25) adds `guide`, `activity`, `realtime` and `warnings`
  blocks; logic still reads the words from data by language code.

### Client settings, routines and live delegation (2026-12-20)

- **A new settings window.** The macOS client's settings are 1080 by 716 points: a sidebar with a
  search field and thirteen pages in four groups (You: General, Your details, Notes per app,
  Routines; How I work: Behavior, Screen, Privacy; Intelligence: Account and model, Providers, Live
  conversation; This Mac: Local models, Usage and metrics, About). The first-run guide lists four
  permissions with Screen Recording optional, the bubble has sixteen states, the menu bar panel six,
  and the snapshot gallery renders one plate per surface and takes a name prefix
  (`swift run AirflowSnapshots settings-general`). Paragraphs use the client's own `FlowText` so
  they break where the design's browser breaks them.
- **Five more saved settings over the wire.** `judge`, `judge_model`, `look_strict`, `idle_release`
  and `metrics` are sent and saved, so `look.strict`, the judge switch and its model, the idle
  release of local models and usage recording are no longer data-file-only. The `state` message may
  carry `checking` and `guiding`.
- **Saved settings apply while the core runs.** Speak replies, look always, idle release, language,
  hold key, activation and conversation take effect without a relaunch; a change to conversation,
  activation, hold key or language restarts the listener at once, and an account or cloud-consent
  change re-resolves the judge that decides whether always-listening speech was addressed. The saved
  `look_always` choice reaches the planner, the saved `speak_replies` choice is read on each reply
  (the command loop's answers are spoken), and the command loop reads the saved mode, so guide mode
  is enforced when a command starts and before every action, including from a partial transcript.
- **Routines by voice.** "save this as <name>" and "run <name>" are handled by voice
  (`runtime/routines/voice.py`, phrases in `data/lang/*.yaml`) and listed in Settings > Routines.
  Shipped switched off (`data/fast.yaml: routines.voice`); a replay is fail closed, so a step it
  cannot tie to the recorded place and control goes back to the planner.
- **Live conversation delegation.** A live conversation hands a long task to the cloud planner on a
  worker thread and keeps talking. One actor at a time (`act` and `mark` are refused as busy while a
  task runs), the task's stop never clears a double Escape, the `check` tool asks the routed cloud
  judge, the task runs with the command loop's automatic turn allowance, and its result returns
  without the answer text. The screen goes as it changes at most once a second, the OpenAI backend
  opens on a default model (`gpt-realtime`), and a burst of Gemini audio no longer ends the session.
- **Long tasks that wait.** A task with automatic turns backs off instead of giving up and polls
  locally while the screen is unchanged, up to `long_task.wait_ceiling_s`.
- **Usage log.** `logs/usage.jsonl` is written only while recording is on and can be cleared with
  its rotations (`runtime/usage_log.py`).

### Hold-to-talk microphone (2026-12-18)

With the hold-to-talk key, the core used to open the microphone at startup and keep capturing, so
the macOS microphone indicator stayed on. The device is now opened without capturing and starts on
key press (`runtime/heldmic.py`). Measured on an M3 Pro: first audio arrives about 50 ms after the
key goes down; on release one more block is captured as before, then capture stops. CoreAudio
confirms the process is not capturing while the key is up. Always-listening modes (no key or wake
phrase) keep the microphone open.

### Full live benchmark (2026-12-18)

Measured on an M3 Pro with Chrome as the default browser, outside fullscreen:

| Battery | Result | Median |
|---|---|---|
| 50 spoken commands (es) | 49/50; first action 191 ms (p90 414 ms) | n/a |
| App tasks | es 35/36, en 36/36 | 3.0 s |
| Web tasks | es 53/54, en 51/54 | 2.4 s and 2.2 s |
| Sight tasks (look enabled) | es 33/36, en 32/36 | 1.3 s |
| Written sight clicks | 10/10; 214 ms | n/a |
| Difficult interfaces (es) | 9, 12, 8 and 12 of 28 in four runs of the same code | 3.5 to 3.9 s |
| Background (es) | 11/13 with Finder tasks before browser tasks; 9/13 in their own order | 0.9 s |

- **Browser fullscreen.** The window image was the toolbar instead of the page, so sight mode
  scored 0/36 until the fix (`runtime/vision.py: window_of`).
- **Navigating in a background window.** The browser window was looked up by a number the browser
  does not know, so it never loaded a page. It is now found by position and title. Chrome comes to
  the front by itself when a page is loaded (0.2 to 0.3 s later); the front window is restored
  when the page finishes loading, and those tasks ask for "one step forward" rather than "none".
- **Dictation.** The local model dropped the article that starts dictated text; it is restored
  (`runtime/dictated.py`).
- **Loops.** A loop is the same step three times on a screen that says the same thing; pressing
  the same button while the screen changes is the task continuing.
- **Enter.** Enter on a focused button, link or menu item on a page is judged as the click it is.
- **Battery.** It takes the browser out of fullscreen after each task, and a task can declare which
  question kinds its user answers yes to (`user_says_yes`): a sign-in task accepts typing the
  password.
- **Background via accessibility.** In a background window, "select all" and "copy" act on the
  field that has the keyboard, a keyboard shortcut selects the matching menu command, and an app
  already running that command is not opened again (asking the system again brought it to the
  front and did not return).
- **"Mark option X".** In Spanish, "marcá" was treated as a pointing word and drew an arrow; it is
  now a press.
- **Live repetition.** "Scrolleá hacia abajo hasta que te diga basta" ("scroll down until I tell
  you enough") ran 5 scrolls in 5.1 s and stopped on the stop signal (the one triggered by double
  Escape).
- **Still failing.** Interfaces: sliders, dropdown lists, tabs, page menus (the focused item is not
  visible) and drags inside pages. Background: naming a new folder in Finder (it does not take keys
  while in the background). After background browser tasks, Chrome returns to the front and the
  next task cannot be prepared. Double Escape sent by a script did not stop a repetition; voice
  stop ("pará", "stop") has not been tested with a microphone yet.

### Long tasks, voice stop and repeat-until-said (2026-12-17)

- **Long tasks.** A request the planner marks with `long` (a whole game, every item of a list) may
  run up to 300 turns, 30 minutes or 1 dollar (`data/fast.yaml: long_task`) instead of 16 turns.
  The planner may write `wait` when there is nothing to do yet, and after a click on an image point
  its next turn sees what happened. A request that repeats the same click or drag three times in a
  row ends.
- **Voice stop.** While a command runs, the microphone keeps being read. In a long phase (a planner
  task, a repetition), a spoken stop phrase ("pará", "basta", "stop") stops it like double Escape.
  Not tested with a real microphone.
- **Repeat until told.** "Scrolleá hasta que te diga" / "scroll down until I say stop": a scroll or
  key repeats (every 0.6 s, at most 300 s) until told to stop (`data/fast.yaml: repeat`).
- **First live test.** On a chess website against the computer, the drag moved a piece and the
  planner repeated the same drag without seeing that the move was done. A full game was not played:
  the planner model does not read a board well from an image.
- **Clicking what a page draws.** In a window that names its controls, a click on a drawn element
  with no accessible name (a piece, an image) is no longer questioned; a point nothing responds to
  still is.

### Product name and data locations (2026-12-17)

The product is called Airflow in messages, the menu bar, documentation, `pyproject.toml` and the
assembled app (`~/Applications/Airflow.app`). The Python package layout does not change.
Environment variables use the `AIRFLOW_*` prefix, and the Swift client targets use the same name
(`Airflow`, `AirflowProtocol`, `AirflowCore`, `AirflowUI`, `AirflowSetup`). User files
(settings, memory, plans, `me.yaml`, downloaded models) live under
`~/Library/Application Support/Airflow/`; secrets are stored in the login keychain under the
service `airflow`; the protocol schema is `protocol/airflow-protocol.v1.json`. Covered by tests.

### Sight mode: a picture for one turn (2026-12-17)

- **Picture for one turn.** Everything runs on control names without a picture, which keeps it
  fast. With `data/fast.yaml: look.enabled` on (off by default; `AIRFLOW_LOOK=1` enables it for a
  run), the cloud planner receives a picture for one turn (at most 16 per request): when what is in
  front has no names inside (a page's drawing surface, a window that is one image, a window that
  describes almost nothing about itself) or when the planner asks with the `look` line. The picture
  is taken while the person is still speaking and used if the app reported no change since. It
  shows that surface or the whole window, one pixel per point, with red rulers on the top and left
  edges counting points from the top-left corner and a faint line every 50 points; the planner acts
  on it with `press #N x y`, `open #N x y`, `menu #N x y` or `drag #N x1 y1 x2 y2`. A turn working
  only by sight gets the short instructions in `data/prompts/sight.txt` instead of the full planner
  prompt.
- **Point rules.** A click on a point has no control name to judge it by, so safety rules judge it
  by the words read on this Mac at that point (`runtime/pointwords.py`) over the same picture the
  planner saw. The picture is never taken for private apps or sites, and a local planner never
  receives it. Covered by tests.
- **Sight task set.** `data/eval/sight_tasks.yaml` (now 36 tasks; the first run used 15) covers
  pages whose entire interface is drawn on one canvas: press a drawn button, press an icon without
  text, drag a box to a zone, type in a drawn field and press OK, press a button when it appears.
  The first run scored 13/15 in Spanish (median 1.5 s per task); after stopping the local selector
  from being asked what only sight can see, 15/15 in Spanish (median 1.4 s) and 15/15 in English
  (median 1.8 s). The first two failures were the local selector pressing a browser button for
  "apretá la cruz negra" ("press the black cross") and a drag starting beside the box.
- **One sight click.** Ten instructions on the drawn buttons page were 10/10 correct at each stage:
  about 890 ms at first; median 834 ms with the short instructions; 826 ms without pointer
  animation; and median 704 ms (minimum 570 ms) with the picture taken while the person speaks, no
  pause after the click, and the rules judging the picture the planner saw. Of those 704 ms, the
  planner's first line took 636 ms median (minimum 507 ms), reading the words under the point took
  32 ms, and the click took 25 ms.
- **Capture cost.** Taking the picture dropped from 160 ms to 16 ms by cropping and scaling inside
  Core Graphics before any conversion (`benchmark/look_capture.py`, synthetic 3024x1964 image,
  median of 20); live, `look.take` with window capture took 63 ms. The picture does not slow the
  model: the planner's first line with the picture attached took a median of 643 ms against 781 ms
  without it (4 runs each, same request, 785 more prompt tokens). The planner placed a new box
  under an existing one from the picture alone.
- **Who sees.** The planner's own model does the seeing: with its full instructions it wrote its
  first line in 540 ms and placed a new box under an existing one; `claude-haiku-5.5` took 1370 ms
  and wrote prose before its lines; `gpt-6-luna` answered only `done`. With a two-line pointing
  request, `claude-haiku-5.5` was exact (0 to 4 points off, 631 to 762 ms for the whole response),
  while the planner's model was 14 to 67 points off with rulers alone (7/10 within 40) and 5 to 45
  points off with the faint lines every 50 (9/10 within 40). Scale the picture to 60% and the
  planner answered in the scaled picture's coordinates, the wrong place, so the picture stays one
  pixel per point. Provider routing: `:nitro` 548 ms median to first line (minimum 450), default
  routing 557 ms, `sort: latency` 701 ms, and single providers 761 to 2178 ms (8 runs each,
  round-robin).
- **Rules on a point click, live.** A drawn "Enviar" button was rejected as sending, "Pagar" as
  payment and "Eliminar" as deletion; "Cancelar" was pressed. Words are read in a 240 x 84 point
  region at the exact level: median 15 ms against 24 ms for 300 x 88, with 624 of 624 words read;
  the fast level takes 6.5 ms but reads C as G in some fonts ("Close" as "Glose"). The recognizer's
  first read in a process took 238 ms and later reads 16 to 22 ms, so it loads when the first
  picture is taken.
- **Third-party comparison.** For comparison, third-party figures published on 2026-12-17 for a
  system that streams the screen to its model continuously: 0.78 s from typed instruction to click,
  and 0.56 to 0.62 s for that author's own reconstruction of the loop; 2.9 to 3.5 s for a loop
  requesting a capture every turn. Those are third-party figures on different tasks and another
  machine.
- **Not verified.** A window that is a single image (a mirrored phone on the Mac) was not tested;
  whether such an app accepts clicks posted by another program is unknown.

### Sight mode measurements and review (2026-12-17)

After an independent code review the same day:

- A drag between two points is also judged by the rules: ending where it started is a click and is
  judged as one; otherwise it is judged at the release point (before, it was not judged, and the
  planner used that drag to click).
- `open #N x y` (double click on a point) is judged as a click.
- What cannot be read is not pressed blindly: without screen-recording permission, or in a window
  that is a single image with no word or name at that point, the action asks. A point outside the
  window fails.
- All words around the point are judged, not only the longest; without words, the accessibility
  name is used.
- After a yes, the point is read again; if it changed, the click does not happen. The picture the
  planner saw is no longer reused for judging.
- A surface is never pressed without naming a point.
- No picture is taken of a private place or while the user is speaking; with `cloud_sees: controls`
  no picture is sent; with a window pinned in the background the picture is of that window.
- An element's picture no longer shifts when the element extends past its window.
- With look off, `look` is not offered to the planner.
- Live after these changes: 10/10 clicks were right; drawn "Enviar", "Pagar" and "Eliminar" were
  stopped, and "Cancelar" was pressed.
- A request resolved by looking is planned while the sentence is still being spoken (`draft.sight`):
  measured with sentences spoken by the Mac synthesizer, median from end of sentence to click fell
  from 1100 ms to 985 ms, and to 915 ms in the 9 of 15 sentences whose plan arrived early (best
  514 ms); 12/15 were right both ways. With the early sentence close used by the product, the
  median is 792 ms against 833 ms, and 725 ms on early sentences (best 503 ms). An early plan is
  kept if the final sentence changes the verb by one or two letters, and a spare connection opens
  while it is made: without it, the next call to a discarded plan took 563 ms to first word instead
  of 354 ms.
- Anything with drawn words is pressed by a rule, without a model: the surface is read on the Mac
  (65 ms) and clicked where the requested word is. Live: median click at 124 ms (minimum 115),
  10/10 right, against 704 to 895 ms through the planner with a picture. It does not need look
  enabled, and nothing leaves the Mac. An icon or shape without words still needs the picture.
- A sweep of 65 inexpensive image-capable models (`benchmark/eye.py`): 11 point exactly; the fastest
  of those is the model the planner already uses (492 to 522 ms for the whole response).
- Interface task addresses were checked against the pages: 10 of 12 contain what the check
  expects; the other two are built in the browser and could not be verified without opening them.

### Speech model with many voices and screen labels (2026-12-17)

- **Command-word bias stays at 2, now measured with 44 voices.** On 352 sentences (8 per speaker)
  from the 44 Buenos Aires voices of OpenSLR SLR61 (CC BY-SA 4.0, stored outside the repository),
  speech that is not a command (`training/eval_voices.py`): with no bias, 78 of 3154 words were
  wrong (2.47%), per-speaker median 1.9%, worst 13.1%; with 2, 78, 1.5% and 13.1%; with 2.5, 80;
  with 3, 82. At every value one word from the list is invented (0.32 per 1,000 words), the same
  as with no bias. On the 51 reference recordings (one speaker): with no bias 14.3% and 46 commands
  heard; with 2, 13.4% and 48; with 2.5 and 3, 12.5% and 48. 2 is the largest value at which many
  voices do not get worse; it costs about 6 ms per update.
- **Front-window labels while speaking.** The speech model also favours the names shown in the
  front window (buttons, rows, tabs, visible links; never a password field, field contents, a link
  to another site or a menu-bar item). Up to 64 labels, listed in 5 ms, before the first partial.
  There is synthetic evidence only, because no recording has a screen: with the app or site name
  moved from the fixed list to the screen, the 26 recordings that name one score the same as with
  the fixed list; in the 25 in-app commands and 352 many-voice sentences, 63 invented labels
  changed no transcript.

### Lighter models (2026-12-17)

The selector ships in 6 bits and the shortlist encoder in 8. Measured on 150 unseen commands per
language: the 6-bit selector loses no case in either language (94.0% es / 89.3% en; the two changed
English answers were already wrong in the 8-bit one), drops from 645 MB to 496 MB, from 2478 MB of
memory to 2032 MB, and decides in 101/104 ms against 107/108. The 8-bit encoder loses no case
either (94.0% / 89.3%, winning one English case): 150 MB against 252 MB, shortlist matches in 236
of 300 screens (top-32 Jaccard 0.987, largest cosine difference 3.6e-4 over 1383 real labels) and
takes the same time (582 against 596 ms per screen of 531 labels). Together: 1395 MB of models
against 1647 MB, and 1551 MB of memory against 2094 MB in the same run.
`tools/scripts/pack_models.py` quantizes the prefilter and regenerates `data/models.lock.json` with
the same speech-to-text model (byte-identical); the torch fallback encoder rejects a packed
prefilter instead of loading it wrong. Not used: the 5-bit selector (loses 1 English case and 3
Spanish), 4-bit (3 and 2), mixed 4/6 (2 and 1) and mixed 3/6 (drops to 65.3% / 79.3%); nor the
6-bit encoder (loses 1 English case against 8 bits).

### Running without torch (2026-12-17)

- **The product no longer needs torch.** The shortlist encoder (`multilingual-e5-small`) runs on
  MLX over the same weights: the selector stays the same (94.0% es / 89.3% en on 150 unseen
  commands; shortlist answer 97.6% / 96.9%) and a decision is not slower (101 ms against 106 ms
  median). Pointing at an icon with the vision model is unavailable without torch and says so once;
  the window's text is still read by the system OCR, which needs nothing. `torch` and
  `transformers` leave the dependencies and remain in the optional `full` and `train` groups; the
  server and the default configuration start without them (`tests/system/test_host.py`).
- **Second hearing without torch, with Cohere Transcribe 2 Nano on MLX.** On the 51 recordings, each
  heard whole: it recovers the 3 sentences the first model did not understand, 51 of 51 understood,
  12.5% of words wrong, 54 ms per hearing; Whisper alone gets 2 of 3, 50 of 51, 13.4%, 659 ms;
  today's hearing gets 13.0% and 1313 ms. Since Cohere through the whole product loses one command
  that the two small models recover, the default stays the same and Cohere is used by a runtime
  without torch.
- **Speech model packed once in 8 bits** (`models/stt`, 749 MB, `tools/scripts/pack_models.py`) and
  loaded directly: 101 ms against 223 ms to download 2.5 GB and reduce it at startup, with the 51
  transcripts and their partials identical. License CC BY 4.0 (NVIDIA), attributed in
  [documentation/THIRD_PARTY.md](THIRD_PARTY.md).

### Background work (2026-12-17)

A command keeps working in its app even if the user switches windows: at the start it pins the
command's app and window (`runtime/target.py`), then reads and presses their controls through
accessibility and delivers keys to that process (`CGEventPostToPid`). A page opens in the command's
browser window through AppleScript without bringing it to the front. A click, drag, right click,
wheel scroll or window move needs the window in front: it is brought forward only for that action
and the result says "brought to the front for this", or fails with "this needs the window in
front" (`data/fast.yaml: background.bring_forward`). If the window closes, the command stops and
says so. Typing or clicking in another app no longer stops the command; doing so in the command's
app does, and double Escape stops everything. **Off by default** (`background.enabled`): with the
setting off every action sends exactly the same events as before. Covered by tests; not yet run
live.

### Accounts and login (2026-12-17)

Asking to sign in or create an account is a task sent entirely to the planner in any language
(`data/lang/*.yaml: account_words`), and pressing the control that creates an account or signs in
with an identity ("Create account", "Continue as Ada", "Continue with Google") asks for
confirmation as `credentials`, with the label in the question (`risk_labels.account`). The planner
receives how to sign in (fill user name and password, use Google or Apple when asked, never invent
a password) and how to create an account (fill what is known, say what is missing, do not invent
it). Four new web tasks carry the `account` tag (the-internet, saucedemo, demoqa). Covered by tests;
not yet run live.

### Personal data and spoken passwords (2026-12-17)

User data (`me.yaml`) and a password spoken aloud never leave the Mac. The user edits
`~/Library/Application Support/Airflow/me.yaml` with flat fields (`name`, `email`, `username`,
...), and the planner writes `{me.email}`; the executor fills the value locally when typing. A
password spoken aloud is masked to `{secret.N}` as soon as it is transcribed, so rules, models,
reports and logs never see it, and it is written only into a password field. Covered by tests; not
yet run live.

### Planning while speaking (2026-12-17)

A task is planned while the person is still speaking: at the end of the sentence, if the final
words are the same, the plan that has already arrived runs without asking again; one word more or
less returns to the normal path. It is not planned in private places, in a dry run, without a cloud
planner, with the setting off, after a fast action, or when `planner_conversation` is on. Covered
by tests; not yet measured live, so it is **off by default** (`data/fast.yaml: draft.enabled`).

### Live run in Chrome (2026-12-17, afternoon)

- **Session-level input.** Keys and clicks enter at the session level (`data/fast.yaml: input.tap`).
  A launcher restarted after an update had a hardware-level keyboard interceptor, so most of what
  the agent typed there never arrived (3 of 8 events): the folder was created but not named, the
  document was written but not saved, and each step was reported as done.
- **36 tasks in Chrome** (previously always Safari): Spanish 92% (33/36), median 2.7 s, p90 5.3 s;
  English 89% (32/36), median 2.6 s, p90 5.2 s. Both languages fail on sorting in eBay and Mercado
  Libre (the sites send the sorted address to their home page) and on a search starting from
  DuckDuckGo.
- **New web task set** (`data/eval/web_tasks.yaml`): 50 tasks in both languages before the four
  `account` tasks were added (54 total). In Spanish, 76% (38/50) passed on the first try, median
  2.1 s; after the fixes below, 88% (44/50), median 1.6 s, p90 4.4 s.
- **Web rules fixed from the run:** the nth result of a search engine is the page its URL and title
  lead to, and the nth result of a Wikipedia search is an article (`data/sites.yaml: result_links,
  result_skip`); "search this page for word X" searches the page; "play X on YouTube" plays it;
  "lower the video volume" uses the Mac volume keys in one step.
- **Player state before keys.** Pause, resume, mute, unmute and fullscreen need a state: the page
  key is pressed only if the player is not already in that state (`player_states`). Before, "mute
  the video" on a video the browser had started muted turned the sound on. Covered by tests; not
  yet run live, as with matched results.
- **Chrome sign-in prompt.** Chrome's "Sign in with Google" prompt no longer blinds the agent. On
  sites that show it, the prompt takes the keyboard and was the window being read (two buttons, no
  address). In a browser, the main window is now read (`runtime/axtree.py: _MainWindowBackend`).
- **Unresponsive results are clicked.** DuckDuckGo results receive an accessibility press and do
  not navigate: if the address did not change, the link is clicked.
- **Page note length.** A note carrying a page's text previously held only its first 4000
  characters. Asked for a repository's stars, the planner read, did not find the number and read
  again: 14 calls, 28 s, no answer. With the whole page (12000 chars) it answers in one call
  (reproduced with what the planner saw: 0.55 s).
- **Live checks after these fixes:** the second DuckDuckGo result (2.5 s), the subreddit (4.0 s),
  pause, resume, mute, unmute and fullscreen by state (0.7 to 1.2 s), and search and sort on eBay
  (2.9 s) and Mercado Libre (1.1 s). There was no full run afterwards: the percentages above are
  from before these fixes.
- **Still slow.** A request to search the web for a company and open its site takes 9.6 s. Profile:
  3.5 s in five readings of the results page (0.7 s each), 1.4 s in fixed waits, 1.3 s by the
  planner, and 3.0 s unaccounted for.

### Core, macOS client and planner providers (2026-12-17, midday)

- **Core and client separated.** The Python core speaks a protocol over standard input and output
  (`python -m runtime.server`, `runtime/wire.py`, [documentation/PROTOCOL.md](PROTOCOL.md), with
  schema and shared examples in `protocol/`). The macOS client is a Swift package (`clients/macos/`:
  `AirflowProtocol`, `AirflowCore`, `AirflowUI`, `AirflowSetup` and the `Airflow` app): menu
  bar, screen overlay, confirmation prompt, settings and first run. The bundle weighed 960 KB. Both
  sides test against the same examples, and a test starts the real core from Swift.
- **Subscription plans as planner** (`runtime/providers/`): Claude or ChatGPT through the program
  already signed in, or an API key. The account is chosen, never the model. Measured: key (DeepSeek)
  0.55 s to first line; Claude (Sonnet, low effort) 2.7 s; ChatGPT (gpt-reserve, low effort) about
  5.6 s.
- **Model-free web rules:** video controls through the page's keys (pause, mute, fullscreen,
  forward, next, captions and more) and a person's profile or channel on a site ("search X's
  profile on GitHub", "go to the profile of @x on X").
- **"Again"** for things harmless to repeat, and **window arrangement** (`window
  left|right|full|center`).
- Models load concurrently at startup (4.85 to 4.22 s), and the planner connection opens when the
  person starts speaking.
- The task benchmark opens its own window in the user's browser and closes it when finished.
- **Fixed:** "open the first video" opened Prime Video (a site name one letter away).

### Performance, memory and packaging (2026-12-17, afternoon)

No full live run yet for these changes:

- **App notifications instead of re-reads** (`runtime/screencache.py`, `runtime/session.py`):
  between plan steps, wait for the app to stop reporting changes (accessibility notifications) and
  then read its window once. The observer in `runtime/ready.py` had never started (pyobjc rejected
  the callback); it now starts.
- **Lighter voice model:** the speech model in 8 bits and without tokens from other alphabets
  (`data/stt.yaml`: `bits`, `scripts`). Measured on the 51 reference recordings: from 17.1% to 14.3%
  of words wrong alone, 40 ms per pass (previously 84), about 1020 MB (previously 1494), with no
  Cyrillic.
- **Optional Cohere Transcribe 2 Nano voice engine** (`transcription/cohere.py`, MLX, no torch):
  10.2 to 10.7% alone and 1180 MB, but inside the product it performs worse than the default
  (13.8 to 15.7% against 11.4%), so it is not the default.
- **Selector:** one GPU trip per token; 103 to 105 ms per decision (previously 118 to 120) with the
  same answers.
- **Memory:** prefilter on CPU and a bounded MLX reserve; 2200 MB at startup (4988 in the morning).
  After `memory.idle_release_s` (600 s) without commands, models are released and return when the
  person starts speaking (0.5 to 0.6 s each).
- **Light build** (`build_app.py --light`, `runtime/models.py`): the app carries the list of its
  models and downloads them on first launch. Where the models are published is still to be defined.
- **Planner conversation** (`runtime/conversation.py`, `planner_conversation`): each round only
  appends; in a replay against the provider, 96% of tokens came from its cache. It lowers cost, not
  time to first line. Enabled by default for compatible cloud planners.
- `python -m training.eval_stt` measures a speech engine over the recordings.
- **Also changed:** benchmarks open pages in the system default browser (previously Safari named),
  and the planner is told which browser the person uses. The installed app installs only what the
  running code requires (9 fewer packages, 16 MB).

### Gestures and layout test (2026-12-17, morning)

- **Gestures:** `menu #N` opens an element's own menu (the one a secondary click shows) through
  accessibility, and its items are listed while it is open; `select_text "words"` selects exactly
  that span of text and verifies it stayed selected. With that, one word can be made bold, a phrase
  replaced, a link address copied or an archive compressed. Four new tasks in the benchmark
  (`--tags gestures`) and the `file_matches` check.
- `tests/system/test_layout.py`: paths built by hand point to files that exist.

### Repository layout and Trash safety (2026-12-17, morning)

- Folders were renamed to descriptive names: `action/`, `transcription/`, `benchmark/`, `desktop/`,
  `documentation/`, `vendor/` and `tools/`.
- **Security:** on Latin American Spanish macOS, the Trash is called "Basurero" and its command is
  "Transferir al basurero"; neither was recognised, so pressing that item or dropping a file on the
  Dock Trash did not ask for confirmation. Both now ask.
- After the folder change: the sentence-end detector could not find its weights (and the product ran
  without it silently); benchmark results were written outside the ignored folder; the packager
  warned that the selector was missing; several web addresses had changed (including the Bluesky
  search).

### Task mode, memory and host layer (night of 2026-12-16 to 2026-12-17)

- **Task mode:** a multi-step request goes entirely to the planner (`task_markers`, question
  verbs); a plan whose lines name no elements runs straight through with a single query. New verbs:
  `copy_page` and `open #N`, besides `copy`, `paste`, `back`, `tab`, `read` and `answer`. Live task
  benchmark: `python -m benchmark.tasks`.
- **Responses** in the overlay (`answer` action).
- **Plan memory** (`runtime/plancache.py`): where a request naming a stable place ended is
  remembered on the Mac, and the next such request goes there directly; "eso estuvo mal" ("that was
  wrong") forgets it.
- **Model-free rules:** arithmetic (`runtime/mathrule.py`), sorting by price on Mercado Libre, eBay
  and Amazon, media and volume keys, back/forward/tabs, bare domains, "a video of X", and brand
  names as a Spanish speech recognizer writes them.
- `runtime/treediff.py` (diff between two screen reads, used by the planner conversation),
  `runtime/host/` and [documentation/PORTING.md](PORTING.md), `runtime/cloud.py` (cloud as a stored
  choice).
- Benchmark: p95 and per-stage times (`benchmark/run.py: stages`); development trace
  `AIRFLOW_TRACE`.
- **Fixed:** reading a page could crash a Safari tab process, because names are now requested only
  for what is on screen; scrolling went to the window under the pointer and now targets the front
  window; a second Save with the dialog open hung TextEdit, and an unresponsive app is reported;
  Finder rows carry the file name, select themselves and drag by name; text typed outside a text
  field goes key by key (Calculator took only one character); "which app is in front" is reliable
  from any thread; the first result is no longer an ad, and on a video site a result is a video; a
  page on the same site does not count as reaching the requested home page; a thread race when
  looking up system functions (`KeyError: CGEventGetIntegerValueField`); the local selector prompt
  returned to the text it was trained with and is fixed by a test; the large voice model is
  released after three minutes unused.

### Initial documentation and tooling

- Initial governance: [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md),
  [PRIVACY.md](PRIVACY.md), [CODE_OF_CONDUCT.md](../.github/CODE_OF_CONDUCT.md), issue and pull request
  templates, `CODEOWNERS`, this changelog and cross-platform CI.
- [documentation/ARCHITECTURE.md](ARCHITECTURE.md) with the repository map and target contracts;
  [documentation/README.md](README.md) as the documentation index; [ROADMAP.md](ROADMAP.md).
- `Makefile` shortcuts: `setup`, `test`, `doctor`, `dry-run`, `app`, `bench`, `clean`.
- Secondary documentation moved from the root to `documentation/` (`RESEARCH`, `DECISIONS`, `LATER`,
  `COSTS`, `SETUP`, `THIRD_PARTY`, `ADDING_A_LANGUAGE`) with updated links.
- `pyproject.toml`: macOS dependencies (`pyobjc-*`, `parakeet-mlx`, `mlx-lm`) marked by platform so
  `uv sync` works on Linux and Windows.
- `tools/packaging/build_app.py`: the model copy uses APFS clone on macOS and `shutil.copytree`
  elsewhere.
- `.gitignore` cleaned up (duplicate entries and tool caches).

## [0.1.0] - 2026-12-16

First version of the local voice agent for macOS: rule cascade, local selector, pixel VLM, optional
planner, executor with safety gate and benchmark.
