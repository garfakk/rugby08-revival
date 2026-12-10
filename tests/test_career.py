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
class InGame(unittest.TestCase):
    """What the game gets: players' looks and the home club's sponsors."""

    @classmethod
    def setUpClass(cls):
        cls.c = make(seed=4)

    @classmethod
    def tearDownClass(cls):
        drop(cls.c)

    def _winter_home(self):
        c = self.c
        return next(f for f in c.league.fixtures if f.home == c.user_club and f.date[5:7] in ("01", "02"))

    def test_winter_looks_reach_the_game_record(self):
        from app.career import looks
        from app.tournament import bridge, engine
        c = self.c
        t, f = c.league, self._winter_home()
        engine.prepare_fixture(t, f)
        sel = t.teams[c.user_club].selection["players"]
        # one player back from a knee injury, one with his own baselayer
        strapped, own = c.players[sel[0]], c.players[sel[1]]
        strapped.components.setdefault("career", {})["look"] = {
            "straps": [{"part": "knee", "side": "left", "matches_left": 2, "why": "sprained knee"}]}
        own.base["skin_overlay"] = ["players/baselayers/baselayer_top_black.png"]
        before = list(strapped.base.get("skin_overlay") or [])
        _lineup, records = bridge.side_lineup(t, f, c.user_club)
        by_pid = {bridge._source_pid(t, pid): pid for pid in sel}
        rec = {by_pid[k]: v for k, v in records.items()}
        self.assertIn("players/straps/knee_left.png", rec[strapped.pid]["skin_overlay"])
        layers = rec[strapped.pid]["skin_overlay"]
        base_at = [i for i, x in enumerate(layers) if "baselayer" in str(x)]
        strap_at = [i for i, x in enumerate(layers) if "/straps/" in str(x)]
        tattoo_at = [i for i, x in enumerate(layers) if "/tattoos/" in str(x)]
        if base_at:                       # tattoos < baselayer < straps
            self.assertTrue(all(i < min(base_at) for i in tattoo_at))
            self.assertTrue(all(i > max(base_at) for i in strap_at))
        self.assertEqual(rec[own.pid]["skin_overlay"][0], "players/baselayers/baselayer_top_black.png")
        self.assertEqual(sum("baselayers" in str(x) for x in rec[own.pid]["skin_overlay"]), 1)   # kept, none added
        self.assertEqual(list(strapped.base.get("skin_overlay") or []), before)   # the store is untouched
        fc = looks._forecast(c, t, f)
        if fc.get("baselayers"):
            dressed = [r for r in rec.values() if any("baselayer" in str(x) for x in r.get("skin_overlay") or [])]
            self.assertTrue(dressed)
        for r in rec.values():
            for layer in r.get("skin_overlay") or []:
                from shared.config import config
                self.assertTrue(os.path.isfile(os.path.join(config.mod_data_directory, layer)), layer)

    def test_national_baselayer_is_made_in_the_nation_colour(self):
        from PIL import Image
        from app.career import looks
        path = looks.baselayer_image(self.c, "top", "#1e3cA0", national=True)
        self.assertTrue(os.path.isabs(path) and os.path.isfile(path))
        with Image.open(path) as im:
            px = [im.getpixel((x, y)) for x in range(0, 380, 20) for y in range(0, 150, 10)]
        opaque = [p for p in px if p[3] > 200]
        self.assertTrue(opaque)
        r, g, b = (sum(p[i] for p in opaque) / len(opaque) for i in range(3))
        self.assertGreater(b, r)

    def test_sponsors_dress_the_home_match(self):
        from app.career import dressing
        from app.state import MatchConfig
        from backend import adboards
        c = self.c
        club = c.clubs[c.user_club]
        club["sponsors"] = [{"name": "Volta Energy", "slot": "boards", "fixed": 300},
                            {"name": "Ember Coffee", "slot": "pitch_logo", "fixed": 200},
                            {"name": "Tidal Beer", "slot": "shirt", "fixed": 900}]
        f = self._winter_home()
        cfg = MatchConfig()
        over = dressing.prepare(c, f, cfg)
        ads = adboards.load_set(cfg.adboards)
        self.assertTrue(ads.sheets)
        self.assertEqual(sorted(os.listdir(cfg.adboards))[0], "ad_00.png")
        from PIL import Image
        for n, size in dressing.PITCH_SIZES.items():
            with Image.open(over["pitch_logos"].replace("%", str(n))) as im:
                self.assertEqual(im.size, size)
        self.assertIn("ad boards", dressing.on_show(c, f))
        away = next(g for g in c.league.fixtures if g.away == c.user_club)
        other = c.clubs[away.home]
        saved, other["sponsors"] = other.get("sponsors"), []
        cfg2 = MatchConfig()
        self.assertEqual(dressing.prepare(c, away, cfg2), {})
        self.assertIsNone(cfg2.adboards)                                   # the stadium's own
        other["sponsors"] = saved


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
        for key in ("leavers", "retired", "money"):
            self.assertIn(key, summary)
        self.assertTrue(a.league.fixtures and not a.league.finished)
        self.assertIn("league_avg_ovr", summary)
        drop(a, b)


@unittest.skipUnless(os.path.isdir(os.path.join(DATA, "teams")), "no data folder")
class Calendar(unittest.TestCase):
    def test_every_competition_plays_inside_the_season(self):
        """A later edition's pinned dates (Nations Championship 2026) are moved into the career's season."""
        c = make(seed=9, internationals=["six_nations", "nations_championship", "world_cup"])
        for t in c.tournaments:
            dates = sorted(f.date[:10] for f in t.fixtures if f.date)
            self.assertGreaterEqual(dates[0], "2023-07-01", t.name)
            self.assertLessEqual(dates[-1], "2024-07-31", t.name)
        drop(c)

    def test_rollover_keeps_a_squad_and_relaxed_renews(self):
        from app.career import calendar, rollover
        from app.career import players as P
        c = make(seed=13, preset="relaxed", internationals=[])
        calendar.advance(c, include_human=True)
        me = c.clubs[c.user_club]
        best = max((c.players[q] for q in me["squad"] if P.age(c.cc(q), c.today) <= 30), key=P.best_overall)
        for q in me["squad"]:                        # every contract ends now
            c.cc(q)["contract"]["until"] = int(c.season)
        rollover.run(c)
        self.assertIn(best.pid, me["squad"])          # renewed by the club (relaxed)
        self.assertGreater(int(c.cc(best.pid)["contract"]["until"]), int(c.season) - 1)
        self.assertGreaterEqual(len(me["squad"]), c.T.get("user_squad_floor", 28))
        drop(c)

    def test_board_place_target_has_a_margin(self):
        from app.career import board
        c = make(seed=9)
        n = sum(1 for x in c.clubs.values() if x["kind"] == "club")
        for cid, club in c.clubs.items():
            if club["kind"] != "club":
                continue
            target = club["board"]["objectives"][0]["target"]
            self.assertEqual(target, min(n, board.expected_place(c, cid) + 2))
            self.assertGreater(target, 1)
        drop(c)


if __name__ == "__main__":
    unittest.main()


class AnySeason(unittest.TestCase):
    """A career starts in any season: a team the data lacks that year plays
    as it last was (squad and kit), and kits follow the calendar."""

    def test_previous_season(self):
        from app.variants import previous_season
        seasons = {"2009": 1, "2010": 1, "2018": 1, "2024": 1}
        self.assertEqual(previous_season(seasons, "2015"), "2010")
        self.assertEqual(previous_season(seasons, "2027"), "2024")
        self.assertEqual(previous_season(seasons, "2018"), "2018")
        self.assertEqual(previous_season(seasons, "2005"), "2009")
        self.assertEqual(previous_season(seasons, "2015", ok=lambda s: s != "2010"), "2009")
        self.assertEqual(previous_season({}, "2015"), "")

    def test_start_beyond_the_data(self):
        c = make(league_family="5002", start_season="2027", league=None)
        try:
            self.assertEqual(c.season, "2027")
            clubs = [x for x in c.clubs.values() if x["kind"] == "club"]
            self.assertEqual(len(clubs), 14)
            self.assertTrue(all(int(x["data_season"]) <= 2027 for x in clubs))
            self.assertTrue(all(len(x["squad"]) >= 22 for x in clubs))
            dates = sorted(f.date[:10] for t in c.tournaments for f in t.fixtures if f.date)
            self.assertGreaterEqual(dates[0], "2026-07-01")
            self.assertLessEqual(dates[-1], "2027-07-31")
            self.assertEqual(c.league.teams["10101"].season, c.clubs["10101"]["kit_season"])
        finally:
            drop(c)

    def test_gap_season_uses_the_last_clubs_before_it(self):
        from app.career import world
        teams = world.teams_for(store(), "5002", "2013")
        self.assertEqual(len(teams), 14)
        c = make(league_family="5002", start_season="2013", league=None)
        try:
            self.assertTrue(all(x["data_season"] <= "2013" for x in c.clubs.values() if x["kind"] == "club"))
        finally:
            drop(c)

    def test_kits_follow_the_calendar_squads_stay(self):
        from app.career import world
        c = make(league_family="5002", start_season="2023", league=None)
        try:
            club = c.clubs["10101"]
            self.assertEqual(club["kit_season"], "2023")
            squad = list(club["squad"])
            c.data["season"] = "2024"
            world.refresh_kits(c)
            self.assertEqual(club["kit_season"], "2024")
            self.assertEqual(club["squad"], squad)
            self.assertEqual(c.league.teams["10101"].season, "2024")
        finally:
            drop(c)

    def test_match_ages_count_in_the_career_season(self):
        from app import match_data_builder as M
        from app.state import TeamSlot
        self.assertEqual(M._player_age({"birthdate": "2000/01/01"}, TeamSlot(season="2024", age_season="2030").age_season), 30)
        src = open(M.__file__, encoding="utf-8").read()
        self.assertIn("slot.age_season or slot.season", src)


class Simple(unittest.TestCase):
    """The simplified club: four tracks drive the derived staff, one main
    sponsor is chosen, ticket prices follow the crowds, money reads in five
    lines, and the to-do list holds what wants a decision."""

    @classmethod
    def setUpClass(cls):
        cls.c = make(seed=9)

    @classmethod
    def tearDownClass(cls):
        drop(cls.c)

    def test_tracks_drive_the_derived_staff(self):
        from app.career import club as C
        club = dict(self.c.clubs["10101"])
        club["tracks"] = {"training": 5, "medical": 0, "academy": 2, "stadium": 4}
        club["facilities"] = {}
        C.apply_tracks(club, self.c.T)
        self.assertEqual(club["staff"]["forwards"]["skill"], 18)
        self.assertEqual(club["staff"]["medical"]["skill"], 6)
        self.assertEqual(club["facilities"]["training"], 3)
        self.assertEqual(club["facilities"]["hybrid"], 1)
        self.assertEqual(C.surface(club), "hybrid")

    def test_upgrade_costs_funds(self):
        from app.career import club as C
        club = self.c.clubs["10101"]
        lvl = club["tracks"]["medical"]
        club["finance"]["cash"] += 10000
        cash = club["finance"]["cash"]
        r = C.upgrade_track(self.c, "10101", "medical")
        self.assertTrue(r["ok"], r)
        self.assertEqual(club["tracks"]["medical"], lvl + 1)
        self.assertEqual(club["finance"]["cash"], cash - C.track_cost(self.c.T, "medical", lvl))
        r = C.upgrade_track(self.c, "10101", "stadium")
        self.assertTrue(C.track_building(club, "stadium"))

    def test_auto_ticket_price_stays_in_bounds(self):
        from app.career import club as C
        club = dict(self.c.clubs["10102"])
        ref = self.c.T["ticket_reference"] * club["price_scale"]
        for fills in ([1.0] * 5, [0.3] * 5):
            for _ in range(10):
                club["fills"] = list(fills)
                C.auto_price(self.c, club)
            self.assertTrue(0.8 * ref - 0.1 <= club["ticket_price"] <= 1.3 * ref + 0.1)

    def test_main_sponsor_choice(self):
        from app.career import club as C
        from app.career import views
        c = make(seed=10)
        try:
            self.assertEqual(len(c.data["sponsor_choice"]), 3)
            self.assertIn("sponsor", [x["id"] for x in views.todo(c)])
            club = c.clubs["10101"]
            self.assertEqual(len(club["sponsors"]), len(c.T["sponsor_slots"]) - 1)
            pick = c.data["sponsor_choice"][1]
            self.assertTrue(C.choose_main_sponsor(c, pick["id"])["ok"])
            self.assertEqual(C.main_sponsor(club)["name"], pick["name"])
            self.assertNotIn("sponsor", [x["id"] for x in views.todo(c)])
        finally:
            drop(c)

    def test_ledger_groups_cover_every_category(self):
        import re
        from app.career import club as C
        src = "".join(open(os.path.join(ROOT, "src", "frontend", "app", "career", f), encoding="utf-8").read()
                      for f in os.listdir(os.path.join(ROOT, "src", "frontend", "app", "career")) if f.endswith(".py"))
        cats = set(re.findall(r'ledger\([^)]*?,\s*[^,]+,\s*"([^"]+)"\)', src))
        self.assertTrue(cats)
        self.assertEqual({k for k in cats if C.ledger_group(k) == "Other"}, {"owner top-up"})

    def test_signing_at_asking_terms(self):
        from app.career import market
        c = self.c
        c.clubs["10101"]["finance"]["cash"] = 50000
        row = market.listing(c)[-1]
        terms = market.sign_terms(c, row["pid"])
        self.assertEqual(terms["fee"], row["fee"])
        r = market.bid(c, row["pid"], 2)
        self.assertEqual(r["ok"], terms["ok"], (r, terms))
        if terms["ok"]:
            self.assertIn(row["pid"], c.clubs["10101"]["squad"])
            self.assertEqual(c.cc(row["pid"])["contract"]["wage"], terms["wage"])


class SaveVersions(unittest.TestCase):
    def test_v1_save_loads_and_plays_a_week(self):
        import json
        from app.career.model import Career, SAVE_VERSION
        from app.career.session import CareerSession
        s = CareerSession.new(store(), dict(SETUP), seed=4)
        cid = s.id
        path = os.path.join(_SAVES, cid, "career.json")
        s.close()
        raw = json.load(open(path, encoding="utf-8"))
        d = raw["data"]
        d.pop("version")
        d["tuning"].pop("wl")
        d["tuning"]["training_load"] = {"light": 0, "normal": 4, "hard": 9}
        d["rentals"], d["staff_pool"] = {}, []
        d["market"]["scouted"] = {}
        club = d["clubs"]["10101"]
        club.pop("tracks")
        club["staff"] = {r: {"skill": 14} for r in ("head_coach", "forwards", "backs", "medical", "academy")}
        club["facilities"] = {"training": 2, "drainage": 1, "lights": 1}
        club["board"]["budget"] = {"wages": 1}
        json.dump(raw, open(path, "w", encoding="utf-8"))
        s = CareerSession.load(cid, store())
        try:
            c = s.career
            self.assertEqual(c.data["version"], SAVE_VERSION)
            self.assertIn("wl", c.T)
            self.assertEqual(c.T["training_load"], 4)
            self.assertEqual(c.clubs["10101"]["tracks"]["training"], 3)
            self.assertNotIn("budget", c.clubs["10101"]["board"])
            s.advance_week()
            self.assertTrue(Career.list_saves())
        finally:
            s.close()
