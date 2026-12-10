"""World League (app/career/worldleague.py) on the real data pack, in a
4 x 4 world (clubs_per_division = 4) so a season is quick."""
import copy
import os
import sys
import unittest

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_career import drop, setUpModule, store, tearDownModule  # noqa: E402,F401

pytestmark = pytest.mark.data

SETUP = {"mode": "world_league", "club": "10101", "start_season": "2024", "preset": "standard"}


def tuning4(**wl):
    from app.career import tuning
    T = copy.deepcopy(tuning.DEFAULTS)
    T["wl"]["clubs_per_division"] = 4
    T["wl"]["promote"] = 1
    T["wl"].update(wl)
    return T


def make(seed=3, **kw):
    from app.career import features, worldleague
    c = worldleague.create(store(), dict(SETUP, **kw), tuning4(), seed=seed)
    features.rebuild_duty(c)
    return c


def play_season(c):
    from app.career import api, calendar
    guard = 0
    while not calendar.season_over(c) and guard < 500:
        guard += 1
        r = calendar.advance(c)
        if r["stop"] == "human":
            api.a_sim_match(c)
        elif r["stop"] in ("stuck", "steps"):
            raise AssertionError(f"stuck {r} {c.data['date']}")


class Pool(unittest.TestCase):
    def test_no_club_from_the_future_or_long_gone(self):
        from app.career import worldleague as WL
        ds = store()
        for season in ("2010", "2013", "2024", "2027"):
            rows = WL.clubs_for(ds, season)
            self.assertGreaterEqual(len(rows), 32, season)
            for r in rows:
                self.assertLessEqual(int(r["data_season"]), int(season))
                self.assertGreaterEqual(int(r["data_season"]), min(int(season), 2026) - WL.FRESH_YEARS)

    def test_big_clubs_rank_high(self):
        from app.career import worldleague as WL
        top = [r["name"] for r in WL.clubs_for(store(), "2024")[:8]]
        self.assertIn("Leinster", top)
        self.assertTrue({"Crusaders", "Chiefs", "Blues"} & set(top))


class Start(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = make()

    @classmethod
    def tearDownClass(cls):
        drop(cls.c)

    def test_shape(self):
        from app.career import worldleague as WL
        c = self.c
        wl = c.data["wl"]
        self.assertEqual([len(wl["divisions"][d]) for d in WL.DIVISIONS], [4, 4, 4, 4])
        self.assertEqual(WL.my_division(c), "d3")
        self.assertEqual(c.league.template["wl_division"], "d3")
        self.assertEqual(len(c.tournaments), 5)
        cup = WL.cup(c)
        self.assertEqual(len(cup.teams), 16)
        self.assertEqual(c.mode, "world_league")
        lines = wl["restrict"]
        self.assertTrue(lines["d3"] <= lines["d2"] <= lines["d1"])

    def test_stars_swapped_out(self):
        c = self.c
        from app.career import players as P
        line = c.data["wl"]["restrict"]["d3"]
        squad = c.clubs[c.user_club]["squad"]
        self.assertFalse([q for q in squad if P.best_overall(c.players[q]) >= line][8:])
        self.assertTrue(any(c.cc(q).get("generic") for q in squad))
        self.assertIn("Stars leave", " ".join(x["text"] for x in c.data["inbox"]))

    def test_no_two_matches_the_same_day(self):
        dates = [f.date for t in self.c.tournaments for f in t.fixtures if f.involves(self.c.user_club)]
        self.assertEqual(len(dates), len(set(dates)))

    def test_locked_stars_and_costs(self):
        from app.career import worldleague as WL
        from app.career import players as P
        c = self.c
        best = max(c.players.values(), key=P.best_overall)
        self.assertIsNotNone(WL.locked(c, best))
        t = WL.player_terms(c, best)
        self.assertFalse(t["sign"]["ok"])
        fa = [c.players[q] for q in c.data["market"]["free_agents"]]
        cheap = min((p for p in fa if not WL.locked(c, p)), key=lambda p: WL.cost(c, p))
        self.assertEqual(WL.cost(c, cheap), WL.value(c, cheap))      # free agents: no club premium

    def test_seed_determinism(self):
        c2 = make()
        try:
            self.assertEqual(c2.data["wl"]["divisions"], self.c.data["wl"]["divisions"])
            self.assertEqual(sorted(c2.clubs[c2.user_club]["squad"]), sorted(self.c.clubs[self.c.user_club]["squad"]))
        finally:
            drop(c2)


class Economy(unittest.TestCase):
    def setUp(self):
        self.c = make(seed=11)

    def tearDown(self):
        drop(self.c)

    def test_buy_and_sell(self):
        from app.career import worldleague as WL
        c = self.c
        me = c.user_club
        c.data["wl"]["points"][me] = 500
        fa = [c.players[q] for q in c.data["market"]["free_agents"] if not WL.locked(c, c.players[q])]
        p = max(fa, key=lambda x: WL.value(c, x))
        mine = c.clubs[me]["squad"]
        out = min(mine, key=lambda q: WL.value(c, c.players[q]))
        self.assertTrue(WL.sell(c, out)["ok"])
        cost = WL.cost(c, p)
        before = WL.points(c)
        self.assertTrue(WL.buy(c, p.pid)["ok"])
        self.assertEqual(WL.points(c), before - cost)
        self.assertIn(p.pid, c.clubs[me]["squad"])
        c.data["wl"]["points"][me] = 0
        other = next(q for q in c.data["market"]["free_agents"] if not WL.locked(c, c.players[q]))
        self.assertEqual(WL.buy(c, other)["text"], "Not enough points.")

    def test_points_by_division(self):
        from app.career import worldleague as WL
        c = self.c
        t = c.league
        f = next(f for f in t.fixtures if f.involves(c.user_club))
        from app.career import calendar
        before = dict(c.data["wl"]["points"])
        calendar.simulate_fixture(c, t, f)
        winner = f.result.winner_id()
        for cid in (f.home, f.away):
            self.assertGreaterEqual(c.data["wl"]["points"][cid], before[cid])
        if winner:
            self.assertGreaterEqual(c.data["wl"]["points"][winner] - before[winner], c.T["wl"]["earn"]["d3"][0])

    def test_sacked_then_offers_then_switch(self):
        from app.career import worldleague as WL
        c = self.c
        c.data["wl"]["security"] = 1
        c.data["wl"]["streak"] = -4
        WL._security(c, "d3", False, False)
        self.assertTrue(c.data.get("sacked"))
        offers = c.data["wl"]["job_offers"]
        self.assertTrue(1 <= len(offers) <= 3)
        old = c.user_club
        o = offers[0]
        self.assertTrue(WL.answer_job(c, o["id"])["ok"])
        self.assertEqual(c.user_club, o["club"])
        self.assertFalse(c.data.get("sacked"))
        for t in c.tournaments:
            if o["club"] in t.teams:
                self.assertTrue(t.teams[o["club"]].human)
            if old in t.teams:
                self.assertFalse(t.teams[old].human)
        self.assertEqual(c.league.template["wl_division"], WL.my_division(c))
        play_season(c)                 # the season goes on with the new club


class Seasons(unittest.TestCase):
    def test_promotion_relegation_and_next_season(self):
        from app.career import api
        from app.career import worldleague as WL
        c = make(seed=21)
        try:
            play_season(c)
            tables = {d: WL.places(c, d) for d in WL.DIVISIONS}
            r = api.a_next_season(c)
            self.assertTrue(r.get("ok", True), r)
            div = c.data["wl"]["divisions"]
            self.assertIn(tables["d3"][0], div["d2"])
            self.assertIn(tables["d2"][-1], div["d3"])
            self.assertIn(tables["d1"][0], div["elite"])
            self.assertIn(tables["elite"][-1], div["d1"])
            self.assertEqual(sorted(sum(div.values(), [])), sorted(sum((tables[d] for d in WL.DIVISIONS), [])))
            self.assertEqual(c.season, "2025")
            self.assertEqual(c.league.template["wl_division"], WL.my_division(c))
            mx = c.T["wl"]["squad_max"]
            for cid, club in c.clubs.items():
                self.assertLessEqual(len(club["squad"]), mx + 2, club["name"])
                self.assertGreaterEqual(len(club["squad"]), c.T["wl"]["squad_min"] - 2, club["name"])
            self.assertTrue(c.data["wl"]["goals"])
            play_season(c)
        finally:
            drop(c)

    def test_match_dressing_and_trophy(self):
        from app.career import worldleague as WL
        from app.state import MatchConfig
        c = make(seed=4)
        try:
            cfg = MatchConfig()
            cfg.environment = "night"
            cfg.trophy_lift = "on"
            WL.dress(cfg, WL.cup(c))
            self.assertEqual(cfg.pads, "stock:tournaments/world_league")
            self.assertEqual(cfg.trophy["ceremony"], "WLKO")
            cfg = MatchConfig()
            cfg.trophy_lift = "on"
            cfg.environment = "overcast"
            WL.dress(cfg, c.league)
            self.assertEqual(cfg.trophy["ceremony"], "WL3")
            self.assertTrue(cfg.pads.endswith("_day"))
        finally:
            drop(c)


class Session(unittest.TestCase):
    def test_new_save_load(self):
        from app.career.model import Career
        from app.career.session import CareerSession
        s = CareerSession.new(store(), dict(SETUP), seed=2)
        try:
            for name in ("home", "todo", "squad", "season"):
                self.assertTrue(s.view(name) is not None, name)
            sid = s.id
            s.close()
            s = CareerSession.load(sid, store())
            self.assertEqual(s.career.mode, "world_league")
            row = next(x for x in Career.list_saves() if x["id"] == sid)
            self.assertEqual(row["mode"], "world_league")
            self.assertEqual(row.get("division"), "Division 3")
        finally:
            s.close()
