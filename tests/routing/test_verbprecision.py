from runtime.fast import READY, Router, _near


def test_a_first_letter_substitution_is_not_a_tolerated_verb_error():
    assert not _near("danza", "lanza")
    assert _near("habri", "abri")
    assert _near("brime", "abrime")


def test_a_search_word_one_letter_from_a_verb_stays_in_the_compound_search():
    router = Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)

    steps = router.parse("buscá ballet y danza contemporánea", "es", final=True)

    assert len(steps) == 1
    assert (steps[0].status, steps[0].line) == (
        READY, 'open_url "https://www.google.com/search?q=ballet+y+danza+contempor%C3%A1nea"')
