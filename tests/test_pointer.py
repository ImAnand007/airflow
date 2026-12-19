import threading

from runtime.pointer import PointerRecorder, PointerSample, PointerTrail


class Hand:
    def __init__(self, position=(10.0, 20.0)):
        self.where = position
        self.read = threading.Event()
        self.calls = 0

    def position(self):
        self.calls += 1
        self.read.set()
        return self.where


def test_the_trail_lets_go_of_positions_older_than_its_length():
    trail = PointerTrail(length_in_seconds=1.0)

    for seconds in (0.0, 0.5, 1.2, 1.6):
        trail.add(PointerSample(seconds, 0.0, 0.0))

    assert [sample.time_in_seconds for sample in trail.between(0.0, 2.0)] == [1.2, 1.6]


def test_a_span_starts_with_where_the_pointer_was_when_it_began():
    trail = PointerTrail()
    for seconds, x in ((0.0, 1.0), (0.5, 2.0), (1.0, 3.0), (1.5, 4.0)):
        trail.add(PointerSample(seconds, x, 0.0))

    inside = trail.between(0.7, 1.2)

    assert [sample.x for sample in inside] == [2.0, 3.0]


def test_a_reading_goes_into_the_trail_at_the_recorders_clock():
    recorder = PointerRecorder(Hand((5.0, 6.0)), clock=lambda: 3.5)

    recorder.record()

    assert recorder.trail.between(0.0, 10.0) == [PointerSample(3.5, 5.0, 6.0)]


def test_a_pointer_that_cannot_be_read_adds_nothing():
    recorder = PointerRecorder(Hand(None), clock=lambda: 1.0)

    recorder.record()

    assert len(recorder.trail) == 0


def test_the_recorder_reads_the_pointer_only_between_start_and_stop_and_keeps_nothing_after():
    hand = Hand()
    recorder = PointerRecorder(hand, interval_in_seconds=60.0)

    recorder.start()
    reader = recorder._thread
    assert hand.read.wait()
    recorder.stop()

    assert hand.calls == 1
    assert not reader.is_alive()
    assert len(recorder.trail) == 0


def test_starting_twice_keeps_one_reader_and_stopping_without_a_start_is_harmless():
    hand = Hand()
    recorder = PointerRecorder(hand, interval_in_seconds=60.0)
    recorder.stop()
    assert hand.calls == 0

    recorder.start()
    first = recorder._thread
    recorder.start()

    assert recorder._thread is first
    recorder.stop()
    assert not first.is_alive()


def test_waiting_for_a_moment_already_read_returns_at_once(monkeypatch):
    slept = []
    monkeypatch.setattr("runtime.pointer.time.sleep", slept.append)
    recorder = PointerRecorder(Hand(), clock=lambda: 5.0)

    recorder.wait_until(4.0)

    assert slept == []


class RestedHand(Hand):
    def __init__(self, idle, position=(10.0, 20.0)):
        super().__init__(position)
        self.idle = idle

    def idle_in_seconds(self):
        return self.idle


def started(hand) -> PointerRecorder:
    recorder = PointerRecorder(hand, clock=lambda: 1.0, interval_in_seconds=60.0)
    recorder.start()
    assert hand.read.wait()
    return recorder


def test_a_pointer_left_where_it_was_long_before_the_sentence_points_at_nothing():
    recorder = started(RestedHand(idle=60.0))

    assert not recorder.is_pointing()
    recorder.stop()


def test_a_pointer_at_rest_that_moves_while_the_sentence_is_said_points():
    hand = RestedHand(idle=60.0)
    recorder = started(hand)

    hand.where = (300.0, 20.0)
    recorder.record()

    assert recorder.is_pointing()
    recorder.stop()


def test_a_pointer_moved_shortly_before_the_sentence_points_without_moving_again():
    recorder = started(RestedHand(idle=2.0))

    assert recorder.is_pointing()
    recorder.stop()


def test_a_pointer_at_rest_that_moves_only_after_a_moment_does_not_point_up_to_it():
    hand = RestedHand(idle=60.0)
    recorder = started(hand)
    hand.where = (300.0, 20.0)
    recorder.trail.add(PointerSample(5.0, *hand.where))

    assert not recorder.is_pointing(until_in_seconds=3.0)
    assert recorder.is_pointing(until_in_seconds=5.0)
    recorder.stop()
