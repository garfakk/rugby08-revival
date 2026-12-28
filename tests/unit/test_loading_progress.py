"""The loading ring follows the time left (app/loading_progress.py)."""
import os

import pytest

from app import loading_progress as lp

HERE = os.path.dirname(os.path.abspath(__file__))
PREP = [s for s in lp.DEFAULT_SECONDS if s != lp.GAME]


def run(times, real, counter=True, hidden=0.0, dt=0.033):
    """Simulate a load whose steps take `real` seconds; [(t, shown)]."""
    m = lp.LoadingProgress(times)
    m.start(0.0)
    t, trace, shown = 0.0, [], hidden <= 0
    for name in PREP + [lp.GAME]:
        m.step(name, t)
        end = t + real[name]
        begun = t
        while t < end:
            t += dt
            if name == lp.GAME and counter:
                m.counter(max(0.0, (t - begun) / real[name] - 0.2) / 0.8, t)
            if not shown and t >= hidden:
                m.restart_ring(t)
                shown = True
            m.tick(t)
            if shown:
                trace.append((t, m.shown))
    m.finished(t)
    return m, trace


def longest_stop(trace):
    """Seconds the written percentage stays the same, at most."""
    worst, since, last = 0.0, trace[0][0], int(trace[0][1] * 100)
    for t, v in trace:
        if int(v * 100) != last:
            worst, since, last = max(worst, t - since), t, int(v * 100)
    return max(worst, trace[-1][0] - since)


SLOW = dict(lp.DEFAULT_SECONDS, **{"Building graphics files": 18.0, "Writing roster and player faces": 9.0,
                                   "Copying static files": 3.0, lp.GAME: 40.0})


@pytest.mark.parametrize("real, times, stop", [
    (lp.DEFAULT_SECONDS, {}, 0.7),
    (SLOW, {}, 2.5),                    # a slow computer's first load
    (SLOW, SLOW, 1.6),                  # its next ones
], ids=["usual", "slow-first", "slow-known"])
@pytest.mark.parametrize("counter", [True, False])
def test_it_never_goes_back_nor_stops(real, times, stop, counter):
    _, trace = run(times, real, counter)
    values = [v for _, v in trace]
    assert all(b >= a for a, b in zip(values, values[1:]))
    assert max(b - a for a, b in zip(values, values[1:])) < 0.02       # no jump
    assert longest_stop(trace) <= stop
    assert values[-1] <= lp.CEILING


def test_a_known_load_ends_nearly_full():
    _, trace = run(SLOW, SLOW)
    assert trace[-1][1] > 0.9
    half = next(t for t, v in trace if v >= 0.5) / trace[-1][0]
    assert 0.4 < half < 0.6                                             # an even pace


def test_ring_shown_late_climbs_from_zero():
    _, trace = run({}, lp.DEFAULT_SECONDS, hidden=2.5)
    assert trace[0][1] < 0.01 and trace[-1][1] > 0.85


def test_times_are_learnt(tmp_path):
    m, _ = run({}, SLOW)
    assert m.times["Building graphics files"] == pytest.approx(18.0, abs=0.1)
    path = str(tmp_path / "times.json")
    lp.save_times(path, m.times)
    again = lp.load_times(path)
    m2, _ = run(again, dict(SLOW, **{"Building graphics files": 10.0}))
    assert m2.times["Building graphics files"] == pytest.approx(14.0, abs=0.1)
    (tmp_path / "times.json").write_text("{broken")
    assert lp.load_times(path) == {} and lp.load_times(str(tmp_path / "none")) == {}


def test_without_the_game_it_fills_after_the_preparation():
    m = lp.LoadingProgress()
    m.start(0.0, game=False)
    m.step(PREP[-1], 0.0)
    m.step(None, 0.3)
    t = 0.3
    while t < 4:
        t += 0.033
        m.tick(t)
    assert m.shown == 1.0


def test_steps_are_the_backends():
    with open(os.path.join(HERE, "..", "..", "src", "backend", "start_match.py"), encoding="utf-8") as fh:
        source = fh.read()
    at = [source.index(f'"{name}"') for name in PREP]
    assert at == sorted(at) and source.count("    report('") == len(PREP)
