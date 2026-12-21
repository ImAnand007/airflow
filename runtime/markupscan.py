from __future__ import annotations

from copy import copy

from .markup import (
    ESCAPE_KEYWORDS,
    TAG_NEXT,
    WRAPPER_CANDIDATE_LIMIT,
    WRAPPER_LEADING,
    WRAPPER_START,
)


class _LineScanner:
    def __init__(self) -> None:
        self.is_markup = False
        self._pending_angle = ""
        self._escape_state = 0
        self._escape_buffer = ""
        self._prefix_state = "whitespace"
        self._can_be_bullet = True
        self._is_json_bracket = False
        self._is_lone_angle = False
        self._wrapper_state = "content_leading"
        self._is_wrapper_leading = False
        self._wrapper_candidate = ""

    def consume(self, character: str) -> None:
        if self.is_markup:
            return
        if self._consume_tag(character):
            return
        if self._consume_escape(character):
            return
        self._consume_prefix(character)

    def has_pending_markup(self) -> bool:
        if self._is_json_bracket or self._is_lone_angle:
            return True
        if self._wrapper_state != "candidate":
            return False
        return WRAPPER_START.match(self._wrapper_text()) is not None

    def _consume_tag(self, character: str) -> bool:
        previous = self._pending_angle
        self._pending_angle = character if character in "<＜" else ""
        if previous and character in TAG_NEXT:
            self.is_markup = True
            return True
        return False

    def _consume_escape(self, character: str) -> bool:
        if self._escape_state == 0:
            if character == "&":
                self._escape_state = 1
            return False
        if self._escape_state == 1:
            return self._consume_escape_start(character)
        if self._escape_state == 2:
            return self._consume_escape_keyword(character)
        return self._consume_escape_semicolon(character)

    def _consume_escape_start(self, character: str) -> bool:
        if character.isspace() or character == "&":
            return False
        self._escape_buffer = character.lower()
        if any(keyword.startswith(self._escape_buffer) for keyword in ESCAPE_KEYWORDS):
            self._escape_state = 2
            return False
        self._escape_state = 0
        return False

    def _consume_escape_keyword(self, character: str) -> bool:
        if character == "&":
            self._escape_state = 1
            self._escape_buffer = ""
            return False
        candidate = self._escape_buffer + character.lower()
        if candidate in ESCAPE_KEYWORDS:
            self._escape_state = 3
            self._escape_buffer = ""
            return False
        if any(keyword.startswith(candidate) for keyword in ESCAPE_KEYWORDS):
            self._escape_buffer = candidate
            return False
        self._escape_state = 0
        self._escape_buffer = ""
        return False

    def _consume_escape_semicolon(self, character: str) -> bool:
        if character.isspace():
            return False
        if character == ";":
            self.is_markup = True
            return True
        self._escape_state = 1 if character == "&" else 0
        return False

    def _consume_prefix(self, character: str) -> None:
        state = self._prefix_state
        if state == "whitespace":
            self._consume_prefix_whitespace(character)
        elif state == "marker":
            self._consume_prefix_marker(character)
        elif state == "digits":
            self._consume_prefix_digits(character)
        elif state == "separator":
            self._consume_prefix_separator(character)
        else:
            self._consume_content(character)

    def _consume_prefix_whitespace(self, character: str) -> None:
        if character.isspace():
            return
        if not self._can_be_bullet:
            self._start_content(character)
            return
        if character in "-*+":
            self._prefix_state = "marker"
            return
        if character.isdigit():
            self._prefix_state = "digits"
            return
        self._start_content(character)

    def _consume_prefix_marker(self, character: str) -> None:
        if not character.isspace():
            self._wrapper_state = "failed"
            self._prefix_state = "content"
            return
        self._can_be_bullet = False
        self._prefix_state = "whitespace"

    def _consume_prefix_digits(self, character: str) -> None:
        if character.isdigit():
            return
        if character in ".)":
            self._prefix_state = "separator"
            return
        self._wrapper_state = "failed"
        self._prefix_state = "content"

    def _consume_prefix_separator(self, character: str) -> None:
        if not character.isspace():
            self._wrapper_state = "failed"
            self._prefix_state = "content"
            return
        self._can_be_bullet = False
        self._prefix_state = "whitespace"

    def _start_content(self, character: str) -> None:
        self._prefix_state = "content"
        if character == "{":
            self.is_markup = True
            return
        if character == "[":
            self._is_json_bracket = True
        if character in "<＜":
            self._is_lone_angle = True
        self._consume_wrapper_character(character)

    def _consume_content(self, character: str) -> None:
        self._consume_json_bracket(character)
        if self._is_lone_angle and not character.isspace():
            self._is_lone_angle = False
        self._consume_wrapper_character(character)

    def _consume_json_bracket(self, character: str) -> None:
        if not self._is_json_bracket:
            return
        if character.isspace():
            return
        if character in "{[\"'<":
            self.is_markup = True
            return
        self._is_json_bracket = False

    def _consume_wrapper_character(self, character: str) -> None:
        if self._wrapper_state == "failed":
            return
        if self._wrapper_state == "content_leading":
            if character.isspace() or character in WRAPPER_LEADING:
                self._is_wrapper_leading = True
                return
            self._wrapper_state = "candidate"
            self._wrapper_candidate = ""
        if self._is_function_spacing(character):
            return
        self._wrapper_candidate += character
        self._evaluate_wrapper_candidate()

    def _is_function_spacing(self, character: str) -> bool:
        candidate = self._wrapper_candidate
        if not character.isspace() or not candidate.lower().startswith("function"):
            return False
        if candidate.lower() == "function":
            self._wrapper_candidate = candidate + " "
            return True
        return candidate[8:].isspace()

    def _evaluate_wrapper_candidate(self) -> None:
        text = self._wrapper_text()
        match = WRAPPER_START.match(text)
        if match is not None and match.end() < len(text):
            self.is_markup = True
            return
        if len(self._wrapper_candidate) > WRAPPER_CANDIDATE_LIMIT:
            self._wrapper_state = "failed"

    def _wrapper_text(self) -> str:
        prefix = "/" if self._is_wrapper_leading else ""
        return prefix + self._wrapper_candidate


class MarkupScanner:
    def __init__(self) -> None:
        self._state = _LineScanner()
        self._is_quoted = False
        self._is_escaped = False
        self._quoted_state: _LineScanner | None = None

    def feed(self, delta: str, start: int, end: int) -> None:
        """Scan one piece of the current line for markup outside quoted text."""
        if self._state.is_markup:
            return
        for index in range(start, end):
            self._consume(delta[index])
            if self._state.is_markup:
                return

    def finish_line(self) -> bool:
        """Finish the current line and report whether it carries markup."""
        state = self._quoted_state if self._is_quoted else self._state
        is_markup = state is not None and (state.is_markup or state.has_pending_markup())
        self._state = _LineScanner()
        self._is_quoted = False
        self._is_escaped = False
        self._quoted_state = None
        return is_markup

    def _consume(self, character: str) -> None:
        if self._is_quoted:
            self._consume_quoted(character)
            return
        if character == '"':
            self._open_quote()
            return
        self._state.consume(character)

    def _open_quote(self) -> None:
        quoted = copy(self._state)
        quoted.consume('"')
        self._quoted_state = quoted
        self._is_quoted = True
        self._is_escaped = False

    def _consume_quoted(self, character: str) -> None:
        if self._quoted_state is not None:
            self._quoted_state.consume(character)
        if self._is_escaped:
            self._is_escaped = False
            return
        if character == "\\":
            self._is_escaped = True
            return
        if character == '"':
            self._is_quoted = False
            self._quoted_state = None
