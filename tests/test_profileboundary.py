from runtime.fast import BRAIN, READY, Router


def router():
    return Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)


def steps(text, code="es", site=None):
    return [(s.status, s.line, s.ordinal) for s in router().parse(text, code, final=True, site=site)]


def test_opening_a_generic_account_on_a_people_site_is_not_a_profile_lookup():
    assert steps("abrí la cuenta de ahorros", site="https://www.youtube.com") == [(BRAIN, None, 0)]
    assert steps("open the savings account", "en", site="https://github.com") == [(BRAIN, None, 0)]


def test_opening_a_generic_user_on_a_people_site_is_not_a_profile_lookup():
    assert steps("abrí un usuario nuevo", site="https://www.youtube.com") == [(BRAIN, None, 0)]
    assert steps("open a new user", "en", site="https://github.com") == [(BRAIN, None, 0)]


def test_a_search_for_a_person_on_the_site_in_front_is_still_a_profile_lookup():
    assert steps("buscá a Lionel Messi", site="https://x.com/home") == [
        (READY, 'open_url "https://x.com/search?q=Lionel+Messi&f=user"', 0)]


def test_an_at_sign_on_the_site_in_front_is_still_a_handle():
    assert steps("andá al perfil de @openai", site="https://x.com/home") == [
        (READY, 'open_url "https://x.com/openai"', 0)]


def test_a_possessive_name_on_the_site_in_front_is_still_a_profile_lookup():
    assert steps("open Ada Lovelace's profile", "en", site="https://github.com") == [
        (READY, 'open_url "https://github.com/search?q=Ada+Lovelace&type=users"', 0)]


def test_a_named_site_still_opens_the_profile_it_names():
    assert steps("abrí el perfil de la NASA en X") == [
        (READY, 'open_url "https://x.com/NASA"', 0)]
