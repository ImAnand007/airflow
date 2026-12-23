from dataclasses import replace

from runtime import surface
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.look import Picture, PictureRequest
from runtime.pointfresh import PointLine, is_same_frame, is_same_surface, revive_point_line
from tests.planning.test_gestureflow import CanvasSession
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels, picture_request
from tests.vision.test_look import pixels_for

FRAME = [100.0, 100.0, 600.0, 400.0]
CHANGED_AT = (300, 300, 480, 480)


def board(identifier: int, handle: str = "c", frame: list[float] | None = None) -> Snapshot:
    canvas = Element(identifier, "AXImage", "canvas", surface.surface_label(frame or FRAME),
                     frame=list(frame or FRAME), handle=handle, in_web=True)

    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}, window="Board",
                    binding=BOARD, elements=[canvas])


def picture_of(snapshot: Snapshot, pixels: WindowPixels) -> Picture:
    picture = picture_request(PictureReader(snapshot), pixels, lambda: True).take(snapshot)
    assert picture is not None

    return picture


def request_for(snapshot: Snapshot, pixels: WindowPixels, consent: bool = True) -> PictureRequest:
    return picture_request(PictureReader(snapshot), pixels, lambda: consent)


def revived(planned: Snapshot, fresh: Snapshot, pixels: WindowPixels, line: str = "drag #1 80 80 400 300",
            consent: bool = True, picture: Picture | None = None) -> Action | None:
    shown = picture if picture is not None else picture_of(planned, pixels)
    return revive_point_line(PointLine(parse_line(line), planned, fresh, shown, request_for(fresh, pixels, consent)))


def test_a_point_line_is_kept_and_remapped_when_the_same_surface_did_not_change() -> None:
    planned, fresh, pixels = board(263), board(264), pixels_for(board(263))

    kept = revived(planned, fresh, pixels, line="drag #263 80 80 400 300")

    assert kept is not None and kept.target == 264 and kept.line() == "drag #264 80 80 400 300"


def page(count: int) -> Snapshot:
    links = [Element(number, "AXLink", "link", f"link {number}", frame=[120.0, 100.0 + 30 * number, 80.0, 20.0],
                     handle=f"l{number}", in_web=True) for number in range(1, count + 1)]

    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}, window="Board",
                    binding=BOARD, elements=links)


def test_a_point_line_on_a_whole_window_picture_is_kept_when_the_window_did_not_change() -> None:
    planned, fresh = page(3), page(4)
    pixels = pixels_for(planned)
    picture = picture_of(planned, pixels)
    assert picture.element_id == 4 and planned.get(4).role == "AXWindow"

    kept = revived(planned, fresh, pixels, line="drag #4 80 80 400 300", picture=picture)

    assert kept is not None and kept.target == 5 and kept.line() == "drag #5 80 80 400 300"


def test_a_line_that_waits_for_its_place_to_change_starts_with_no_picture_of_it() -> None:
    planned, fresh, pixels = board(1), board(2), pixels_for(board(1))
    picture = picture_of(planned, pixels)
    pixels.image.paste("black", CHANGED_AT)
    taken = pixels.grabs

    kept = revived(planned, fresh, pixels, line="hit #1 300 200 green", picture=picture)

    assert kept is not None and kept.line() == "hit #2 300 200 green" and pixels.grabs == taken


def test_a_line_that_waits_for_a_change_is_kept_on_a_whole_window_too() -> None:
    planned, fresh = page(3), page(4)
    pixels = pixels_for(planned)
    picture = picture_of(planned, pixels)
    pixels.image.paste("black", CHANGED_AT)

    kept = revived(planned, fresh, pixels, line="hit #4 300 200 green", picture=picture)

    assert kept is not None and kept.target == 5


def test_a_point_line_on_a_whole_window_picture_is_stale_when_the_window_changed() -> None:
    planned, fresh = page(3), page(4)
    pixels = pixels_for(planned)
    picture = picture_of(planned, pixels)
    pixels.image.paste("black", CHANGED_AT)

    assert revived(planned, fresh, pixels, line="drag #4 80 80 400 300", picture=picture) is None


def test_a_point_line_on_a_whole_window_picture_is_stale_without_a_fresh_capture() -> None:
    planned, fresh = page(3), page(3)
    pixels = pixels_for(planned)
    picture = picture_of(planned, pixels)

    assert revived(planned, fresh, pixels, line="drag #4 80 80 400 300", picture=picture, consent=False) is None


def test_a_point_line_is_stale_when_the_surface_moved() -> None:
    planned, pixels = board(1), pixels_for(board(1))
    moved = board(1, frame=[150.0, 100.0, 600.0, 400.0])

    assert revived(planned, moved, pixels) is None


def test_a_point_line_is_stale_when_the_pixels_changed() -> None:
    planned, fresh, pixels = board(1), board(1), pixels_for(board(1))
    picture = picture_of(planned, pixels)
    pixels.image.paste("black", CHANGED_AT)

    assert revived(planned, fresh, pixels, picture=picture) is None


def test_a_point_line_is_stale_when_the_window_is_not_the_same() -> None:
    planned, pixels = board(1), pixels_for(board(1))
    elsewhere = board(1)
    elsewhere.app = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 8}

    assert revived(planned, elsewhere, pixels) is None


def test_a_point_line_is_stale_when_the_picture_shows_another_element() -> None:
    planned, fresh, pixels = board(1), board(1), pixels_for(board(1))
    picture = replace(picture_of(planned, pixels), element_id=99)

    assert revived(planned, fresh, pixels, picture=picture) is None


def test_a_line_that_is_not_a_point_is_left_to_the_ordinary_check() -> None:
    planned, fresh, pixels = board(1), board(1), pixels_for(board(1))

    assert revived(planned, fresh, pixels, line="press #1") is None
    assert revived(planned, fresh, pixels, line="key enter") is None


def test_a_point_line_is_kept_without_a_capture_when_the_screen_signature_is_the_same() -> None:
    planned, fresh, pixels = board(1), board(1), pixels_for(board(1))

    assert revived(planned, fresh, pixels, consent=False) is not None


def test_a_point_line_is_stale_without_a_capture_when_the_screen_signature_changed() -> None:
    planned, pixels = board(1), pixels_for(board(1))
    fresh = board(1)
    fresh.texts = ["something else"]

    assert revived(planned, fresh, pixels, consent=False) is None


def test_a_frame_that_moved_within_the_tolerance_is_the_same_surface() -> None:
    assert is_same_frame(FRAME, [100.5, 100.0, 600.0, 400.0])
    assert not is_same_frame(FRAME, [103.0, 100.0, 600.0, 400.0])
    assert not is_same_frame(None, FRAME)


def test_a_surface_is_the_same_by_its_live_element_or_its_place() -> None:
    before = board(1).elements[0]

    assert is_same_surface(before, board(2).elements[0])
    assert not is_same_surface(before, board(2, handle="other").elements[0])
    assert not is_same_surface(before, board(2, frame=[150.0, 100.0, 600.0, 400.0]).elements[0])


def test_a_point_line_after_a_type_runs_when_its_surface_did_not_change() -> None:
    session = CanvasSession('type "x"\ndrag #1 80 80 400 300', "none")

    report = session.handle("Orion", "en")

    assert session.ex.lines == ['type "x"', "drag #1 80 80 400 300"]
    assert report.stale_kept == 1 and report.stale_dropped == 0


def test_a_point_line_after_a_type_is_stale_when_its_surface_changed_and_nothing_says_what_is_there() -> None:
    session = CanvasSession('type "x"\ndrag #1 80 80 400 300', "away")

    report = session.handle("Orion", "en")

    assert session.ex.lines == ['type "x"']
    assert report.stale_dropped == 1


def test_a_point_line_on_a_whole_window_picture_is_kept_when_only_a_far_place_changed() -> None:
    planned, fresh = page(3), page(4)
    pixels = pixels_for(planned)
    picture = picture_of(planned, pixels)
    pixels.image.paste("black", CHANGED_AT)

    assert revived(planned, fresh, pixels, line="press #4 400 300", picture=picture) is not None
    assert revived(planned, fresh, pixels, line="press #4 200 200", picture=picture) is None
