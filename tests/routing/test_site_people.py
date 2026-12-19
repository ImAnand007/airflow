from runtime.fast import BRAIN, READY, Router, site_handle_url, site_people_url


def router():
    return Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)


def steps(text, code="es", site=None):
    return [(s.status, s.line, s.ordinal) for s in router().parse(text, code, final=True, site=site)]


def test_a_name_becomes_the_sites_search_for_people():
    assert steps("buscame el perfil de Lionel Messi en X") == [
        (READY, 'open_url "https://x.com/search?q=Lionel+Messi&f=user"', 0)]
    assert steps("buscá a Linus Torvalds en GitHub") == [
        (READY, 'open_url "https://github.com/search?q=Linus+Torvalds&type=users"', 0)]
    assert steps("search GitHub for the profile of Ada Lovelace", "en") == [
        (READY, 'open_url "https://github.com/search?q=Ada+Lovelace&type=users"', 0)]
    assert steps("find Ada Lovelace's profile on GitHub", "en") == [
        (READY, 'open_url "https://github.com/search?q=Ada+Lovelace&type=users"', 0)]


def test_a_channel_is_reached_by_its_name():
    assert steps("buscá el canal de NASA en YouTube") == [
        (READY, 'open_url "https://www.youtube.com/@NASA"', 0)]
    assert steps("el canal de Veritasium en YouTube") == [
        (READY, 'open_url "https://www.youtube.com/@Veritasium"', 0)]
    assert steps("open the Veritasium channel on YouTube", "en") == [
        (READY, 'open_url "https://www.youtube.com/@Veritasium"', 0)]


def test_a_handle_is_written_with_an_at_sign_or_said_with_arroba():
    assert steps("andá al perfil de @openai en X") == [(READY, 'open_url "https://x.com/openai"', 0)]
    assert steps("andá al perfil de arroba openai en X") == [(READY, 'open_url "https://x.com/openai"', 0)]
    assert steps("buscame el perfil de Messi en X") == [(READY, 'open_url "https://x.com/Messi"', 0)]


def test_a_handle_with_characters_an_account_never_has_is_left_to_the_normal_search():
    assert steps("buscame el perfil de josé en X") == [
        (READY, 'open_url "https://x.com/search?q=perfil+de+jos%C3%A9"', 0)]


def test_the_site_in_front_is_where_the_profile_is():
    assert steps("buscame el perfil de Lionel Messi", site="https://x.com/home") == [
        (READY, 'open_url "https://x.com/search?q=Lionel+Messi&f=user"', 0)]
    assert steps("buscame el perfil de Messi", site="https://github.com/x") == [
        (READY, 'open_url "https://github.com/Messi"', 0)]


def test_a_private_site_never_gets_this_rule():
    """A profile lookup on a private site fails closed to the brain: it is never sent to a public search."""
    assert steps("buscame el perfil de Messi en WhatsApp") == [(BRAIN, None, 0)]
    assert steps("buscame el perfil de Messi", site="https://web.whatsapp.com") == [(BRAIN, None, 0)]


def test_no_site_at_all_leaves_it_to_the_normal_search():
    assert steps("buscame el perfil de Lionel Messi") == [
        (READY, 'open_url "https://www.google.com/search?q=perfil+de+Lionel+Messi"', 0)]
    assert steps("el canal de Veritasium") == [(BRAIN, None, 0)]


def test_the_result_is_one_address_so_open_the_first_one_still_works():
    assert steps("buscame el perfil de Lionel Messi en X y abrí el primero") == [
        (READY, 'open_url "https://x.com/search?q=Lionel+Messi&f=user"', 0), (BRAIN, None, 1)]


def test_the_addresses_come_from_the_catalogue():
    assert site_people_url("https://x.com/home", "Lionel Messi") == "https://x.com/search?q=Lionel+Messi&f=user"
    assert site_handle_url("https://github.com/openai/whisper", "torvalds") == "https://github.com/torvalds"
    assert site_handle_url("https://www.instagram.com/", "nasa") == "https://www.instagram.com/nasa/"
    assert site_people_url("https://example.com", "x") is None
    assert site_handle_url("https://example.com", "x") is None
    assert site_people_url(None, "x") is None
