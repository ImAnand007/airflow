from pathlib import Path

import pytest
import yaml

from runtime import answerlanguage, hush, lang, negation
from runtime.actions import Action
from runtime.fast import Router
from runtime.safety import classify, label_risk
from runtime.snapshot import Element, Snapshot
from transcription.langid import detect

LANGUAGES = tuple(lang.available())
EXAMPLES = yaml.safe_load(Path(__file__).with_name("spoken_open.yaml").read_text(encoding="utf-8"))


def _router() -> Router:
    return Router(apps_index=lambda: {"safari": "/Safari.app"}, apps_resolve=lambda *args, **kwargs: None,
                  is_folder=lambda path: True)


@pytest.mark.parametrize("code", LANGUAGES)
def test_a_local_open_needs_no_planner(code: str) -> None:
    verb = lang.load(code).fast["verbs"]["open"][0]
    steps = _router().parse(f"{verb} Safari", code, final=True)

    assert [step.line for step in steps] == ['open_app "Safari"']


@pytest.mark.parametrize("code", LANGUAGES)
def test_a_search_preserves_the_query(code: str) -> None:
    verb = lang.load(code).fast["verbs"]["search"][0]
    steps = _router().parse(f"{verb} Saturn", code, final=True)

    assert [step.line for step in steps] == ['open_url "https://www.google.com/search?q=Saturn"']


@pytest.mark.parametrize("code", LANGUAGES)
def test_stop_works_independently_of_the_original_command_language(code: str) -> None:
    for phrase in lang.load(code).stop_phrases:
        assert hush.is_stop_phrase(phrase)
        assert not hush.is_stop_phrase(f"Bravo {phrase} Zulu")


@pytest.mark.parametrize("code", LANGUAGES)
@pytest.mark.parametrize("kind", ("send", "delete", "pay"))
def test_risky_buttons_are_gated_across_interface_languages(code: str, kind: str) -> None:
    for label in lang.load(code).risk_labels[kind]:
        button = Element(1, "AXButton", "button", label)
        risk = classify(Action("press", target=1), Snapshot(app={}, elements=[button]))

        assert risk and risk.kind == kind, label
        assert label_risk(f"… {label} …") == kind


@pytest.mark.parametrize("code", LANGUAGES)
def test_each_language_distinguishes_approval_and_refusal(code: str) -> None:
    pack = lang.load(code)

    assert pack.answer(pack.confirm["button_no"]) is False
    assert pack.answer(pack.confirm["button_yes"]) is True


@pytest.mark.parametrize("code", LANGUAGES)
def test_a_known_language_wins_an_ambiguous_command(code: str) -> None:
    verb = lang.load(code).fast["verbs"]["open"][0]

    assert detect(f"{verb} Safari", default=code) == code


@pytest.mark.parametrize("code", [code for code in LANGUAGES if code not in lang.standalone()])
def test_localized_negation_blocks_a_destructive_instruction(code: str) -> None:
    words = lang.document(code)["negation"]
    request = f"{words['negators'][0]} {words['danger'][0]}"

    assert negation.guard(request, code).is_dangerous


@pytest.mark.parametrize("code", [code for code in LANGUAGES if code not in lang.standalone()])
def test_spoken_scroll_moves_in_the_requested_direction(code: str) -> None:
    phrase = lang.document(code)["scroll"]["down"][0]
    steps = _router().parse(phrase, code, final=True)

    assert [step.line for step in steps] == ["scroll down"]


@pytest.mark.parametrize("code", LANGUAGES)
def test_a_spoken_password_is_masked_before_planning(code: str) -> None:
    from runtime.me import mask_secrets

    vocabulary = lang.load(code).fast
    phrase = f"{vocabulary['secret_terms'][0]} {vocabulary['secret_particles'][0]} ZX1942"

    masked, secrets = mask_secrets(phrase, code)

    assert "ZX1942" not in masked
    assert secrets == ["ZX1942"]


@pytest.mark.parametrize("label,kind", [("Del", "send"), ("Pērc", "pay")])
def test_short_control_names_are_still_protected_on_their_own(label: str, kind: str) -> None:
    button = Element(1, "AXButton", "button", label)
    risk = classify(Action("press", target=1), Snapshot(app={}, elements=[button]))

    assert risk and risk.kind == kind


@pytest.mark.parametrize("code", LANGUAGES)
def test_automatic_routing_with_independent_phrasing(code: str) -> None:
    spoken = EXAMPLES[code]
    steps = Router(is_folder=lambda path: False).parse(spoken, detect(spoken, default="en"), final=True)

    assert [step.line for step in steps] == ['open_app "Safari"']


@pytest.mark.parametrize("code", LANGUAGES)
def test_general_answer_feedback_uses_the_spoken_language(code: str) -> None:
    assert answerlanguage.phrases(code).no_answer == lang.document(code)["answers"]["no_answer"]


@pytest.mark.parametrize(("code", "request_text"), [
    ("pl", "Proszę otworzyć aplikację Safari"),
    ("sv", "Öppna appen Safari"),
    ("hu", "Nyisd meg a Safari alkalmazást"),
    ("fr", "Ouvre l’application Safari"),
    ("ro", "Deschide aplicația Safari"),
])
def test_inflected_application_nouns_are_not_part_of_the_name(code: str, request_text: str) -> None:
    steps = _router().parse(request_text, code, final=True)

    assert [step.line for step in steps] == ['open_app "Safari"']


@pytest.mark.parametrize(("code", "request_text"), [
    ("cs", "Otevři prosím aplikaci Safari"),
    ("it", "Apri per favore Safari"),
    ("el", "Άνοιξε σε παρακαλώ το Safari"),
    ("lv", "Atver lūdzu lietotni Safari"),
])
def test_polite_opening_before_an_exact_name(code: str, request_text: str) -> None:
    steps = _router().parse(request_text, code, final=True)

    assert [step.line for step in steps] == ['open_app "Safari"']


def test_an_application_whose_name_starts_with_a_filler_wins() -> None:
    installed = {"please edit": "/Please Edit.app", "edit": "/Edit.app"}
    router = Router(apps_index=lambda: installed, apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)

    steps = router.parse("open Please Edit", "en", final=True)

    assert [step.line for step in steps] == ['open_app "Please Edit"']


@pytest.mark.parametrize(("up", "down"), [
    ("Ανέβα λίγο προς τα πάνω", "Κατέβα λίγο προς τα κάτω"),
    ("Scroll up once", "Scroll down once"),
    ("Skrolaj malo gore", "Skrolaj malo dolje"),
    ("Görgess felfelé egyet", "Görgess lefelé egyet"),
    ("Iskrollja ftit 'il fuq", "Iskrollja ftit 'l isfel"),
    ("Scroll een stukje omhoog", "Scroll een stukje omlaag"),
    ("Przewiń do góry", "Przewiń do dołu"),
    ("Sobe um pouco", "Desce um pouco"),
    ("Derulează o dată în sus", "Derulează o dată în jos"),
])
def test_one_short_scroll_preserves_direction_in_auto_mode(up: str, down: str) -> None:
    router = _router()
    for direction, command in (("up", up), ("down", down)):
        code = detect(command, default="en")
        assert [step.line for step in router.parse(command, code, final=True)] == [f"scroll {direction}"]
