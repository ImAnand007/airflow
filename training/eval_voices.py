from __future__ import annotations

import argparse
import gc
import json
import os
import random
import statistics
from collections import defaultdict
from dataclasses import dataclass

import yaml

from runtime.lang import ROOT
from training.eval_stt import edits, run, words

CORPUS_INDEXES = {"female": "line_index_female.tsv", "male": "line_index_male.tsv"}
UTTERANCES_PER_SPEAKER = 8
SAMPLE_SEED = 61
DEFAULT_MODEL = "mlx-community/parakeet-tdt-0.6b-v3"
DEFAULT_BITS = 8
WORDS_PER_RATE = 1000
SCREEN_LABELS = os.path.join(ROOT, "data", "eval", "screen.yaml")


@dataclass(frozen=True)
class Utterance:
    id: str
    text: str
    speaker: str
    sex: str


@dataclass(frozen=True)
class Setup:
    model: str
    bits: int
    audio_folder: str
    screen_labels: tuple[str, ...] = ()


class LabelledBackend:
    def __init__(self, backend, labels: tuple[str, ...]):
        self.backend = backend
        self.labels = list(labels)

    def stream(self):
        """A stream of the speech model with the labels on screen handed in, as the product does."""
        stream = self.backend.stream()
        stream.prefer(self.labels)
        return stream


def read_screen_labels() -> tuple[str, ...]:
    """The labels of the made-up window of data/eval/screen.yaml."""
    with open(SCREEN_LABELS, encoding="utf-8") as handle:
        return tuple(str(label) for label in yaml.safe_load(handle)["es"])


def speaker_of(file_id: str) -> str:
    """The speaker part of a corpus file id: `arf_05679_01463815283` is speaker `arf_05679`."""
    return "_".join(file_id.split("_")[:2])


def read_index(folder: str) -> list[Utterance]:
    """Every utterance of the corpus indexes (one `id<TAB>text` line each) in `folder`."""
    utterances = []
    for sex, name in CORPUS_INDEXES.items():
        with open(os.path.join(folder, name), encoding="utf-8") as handle:
            for line in handle:
                file_id, _, text = line.rstrip("\n").partition("\t")
                if file_id and text:
                    utterances.append(Utterance(file_id, text, speaker_of(file_id), sex))

    return utterances


def sample(utterances: list[Utterance], per_speaker: int, seed: int) -> list[Utterance]:
    """The same few utterances of every speaker on every run: `per_speaker` each, drawn with `seed`."""
    by_speaker: dict[str, list[Utterance]] = defaultdict(list)
    for utterance in utterances:
        by_speaker[utterance.speaker].append(utterance)

    generator = random.Random(seed)
    chosen = []
    for speaker in sorted(by_speaker):
        candidates = sorted(by_speaker[speaker], key=lambda utterance: utterance.id)
        chosen.extend(generator.sample(candidates, min(per_speaker, len(candidates))))

    return chosen


def count_phrase(transcript_words: list[str], phrase: tuple[str, ...]) -> int:
    """How many times the words of `phrase` appear in a row in `transcript_words`."""
    width = len(phrase)
    return sum(tuple(transcript_words[start:start + width]) == phrase
               for start in range(len(transcript_words) - width + 1))


def hot_phrases(hot_words: list[str]) -> list[tuple[str, ...]]:
    """The hot words as the folded word sequences the transcripts are compared in."""
    return sorted({tuple(words(word)) for word in hot_words if words(word)})


def inserted_hot_words(said: str, heard: str, phrases: list[tuple[str, ...]]) -> list[str]:
    """The hot words the transcript has more times than the reference: what a bias may have invented."""
    said_words, heard_words = words(said), words(heard)
    inserted = []
    for phrase in phrases:
        extra = count_phrase(heard_words, phrase) - count_phrase(said_words, phrase)
        inserted.extend([" ".join(phrase)] * max(0, extra))

    return inserted


def speaker_error_rates(rows: list[dict], speakers: dict[str, str]) -> dict[str, float]:
    """Words wrong over words said, per speaker, from the rows of `training.eval_stt.run`."""
    wrong: dict[str, int] = defaultdict(int)
    said: dict[str, int] = defaultdict(int)
    for row in rows:
        speaker = speakers[row["id"]]
        wrong[speaker] += edits(words(row["said"]), words(row["heard"]))
        said[speaker] += len(words(row["said"]))

    return {speaker: wrong[speaker] / max(1, said[speaker]) for speaker in said}


def summarize(result: dict, utterances: list[Utterance], phrases: list[tuple[str, ...]]) -> dict:
    """The many-voice figures of one run: words wrong overall, per sex and per speaker, and the
    hot words inserted per thousand words said."""
    speakers = {utterance.id: utterance.speaker for utterance in utterances}
    sexes = {utterance.id: utterance.sex for utterance in utterances}
    rates = speaker_error_rates(result["rows"], speakers)
    worst_speaker = max(rates, key=rates.get)
    inserted = [word for row in result["rows"] for word in inserted_hot_words(row["said"], row["heard"], phrases)]
    by_sex = {sex: speaker_error_rates([row for row in result["rows"] if sexes[row["id"]] == sex], speakers)
              for sex in sorted(set(sexes.values()))}

    return {"recordings": result["recordings"], "words": result["words"], "wer": result["wer"],
            "median_speaker_wer": round(statistics.median(rates.values()), 4),
            "worst_speaker": worst_speaker, "worst_speaker_wer": round(rates[worst_speaker], 4),
            "wer_by_sex": {sex: round(statistics.mean(values.values()), 4) for sex, values in by_sex.items()},
            "inserted_hot_words": len(inserted),
            "inserted_per_thousand_words": round(WORDS_PER_RATE * len(inserted) / max(1, result["words"]), 2),
            "inserted_examples": sorted(set(inserted)), "update_ms": result["update_ms"]}


def build_backend(bias: float, model: str, bits: int):
    """The speech model with `bias`, detecting the language among the installed packs as the product does."""
    from transcription.parakeet import ParakeetRedecode

    return ParakeetRedecode(model, bits=bits, bias=bias)


def evaluate(bias: float, utterances: list[Utterance], setup: Setup) -> dict:
    """Feed the sample to the speech model with `bias` the way the product does, and summarize. With
    labels on screen, every utterance gets them and an inserted label counts as an inserted hot word."""
    from transcription import CHUNK
    from transcription.bias import hot_words_for

    backend = build_backend(bias, setup.model, setup.bits)
    listened = LabelledBackend(backend, setup.screen_labels) if setup.screen_labels else backend
    commands = [{"id": utterance.id, "text": utterance.text} for utterance in utterances]
    result = run(listened, commands, setup.audio_folder, CHUNK, lang="es")
    backend.release()
    gc.collect()

    hot_words = hot_words_for("auto", None) + list(setup.screen_labels)
    summary = summarize(result, utterances, hot_phrases(hot_words))
    summary["bias"] = bias
    summary["screen_labels"] = len(setup.screen_labels)
    summary["rows"] = [{key: row[key] for key in ("id", "said", "heard", "edits")} for row in result["rows"]]
    return summary


def describe(summary: dict) -> str:
    """One line for the terminal."""
    return (f"bias {summary['bias']}, {summary['screen_labels']} labels on screen: {summary['recordings']} utterances, WER {100 * summary['wer']:.1f}% "
            f"(median speaker {100 * summary['median_speaker_wer']:.1f}%, worst {summary['worst_speaker']} "
            f"{100 * summary['worst_speaker_wer']:.1f}%, by sex {summary['wer_by_sex']}), "
            f"hot words inserted {summary['inserted_hot_words']} ({summary['inserted_per_thousand_words']} "
            f"per 1,000 words: {', '.join(summary['inserted_examples'])}), "
            f"update median {summary['update_ms']['median']} ms p90 {summary['update_ms']['p90']} ms")


def main(argv: list[str] | None = None) -> int:
    """Measure the speech model on many voices at several biases, or list the sample."""
    parser = argparse.ArgumentParser(
        prog="python -m training.eval_voices",
        description="The speech model on a seeded sample of a read-speech corpus with many speakers "
                    "(OpenSLR SLR61's indexes in --corpus, its audio as 16 kHz mono <id>.wav in --audio).")
    parser.add_argument("--corpus", required=True, help="folder with line_index_female.tsv and line_index_male.tsv")
    parser.add_argument("--audio", default=None, help="folder of <id>.wav at 16 kHz mono (default: <corpus>/audio)")
    parser.add_argument("--bias", action="append", type=float, help="a hot-word bonus to measure; repeatable")
    parser.add_argument("--per-speaker", type=int, default=UTTERANCES_PER_SPEAKER)
    parser.add_argument("--seed", type=int, default=SAMPLE_SEED)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--bits", type=int, default=DEFAULT_BITS)
    parser.add_argument("--screen", action="store_true", help="hand every utterance the made-up window's labels")
    parser.add_argument("--list", action="store_true", help="print the ids of the sample and stop")
    parser.add_argument("--out", default=None, help="write the summaries and transcripts here, as JSON")
    arguments = parser.parse_args(argv)

    utterances = sample(read_index(arguments.corpus), arguments.per_speaker, arguments.seed)
    if arguments.list:
        print("\n".join(utterance.id for utterance in utterances))
        return 0

    setup = Setup(arguments.model, arguments.bits, arguments.audio or os.path.join(arguments.corpus, "audio"),
                  read_screen_labels() if arguments.screen else ())
    summaries = []
    for bias in arguments.bias or [0.0]:
        summaries.append(evaluate(bias, utterances, setup))
        print(describe(summaries[-1]), flush=True)

    if arguments.out:
        with open(arguments.out, "w", encoding="utf-8") as handle:
            json.dump(summaries, handle, ensure_ascii=False, indent=1)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
