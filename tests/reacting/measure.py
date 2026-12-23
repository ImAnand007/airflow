from __future__ import annotations

import random
from multiprocessing import Pool
from statistics import median, quantiles

from tests.reacting.test_turning import Light, turning
from tests.reacting.worlds import Gallery, Kind, hit_in

ROUNDS, TIMES = 20, 30
TURNS = 200
KINDS = {
    "still": Kind(), "still, looks of 30 ms": Kind(looks=(0.028, 0.032)),
    "still, looks of 60 ms": Kind(looks=(0.058, 0.062)), "small": Kind(size=20), "large": Kind(size=100),
    "shaded ground": Kind(is_shaded=True), "ring": Kind(is_ring=True), "3 rings by turns": Kind(rings=3),
    "5 rings by turns": Kind(rings=5), "5 rings by turns, large": Kind(rings=5, size=100),
    "8 others around": Kind(distractors=8), "fades in and out": Kind(fades_in=0.25, fades_out=0.25),
    "grows": Kind(grows_in=0.4), "answers after 150 ms": Kind(answers_after=0.15),
    "under the pointer": Kind(under_the_pointer=True), "one each 0.3 s": Kind(every=0.3, lives=0.6),
    "150 points a second": Kind(speed=150), "400 points a second": Kind(speed=400),
    "700 points a second": Kind(speed=700), "1 alike that stays": Kind(still_ones=1),
    "3 alike that stay": Kind(still_ones=3),
}


def told_of(name: str) -> str:
    """How the rounds of one kind of thing went, in a line."""
    worlds, clicked = [Gallery(KINDS[name], seed) for seed in range(ROUNDS)], 0
    for world in worlds:
        clicked += hit_in(world, TIMES).clicked

    delays = [delay * 1000 for world in worlds for delay in world.delays[1:]]        # the first one was there already
    hits, wrong = sum(world.hits for world in worlds), sum(world.wrong for world in worlds)

    return _line(name, clicked, hits, wrong, delays)


def told_of_a_color() -> str:
    """The same for one surface that turns a color after one to four seconds."""
    chance = random.Random(1)
    light = Light([chance.uniform(1.0, 4.0) for _ in range(TURNS)])
    clicked = sum(turning(light, 1).run().clicked for _ in range(TURNS))

    return _line("turns a color", clicked, light.good, light.bad, [delay * 1000 for delay in light.delays])


def _line(name: str, clicked: int, hits: int, wrong: int, delays: list[float]) -> str:
    return (f"{name:<26} {clicked:>4} clicked, {hits:>4} hits, {wrong:>4} wrong, "
            f"median {median(delays):4.0f} ms, p95 {quantiles(delays, n=20)[-1]:4.0f} ms")


if __name__ == "__main__":
    with Pool() as pool:
        for line in pool.imap(told_of, KINDS):
            print(line)
    print(told_of_a_color())
