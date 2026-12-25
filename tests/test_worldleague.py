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

    def test_divisions_differ_in_strength(self):
        from app.career import worldleague as WL
        at = [WL.strength(self.c, d) for d in WL.DIVISIONS]
        for up, down in zip(at, at[1:]):
            self.assertGreaterEqual(up - down, 1.0, at)
        flat = make(star_draft=False)
        try:
            self.assertLess(WL.strength(flat, "elite") - WL.strength(flat, "d3"), at[0] - at[3])
        finally:
            drop(flat)

    def test_stars_need_a_higher_division(self):
        from app.career import market
        from app.career import players as P
        c = self.c
        best = max((p for p in c.players.values() if p.team_id != c.user_club), key=P.best_overall)
        terms = market.sign_terms(c, best.pid)
        self.assertEqual((terms["ok"], terms["why"]), (False, "Elite clubs only"))
        self.assertIsNone(market.division_needed(c, best, c.data["wl"]["divisions"]["elite"][0]))
        self.assertTrue(market.listing(c, kind="reach", limit=5))

    def test_every_club_has_money_and_contracts(self):
        from app.career import club as C
        c = self.c
        for cid, club in c.clubs.items():
            self.assertGreater(club["finance"]["cash"], 0, club["name"])
            self.assertLess(0.5, C.payroll(c, cid) / club["cap"], club["name"])
            self.assertTrue(all(c.cc(q)["contract"]["club"] == cid and c.cc(q)["contract"]["wage"] > 0
                                for q in club["squad"]), club["name"])
        self.assertEqual(c.clubs[c.user_club]["sponsors"], [])
        self.assertTrue(c.clubs[c.user_club]["board"]["objectives"])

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

    def test_a_higher_division_pays_more(self):
        from app.career import calendar
        from app.career import club as C
        from app.career import worldleague as WL
        c = self.c
        cash = [C.tv_money(c, c.clubs[c.data["wl"]["divisions"][d][0]]) for d in WL.DIVISIONS]
        self.assertEqual(cash, sorted(cash, reverse=True))
        f = next(f for f in c.league.fixtures if f.involves(c.user_club))
        calendar.simulate_fixture(c, c.league, f)
        winner = f.result.winner_id()
        if winner:
            self.assertEqual(c.clubs[winner]["finance"]["season"]["prize money"], c.T["wl"]["win_money"]["d3"])

    def test_sacked_then_offers_then_switch(self):
        from app.career import board, jobs
        from app.career import worldleague as WL
        c = self.c
        c.clubs[c.user_club]["board"].update(confidence=16, streak=-4)
        board.match_result(c, c.user_club, False, False, True)
        self.assertTrue(c.data.get("sacked"))
        offers = jobs.offers(c)
        self.assertTrue(1 <= len(offers) <= 3)
        old = c.user_club
        o = offers[0]
        self.assertTrue(jobs.answer(c, o["id"])["ok"])
        self.assertEqual(c.user_club, o["club"])
        self.assertFalse(c.data.get("sacked"))
        self.assertIsNotNone(next(x for x in c.clubs[old]["sponsors"] if x["slot"] == "shirt"))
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
            for cid, club in c.clubs.items():
                self.assertEqual(club["cap"], c.T["wl"]["cap"][WL.division_of(c, cid)])
                self.assertGreaterEqual(len(club["squad"]), 28, club["name"])
                self.assertEqual(len(club["squad"]), len(set(club["squad"])))
                self.assertTrue(all(c.players[q].team_id == cid for q in club["squad"]), club["name"])
            self.assertTrue(c.clubs[c.user_club]["board"]["objectives"])
            self.assertIn("new_division", r["summary"])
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

    def test_points_save_becomes_a_money_career(self):
        """A save of the old World League (points, no contracts) opens and plays on."""
        import json

        from app.career import club as C
        from app.career.model import SAVE_VERSION, Career
        from app.career.session import CareerSession
        s = CareerSession.new(store(), dict(SETUP), seed=5)
        cid = s.id
        folder = Career.directory(cid)
        path = os.path.join(folder, "career.json")
        s.close()
        raw = json.load(open(path, encoding="utf-8"))
        d = raw["data"]
        d["version"] = 2
        d.pop("job_offers")
        d["tuning"]["wl"] = {"clubs_per_division": 8, "earn": {}, "promote": 2}
        d["wl"].update(points={k: 100 for k in d["clubs"]}, security=33.0, streak=-2, goals=[], job_offers=[], loyalty=1)
        for club in d["clubs"].values():
            club.pop("board")
            club.pop("wage_factor")
            club.update(sponsors=[], finance={"cash": 0, "season": {}, "history": []})
        for p in raw["players"].values():
            con = (p["components"].get("career") or {}).get("contract")
            if con:
                con.update(wage=0, until=9999)
        json.dump(raw, open(path, "w", encoding="utf-8"))
        s = CareerSession.load(cid, store())
        try:
            c = s.career
            me = c.clubs[c.user_club]
            self.assertEqual(c.data["version"], SAVE_VERSION)
            self.assertTrue(os.path.isfile(os.path.join(folder, "career_v2.json")))      # the old one is kept
            self.assertEqual((me["board"]["confidence"], me["board"]["streak"]), (33.0, -2))
            self.assertGreater(me["finance"]["cash"], 2000)
            self.assertGreater(C.payroll(c, c.user_club), 1000)
            self.assertNotIn("points", c.data["wl"])
            self.assertTrue(c.sackable)
            for name in ("home", "transfers", "club", "season"):
                self.assertTrue(s.view(name), name)
            s.advance()
            s.simulate(*s.due())
        finally:
            s.close()
