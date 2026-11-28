"""Career mode on the real data pack (read only): a season is played across
tournaments that share one player store, typed scores are recorded as
typed, seasons roll over, the cabinet never counts a title twice, and the
same seed gives the same season.

Saves go to a throw-away folder; data/ is never written.
"""
import os
import random
import shutil
import sys
import tempfile
import unittest

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
for path in (os.path.join(ROOT, "src"), os.path.join(ROOT, "src", "frontend")):
    if path not in sys.path:
        sys.path.insert(0, path)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_tournament_realism import Store  # noqa: E402

pytestmark = pytest.mark.data

_SAVES = tempfile.mkdtemp(prefix="r08-career-")
_STORE = None


def store():
    global _STORE
    if _STORE is None:
        _STORE = Store()
    return _STORE


_SAVED_CONFIG = {}


def setUpModule():
    # the real pack's competitions (read only); saves and custom tournaments
    # in a throw-away folder
    from shared.config import config
    for k, v in (("directory_career_saves", _SAVES), ("mod_data_directory", DATA),
                 ("directory_custom_tournaments", os.path.join(_SAVES, "custom"))):
        _SAVED_CONFIG[k] = getattr(config, k, None)
        setattr(config, k, v)


def tearDownModule():
    from shared.config import config
    for k, v in _SAVED_CONFIG.items():
        setattr(config, k, v)
    shutil.rmtree(_SAVES, ignore_errors=True)


SETUP = {"name": "test", "role": "both", "league": "top_14@2024", "club": "10101", "nation": "10001",
         "internationals": ["six_nations"], "squads": "real", "preset": "standard"}


def make(seed=5, **kw):
    from app.career import features, tuning, world
    c = world.create(store(), dict(SETUP, **kw), tuning.DEFAULTS, seed=seed)
    features.rebuild_duty(c)
    return c


def drop(*careers):
    from app.career.model import CAREERS
    for c in careers:
        CAREERS.pop(c.id, None)


@unittest.skipUnless(os.path.isdir(os.path.join(DATA, "teams")), "no data folder")
class Scoreline(unittest.TestCase):
    def test_every_score_decomposes(self):
        from app.career import scoreline
        rng = random.Random(1)
        for pts in range(0, 80):
            if pts in (1, 2, 4):
                continue
            tr, co, pe, dr = scoreline.pick(pts, rng)
            self.assertEqual(5 * tr + 2 * co + 3 * (pe + dr), pts)
            self.assertLessEqual(co, tr)


@unittest.skipUnless(os.path.isdir(os.path.join(DATA, "teams")), "no data folder")
class Career(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = make()

    @classmethod
    def tearDownClass(cls):
        drop(cls.c)

    def test_shared_players(self):
        for t in self.c.tournaments:
            self.assertIs(t.players, self.c.players)
            self.assertTrue(t.options.get("career_recovery"))

    def test_typed_score_is_recorded(self):
        from app.career import api, calendar
        c = make(seed=11)
        r = calendar.advance(c)
        self.assertEqual(r["stop"], "human")
        t, f = c.find_fixture(r["fixture"])
        d = api.a_draft(c, f.id, 27, 20)["draft"]
        api.a_submit(c, f.id, d["home"], d["away"])
        self.assertEqual((f.result.home.points, f.result.away.points), (27, 20))
        info = c.data["match_info"][f.id]
        self.assertLessEqual(info["attendance"], info["capacity"])
        drop(c)

    def test_save_load_round_trip(self):
        from app.career.model import CAREERS, Career as CareerModel
        c = make(seed=3)
        c.save()
        drop(c)
        again = CareerModel.load(c.id, store())
        self.assertEqual(again.data["clubs"].keys(), c.data["clubs"].keys())
        for t in again.tournaments:
            self.assertIs(t.players, again.players)
        self.assertIn(c.id, [s["id"] for s in CareerModel.list_saves()])
        CareerModel.delete(c.id)
        self.assertNotIn(c.id, CAREERS)

    def test_pitch_bounds(self):
        from app.career import club as C
        club = dict(self.c.clubs[self.c.user_club], pitch={"health": 99.0})
        for _ in range(60):
            C.pitch_wear(self.c, club, {"precip": "rain", "heavy": True})
        self.assertGreaterEqual(club["pitch"]["health"], 5.0)
        self.assertEqual(C.pitch_condition(dict(club, facilities={"synthetic": 1}), {"condition": "muddier"}),
                         "best")


@unittest.skipUnless(os.path.isdir(os.path.join(DATA, "teams")), "no data folder")
class Session(unittest.TestCase):
    def test_game_round_trip_and_undo(self):
        from app.career.session import CareerSession
        ds = store()
        ds.tournaments = getattr(ds, "tournaments", {}) or {}
        s = CareerSession.new(ds, dict(SETUP, name="session"), seed=8)
        r = s.advance()
        self.assertEqual(r["stop"], "human")
        t, f = s.due()
        cfg, _repairs = s.begin_game(t, f)
        info = s.career.data["match_info"][f.id]
        self.assertEqual(cfg.crowd_size, info["crowd"])
        self.assertTrue(s.has_snapshot("prematch"))
        s.finish_game(t, f, {"team_A": {"players": []}, "team_B": {"players": []}, "finished": True})
        self.assertTrue(f.played)
        self.assertFalse(s.has_snapshot("prematch"))
        self.assertTrue(s.undo_match())
        t2, f2 = s.career.find_fixture(f.id)
        self.assertFalse(f2.played)
        s.close()
        CareerSession.delete(s.id)


@unittest.skipUnless(os.path.isdir(os.path.join(DATA, "teams")), "no data folder")
class Seasons(unittest.TestCase):
    def test_season_rollover_and_determinism(self):
        from app.career import cabinet, calendar, rollover
        a, b = make(seed=21), make(seed=21)
        for c in (a, b):
            calendar.advance(c, include_human=True)
        self.assertEqual(a.league.champion, b.league.champion)
        self.assertEqual([(f.id, f.result.score_text()) for f in a.league.fixtures],
                         [(f.id, f.result.score_text()) for f in b.league.fixtures])
        n = len(a.data["honours"])
        cabinet.close_tournament(a, a.league)                 # closing twice adds nothing
        self.assertEqual(len(a.data["honours"]), n)
        summary = rollover.run(a)
        self.assertEqual(a.season, "2025")
        self.assertTrue(a.league.fixtures and not a.league.finished)
        self.assertIn("league_avg_ovr", summary)
        drop(a, b)


if __name__ == "__main__":
    unittest.main()
