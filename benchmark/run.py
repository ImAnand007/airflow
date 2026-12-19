"""The benchmark: every published number comes from here.

    python -m benchmark.run --lang es                      # one language
    python -m benchmark.run --lang es --lang en            # several, reported separately
    python -m benchmark.run --set day1 --brain local       # brain: openrouter (default) or local
    python -m benchmark.run --text                         # skip speech (typed commands): isolates the brain
    python -m benchmark.run --dry-run                      # plan only, act on nothing (accuracy is not scored)

For each command of data/eval/<set>.<lang>.jsonl: the audio (a human recording in
data/eval/audio/<id>.wav when there is one, else the system voice of data/eval/voices.yaml) is
played to the speech model at real-time speed, the transcript goes through the runtime, and the
final state of the Mac is checked through the accessibility tree.

Reported per language, median and p90:
  action start latency  ms from the end of speech to the start of the first executed action
                        (negative = it started before the speaker finished)
  end-to-end accuracy   share of commands whose final state passes the automatic check
  WER                   word error rate of the transcripts against the command texts
  commands heard        share of transcripts the rules read the same way as the command itself
  done                  ms from the end of speech until the last action finished
  no model              share of commands the rules resolved without calling any model
  misfires              actions fired on a partial transcript that the final transcript did not confirm
  brain latency         ms to the first action line, per brain call
  cloud usage           share of commands that called a cloud brain, and its cost

The benchmark tidies up after every command, touching only what it opened itself: the apps it
launched are quit (if they were not running before), the Finder windows of the folders it opened
are closed, and pages open in --browser (Safari by default), not in the browser you work in. It
never closes anything else, and never the terminal it runs in. Commands marked side_effect (they create or change the user's data)
are skipped unless --allow-side-effects is given. Results: benchmark/out/<set>-<stamp>.json.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from typing import TYPE_CHECKING

import numpy as np
import yaml

from benchmark.comparison_capture import count_no_effect_steps, format_cost, total_if_complete
from runtime import axtree
from runtime import lang as L

if TYPE_CHECKING:
    from runtime.live import LiveReport

OUT = os.path.join(L.ROOT, "benchmark", "out")
EVAL = os.path.join(L.ROOT, "data", "eval")


def norm(s: str) -> str:
    return " ".join(re.findall(r"\w+", L.fold(s)))


def reading(router, text: str, code: str) -> list[tuple]:
    """How the rules read one sentence: (intent, status, action line or recipe) of every clause."""
    return [(step.intent, step.status, step.line or step.recipe) for step in router.parse(text, code, final=True)]


def heard_same(router, said: str, transcript: str, code: str) -> bool:
    """Whether the rules read what was heard the same way they read what was said."""
    return reading(router, said, code) == reading(router, transcript, code)


def load_set(name: str, code: str) -> list[dict]:
    path = os.path.join(EVAL, f"{name}.{code}.jsonl")
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def audio_for(cmd: dict, code: str, index: int) -> tuple[str, str]:
    """(wav path, "human" | "synthetic:<voice>")"""
    human = os.path.join(EVAL, "audio", cmd["id"] + ".wav")
    if os.path.exists(human):
        return human, "human"
    with open(os.path.join(EVAL, "voices.yaml"), encoding="utf-8") as f:
        voices = yaml.safe_load(f)[code]
    voice = voices[index % len(voices)]
    os.makedirs(os.path.join(OUT, "tts"), exist_ok=True)
    wav = os.path.join(OUT, "tts", f"{cmd['id']}.wav")
    if not os.path.exists(wav):
        aiff = wav[:-4] + ".aiff"
        subprocess.run(["/usr/bin/say", "-v", voice, "-o", aiff, cmd.get("speak", cmd["text"])], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", aiff, "-ar", "16000", "-ac", "1", wav], check=True)
        os.remove(aiff)
    return wav, f"synthetic:{voice}"


def url_verdict(page: str, expect: dict) -> tuple[bool, str]:
    """Whether the address of the page in front satisfies `url_any` / `url_none`.

    Only the page's own address is compared: a URL-shaped string sitting in a search or address
    text field is not the page, so it must not make the check pass or fail. The comparison is
    folded and percent-decoded, as the rest of the benchmark matches spoken words.
    """
    folded = L.fold(urllib.parse.unquote(page or ""))
    if expect.get("url_any") and not any(L.fold(w) in folded for w in expect["url_any"]):
        return False, f"the page is {folded[:70]!r}, none of {expect['url_any']}"
    if any(L.fold(w) in folded for w in expect.get("url_none", [])):
        return False, f"the page is still {folded[:70]!r}"
    return True, ""


def check(reader, expect: dict) -> tuple[bool, str]:
    snap = axtree.capture(reader, menus=bool(expect.get("menu_marked")))
    bundle = snap.app.get("bundle_id", "")
    if expect.get("front_bundle") and bundle not in expect["front_bundle"]:
        return False, f"front app is {bundle}"
    if expect.get("window_any"):            # the window TITLE only: a sidebar lists every folder
        if not any(L.fold(w) in L.fold(snap.window) for w in expect["window_any"]):
            return False, f"window {snap.window!r} is none of {expect['window_any']}"
    if expect.get("text_any"):              # visible text and field labels of the window
        hay = L.fold(" | ".join(snap.texts + [e.label for e in snap.elements if e.kind in ("textarea", "textfield", "row")]))
        if not any(L.fold(w) in hay for w in expect["text_any"]):
            return False, f"none of {expect['text_any']} is visible"
    if expect.get("url_any") or expect.get("url_none"):     # the page in front only, never a text field
        from runtime.context import front_url
        ok, why = url_verdict(front_url(reader) or "", expect)
        if not ok:
            return False, why
    if expect.get("row_selected"):          # a selected row (a sidebar section) with this label
        dash = lambda t: L.fold(t).replace("\u2011", "-").replace("\u2010", "-")
        sel = [dash(e.label) for e in snap.elements if e.kind in ("row", "cell") and reader.ax.attr(e.handle, "AXSelected")]
        if not any(dash(w) in s_ for w in expect["row_selected"] for s_ in sel):
            return False, f"no selected row among {expect['row_selected']}"
    if expect.get("menu_marked"):           # a menu item that now carries the check mark (the current view)
        marked = [L.fold(e.label) for e in snap.elements if e.kind == "menu" and e.marked]
        if not any(L.fold(w) in m for w in expect["menu_marked"] for m in marked):
            return False, f"no checked menu item among {expect['menu_marked']}"
    return True, ""


SANDBOX = os.path.join(OUT, "sandbox")


class Tidy:
    """Leaves the Mac as it was, touching only what the benchmark itself opened.

    After a command it quits the apps that the command launched (named by `launched`) and that
    were not running when the benchmark started, and closes the Finder windows of the folders
    the command opened. It never quits or closes anything else: not apps the user opens
    meanwhile, not other windows, and never the terminal this process runs in. When the windows
    of an app cannot be read, nothing of that app is closed. At the end the app that was in
    front comes back.
    """

    FINDER = "com.apple.finder"

    def __init__(self, reader):
        import AppKit
        self.reader, self.ws = reader, AppKit.NSWorkspace.sharedWorkspace()
        reader.pump(0.3)
        self.baseline = {str(a.bundleIdentifier()) for a in self._apps()}
        self.protected = self._own_terminal()
        front = self.ws.frontmostApplication()
        self.front = str(front.bundleURL().path()) if front is not None else None
        self.finder_before: list | None = None
        self.launched: set = set()        # bundle paths of apps this command opened
        self.folders: set = set()         # folder names this command opened in Finder

    def _apps(self):
        return [a for a in self.ws.runningApplications() if a.activationPolicy() == 0]

    def _own_terminal(self) -> set:
        """Bundle ids of every app in this process's ancestry (the terminal that hosts us)."""
        import AppKit
        out, pid = set(), os.getpid()
        for _ in range(20):
            try:
                pid = int(subprocess.run(["/bin/ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True).stdout.strip() or 0)
            except ValueError:
                break
            if pid <= 1:
                break
            app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            if app is not None and app.bundleIdentifier():
                out.add(str(app.bundleIdentifier()))
        return out

    def _finder_windows(self) -> list | None:
        """Finder's windows, or None when they could not be read."""
        for a in self._apps():
            if str(a.bundleIdentifier()) == self.FINDER:
                ws = self.reader.ax.attr_raw(self.reader.ax.app_element(int(a.processIdentifier())), "AXWindows")
                return list(ws) if ws is not None else None
        return None

    def note(self, app_path: str | None = None, folder: str | None = None) -> None:
        if app_path:
            self.launched.add(os.path.realpath(app_path))
        if folder:
            self.folders.add(os.path.basename(os.path.realpath(os.path.expanduser(folder))))

    def mark(self) -> None:
        """Before a command: forget the previous one and remember Finder's windows."""
        self.reader.pump(0.1)
        self.launched, self.folders = set(), set()
        self.finder_before = self._finder_windows()

    def plan(self) -> tuple[list, list]:
        """(apps to quit, Finder windows to close) for the command that just ran."""
        self.reader.pump(0.1)
        quit_, close = [], []
        for a in self._apps():
            b = str(a.bundleIdentifier())
            path = os.path.realpath(str(a.bundleURL().path())) if a.bundleURL() is not None else ""
            if b not in self.baseline and b not in self.protected and path in self.launched:
                quit_.append(a)
        if self.folders and self.finder_before is not None:
            now = self._finder_windows()
            for w in now or []:
                if any(w == old for old in self.finder_before):
                    continue
                title = str(self.reader.ax.attr(w, "AXTitle") or "")
                if title in self.folders or any(L.fold(title) == L.fold(f) for f in self.folders):
                    close.append(w)
        return quit_, close

    def clean(self) -> None:
        quitting, closing = self.plan()
        for w in closing:
            btn = self.reader.ax.attr_raw(w, "AXCloseButton")
            if btn is not None:
                self.reader.ax.AS.AXUIElementPerformAction(btn, "AXPress")
        for a in quitting:
            a.terminate()
        deadline = time.monotonic() + 3.0
        while quitting and time.monotonic() < deadline and any(not a.isTerminated() for a in quitting):
            self.reader.pump(0.1)

    def restore(self) -> None:
        if self.front:
            subprocess.run(["/usr/bin/open", "-a", self.front], check=False)


def app_path(name: str) -> str | None:
    from runtime import apps
    hit = apps.resolve(name)
    return hit[0] if hit else None


def setup(cmd: dict, reader, ex, tidy=None) -> None:
    """Put the Mac in the command's starting state. `pre`: [[app, action line], ...] run first in
    other apps (so "open X and ..." starts from a known state of X); then `start_app` comes to
    the front and the `setup` action lines run there. "{sandbox}" is a scratch folder, so view
    changes made in Finder do not touch the user's own folders."""
    from runtime.actions import parse_line
    if not os.path.isdir(SANDBOX):
        os.makedirs(SANDBOX)
        for name in ("alpha.txt", "beta.txt", "gamma.txt"):
            open(os.path.join(SANDBOX, name), "w").close()

    def launch(app):
        if tidy is not None:
            tidy.note(app_path=app_path(app))
        subprocess.run(["/usr/bin/open", "-a", app], check=False)

    def act(line):
        a = parse_line(line.replace("{sandbox}", SANDBOX))
        if tidy is not None and a.verb == "open_path":
            tidy.note(folder=a.text)
        ex.run(a, None, "en")
        reader.pump(0.6)

    for app, line in cmd.get("pre", []):
        launch(app)
        reader.pump(1.0)
        act(line)
    launch(cmd.get("start_app", "Finder"))
    reader.pump(0.9)
    for line in cmd.get("setup", []):
        act(line)


def note_actions(tidy, actions: list) -> None:
    """Tell Tidy what the command's own actions opened."""
    from runtime.actions import parse_line
    from runtime.fast import default_browser
    for a in actions:
        if a.get("status") != "done":
            continue
        act = parse_line(a["line"])
        if act.verb == "open_app":
            tidy.note(app_path=app_path(act.text))
        elif act.verb == "open_path":
            tidy.note(folder=act.text)
        elif act.verb == "open_url":
            tidy.note(app_path=default_browser())


def pct(xs, q):
    return round(float(np.percentile(xs, q)), 1) if xs else None


def stages(rows: list[dict]) -> dict:
    """Where the time of a command goes, from what every row already records (all in ms, counted
    from the end of speech): when the first action started, by who decided it (the rules or a
    model), how long a model took to give its first line, and how long each kind of action took
    from being started to being done. A negative start is an action begun while the user spoke."""
    first: dict[str, list] = {}
    doing: dict[str, list] = {}
    for r in rows:
        acts = [a for a in (r.get("actions") or []) if a.get("status") == "done" and a.get("t") is not None]
        if acts:
            first.setdefault("rules" if acts[0].get("source") == "fast" else "model", []).append(acts[0]["t"])
        for a in acts:
            if a.get("t_done") is not None:
                doing.setdefault(str(a.get("line") or "").split(" ", 1)[0], []).append(a["t_done"] - a["t"])
    brain = [m for r in rows for m in r.get("brain_ms", [])]
    return {"first_action_start": {k: {"median": pct(v, 50), "p95": pct(v, 95), "n": len(v)} for k, v in sorted(first.items())},
            "model_first_line": {"median": pct(brain, 50), "p95": pct(brain, 95), "n": len(brain)},
            "action_duration": {k: {"median": pct(v, 50), "p95": pct(v, 95), "n": len(v)} for k, v in sorted(doing.items())}}


def grade(dry_run: bool, has_report: bool, checked: tuple[bool, str] | None) -> tuple[bool | None, str]:
    """Whether one command passes, and why.

    A dry run is not scored (`ok` is None): nothing was acted on, so there is nothing to check.
    A command the speech model heard nothing for is a failure, not a missing value: silence is
    exactly the outcome the denominator must count, so it stays in the accuracy. `checked` is
    the outcome of the final-state check for a command that did produce a report.
    """
    if dry_run:
        return None, "dry run"
    if not has_report:
        return False, "no transcript"
    return checked


def merge_utterances(reps: list["LiveReport"], ends: list[float]) -> "LiveReport":
    """Several utterances of one command are one command.

    Each report times its actions from the end of speech of its own utterance, so pooling their
    actions has to keep that reference: `ends[i]` is the perf_counter of the end of utterance i
    (the `t_ref` that `finish` leaves behind). The merged command's first action is timed from
    the end of the utterance that produced it, and its last action from the end of the last
    utterance. The pooled actions are rewritten into the last utterance's frame so the row stays
    consistent. Model calls, cloud calls and cost add up, and every error is kept.
    """
    from runtime.executor import DONE
    merged = reps[-1]
    last_end = ends[-1]
    pooled, ran = [], []
    for r, end in zip(reps, ends):
        shift = round((end - last_end) * 1e3, 1)
        for a in r.actions:
            pooled.append({**a, "t": round(a["t"] + shift, 1), "t_done": round(a["t_done"] + shift, 1)})
            if a["status"] == DONE and a["source"] != "memory":
                ran.append((end, a))
    merged.actions = pooled
    merged.used_brain = any(r.used_brain for r in reps)
    merged.misfires = [m for r in reps for m in r.misfires]
    merged.brain_calls = [c for r in reps for c in r.brain_calls]
    merged.cloud_calls = sum(r.cloud_calls for r in reps)
    merged.cost_usd = sum(r.cost_usd for r in reps)
    merged.error = " | ".join(r.error for r in reps if r.error)
    if ran:
        first_a = min(ran, key=lambda ea: ea[0] + ea[1]["t"] / 1e3)[1]
        merged.ms_first_action = first_a["t"]
        merged.ms_done = round((max(end + a["t_done"] / 1e3 for end, a in ran) - last_end) * 1e3, 1)
    else:
        merged.ms_first_action = None
        merged.ms_done = None
    return merged


def run_lang(code: str, a, reader, live, backend, tidy) -> dict:
    from runtime.audio import FileSource
    from runtime.live import listen
    rows = []
    cmds = [c for c in load_set(a.set, code) if a.allow_side_effects or not c.get("side_effect")]
    if a.only:
        cmds = [c for c in cmds if any(c["id"].startswith(p) for p in a.only)]
    if a.limit:
        cmds = cmds[: a.limit]
    for i, cmd in enumerate(cmds):
        tidy.mark()
        stage_started = time.monotonic()
        setup(cmd, reader, live.ex, tidy)
        live.ex.stop.clear()
        live.start()
        live.last_site = None                 # every command starts without context from the previous one
        row = {"id": cmd["id"], "text": cmd["text"], "source": "text", "kind": cmd.get("kind", ""),
               "setup_seconds": round(time.monotonic() - stage_started, 3)}
        rep = None
        no_effect_counts: list[int | None] = []
        if a.text:
            rep = live.finish(cmd["text"], code)
            no_effect_counts.append(count_no_effect_steps(live.brain_reports))
        else:
            wav, row["source"] = audio_for(cmd, code, i)
            reps, ends = [], []
            with FileSource(wav, tail_s=2.0) as src:                # a file can hold several sentences with pauses
                for one in listen(src, backend, live, code, once=False, second=getattr(live, "second", None)):
                    reps.append(one)
                    no_effect_counts.append(count_no_effect_steps(live.brain_reports))
                    ends.append(live.t_ref)                         # finish() left the end of that utterance here
            if reps:
                rep = merge_utterances(reps, ends)
                row["transcript"], row["lang_detected"] = " ".join(r.transcript for r in reps), reps[0].lang
                row["utterances"] = len(reps)
                if len(reps) > 1:
                    row["per_utterance_first_ms"] = [r.ms_first_action for r in reps]
        if rep is not None:
            row.update(ms_first_action=rep.ms_first_action, ms_done=rep.ms_done, actions=rep.actions,
                       used_brain=rep.used_brain, misfires=rep.misfires,
                       confirmations=sum(1 for a in rep.actions if a.get("risk")),
                        false_activations=len(rep.misfires),
                        no_effect_steps=total_if_complete(no_effect_counts),
                       brain_ms=[c["ms_first_line"] for c in rep.brain_calls if c["ms_first_line"] is not None],
                       cloud=bool(rep.cloud_calls), cost_usd=rep.cost_usd, error=rep.error)
        checked = None
        if not a.dry_run and rep is not None:
            reader.pump(max(a.settle, cmd.get("settle", 0)))
            checked = check(reader, cmd["expect"])
        row["ok"], row["why"] = grade(a.dry_run, rep is not None, checked)
        rows.append(row)
        note_actions(tidy, row.get("actions") or [])
        tidy.clean()
        mark = {True: "ok ", False: "BAD", None: "-- "}[row["ok"]]
        print(f"  {mark} {cmd['id']} first={row.get('ms_first_action')}ms done={row.get('ms_done')}ms "
              f"{'rules' if rep is not None and not rep.used_brain else 'brain'}  {row.get('transcript', cmd['text'])!r}"
              + (f"  [{row['why']}]" if row.get("why") else "") + (f"  misfires={row['misfires']}" if row.get("misfires") else ""), flush=True)

    scored = [r for r in rows if r["ok"] is not None]
    lat = [r["ms_first_action"] for r in rows if r.get("ms_first_action") is not None]
    done = [r["ms_done"] for r in rows if r.get("ms_done") is not None]
    brain = [m for r in rows for m in r.get("brain_ms", [])]
    n = len(rows) or 1
    out = {"lang": code, "commands": len(rows), "scored": len(scored),
           "accuracy": round(sum(r["ok"] for r in scored) / len(scored), 3) if scored else None,
           "latency_ms": {"median": pct(lat, 50), "p90": pct(lat, 90), "p95": pct(lat, 95), "n": len(lat)},
           "done_ms": {"median": pct(done, 50), "p90": pct(done, 90), "p95": pct(done, 95)},
           "stages": stages(rows),
           "under_1s": round(sum(x < 1000 for x in lat) / len(lat), 3) if lat else None,
           "no_model_share": round(sum(not r.get("used_brain", True) for r in rows) / n, 3),
           "misfires": total_if_complete(row.get("false_activations") for row in rows),
           "confirmations": total_if_complete(row.get("confirmations") for row in rows),
           "no_effect_steps": total_if_complete(row.get("no_effect_steps") for row in rows),
           "brain_first_line_ms": {"median": pct(brain, 50), "p90": pct(brain, 90), "n": len(brain)},
           "cloud_share": round(sum(bool(r.get("cloud")) for r in rows) / n, 3),
           "cloud_cost_usd": total_if_complete(row.get("cost_usd") for row in rows),
           "sources": sorted({r["source"].split(":")[0] for r in rows}), "rows": rows}
    kinds = sorted({r["kind"] for r in rows if r["kind"]})
    out["by_kind"] = {k: {"n": sum(r["kind"] == k for r in scored),
                          "accuracy": round(sum(r["ok"] for r in scored if r["kind"] == k) / max(1, sum(r["kind"] == k for r in scored)), 3),
                          "latency_median": pct([r["ms_first_action"] for r in rows if r["kind"] == k and r.get("ms_first_action") is not None], 50)}
                      for k in kinds}
    if not a.text:
        import jiwer
        from runtime.fast import Router
        refs, hyps = [norm(r["text"]) for r in rows], [norm(r.get("transcript", "")) for r in rows]
        out["wer"] = round(jiwer.wer(refs, hyps), 4) if refs else None
        out["lang_detected_ok"] = round(sum(r.get("lang_detected") == code for r in rows) / n, 3)
        router = Router()
        heard = [heard_same(router, r["text"], r.get("transcript", ""), code) for r in rows]
        out["commands_heard"] = sum(heard)
        out["heard_failed"] = [r["id"] for r, ok in zip(rows, heard) if not ok]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m benchmark.run", description=__doc__.split("\n")[0])
    ap.add_argument("--lang", action="append", help="language code; repeat for several (default: every pack)")
    ap.add_argument("--set", default="day1")
    ap.add_argument("--brain", default=None)
    ap.add_argument("--stt", default=None, help="multilingual (default) or per_language")
    ap.add_argument("--text", action="store_true", help="typed commands: no speech, no WER")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--allow-side-effects", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", action="append", help="only commands whose id starts with this; repeatable")
    ap.add_argument("--no-trigger", action="store_true", help="do not end commands early with the trigger")
    ap.add_argument("--browser", default="default", help="browser the benchmark opens pages in, so it never adds "
                    "tabs to the browser you work in (\"default\": the system default browser)")
    ap.add_argument("--settle", type=float, default=1.5, help="seconds to wait before checking the final state")
    a = ap.parse_args(argv)

    if a.browser != "default":
        os.environ["FREEFALL_BROWSER"] = a.browser
    from runtime.executor import Executor
    from runtime.planner import BrainError, ChatBrain
    from runtime.safety import DenyAll, StopFlag
    from runtime.session import Session
    from runtime.fast import Router
    reader = axtree.make_reader()
    if not reader.trusted():
        print("Accessibility permission is missing for this terminal.", file=sys.stderr)
        return 2
    try:
        import action as selector
        from action import trigger as _trigger
        brain = selector.make(a.brain)
    except BrainError as e:
        print(f"brain: {e}", file=sys.stderr)
        return 2
    from runtime.live import LiveCommand
    session = Session(brain, Executor(reader, DenyAll(), StopFlag(), dry_run=a.dry_run), reader, log=lambda *_: None)
    # The second hearing the product gives a sentence the first model did not make sense of.
    from transcription import second as second_hearing
    _router = Router()
    second = second_hearing.from_config(
        lambda text, code: any(c[0] != "none" for c in _router.clauses(text, _router.language(text, code))[:1]))
    cloud = None
    if a.brain in (None, "auto") and not a.dry_run:
        # The product's own cascade: the cloud planner behind the local selector, when there is a key.
        from runtime.planner import BrainError, ChatBrain
        try:
            cloud = Session(ChatBrain("openrouter"), session.ex, reader, log=lambda *_: None)
        except BrainError:
            print("no key for the cloud planner: measuring the local selector alone", file=sys.stderr)
    live = LiveCommand(session, session.ex, log=lambda *_: None, trigger=None if a.no_trigger else _trigger.load(), cloud=cloud)
    live.second = second
    live.deliberate = True                    # the recordings are commands said to Freefall on purpose
    backend = None
    if not a.text:
        import transcription as stt
        backend = stt.load("auto", a.stt)       # the language is detected, never given
    codes = a.lang or L.available()
    results = []
    tidy = Tidy(reader)
    try:
        for code in codes:
            print(f"[{code}] set {a.set}")
            results.append(run_lang(code, a, reader, live, backend, tidy))
    finally:
        tidy.clean()
        tidy.restore()
    meta = {"set": a.set, "trigger": bool(live.trigger), "brain": f"{brain.provider}:{brain.model}", "stt": "text" if a.text else (a.stt or "multilingual"),
            "dry_run": a.dry_run, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "machine": subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip()}
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"{a.set}-{time.strftime('%Y%m%d-%H%M%S')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "results": results}, f, ensure_ascii=False, indent=1)
    print(f"\n{meta['brain']} | stt {meta['stt']} | {meta['machine']}")
    print("| lang | commands | accuracy | first action median | p90 | under 1 s | done median | no model | misfires | WER | heard | brain median | cloud share | cloud cost |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in results:
        acc = f"{100 * r['accuracy']:.0f}% ({r['scored']})" if r["accuracy"] is not None else "n/a"
        wer = f"{100 * r['wer']:.1f}%" if r.get("wer") is not None else "n/a"
        heard = f"{r['commands_heard']}/{r['commands']}" if r.get("commands_heard") is not None else "n/a"
        u1 = f"{100 * r['under_1s']:.0f}%" if r["under_1s"] is not None else "n/a"
        print(f"| {r['lang']} | {r['commands']} | {acc} | {r['latency_ms']['median']} ms | {r['latency_ms']['p90']} ms | {u1} "
              f"| {r['done_ms']['median']} ms | {100 * r['no_model_share']:.0f}% | {r['misfires']} | {wer} | {heard} "
              f"| {r['brain_first_line_ms']['median']} ms | {100 * r['cloud_share']:.0f}% | "
              f"{format_cost(r['cloud_cost_usd'])} |")
        for k, v in r["by_kind"].items():
            print(f"    {r['lang']} {k:10s} n={v['n']:2d} accuracy={100 * v['accuracy']:.0f}% first action median={v['latency_median']} ms")
        st = r.get("stages") or {}
        print(f"    {r['lang']} no_effect_steps={r['no_effect_steps']} confirmations={r['confirmations']}")
        print(f"    {r['lang']} first action p95={r['latency_ms'].get('p95')} ms · done p95={r['done_ms'].get('p95')} ms")
        for who, v in (st.get("first_action_start") or {}).items():
            print(f"    {r['lang']} stage: first action started by {who:5s} n={v['n']:2d} median={v['median']} ms p95={v['p95']} ms")
        for verb, v in (st.get("action_duration") or {}).items():
            print(f"    {r['lang']} stage: {verb:9s} takes n={v['n']:2d} median={v['median']} ms p95={v['p95']} ms")
    print(f"speech: {', '.join(sorted({s for r in results for s in r['sources']}))} | saved {os.path.relpath(path, L.ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
