import subprocess
from types import SimpleNamespace

from benchmark.browserwindow import BrowserWindow


class Scripted:
    """Answers each AppleScript the window asks, in order, and remembers them."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, argv, capture_output=True, text=True, timeout=None):
        self.asked.append(" | ".join(argv[2::2]))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        code, out = answer
        return SimpleNamespace(returncode=code, stdout=out, stderr="")


def test_a_window_is_made_in_the_browser_and_its_id_kept():
    run = Scripted((0, "4217\n"))
    window = BrowserWindow("com.google.Chrome", "chromium", run=run)
    assert window.open() and window.window_id == 4217
    assert run.asked == ['tell application id "com.google.Chrome" | make new window | return id of front window | end tell']


def test_safari_makes_a_document():
    run = Scripted((0, "88"))
    assert BrowserWindow("com.apple.Safari", "safari", run=run).open()
    assert "make new document" in run.asked[0]


def test_a_browser_that_cannot_be_scripted_gets_no_window():
    assert not BrowserWindow("org.mozilla.firefox", "gecko", run=Scripted()).open()
    assert not BrowserWindow("com.google.Chrome", "chromium", run=Scripted((1, ""))).open()
    assert not BrowserWindow("com.google.Chrome", "chromium", run=Scripted((0, "missing value"))).open()
    assert not BrowserWindow("com.google.Chrome", "chromium", run=Scripted(subprocess.TimeoutExpired("osascript", 6))).open()


def test_ensure_brings_the_window_to_the_front_when_it_is_still_there():
    run = Scripted((0, "7"), (0, "true"), (0, ""))
    window = BrowserWindow("com.google.Chrome", "chromium", run=run)
    window.open()
    assert window.ensure()
    # Chrome answers false to `(id of every window) contains 7` for a window that is there: that
    # question once left 193 windows open in an afternoon. This one it answers truly.
    assert "return exists (first window whose id is 7)" in run.asked[1] and "contains" not in run.asked[1]
    assert "set index of (first window whose id is 7) to 1 | activate" in run.asked[2]


def test_a_window_a_task_closed_is_made_again():
    run = Scripted((0, "7"), (0, "false"), (0, "9"), (0, ""))
    window = BrowserWindow("com.google.Chrome", "chromium", run=run)
    window.open()
    assert window.ensure() and window.window_id == 9


def test_only_the_benchmarks_own_window_is_closed():
    run = Scripted((0, "7"), (0, ""))
    window = BrowserWindow("com.google.Chrome", "chromium", run=run)
    window.open()
    window.close()
    assert run.asked[-1] == ('tell application id "com.google.Chrome" | if exists (first window whose id is 7) '
                             'then close (first window whose id is 7) | end tell')
    assert window.window_id is None and window.made == []


def test_every_window_the_run_made_is_closed_at_the_end():
    run = Scripted((0, "7"), (0, "false"), (0, "9"), (0, ""), (0, ""), (0, ""))
    window = BrowserWindow("com.google.Chrome", "chromium", run=run)
    window.open()
    window.ensure()                                # the first one is not found: a second is made
    window.close()
    assert [a.split("then close (first window whose id is ")[1][0] for a in run.asked[-2:]] == ["7", "9"]


def test_a_run_never_makes_more_windows_than_it_can_need():
    from benchmark.browserwindow import MAX_WINDOWS
    answers = [(0, "100")]
    for n in range(1, MAX_WINDOWS):
        answers += [(0, "false"), (0, str(100 + n)), (0, "")]          # not found, made, brought forward
    run = Scripted(*answers, (0, "false"))
    window = BrowserWindow("com.google.Chrome", "chromium", run=run)
    window.open()
    for _ in range(MAX_WINDOWS - 1):
        assert window.ensure()
    assert not window.ensure() and len(window.made) == MAX_WINDOWS     # the next one is refused


def test_closing_twice_or_before_opening_asks_nothing():
    run = Scripted()
    window = BrowserWindow("com.google.Chrome", "chromium", run=run)
    window.close()
    assert run.asked == []
