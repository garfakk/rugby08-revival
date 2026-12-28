"""
app/loading_progress.py — how full the loading ring is
======================================================
A match load is a run of steps (the preparation, reported by
backend.start_match, then the game's own start) that say little while they
run. So the ring follows the time left: it moves at the speed that would fill
it exactly when loading ends, and that estimate is corrected all along.

* What each step takes is learnt on this computer, load after load
  (user_data/loading_times.json); DEFAULT_SECONDS is the first guess.
* A step slower than expected makes the ones to come slower too: the ring
  eases off, it never stops, jumps or goes back.
* The game's own counter, once it moves, says how far its start is.
"""
import json
import math
import os

from shared.log import get_logger

log = get_logger(__name__)

GAME = "game"               # from the end of the preparation to the match
# backend.start_match's steps, in order
DEFAULT_SECONDS = {
    "Cleaning game files": 0.1,
    "Copying static files": 0.4,
    "Creating mission file": 0.1,
    "Building graphics files": 1.5,
    "Writing team names": 0.1,
    "Writing roster and player faces": 0.8,
    "Adding commentary names": 0.2,
    "Deploying windowing patches": 0.3,
    GAME: 9.0,
}
LEARN = 0.5                 # weight of the latest load in what is remembered
CEILING = 0.99              # until the game is ready
TOP_SPEED = 0.45            # of the ring per second
SMOOTH_S = 0.35             # how fast the speed itself changes
MIN_LEFT_S = 0.3
LONGEST_TICK_S = 0.1        # a frozen moment is not caught up in one jump
COUNTER_SAMPLE_S = 0.3      # the counter's rate is trusted after that


def load_times(path):
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        return {k: float(v) for k, v in raw.items() if k in DEFAULT_SECONDS and 0 <= float(v) < 600}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def save_times(path, times):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({k: round(v, 3) for k, v in times.items()}, fh, indent=1)
        os.replace(tmp, path)
    except OSError as e:
        log.warning(f"could not save the loading times: {e}")


class LoadingProgress:
    """`now` is any clock in seconds, the same for every call."""

    def __init__(self, times=None):
        self.times = dict(times or {})
        self.start(0.0)

    def start(self, now, game=True):
        """A new load. `game` False: the game's start is not watched."""
        self.shown = 0.0
        self._speed = 0.0
        self._last = now
        self._order = [s for s in DEFAULT_SECONDS if game or s != GAME]
        self._step, self._since = None, now
        self._took = {}
        self._counter = None            # (first time, first value, last value)
        self._over = False

    def without_game(self):
        self._order = [s for s in self._order if s != GAME]

    # ── what happens ─────────────────────────────────────────────────────
    def step(self, name, now):
        """`name` starts, so the one before it is over; None: all are."""
        if name == self._step:
            return
        self._close(now)
        self._step, self._since = name, now
        self._over = name is None

    def _close(self, now):
        if self._step is not None:
            self._took[self._step] = now - self._since

    def counter(self, fraction, now):
        """The game's own loading counter, 0..1."""
        if fraction <= 0:
            return
        if self._counter is None:
            self._counter = (now, fraction, fraction)
        else:
            self._counter = self._counter[:2] + (max(self._counter[2], fraction),)

    def finished(self, now):
        """The match is loaded: what to remember for the next one."""
        self._close(now)
        self._step = None
        for name, took in self._took.items():
            if name in DEFAULT_SECONDS:
                old = self.times.get(name)
                self.times[name] = took if old is None else old + (took - old) * LEARN
        return self.times

    # ── the estimate ─────────────────────────────────────────────────────
    def _expected(self, name):
        return self.times.get(name, DEFAULT_SECONDS.get(name, 0.5))

    def _slowness(self, now):
        """How this load compares to the expected one so far (1 = as fast)."""
        took = sum(self._took.values())
        expected = sum(self._expected(s) for s in self._took)
        if self._step is not None:
            running = now - self._since
            if running > self._expected(self._step):
                took += running
                expected += self._expected(self._step)
        return max(0.3, min(10.0, (took + 0.5) / (expected + 0.5)))

    def left(self, now):
        """Seconds until the match is loaded."""
        if self._over:
            return 0.0
        slow = self._slowness(now)
        at = self._order.index(self._step) if self._step in self._order else -1
        later = sum(self._expected(s) for s in self._order[at + 1:]) * slow
        if self._step is None:
            return later
        expected = max(0.05, self._expected(self._step) * slow)
        # past most of its time a step is "nearly done" for as long as it takes
        running = max(expected - (now - self._since), expected * 0.2)
        if self._step == GAME and self._counter is not None:
            t0, first, last = self._counter
            if now - t0 >= COUNTER_SAMPLE_S and last > first:
                by_counter = (1.0 - last) * (now - t0) / (last - first)
                running += (by_counter - running) * min(1.0, last * 1.5)
        return running + later

    # ── the ring ─────────────────────────────────────────────────────────
    def restart_ring(self, now):
        """The loading screen comes into view: from 0, whatever is done."""
        self.shown, self._speed, self._last = 0.0, 0.0, now

    def tick(self, now):
        dt = max(0.0, min(LONGEST_TICK_S, now - self._last))
        self._last = now
        wanted = min(TOP_SPEED, (1.0 - self.shown) / max(MIN_LEFT_S, self.left(now)))
        self._speed += (wanted - self._speed) * (1.0 - math.exp(-dt / SMOOTH_S))
        ceiling = 1.0 if self._over else CEILING
        self.shown = max(self.shown, min(ceiling, self.shown + self._speed * dt))
        return self.shown
