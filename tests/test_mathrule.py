"""Arithmetic said aloud is worked out here, by rule: no model, no cloud, no screen."""
from fractions import Fraction

import pytest

from runtime import lang as L
from runtime import mathrule
from runtime.fast import READY, Router


def cfg(code):
    return L.load(code).fast["math"]


@pytest.mark.parametrize("code, text, result, typed", [
    ("es", "cuánto es 27 por 43", 1161, "27*43="),
    ("es", "sumá 1234 más 5678", 6912, "1234+5678="),
    ("es", "sumá 5 y 7", 12, "5+7="),
    ("es", "multiplicá 12 por 5", 60, "12*5="),
    ("es", "dividí 100 entre 8", Fraction(25, 2), "100/8="),
    ("es", "calculá 2 más 3 por 4", 14, "2+3*4="),
    ("es", "cuánto es 1.234 más 1", 1235, "1234+1="),
    ("es", "cuánto es 12,5 más 0,5", 13, f"12{mathrule.DECIMAL}5+0{mathrule.DECIMAL}5="),
    ("es", "Che, ¿cuánto es 10 menos 4?", 6, "10-4="),
    ("en", "what's 27 times 43", 1161, "27*43="),
    ("en", "add 5 and 7", 12, "5+7="),
    ("en", "multiply 12 by 5", 60, "12*5="),
    ("en", "what is 1,000 divided by 8", 125, "1000/8="),
    ("en", "calculate 7 + 8", 15, "7+8="),
])
def test_sums_are_found_and_worked_out(code, text, result, typed):
    m = mathrule.find(text, cfg(code), cfg(code)["decimal"])
    assert m is not None and m.result == result and m.typed == typed


@pytest.mark.parametrize("code, text", [
    ("es", "abrí la calculadora"),
    ("es", "buscá vuelos a Madrid por 300 dólares"),
    ("es", "poné el volumen en 50"),
    ("es", "cuánto es 5 dividido 0"),
    ("es", "sumá 5 y 7 al carrito"),
    ("en", "open tab 3"),
    ("en", "what is the weather in 2 days"),
])
def test_what_is_not_a_sum_is_left_to_the_other_rules(code, text):
    assert mathrule.find(text, cfg(code), cfg(code)["decimal"]) is None


def test_the_user_is_told_in_their_words():
    assert mathrule.find("cuánto es 27 por 43", cfg("es"), ",").said == "27 por 43 es 1161"
    assert mathrule.find("what is 10 divided by 4", cfg("en"), ".").said == "10 divided by 4 is 2.5"
    assert mathrule.find("cuánto es 10 dividido 4", cfg("es"), ",").said == "10 dividido 4 es 2,5"


def test_a_sum_alone_is_answered_without_opening_anything():
    steps = Router().parse("cuánto es 27 por 43", "es", final=True)
    assert [(s.intent, s.status) for s in steps] == [("math", READY)]
    assert steps[0].recipe == ('answer "27 por 43 es 1161"',)


def test_with_the_calculator_it_is_typed_there_too(monkeypatch):
    from runtime import apps
    monkeypatch.setattr(apps, "index", lambda: {"calculadora": "/Applications/Calculator.app", "calculator": "/Applications/Calculator.app"})
    steps = Router().parse("abrí la calculadora y sumá 1234 más 5678", "es", final=True)
    assert [s.line for s in steps][:1] == ['open_app "Calculator"']
    assert steps[1].recipe == ("key escape", "key escape", 'type "1234+5678="', 'answer "1234 más 5678 es 6912"')
    steps = Router().parse("what is 2 plus 2 in the calculator", "en", final=True)
    assert steps[0].recipe[0] == 'open_app "Calculator"' and steps[0].recipe[-1] == 'answer "2 plus 2 is 4"'


def test_a_sum_after_something_else_goes_the_usual_way():
    steps = Router().parse("abrí Safari y sumá 5 más 7", "es", final=True)
    assert all(s.intent != "math" for s in steps)


def test_nothing_is_decided_before_the_sentence_is_over():
    steps = Router().parse("cuánto es 27 por 4", "es", final=False)
    assert all(s.intent != "math" for s in steps)
