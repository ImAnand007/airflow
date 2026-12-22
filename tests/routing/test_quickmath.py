import pytest

from runtime import lang
from runtime import mathrule
from runtime.fast import READY, Router, Step


class FakeAppsHost:
    def __init__(self) -> None:
        self.application_paths = {
            "calculadora": "/Applications/Calculator.app",
            "calculator": "/Applications/Calculator.app",
            "notes": "/System/Applications/Notes.app",
            "notas": "/System/Applications/Notes.app",
        }

    def index(self) -> dict[str, str]:
        return dict(self.application_paths)

    def resolve(self, name: str, cutoff: float = 0.72, prefix: bool = True) -> None:
        return None


def router() -> Router:
    host = FakeAppsHost()
    rules = Router(apps_index=host.index, apps_resolve=host.resolve)

    rules.browser_path = lambda: None

    return rules


def single_answer(text: str, code: str) -> str:
    steps = router().parse(text, code, final=True)

    assert len(steps) == 1
    assert (steps[0].intent, steps[0].status) == ("math", READY)
    assert len(steps[0].recipe) == 1

    return steps[0].recipe[0]


@pytest.mark.parametrize("code, text, said", [
    ("en", "Can you add 18 and 6?", "18 plus 6 is 24"),
    ("en", "Please multiply 9 by 12", "9 times 12 is 108"),
    ("en", "I need you to divide 84 by 7", "84 divided by 7 is 12"),
    ("en", "What does 8 times 5 give?", "8 times 5 is 40"),
    ("en", "Could you tell me what 7 squared is?", "7 times 7 is 49"),
    ("en", "I want to know what 30% of 90 is.", "30 times 90 divided by 100 is 27"),
    ("en", "Tell me what 25 percent of 80 is", "25 times 80 divided by 100 is 20"),
    ("en", "What is 9 to the power of 2?", "9 times 9 is 81"),
    ("en", "Tell me the result of 64 minus 19", "64 minus 19 is 45"),
    ("en", "Can you help me work out what 15 divided by 3 is?", "15 divided by 3 is 5"),
    ("en", "Could you please tell me what 13 squared is?", "13 times 13 is 169"),
    ("en", "I need to know what 70 minus 28 is.", "70 minus 28 is 42"),
    ("es", "¿Cuánto es 18 más 6?", "18 más 6 es 24"),
    ("es", "Por favor sumá 31 más 42", "31 más 42 es 73"),
    ("es", "Necesito que restes 50 menos 13", "50 menos 13 es 37"),
    ("es", "Necesito que multipliques 6 por 7", "6 por 7 es 42"),
    ("es", "Necesito que dividas 96 entre 8", "96 dividido 8 es 12"),
    ("es", "¿Podrías decirme cuánto da 45 menos 18?", "45 menos 18 es 27"),
    ("es", "¿Me decís cuánto es 121 dividido 11?", "121 dividido 11 es 11"),
    ("es", "¿Podrías calcular 15 por 4?", "15 por 4 es 60"),
    ("es", "Decime el resultado de 80 menos 35.", "80 menos 35 es 45"),
    ("es", "Quiero saber cuánto es 12 al cuadrado.", "12 por 12 es 144"),
    ("es", "¿Podría decirme cuánto es 9 al cuadrado?", "9 por 9 es 81"),
    ("es", "¿Me ayudás a resolver cuánto es 24 dividido 6?", "24 dividido 6 es 4"),
    ("es", "Me harías el favor de sumar 111 más 222?", "111 más 222 es 333"),
    ("es", "Por favor calculá el 20% de 150", "20 por 150 dividido 100 es 30"),
    ("es", "Decime cuánto es el 10% de 70.", "10 por 70 dividido 100 es 7"),
    ("es", "¿Cuánto es 10 por ciento de 200?", "10 por 200 dividido 100 es 20"),
    ("es", "¿Cuánto es 7 elevado al cuadrado?", "7 por 7 es 49"),
    ("es", "Necesito saber cuánto da 70 menos 25.", "70 menos 25 es 45"),
])
def test_polite_math_frames_answer_new_examples(code: str, text: str, said: str) -> None:
    assert single_answer(text, code) == f'answer "{said}"'


@pytest.mark.parametrize("code, text", [
    ("en", "Open the calculator"),
    ("es", "abrí la calculadora"),
    ("en", "Search 10% of 200"),
    ("es", "buscá 10% de 200"),
    ("en", "Delete 6 squared items"),
    ("es", "Borrá los 3 archivos y sumá 2 más 3"),
    ("en", "What is 10 divided by 0?"),
    ("es", "¿Cuánto es 5 dividido 0?"),
    ("en", "Type 6 squared"),
    ("es", "Poné el volumen al 30%"),
    ("en", "What is the weather in 3 days?"),
    ("es", "Mostrame cuánto es 2 más 2 en el documento"),
])
def test_numbers_outside_a_safe_math_frame_are_not_math(code: str, text: str) -> None:
    steps = router().parse(text, code, final=True)

    assert all(step.intent != "math" for step in steps)
    assert not any(line.startswith("answer ") for step in steps for line in step.recipe)


def test_a_calculator_sum_opens_and_types_through_the_fake_host() -> None:
    steps = router().parse("Por favor abrí la calculadora y sumá 12 más 8", "es", final=True)

    assert [step.line for step in steps][:1] == ['open_app "Calculator"']
    assert steps[-1].recipe == ("key escape", "key escape", 'type "12+8="', 'answer "12 más 8 es 20"')


def test_a_sum_in_the_calculator_also_opens_it() -> None:
    steps = router().parse("What is 14 plus 6 in the calculator?", "en", final=True)

    assert len(steps) == 1
    assert steps[0].intent == "math"
    assert steps[0].recipe[0] == 'open_app "Calculator"'
    assert steps[0].recipe[-1] == 'answer "14 plus 6 is 20"'


def test_percent_and_square_typed_forms_are_calculator_expressions() -> None:
    cfg = lang.load("en").fast["math"]

    percent = mathrule.find("what is 20% of 50", cfg, ".")
    square = mathrule.find("what is 14 squared", cfg, ".")

    assert percent is not None and (percent.result, percent.typed) == (10, "20*50/100=")
    assert square is not None and (square.result, square.typed) == (196, "14*14=")


def test_a_math_sentence_still_waits_for_the_end() -> None:
    steps: list[Step] = router().parse("What is 18 times 7", "en", final=False)

    assert all(step.intent != "math" for step in steps)


@pytest.mark.parametrize("code, text", [
    ("en", "add 5 times 3"),
    ("en", "subtract 10 divided by 2"),
    ("en", "multiply 5 plus 3"),
    ("en", "divide 6 plus 2"),
    ("en", "add 5 * 3"),
    ("es", "sumá 5 por 3"),
    ("es", "restá 10 por 2"),
    ("es", "multiplicá 5 más 3"),
    ("es", "dividí 6 más 2"),
    ("es", "sumá 5 * 3"),
])
def test_contradictory_explicit_verbs_and_joins_are_declined(code: str, text: str) -> None:
    config = lang.load(code).fast["math"]

    assert mathrule.find(text, config, config["decimal"]) is None


@pytest.mark.parametrize("code, text, said", [
    ("en", "add 5 to 3", "5 plus 3 is 8"),
    ("en", "multiply 5 and 3", "5 times 3 is 15"),
    ("en", "divide 9 over 3", "9 divided by 3 is 3"),
    ("es", "sumá 5 con 3", "5 más 3 es 8"),
    ("es", "multiplicá 5 y 3", "5 por 3 es 15"),
    ("es", "dividí 9 por 3", "9 dividido 3 es 3"),
])
def test_consistent_explicit_verbs_and_joins_answer(code: str, text: str, said: str) -> None:
    assert single_answer(text, code) == f'answer "{said}"'


@pytest.mark.parametrize("code, text", [
    ("en", "5 plus 3 is 8"),
    ("en", "5 + 3 = 8"),
    ("en", "8 = 5 + 3"),
    ("es", "5 más 3 es 8"),
    ("es", "5 + 3 = 8"),
    ("es", "8 = 5 + 3"),
])
def test_stated_results_are_not_evaluated(code: str, text: str) -> None:
    config = lang.load(code).fast["math"]

    assert mathrule.find(text, config, config["decimal"]) is None
