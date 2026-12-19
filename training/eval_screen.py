from __future__ import annotations

import argparse
import json
import os
import statistics
from dataclasses import dataclass

from runtime.lang import ROOT, available
from training.eval_stt import run, words
from training.eval_voices import DEFAULT_BITS, DEFAULT_MODEL, count_phrase, hot_phrases, read_screen_labels

CHECKS = {"names": ("static", "without", "moved"), "labels": ("static", "added")}
EXPECTED_LABEL_KEYS = ("menu_marked", "row_selected")


@dataclass(frozen=True)
class Case:
    command: dict
    names: tuple[tuple[str, ...], ...]


def named_in(text: str, phrases: list[tuple[str, ...]]) -> tuple[tuple[str, ...], ...]:
    """The app and site names a sentence says."""
    said = words(text)
    return tuple(phrase for phrase in phrases if count_phrase(said, phrase))


def cases_of(commands: list[dict], phrases: list[tuple[str, ...]]) -> list[Case]:
    """The recordings whose reference names an app or a site, with those names."""
    cases = [Case(command, named_in(command["text"], phrases)) for command in commands]
    return [case for case in cases if case.names]


def target_label(command: dict) -> tuple[str, ...]:
    """The words of the control an in-app command is about (its expected menu item or row), if any."""
    expected = command.get("expect") or {}
    for key in EXPECTED_LABEL_KEYS:
        if expected.get(key):
            return tuple(words(str(expected[key][0]).split(">")[-1]))

    return ()


def label_cases(commands: list[dict]) -> list[Case]:
    """The in-app recordings, each with the label of the control it is about."""
    cases = [Case(command, (target_label(command),)) for command in commands]
    return [case for case in cases if case.names[0]]


def without_names(hot_words: list[str], names: tuple[tuple[str, ...], ...]) -> list[str]:
    """The static hot list with every spelling of `names` taken out."""
    return [word for word in hot_words if tuple(words(word)) not in names]


def screen_for(case: Case, labels: list[str]) -> list[str]:
    """The window the synthetic check shows: the names the sentence says among the made-up labels,
    leaving out any label the sentence says, so the names are the only help the list gives."""
    said = words(case.command["text"])
    others = [label for label in labels if not count_phrase(said, tuple(words(label)))]
    return [" ".join(name) for name in case.names] + others


def is_name_heard(case: Case, transcript: str) -> bool:
    """Whether every name the sentence says is in the transcript."""
    heard = words(transcript)
    return all(count_phrase(heard, name) for name in case.names)


class ScreenCheck:
    def __init__(self, backend, static_words: list[str], bonus: float):
        self.backend = backend
        self.static_words = static_words
        self.bonus = bonus
        self.inner_joint = backend.bias_joint.joint
        self.joints = {tuple(static_words): backend.bias_joint}
        self.labels: list[str] = []

    def use(self, static_words: list[str], labels: list[str]) -> None:
        """Decode the next recordings with this static list and these labels on screen. A static list
        keeps its joint, as the product keeps its one list, so its bonus vectors are not paid again."""
        from transcription.bias import BiasedJoint, HotWords

        model = self.backend.ensure()
        key = tuple(static_words)
        if key not in self.joints:
            self.joints[key] = BiasedJoint(self.inner_joint, model.vocabulary, HotWords(static_words), self.bonus)
        model.joint = self.backend.bias_joint = self.joints[key]
        self.labels = labels

    def stream(self):
        """A stream of the speech model that favours the current labels."""
        stream = self.backend.stream()
        if self.labels:
            stream.prefer(self.labels)

        return stream


def configure(check: ScreenCheck, case: Case, variant: str, labels: list[str]) -> None:
    """Set the hot lists one variant decodes a case with: the static list as shipped, without the
    case's names, with them moved to the screen, or with the static list kept and the screen added."""
    if variant in ("static", "added"):
        check.use(check.static_words, screen_for(case, labels) if variant == "added" else [])
        return

    reduced = without_names(check.static_words, case.names)
    check.use(reduced, screen_for(case, labels) if variant == "moved" else [])


def evaluate(check: ScreenCheck, cases: list[Case], audio_folder: str, labels: list[str],
             variants: tuple[str, ...]) -> dict:
    """Every case under each variant: words wrong, commands heard, names heard, update time."""
    from runtime.fast import Router
    from transcription import CHUNK

    router = Router()
    report = {}
    for variant in variants:
        rows, medians = [], []
        for case in cases:
            configure(check, case, variant, labels)
            result = run(check, [case.command], audio_folder, CHUNK, lang="es", router=router)
            row = result["rows"][0]
            rows.append({"id": row["id"], "said": row["said"], "heard": row["heard"], "edits": row["edits"],
                         "heard_ok": row["heard_ok"], "name_heard": is_name_heard(case, row["heard"])})
            medians.append(result["update_ms"]["median"])
        report[variant] = summarize_variant(rows, medians)

    return report


def summarize_variant(rows: list[dict], medians: list[float | None]) -> dict:
    """Totals of one variant over the cases."""
    said_words = sum(len(words(row["said"])) for row in rows)
    return {"recordings": len(rows), "wer": round(sum(row["edits"] for row in rows) / max(1, said_words), 4),
            "commands_heard": sum(row["heard_ok"] for row in rows),
            "names_heard": sum(row["name_heard"] for row in rows),
            "update_ms_median": round(statistics.median(value for value in medians if value is not None), 1),
            "rows": rows}


def load_cases(set_name: str, audio_folder: str, check_name: str) -> list[Case]:
    """The recorded commands of one check: those that name an app or a site, or the in-app ones."""
    from transcription.bias import app_names, site_names

    with open(os.path.join(ROOT, "data", "eval", f"{set_name}.es.jsonl"), encoding="utf-8") as handle:
        commands = [json.loads(line) for line in handle if line.strip()]
    present = [command for command in commands if os.path.exists(os.path.join(audio_folder, command["id"] + ".wav"))]
    if check_name == "labels":
        return label_cases(present)

    names = app_names() + [name for code in available() for name in site_names(code)]
    return cases_of(present, hot_phrases(names))


def main(argv: list[str] | None = None) -> int:
    """Run the synthetic check of the labels on screen on the recorded commands."""
    parser = argparse.ArgumentParser(
        prog="python -m training.eval_screen",
        description="SYNTHETIC. names: each recording that names an app or a site is decoded with the static "
                    "hot list, with the names taken out of it, and with the names handed in as labels on screen "
                    "among the made-up window of data/eval/screen.yaml. labels: each in-app recording is decoded "
                    "with the static list, and with the label of its control added on that window.")
    parser.add_argument("--check", choices=sorted(CHECKS), default="names")
    parser.add_argument("--set", default="live50")
    parser.add_argument("--audio", default=os.path.join(ROOT, "data", "eval", "audio"))
    parser.add_argument("--bias", type=float, required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--bits", type=int, default=DEFAULT_BITS)
    parser.add_argument("--out", default=None, help="write every transcript here, as JSON")
    arguments = parser.parse_args(argv)

    from transcription.bias import hot_words_for
    from transcription.parakeet import ParakeetRedecode

    cases = load_cases(arguments.set, arguments.audio, arguments.check)
    backend = ParakeetRedecode(arguments.model, bits=arguments.bits, bias=arguments.bias)
    check = ScreenCheck(backend, hot_words_for("auto", None), arguments.bias)
    report = evaluate(check, cases, arguments.audio, list(read_screen_labels()), CHECKS[arguments.check])

    for variant, summary in report.items():
        print(f"SYNTHETIC {variant}: {summary['recordings']} recordings, WER {100 * summary['wer']:.1f}%, "
              f"commands heard {summary['commands_heard']}, names heard {summary['names_heard']}, "
              f"update median {summary['update_ms_median']} ms")
    if arguments.out:
        with open(arguments.out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=1)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
