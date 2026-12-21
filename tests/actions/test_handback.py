from types import SimpleNamespace

from runtime import handback

USER, TARGET = 51, 41


class Pointer:
    def __init__(self, position=(300.0, 200.0), idle_in_seconds=60.0):
        self.position, self.idle_in_seconds, self.moves = position, idle_in_seconds, []

    def pointer_position(self):
        return self.position

    def pointer_idle_seconds(self):
        return self.idle_in_seconds

    def move_pointer(self, x, y):
        self.moves.append((x, y))
        self.position = (x, y)


class Front:
    """The app the system has in front, which an AXFrontmost request changes at once."""

    def __init__(self, pid):
        self.pid, self.requests = pid, []
        self.ax = SimpleNamespace(app_element=lambda pid: pid, set_attr=self.set_attr)

    def set_attr(self, element, name, value):
        self.requests.append(element)
        self.pid = element
        return 0

    def actual_front(self):
        return {"pid": self.pid} if self.pid else None

    def pump(self, seconds):
        return None


def test_nothing_is_remembered_when_the_target_is_already_in_front_or_the_front_is_unknown():
    assert handback.remember(Front(TARGET), TARGET, Pointer()) is None
    assert handback.remember(Front(0), TARGET, Pointer()) is None


def test_the_users_app_and_pointer_are_given_back():
    reader, pointer = Front(USER), Pointer()
    taken = handback.remember(reader, TARGET, pointer)
    reader.pid, pointer.position = TARGET, (10.0, 10.0)

    handback.give_back(reader, taken, pointer)

    assert reader.pid == USER and reader.requests == [USER] and pointer.moves == [(300.0, 200.0)]


def test_a_user_already_back_in_their_app_gets_only_the_pointer_back():
    reader, pointer = Front(USER), Pointer()
    taken = handback.remember(reader, TARGET, pointer)
    pointer.position = (10.0, 10.0)

    handback.give_back(reader, taken, pointer)

    assert reader.requests == [] and pointer.moves == [(300.0, 200.0)]


def test_nothing_is_touched_when_the_front_is_unknown_after_the_action():
    reader, pointer = Front(USER), Pointer()
    taken = handback.remember(reader, TARGET, pointer)
    reader.pid, pointer.position = 0, (10.0, 10.0)

    handback.give_back(reader, taken, pointer)

    assert reader.requests == [] and pointer.moves == []


def test_a_pointer_that_did_not_move_is_not_moved():
    reader, pointer = Front(USER), Pointer()
    taken = handback.remember(reader, TARGET, pointer)
    reader.pid = TARGET

    handback.give_back(reader, taken, pointer)

    assert reader.pid == USER and pointer.moves == []


def test_the_front_stays_with_the_target_when_the_users_hand_took_over_there():
    reader, pointer = Front(USER), Pointer()
    taken = handback.remember(reader, TARGET, pointer)
    reader.pid, pointer.position, pointer.idle_in_seconds = TARGET, (10.0, 10.0), 0.0

    handback.give_back(reader, taken, pointer)

    assert reader.pid == TARGET and reader.requests == [] and pointer.moves == []


def test_a_hand_takeover_is_checked_on_the_injected_clock():
    now = [20.0]

    def clock() -> float:
        return now[0]

    reader, pointer = Front(USER), Pointer()
    taken = handback.remember(reader, TARGET, pointer, clock=clock)
    reader.pid, pointer.idle_in_seconds = TARGET, 0.1
    now[0] += 0.2

    assert handback.hand_moved_since(taken, pointer, clock=clock)
    handback.give_back(reader, taken, pointer, clock=clock)

    assert reader.pid == TARGET and reader.requests == [] and pointer.moves == []
