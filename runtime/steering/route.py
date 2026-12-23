from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count

from .field import Walls
from .schema import Goal, Point, Turn, Way

MOST_NODES = 4000
LEAST_PITCH_IN_PIXELS = 3.0
COARSE_AND_FINE = (3.0, 1.0)         # widths between the lines it may turn on: far away, few are enough to go around walls
FAR_IN_WIDTHS = 20.0
BODY_SHARE = 0.3                     # of its width, to each side of its middle, that nothing may stand in
NEAR_IN_WIDTHS = 1.6                 # closer to something than this is a way to take only when there is no other
COST_OF_NEARNESS = 1.5
COST_OF_A_TURN_IN_WIDTHS = 2.0
COST_OF_A_TIGHT_TURN_IN_WIDTHS = 10.0      # with something right behind it, where a key that comes late is the end
COST_OF_NO_EXIT_IN_WIDTHS = 60.0
HIT_SHARE = 0.6                      # of where its body still touches the goal, to be sure that it does

Node = tuple[int, int, Way]


@dataclass(frozen=True)
class Body:
    width: float
    least_run: float                 # between two turns
    exit_run: float                  # that has to be free past the goal, for the next turn


@dataclass(frozen=True)
class Route:
    turns: tuple[Turn, ...]


def route_to(goal: Goal, begins: tuple[Point, Way], walls: Walls, body: Body) -> Route | None:
    """The turns that take a body from a place to a goal around what stands in the way, None when no way was found.

    Args:
        goal: What to get to.
        begins: Where the body can turn first, and which way it goes there.
        walls: What it must not touch.
        body: Its size, and how much it needs before a turn.
    """
    away = abs(goal.place[0] - begins[0][0]) + abs(goal.place[1] - begins[0][1])
    pitches = COARSE_AND_FINE if away > FAR_IN_WIDTHS * body.width else COARSE_AND_FINE[::-1]

    return next(filter(None, (_Search(goal, begins, walls, body, pitch).run() for pitch in pitches)), None)


class _Search:
    def __init__(self, goal: Goal, begins: tuple[Point, Way], walls: Walls, body: Body, pitch: float) -> None:
        (x, y), self.first_way = begins
        pitch = max(LEAST_PITCH_IN_PIXELS, pitch * body.width)
        self.goal, self.walls, self.body = goal, walls, body
        self.columns = _lines(x, goal.place[0], pitch, walls.width)
        self.rows = _lines(y, goal.place[1], pitch, walls.height)
        self.first: Node = bisect_left(self.columns, x), bisect_left(self.rows, y), self.first_way
        self.reach = max(1.0, BODY_SHARE * body.width)
        self.tolerance = tuple(HIT_SHARE * (body.width / 2 + half) if goal.is_drawn else body.width / 2
                               for half in goal.half_size)

    def run(self) -> Route | None:
        """Search from the start, the shortest way with the fewest turns first."""
        order, best, before = count(), {self.first: 0.0}, {}
        heap = [(self._left(self.first), next(order), 0.0, self.first, False)]
        for _ in range(MOST_NODES):
            if not heap:
                return None
            _, _, cost, node, is_over = heappop(heap)
            if is_over:
                return Route(self._turns(node, before))
            if cost > best[node]:
                continue
            if self._is_at_goal(self._place(node)):
                heappush(heap, (cost + self._exit_cost(node), next(order), cost, node, True))
                continue
            for after, price in self._moves(node):
                total = cost + price
                if total < best.get(after, float("inf")):
                    best[after], before[after] = total, node
                    heappush(heap, (total + self._left(after), next(order), total, after, False))

        return None

    def _moves(self, node: Node) -> list[tuple[Node, float]]:
        """Going on by one line, or turning to a side and going far enough to turn again."""
        _, _, (right, down) = node
        found = [self._go(node, (right, down), 0.0)]
        found += [self._go(node, way, self.body.least_run) for way in ((down, right), (-down, -right))]

        return [move for move in found if move is not None]

    def _go(self, node: Node, way: Way, least: float) -> tuple[Node, float] | None:
        lines, number = (self.columns, node[0]) if way[0] else (self.rows, node[1])
        step, first = way[0] + way[1], number
        begins = self._place(node)
        while 0 <= (number := number + step) < len(lines):
            after = (number, node[1], way) if way[0] else (node[0], number, way)
            distance = abs(lines[number] - lines[first])
            if distance >= least or self._is_at_goal(self._place(after)):
                break
        else:
            return None
        if self.walls.stand_between(begins, way, distance, self.reach):
            return None

        is_near = self.walls.stand_between(begins, way, distance, NEAR_IN_WIDTHS * self.body.width)

        return after, distance * (1 + COST_OF_NEARNESS * is_near) + self._turning_cost(node, way)

    def _turning_cost(self, node: Node, way: Way) -> float:
        if way == node[2]:
            return 0.0

        is_tight = self.walls.stand_between(self._place(node), node[2], self.body.exit_run, self.reach)

        return self.body.width * (COST_OF_A_TURN_IN_WIDTHS + is_tight * COST_OF_A_TIGHT_TURN_IN_WIDTHS)

    def _exit_cost(self, node: Node) -> float:
        is_closed = self.walls.stand_between(self._place(node), node[2], self.body.exit_run, self.reach)

        return COST_OF_NO_EXIT_IN_WIDTHS * self.body.width if is_closed else 0.0

    def _is_at_goal(self, place: Point) -> bool:
        return (abs(place[0] - self.goal.place[0]) <= self.tolerance[0]
                and abs(place[1] - self.goal.place[1]) <= self.tolerance[1])

    def _left(self, node: Node) -> float:
        (x, y), (right, down) = self._place(node), node[2]
        over = max(0.0, abs(self.goal.place[0] - x) - self.tolerance[0])
        under = max(0.0, abs(self.goal.place[1] - y) - self.tolerance[1])
        needs_a_turn = (over > 0 and not right) or (under > 0 and not down)

        return over + under + needs_a_turn * COST_OF_A_TURN_IN_WIDTHS * self.body.width

    def _place(self, node: Node) -> Point:
        return self.columns[node[0]], self.rows[node[1]]

    def _turns(self, node: Node, before: dict[Node, Node]) -> tuple[Turn, ...]:
        turns: list[Turn] = []
        while (previous := before.get(node)) is not None:
            if previous[2] != node[2]:
                turns.append(Turn(self._place(previous), node[2]))
            node = previous

        return tuple(reversed(turns))


def _lines(start: float, goal: float, pitch: float, length: int) -> list[float]:
    """The lines a body may turn on: those a width apart from the one of the goal, and the one it is on."""
    first = goal % pitch
    lines = {first + number * pitch for number in range(int((length - first) / pitch) + 1)}

    return sorted(lines | {start, goal})


def free_ahead(place: Point, way: Way, walls: Walls, body: Body) -> float:
    """How far a body can go on from a place before something stands in its way."""
    step, distance = max(LEAST_PITCH_IN_PIXELS, body.width), 0.0
    reach = max(1.0, BODY_SHARE * body.width)
    while not walls.stand_between(place, way, distance + step, reach):
        distance += step

    return distance
