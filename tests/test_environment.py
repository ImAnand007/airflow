from runtime import environment


def test_the_new_name_wins_when_both_are_set():
    both = {"FREEFALL_BRAIN": "local", "CHE_BRAIN": "openrouter"}

    assert environment.variable("BRAIN", both) == "local"


def test_the_older_name_still_works_alone():
    assert environment.variable("BRAIN", {"CHE_BRAIN": "openrouter"}) == "openrouter"


def test_an_unset_variable_is_none():
    assert environment.variable("BRAIN", {}) is None


def test_the_new_name_set_to_nothing_still_wins_as_in_the_mac_client():
    both = {"FREEFALL_LOG": "", "CHE_LOG": "full"}

    assert environment.variable("LOG", both) == ""


def test_the_process_environment_is_read_when_no_mapping_is_given(monkeypatch):
    monkeypatch.delenv("FREEFALL_TRACE", raising=False)
    monkeypatch.setenv("CHE_TRACE", "/tmp/trace")

    assert environment.variable("TRACE") == "/tmp/trace"
