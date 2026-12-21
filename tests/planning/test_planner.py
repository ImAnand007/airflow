

def test_a_note_carries_a_whole_page_not_its_first_third():
    # Live, 17 Dec 2026: the stars of a repository are 6300 characters into its page. The note was
    # cut at 4000, the planner asked to read again, and again: 14 calls and no answer.
    from runtime.pagetext import MAX_CHARS
    from runtime.planner import user_message
    page = "x" * 6300 + " Stars 115.0k " + "y" * (MAX_CHARS * 2)

    text = user_message("es", "decime cuántas estrellas tiene", None, [], notes=[page])

    assert "Stars 115.0k" in text and "y" * (MAX_CHARS - 6400) in text and "y" * MAX_CHARS not in text


def test_the_prompt_lists_the_names_of_the_users_own_data_only():
    from runtime import me
    from runtime.planner import user_message
    vault = me.Vault(profile_data={"email": "ada.prueba@example.com", "name": "Ada Prueba"}, secrets=["hunter2"])

    text = user_message("es", "abrí mi perfil", None, [], vault=vault, cloud=True)

    assert "Known about the user (values stay on this Mac; write the placeholder): " \
           "{me.email}, {me.name}, {secret.1}" in text
    assert "ada.prueba@example.com" not in text and "hunter2" not in text


def test_the_prompt_hides_a_known_value_that_the_screen_shows():
    from runtime import me
    from runtime.axtree import Element, Snapshot
    from runtime.planner import user_message
    snap = Snapshot(app={"name": "Safari", "bundle_id": "com.apple.Safari"},
                    elements=[Element(1, "AXStaticText", "text", "ada.prueba@example.com")])
    vault = me.Vault(profile_data={"email": "ada.prueba@example.com"})

    text = user_message("en", "what is my email", snap, [], vault=vault, cloud=True)

    assert "ada.prueba@example.com" not in text
    assert "{me.email}" in text


def test_no_known_data_adds_no_line_and_changes_nothing():
    from runtime import me
    from runtime.planner import user_message
    plain = user_message("es", "hola", None, [])

    with_vault = user_message("es", "hola", None, [], vault=me.Vault(profile_data={}), cloud=True)

    assert with_vault == plain
    assert "Known about the user" not in with_vault


def test_the_prompt_carries_text_with_one_general_paragraph():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert "go to the destination with open_app or open_url" in text
    assert "paste where the focus is" in text
    assert "check on the next screen what arrived" in text
    assert "a new document with key cmd+n" not in text


def _screen_part(message: str) -> str:
    return message.split("<screen_data>\n", 1)[1].split("\n</screen_data>", 1)[0]


def test_the_screen_list_starts_with_the_app_and_window_in_front():
    from runtime.axtree import Element, Snapshot
    from runtime.planner import user_message
    snap = Snapshot(app={"name": "Editor", "bundle_id": "com.example.editor"}, window="Draft",
                    elements=[Element(1, "AXButton", "button", "Send")])

    message = user_message("en", "press it", snap, [])

    assert _screen_part(message).splitlines()[0] == 'app "Editor" window "Draft"'


def test_a_private_screen_keeps_the_app_and_withholds_the_window_title():
    from runtime.axtree import Element, Snapshot
    from runtime.planner import user_message
    snap = Snapshot(app={"name": "Editor", "bundle_id": "com.example.editor"}, window="Draft",
                    elements=[Element(1, "AXButton", "button", "Send")])

    message = user_message("en", "press it", snap, [], private=True)

    assert _screen_part(message).splitlines()[0] == 'app "Editor"'
    assert "Draft" not in message
