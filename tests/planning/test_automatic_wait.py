from PIL import Image, ImageDraw

from runtime import look
from runtime.axtree import Snapshot
from runtime.longtask import AutomaticTurns, Budget
from runtime.pictureencoding import encode_jpeg_data_url
from runtime.session import FrontContext
from tests.planning.test_pointfresh_lines import board as canvas
from tests.support.longtask_fakes import BoardSession, Planner, Quiet
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels, picture_request


class WaitingBoard(BoardSession):
    def _budget(self, rounds: int) -> Budget:
        return Budget(rounds, self.max_pictures, limits={"wait_ceiling_s": 4.0})


class StopAfterSlices(Quiet):
    def __init__(self, session: WaitingBoard, count: int) -> None:
        super().__init__()
        self.session = session
        self.count = count

    def pump(self, seconds: float) -> None:
        super().pump(seconds)
        if sum(self.pumped) >= self.count * 0.25:
            self.session.ex.stop.set()


def test_an_automatic_task_without_a_long_directive_waits_short_and_asks_again() -> None:
    planner = Planner(["wait", "wait", "wait"])
    session = WaitingBoard(planner)
    session.reader = StopAfterSlices(session, 5)

    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(16))

    assert report.stopped
    assert len(planner.turns) == 2
    assert session.reader.pumped == [0.25] * 5


def test_an_automatic_private_wait_polls_without_capturing_the_window() -> None:
    class PrivateBoard(WaitingBoard):
        seeing = True

        def _is_private_page(self, url: str | None, bundle_id: str | None) -> bool:
            return True

        def _take_picture(self, snapshot: Snapshot) -> look.Picture:
            raise AssertionError("A private window must not be captured")

    planner = Planner(["wait", "wait", "wait"])
    session = PrivateBoard(planner)
    session.reader = StopAfterSlices(session, 5)

    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(16))

    assert report.stopped
    assert len(planner.turns) == 2


class PixelBoard(WaitingBoard):
    seeing = True

    def _take_picture(self, snapshot: Snapshot) -> look.Picture:
        image = Image.new("RGB", (160, 100), "white")
        if sum(self.reader.pumped) >= 0.75:
            ImageDraw.Draw(image).rectangle((80, 48, 83, 51), fill="black")
        return look.Picture(encode_jpeg_data_url(image), 1, 160, 100, 0.0)


def test_a_pixel_only_change_ends_a_wait_and_revises_the_planner_history() -> None:
    planner = Planner(["long\nwait", "press #1"])
    session = PixelBoard(planner)
    session.reader = StopAfterSlices(session, 5)

    session.handle("play a game", "en", max_rounds=AutomaticTurns(16))

    assert len(planner.turns) >= 2
    assert sum(session.reader.pumped[:3]) == 0.75
    assert "nothing new yet" not in " ".join(planner.turns[1]["history"])
    assert "changed" in " ".join(planner.turns[1]["history"]).lower()
    assert planner.turns[1]["picture"] is not None


def test_picture_rechecks_do_not_spend_the_next_planner_picture() -> None:
    class CanvasBoard(WaitingBoard):
        max_pictures = 2

        def _budget(self, rounds: int) -> Budget:
            return Budget(rounds, self.max_pictures, limits={"wait_ceiling_s": 8.0})

        def _read_front(self, heard: object) -> Snapshot:
            return canvas(1)

        def _front_context(self, bundle_id: str | None, cloud: bool) -> FrontContext:
            return FrontContext(BOARD.url, False)

    class MovingReader(PictureReader):
        def __init__(self, pixels: WindowPixels) -> None:
            super().__init__(canvas(1))
            self.pixels = pixels
            self.waited = 0.0

        def pump(self, seconds: float) -> None:
            self.waited += seconds
            if self.waited >= 5.0:
                self.pixels.image.paste("black", (280, 180, 320, 220))
            if self.waited >= 6.0:
                session.ex.stop.set()

    pixels = WindowPixels(7, Image.new("RGB", (600, 400), "white"), [100.0, 100.0, 600.0, 400.0])
    planner = Planner(["long\nwait", "answer \"moved\"\ndone"])
    session = CanvasBoard(planner)
    session.reader = MovingReader(pixels)
    session.picture_request = picture_request(session.reader, pixels, lambda: True)

    session.handle("play a game", "en", max_rounds=AutomaticTurns(2))

    assert len(planner.turns) == 2
    assert planner.turns[1]["picture"] is not None
    assert "nothing new yet" not in " ".join(planner.turns[1]["history"])
    assert pixels.grabs > 2
    assert session.reader.waited == 5.0
