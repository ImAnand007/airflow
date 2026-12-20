from runtime.routines import request
from runtime.routines.schema import MAX_NAME_CHARACTERS


def test_a_save_sentence_gives_the_name_after_the_phrase():
    assert request.save_request("guardá esto como comprar café", "es") == "comprar cafe"
    assert request.save_request("Che, guardá esto como comprar café", "es") == "comprar cafe"
    assert request.save_request("save this as buy coffee", "en") == "buy coffee"


def test_a_run_sentence_gives_the_name_after_the_phrase():
    assert request.run_request("ejecutá comprar café", "es") == "comprar cafe"
    assert request.run_request("corré comprar café", "es") == "comprar cafe"
    assert request.run_request("run buy coffee", "en") == "buy coffee"


def test_a_sentence_that_is_not_a_routine_request_gives_nothing():
    assert request.save_request("abrí el correo", "es") is None
    assert request.run_request("abrí el correo", "es") is None
    assert request.save_request("run buy coffee", "en") is None


def test_a_phrase_without_a_name_gives_nothing():
    assert request.save_request("save this as", "en") is None
    assert request.run_request("run", "en") is None
    assert request.run_request("ejecutá", "es") is None


def test_an_unknown_language_gives_nothing():
    assert request.save_request("save this as x", "zz") is None


def test_a_name_longer_than_the_limit_is_refused():
    longest = "x" * (MAX_NAME_CHARACTERS + 1)

    assert request.run_request(f"run {longest}", "en") is None
    assert request.run_request("run " + "x" * MAX_NAME_CHARACTERS, "en") is not None
