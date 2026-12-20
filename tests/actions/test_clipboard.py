from runtime import clipboard


class FakePasteboard:
    def __init__(self, text: object = "", accepts: bool = True, boom: bool = False) -> None:
        self.text, self.accepts, self.boom = text, accepts, boom
        self.cleared = 0

    def stringForType_(self, kind: str) -> object:
        assert kind == clipboard.TEXT_TYPE
        if self.boom:
            raise RuntimeError("no pasteboard")          # what AppKit raises without a session
        return self.text

    def clearContents(self) -> None:
        self.cleared += 1
        self.text = ""

    def setString_forType_(self, text: str, kind: str) -> bool:
        assert kind == clipboard.TEXT_TYPE
        if self.boom or not self.accepts:
            return False
        self.text = text
        return True


def test_the_clipboard_reads_and_writes_text() -> None:
    board = FakePasteboard("antes")
    assert clipboard.get(board) == "antes"
    assert clipboard.set("hola che", board) is True
    assert clipboard.get(board) == "hola che"
    assert board.cleared == 1


def test_the_clipboard_never_raises() -> None:
    assert clipboard.get(FakePasteboard(boom=True)) == ""
    assert clipboard.set("x", FakePasteboard(boom=True)) is False
    assert clipboard.set("x", FakePasteboard(accepts=False)) is False
    assert clipboard.get(FakePasteboard(None)) == ""
    assert clipboard.get(FakePasteboard(0)) == ""        # a number is not text


def test_importing_the_clipboard_does_not_load_appkit() -> None:
    import runtime.clipboard as module
    assert not hasattr(module, "AppKit")                 # the framework is imported inside the calls
