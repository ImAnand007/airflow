from benchmark.selector_tables import reply_shape
from benchmark.selector_time import count_tokens_by_part, shared_share
from benchmark.shortlist_recall import gold_targets


class CharacterSelector:
    _static_ids = [0] * 5

    def _encode(self, text: str) -> list[int]:
        return [ord(character) for character in text]


def test_shared_share_is_the_common_prefix_over_the_current_length():
    assert shared_share([1, 2, 3, 4], [1, 2, 9, 4]) == 0.5


def test_shared_share_of_identical_parts_is_one():
    assert shared_share([1, 2, 3], [1, 2, 3]) == 1.0


def test_a_single_element_reply_is_told_apart_from_wait_and_typed_text():
    assert reply_shape("wait") == "wait"
    assert reply_shape("press #12\ndone") == "verb #N, then done"
    assert reply_shape('type #3 "hola"\ndone') == "other"


def test_gold_targets_are_every_element_the_expected_reply_names():
    assert gold_targets("press #3\npress #14\ndone") == {3, 14}
    assert gold_targets("wait") == set()


def test_the_prompt_parts_add_up_to_the_whole_suffix():
    suffix = 'Elements:\n#1 button "Ok"\n\nDone: -\nLanguage: en\nCommand: press ok<|im_end|>\n'

    parts = count_tokens_by_part(CharacterSelector(), suffix)

    assert parts["instructions"] == 5
    assert parts["screen list"] == len('Elements:\n#1 button "Ok"')
    assert parts["words"] == len("Command: press ok")
    assert sum(parts.values()) - parts["instructions"] == len(suffix)
