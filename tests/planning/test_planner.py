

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


def test_the_prompt_carries_text_by_taking_it_before_leaving_and_pasting_into_a_named_target():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert "take it first, before you leave the place it is in" in text
    assert "go to the destination with open_app or open_url" in text
    assert 'paste #N or type #N "text"' in text
    assert "never a bare paste with no focus" in text
    assert "Check on the next screen what arrived" in text
    assert "a new document with key cmd+n" not in text


def test_the_prompt_says_here_means_the_origin_it_must_come_back_to():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert '"Here", "this" and "there" mean the place named in the origin line' in text
    assert "come back to the origin with open_app" in text
    assert "the destination is the origin" in text


def test_the_prompt_offers_save_for_a_path_and_calls_the_panel_off_limits():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert 'To save the document in front at a path use save "path"' in text
    assert "never drive its panel by hand" in text


def test_the_prompt_says_to_type_a_whole_value_in_one_line():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert 'type the whole value in one type #N "text" line' in text
    assert "not one press per character" in text


def test_the_prompt_says_to_act_on_an_open_dialog_first():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert "act on the dialog first" in text
    assert "a line aimed behind it is refused" in text


def test_the_prompt_says_enter_submits_only_a_single_line_field():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert "To submit a single-line search or form field" in text
    assert "press its submit control" in text


def test_the_prompt_copies_an_element_text_and_gets_a_link_address_from_its_own_menu():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert "copy #N copies an element's visible text, not a link's address" in text
    assert "get the address from the link's own menu" in text
    assert "press the item that copies the address" in text


def test_the_prompt_moves_something_by_drag_or_two_presses_and_never_repeats_the_pair():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert "To move something on a board or a canvas" in text
    assert "press it then the destination" in text
    assert "never repeat the pair a third time" in text


def test_the_prompt_picks_a_drawing_tool_before_a_stroke_on_a_canvas():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert "To draw or write on a canvas" in text
    assert "press the drawing tool the read or the picture shows" in text
    assert "a drag with no drawing tool chosen may only select, pan or move" in text


def test_the_prompt_returns_to_the_origin_as_the_next_line_once_it_has_what_it_came_for():
    from runtime.prompt import system_prompt

    text = system_prompt()

    assert "come back to the origin with open_app as the very next line once you have it" in text
    assert "opening nothing else first" in text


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
