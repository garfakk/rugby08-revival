"""What a manager lives between two matches, on the real data pack (read
only): match goals, stories, the staff, the ground, talks with a club, players
signed for next season, the AI clubs' transfers, the Champions Cup, the rival
and the career's own record. Saves go to a throw-away folder."""
import unittest
from datetime import date

import pytest

import test_career
from test_career import drop, make, store

pytestmark = pytest.mark.data
setUpModule, tearDownModule = test_career.setUpModule, test_career.tearDownModule


def club_career(**kw):
    from app.career import ground, staff
    c = make(role="club", nation=None, internationals=[], league=None, league_family="5002", start_season="2024", **kw)
    staff.ensure(c)
    ground.ensure(c)
    return c


def user_match(c):
    """(t, f) of your next match, ready to be decided."""
    from app.career import calendar
    return calendar.human_fixture(c)


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = club_career()

    @classmethod
    def tearDownClass(cls):
        drop(cls.c)

    def setUp(self):
        c = self.c
        self.me = c.user_club
        self.club = c.clubs[self.me]
        self.club["finance"]["cash"] = 50000

    # ── goals ──
    def test_a_goal_is_kept_and_paid_once(self):
        from app.career import calendar, goals
        c = self.c
        t, f = user_match(c)
        g = goals.current(c, t, f)
        self.assertEqual(len(g["options"]), 3)
        self.assertEqual(len({o["text"] for o in g["options"]}), 3)
        self.assertTrue(all(o["reward"] >= 10 for o in g["options"]))
        self.assertTrue(goals.pick(c, 1)["ok"])
        self.assertFalse(goals.pick(c, 7)["ok"])
        self.assertIs(goals.current(c, t, f), g)                   # looking again changes nothing
        paid = self.club["finance"]["season"].get("match goals", 0)
        calendar.simulate_fixture(c, t, f)
        r = c.data["goal_result"]
        self.assertEqual(r["fixture"], f.id)
        self.assertEqual(r["met"], goals.met(c, g["options"][1], f.result))
        now = self.club["finance"]["season"].get("match goals", 0)
        self.assertEqual(now - paid, r["reward"] if r["met"] else 0)
        self.assertIsNone(goals.settle(c, f))                       # never twice

    def test_every_goal_is_read_from_the_result(self):
        from app.career import calendar, goals
        c = self.c
        t, f = user_match(c)
        calendar.simulate_fixture(c, t, f)
        me, other = f.result.side(self.me), f.result.opponent(self.me)
        gap = me.points - other.points
        for o, want in (({"id": "win"}, gap > 0), ({"id": "margin", "n": gap}, True), ({"id": "margin", "n": gap + 1}, False),
                        ({"id": "tries", "n": me.tries}, True), ({"id": "tries", "n": me.tries + 1}, False),
                        ({"id": "defence", "n": other.tries}, True), ({"id": "defence", "n": other.tries - 1}, False)):
            self.assertEqual(goals.met(c, o, f.result), want, o)
        for line in me.players:
            self.assertEqual(goals.met(c, {"id": "scorer", "pid": line.pid}, f.result), line.tries > 0)

    def test_the_next_match_is_the_earliest(self):
        """The league's and the cup's in the order of their dates."""
        c = self.c
        _t, f = user_match(c)
        first = min(x.date for t in c.tournaments for x in t.fixtures
                    if not x.played and x.ready and x.involves(self.me))
        self.assertEqual(f.date, first)

    # ── rival and record ──
    def test_the_record_counts_each_match_once(self):
        from app.career import calendar, manager
        c = self.c
        m = manager.state(c)
        before = m["w"] + m["d"] + m["l"]
        t, f = user_match(c)
        calendar.simulate_fixture(c, t, f)
        self.assertEqual(m["w"] + m["d"] + m["l"], before + 1)
        h = manager.hall(c)
        self.assertTrue(h["legends"] and h["legends"][0]["apps"] >= 1)
        r = manager.rival(c)
        self.assertIn(r["club"], c.peers(self.me))
        self.assertNotEqual(r["club"], self.me)

    # ── stories ──
    def test_every_story_and_both_answers(self):
        from app.career import stories
        c = self.c
        told = 0
        for kind, (make_one, _a, _b) in stories.STORIES.items():
            for choice in (0, 1):
                s = make_one(c, c.rng("t", kind, choice))
                if not s:
                    continue
                told += 1
                self.assertEqual(len(s["choices"]), 2)
                c.data["story"] = dict(s, kind=kind, until="2099-01-01")
                out = stories.answer(c, choice)
                self.assertTrue(out["ok"] and out["text"], kind)
                self.assertIsNone(c.data["story"])
                self.assertFalse(stories.answer(c, 0)["ok"])         # answered
        self.assertGreaterEqual(told, 8)

    def test_a_rested_player_misses_one_match(self):
        from app.career import calendar, stories
        from app.tournament.effects import MatchContext, unavailable_reason
        c = self.c
        t, f = user_match(c)
        pid = c.clubs[self.me]["squad"][0]
        c.data["story"] = {"kind": "rest", "pid": pid, "title": "", "text": "", "date": f.date[:10], "until": "2099-01-01",
                           "choices": [{"label": "a", "effect": "b"}] * 2}
        stories.answer(c, 0)
        self.assertTrue(unavailable_reason(t, t.players[pid]))
        calendar.simulate_fixture(c, t, f)
        self.assertNotIn(pid, [x.pid for x in f.result.side(self.me).players])
        t2, f2 = user_match(c)                                       # free again for the one after
        self.assertNotEqual(unavailable_reason(t2, t2.players[pid], MatchContext(fixture=f2)), "resting")

    # ── staff ──
    def test_a_coach_makes_the_players_better_in_the_match(self):
        from app.career import staff
        from app.tournament.effects import MatchContext, effective_stats
        c = self.c
        t, _f = user_match(c)
        p = c.players[c.clubs[self.me]["squad"][0]]
        them = next(x for x in c.league_clubs() if x != self.me)
        q = c.players[c.clubs[them]["squad"][0]]
        kick = lambda pl, team: effective_stats(t, pl, MatchContext(team_id=team, position="fly_half"))["goal_kicking"]
        self.club["people"]["attack"] = None
        mine, theirs = kick(p, self.me), kick(q, them)
        self.club["people"]["attack"] = {"name": "A B", "stars": 5, "perk": "kicker", "until": 2030}
        gain = staff.PERKS["attack"]["kicker"][1][4]
        self.assertAlmostEqual(kick(p, self.me), min(99, mine + gain), delta=1.01)
        self.assertEqual(kick(q, them), theirs)                      # yours only

    def test_hiring(self):
        from app.career import staff
        c = self.c
        row = staff.view(c)[1]
        self.assertEqual(len({x["perk"] for x in row["candidates"]}), len(row["candidates"]))
        cash, who = self.club["finance"]["cash"], row["candidates"][0]
        self.assertTrue(staff.hire(c, "defence", 0)["ok"])
        self.assertEqual(self.club["people"]["defence"]["name"], who["name"])
        self.assertEqual(self.club["finance"]["cash"], cash - who["cost"])
        self.club["finance"]["cash"] = 0
        self.assertFalse(staff.hire(c, "defence", 0)["ok"])

    # ── the ground ──
    def test_works_take_ten_weeks_and_never_add_a_seat(self):
        from app.career import club as C
        from app.career import ground
        c = self.c
        seats, day = self.club["capacity"], c.data["date"]
        self.assertEqual(seats, C.capacity_of(c.ds.stadiums[str(self.club["stadium_id"])]))
        before = {k: self.club["ground"][k] for k in ground.WORKS}
        for what in ground.WORKS:
            self.club["ground"][what] = 0
            self.assertTrue(ground.build(c, what)["ok"])
            self.assertFalse(ground.build(c, what)["ok"])             # one at a time there
        ground.week(c)
        self.assertEqual(self.club["ground"]["shop"], 0)
        shop = C.merch_week(c, self.club)
        try:
            c.data["date"] = "2099-01-01"
            ground.week(c)
        finally:
            c.data["date"] = day
        self.assertEqual({k: self.club["ground"][k] for k in ground.WORKS}, {k: 1 for k in ground.WORKS})
        self.assertGreater(C.merch_week(c, self.club), shop)
        self.assertEqual(self.club["facilities"]["hospitality"], 1)
        self.assertEqual(self.club["capacity"], seats)
        self.club["ground"].update(before)

    def test_every_club_has_the_seats_of_its_stadium(self):
        from app.career import club as C
        from app.career import ground
        c = self.c
        self.club["capacity"] += 5000                                 # as an older save could
        ground.true_seats(c)
        for club in c.clubs.values():
            if club.get("stadium_id"):
                self.assertEqual(club["capacity"], C.capacity_of(c.ds.stadiums.get(str(club["stadium_id"])) or {}))

    def test_funds_raise_the_wage_limit(self):
        from app.career import club as C
        c = self.c
        cap = self.club["cap"]
        for cash, extra in ((-500, 0), (1000, 200), (10 ** 6, round(cap * 0.25))):
            self.club["finance"]["cash"] = cash
            C.rich_season(c)
            self.assertEqual(C.wage_limit(self.club), cap + extra)
        self.club.pop("cap_extra")

    # ── what they wear ──
    def _wearing(self, temp, share):
        """The squad's baselayers at a forecast."""
        from unittest import mock

        from app.career import looks
        c = self.c
        t, f = user_match(c)
        fc = {"temp": temp, "baselayers": share, "gloves": 0, "roof_closed": False}
        with mock.patch.object(looks, "_forecast", lambda *_a: fc):
            return {q for q in self.club["squad"]
                    if looks.decide(c, t, f, self.me, c.players[q])["baselayer"]}

    def test_baselayers_come_with_the_cold(self):
        own = self._wearing(20, 0.0)                                  # who always wears one
        cool, cold, freezing = (self._wearing(x, y) - own for x, y in ((10, 0.15), (3, 0.7), (-1, 0.9)))
        self.assertLess(len(cool), len(cold))
        self.assertLess(len(cold), len(freezing) + 1)
        self.assertTrue(cool <= cold <= freezing)                     # the same players feel it first
        self.assertGreater(len(cold), len(self.club["squad"]) * 0.4)

    def _dressed(self, season, **forecast):
        """{pid: decide()} of the squad in the cold, in a season."""
        from unittest import mock

        from app.career import looks
        c = self.c
        t, f = user_match(c)
        fc = dict({"temp": -1, "baselayers": 0.9, "gloves": 0.3, "roof_closed": False}, **forecast)
        with mock.patch.object(looks, "_forecast", lambda *_a: fc), \
                mock.patch.object(type(c), "season", season):
            return {q: looks.decide(c, t, f, self.me, c.players[q]) for q in self.club["squad"]}

    def test_gloves_stop_after_2010(self):
        self.assertTrue(any(d["gloves"] for d in self._dressed("2009").values()))
        self.assertTrue(any(d["gloves"] for d in self._dressed("2010").values()))
        for season in ("2011", "2024"):
            self.assertFalse(any(d["gloves"] for d in self._dressed(season).values()))

    def test_baselayer_colours_come_from_the_kit(self):
        from unittest import mock

        from app.career import looks
        c = self.c
        t, f = user_match(c)
        colours, shorts = looks.kit_layers(c, t, f, self.me)
        self.assertGreaterEqual(len(colours), 2)
        for style, most in (("one", 1), ("two", 2), ("three", 3)):
            with mock.patch.object(looks, "team_style", lambda *_a: style), \
                    mock.patch.object(looks, "habit_of", lambda *_a: None):
                worn = [d["baselayer"] for d in self._dressed("2024").values()
                        if d["baselayer"] and not d["baselayer"].get("own")]
                again = [d["baselayer"] for d in self._dressed("2024").values()
                         if d["baselayer"] and not d["baselayer"].get("own")]
            self.assertEqual(worn, again)
            tops = {b["colour"] for b in worn}
            self.assertTrue(tops <= set(colours[:most]))
            self.assertEqual(len(tops), min(most, len(colours)))
            self.assertTrue(all(b["bottom"] in (None, shorts, b["colour"]) for b in worn))

    def test_a_few_do_not_care(self):
        """Neutral layers, the home kit's under the away shirt and the other
        way round: a few players, the same ones all season."""
        from collections import Counter
        from unittest import mock

        from app.career import looks
        c = self.c
        habits = Counter(looks.habit_of(c, p) for p in c.players.values())
        n = sum(habits.values())
        self.assertTrue(0.04 < habits["neutral"] / n < 0.10)
        self.assertTrue(0.03 < habits["home"] / n < 0.08)
        self.assertTrue(0.01 < habits["away"] / n < 0.05)
        t, f = user_match(c)
        fc = {"temp": 1, "baselayers": 9, "gloves": 0, "roof_closed": False}
        p = c.players[self.club["squad"][0]]
        other = {"color": "#0a643c"}                       # a kit he doesn't care about

        def worn(habit):
            with mock.patch.object(looks, "_forecast", lambda *_a: fc), \
                    mock.patch.object(looks, "team_style", lambda *_a: "one"), \
                    mock.patch.object(looks, "habit_of", lambda *_a: habit):
                return looks.decide(c, t, f, self.me, p, dict(p.base, skin_overlay=None), other)["baselayer"]["colour"]
        self.assertEqual(looks.colour_name(worn(None)), "green")
        for habit, i in (("home", 0), ("away", 1)):
            self.assertEqual(worn(habit), looks.kit_layers(c, t, f, self.me, looks._kit_number(c, t, self.me, i))[0][0])
        self.assertIn(looks.colour_name(worn("neutral")), looks.NEUTRALS)

    def test_the_crowd_follows_the_attendance(self):
        from app.career import calendar, club as C
        from app.career.session import apply_match_day
        from app.match_data_builder import _crowd
        from app.state import MatchConfig
        c = self.c
        f = next(x for x in c.league.fixtures if x.home == self.me and not x.played)
        info = calendar.pre_match(c, c.league, f)
        cfg = MatchConfig()
        apply_match_day(cfg, info)
        cfg.stadium = {"data": {"game_id": 0}}
        from backend import game_specific_variables as gsv
        cfg.stadium["data"]["game_id"] = next(iter(gsv.STADIUM_SLOTS))
        got = _crowd(cfg)                                  # expert mode or not
        self.assertEqual(got["fill"], round(info["attendance"] / info["capacity"], 3))
        low, high = (C.fans_in_colours({"popularity": n}, {"popularity": 50}) for n in (20, 90))
        self.assertTrue(low[0] < 0.3 < 0.6 < high[0])
        self.assertTrue(all(0 < a + b <= 1 for a, b in (low, high, C.fans_in_colours({"popularity": 100}, {"popularity": 100}))))

    def test_the_looks_of_the_ground(self):
        from app.career import dressing, ground
        from app.state import MatchConfig
        c, club = self.c, self.club
        g = ground.ensure(c)
        club["popularity"], honours = 45, c.data["honours"]
        c.data["honours"] = []
        try:
            self.assertEqual(ground.looks_view(c)["open"], ["white", "club"])
            ground.set_look(c, posts="gold")
            self.assertNotEqual(g.get("posts"), "gold")            # not won yet
            c.data["honours"] = [{"team": self.me, "result": "winner"}]
            ground.set_look(c, posts="gold", grass="bold")
            self.assertEqual((g["posts"], g["grass"]), ("gold", "bold"))
            f = next(x for x in c.league.fixtures if x.home == self.me)
            for look, end in (("gold", "black_gold.png"), ("club", "posts.png")):
                ground.set_look(c, posts=look)
                cfg = MatchConfig()
                dressing.prepare(c, f, cfg)
                self.assertTrue(cfg.posts.endswith(end))
            self.assertEqual(cfg.mowing["opacity"], 45)
        finally:
            c.data["honours"] = honours
            ground.set_look(c, posts="", grass="")

    def test_led_boards(self):
        from app.career import ground, sponsors
        c, club = self.c, self.club
        g = ground.ensure(c)
        g["led"], g["ads"], g["works"] = False, "static", []
        before = sponsors.worth(c, club, "board_1"), sponsors.worth(c, club, "shirt")
        self.assertFalse(ground.set_ads(c, "scrolling")["ok"])
        self.assertTrue(ground.build(c, "led")["ok"])
        ground._finish(c, club, g["works"][0])
        self.assertEqual((g["led"], g["ads"]), (True, "scrolling"))
        self.assertGreater(sponsors.worth(c, club, "board_1"), before[0])
        self.assertEqual(sponsors.worth(c, club, "shirt"), before[1])
        self.assertTrue(ground.set_ads(c, "static")["ok"])

    def test_layers_of_known_kits(self):
        from app.career import looks
        navy, white, red = (40, 44, 88), (235, 235, 232), (170, 10, 25)
        got, shorts = looks.layer_colours({"sleeves": navy, "shorts": white, "socks": red, "shirt": navy})
        self.assertEqual([looks.colour_name(x) for x in got], ["navy", "white", "red"])
        self.assertEqual(looks.colour_name(shorts), "white")
        got, _s = looks.layer_colours({z: (16, 16, 16) for z in looks.KIT_ZONES})
        self.assertEqual([looks.colour_name(x) for x in got], ["black", "white"])
        self.assertEqual(looks.zone_colours("/nowhere.png"), {})

    def test_another_kit_changes_the_layers_only(self):
        """The kit picked before kick-off: own layers and straps stay."""
        from unittest import mock

        from app.career import looks
        c = self.c
        t, f = user_match(c)
        p = c.players[self.club["squad"][0]]
        c.cc(p.pid)["look"] = {"straps": [{"part": "knee", "side": "left", "matches_left": 2, "why": "x"}]}
        record = dict(p.base, skin_overlay=["players/tattoos/mine.png"])
        fc = {"temp": -1, "baselayers": 9, "gloves": 0, "roof_closed": False}
        with mock.patch.object(looks, "_forecast", lambda *_a: fc), \
                mock.patch.object(looks, "team_style", lambda *_a: "one"):
            seen = []
            for colour in ("#0a643c", "#f0cd14"):
                looks.dress(c, t, f, self.me, p, record, {"color": colour})
                seen.append(list(record["skin_overlay"]))
        for layers in seen:
            self.assertEqual(layers[0], "players/tattoos/mine.png")
            self.assertEqual(layers[-1], "players/straps/knee_left.png")
        self.assertEqual(len(seen[0]), len(seen[1]))
        self.assertIn("0a643c", seen[0][1])
        self.assertIn("f0cd14", seen[1][1])
        c.cc(p.pid).pop("look")

    def test_no_baselayer_in_the_warm(self):
        from app.tournament import weather
        c = self.c
        seen = {}
        for f in c.league.fixtures:
            fc = weather.forecast(c.league, f, c.ds)
            seen.setdefault(fc["temp"] > 13, []).append(fc["baselayers"])
        self.assertEqual(max(seen[True]), 0.0)
        self.assertGreater(max(seen[False]), 0.3)

    def test_a_strap_where_he_was_hurt(self):
        """The part and side of the injury, once back, for some matches."""
        from app.career import features, looks
        from app.tournament.model import Condition
        c = self.c
        t, f = user_match(c)
        for i, (kind, part) in enumerate((("sprained knee", "knee"), ("pulled hamstring", "above_knee"),
                                          ("broken thumb", "wrist"), ("dislocated shoulder", "arm"))):
            p = c.players[self.club["squad"][i]]
            p.conditions.clear()
            p.conditions.append(Condition(kind="injury", matches_left=2, data={"type": kind, "side": "left"}))
            c.cc(p.pid)["look"] = {"pending_injury": {"type": kind, "matches": 2, "side": "left"}}
            features.straps_week(c, c.rng("s"))
            self.assertFalse(looks.decide(c, t, f, self.me, p)["straps"])        # still out
            p.conditions.clear()
            features.straps_week(c, c.rng("s"))
            strap = looks.decide(c, t, f, self.me, p)["straps"][0]
            self.assertEqual((strap["part"], strap["side"]), (part, "left"))
            self.assertGreaterEqual(strap["matches_left"], 3)
            record = dict(p.base)
            looks.dress(c, t, f, self.me, p, record)
            self.assertIn(f"players/straps/{part}_left.png", record["skin_overlay"])
            # hurt there again: still one strap
            c.cc(p.pid)["look"]["pending_injury"] = {"type": kind, "matches": 1, "side": "left"}
            features.straps_week(c, c.rng("s"))
            self.assertEqual(len(c.cc(p.pid)["look"]["straps"]), 1)

    # ── the market ──
    def _seller(self):
        """A player of another club you could buy now."""
        from app.career import market
        c = self.c
        for cid in c.league_clubs():
            if cid != self.me:
                for q in c.clubs[cid]["squad"]:
                    t = market.sign_terms(c, q)
                    if t["ok"] and t["fee"] > 60 and q not in c.data["market"].get("talks", {}):
                        return q
        self.fail("nobody to buy")

    def test_talks(self):
        from app.career import market
        c = self.c
        pid = self._seller()
        p, seller = c.players[pid], c.players[pid].team_id
        ask = market.price(c, p)
        out = market.offer(c, pid, ask * 0.1)
        self.assertTrue(out["ok"] and out["signed"] is False)
        self.assertEqual(market.talks(c, pid)["patience"], c.T["patience"] - 2)      # an insult
        self.assertEqual(p.team_id, seller)
        out = market.offer(c, pid, market.price(c, p))
        self.assertTrue(out["ok"], out)
        self.assertEqual(p.team_id, self.me)
        self.assertNotIn(pid, c.data["market"]["talks"])

    def test_out_of_patience(self):
        from app.career import market
        c = self.c
        pid = self._seller()
        for _ in range(3):
            market.offer(c, pid, 1)
        self.assertTrue(market.talks(c, pid)["off"])
        self.assertFalse(market.offer(c, pid, 10 ** 6)["ok"])
        self.assertNotEqual(c.players[pid].team_id, self.me)

    def test_a_low_offer_brings_the_price_down(self):
        from app.career import market
        c = self.c
        pid = self._seller()
        t = market._talk(c, pid, start=True)
        t.update(floor=round(t["ask"] * 0.8))
        full = market.price(c, c.players[pid])
        market.offer(c, pid, round(full * 0.7))
        self.assertLess(market.price(c, c.players[pid]), full)

    def test_targets_are_for_the_weak_spots(self):
        from app.career import market
        from app.career import players as P
        c = self.c
        spots = market.weak_spots(c)
        self.assertEqual(len(spots), 3)
        for s in spots:
            rows = market.targets(c, s["group"])
            self.assertEqual(len({r["pid"] for r in rows}), len(rows))
            for r in rows:
                p = c.players[r["pid"]]
                self.assertNotEqual(p.team_id, self.me)
                self.assertEqual(market.group_of(P.position(p)), s["group"])
                if r["kind"] == "cheap":
                    self.assertEqual(r["fee"], 0)

    def test_asking_more(self):
        from app.career import market
        c = self.c
        pid = self.club["squad"][-1]
        c.data["market"]["offers"] = [{"id": "x", "pid": pid, "club": "1", "club_name": "Paris", "fee": 100, "most": 120,
                                       "expires": "2099-01-01"}]
        self.assertTrue(market.haggle(c, "x")["ok"])
        self.assertEqual(c.data["market"]["offers"][0]["fee"], 115)
        market.haggle(c, "x")                                        # too much: gone
        self.assertEqual(c.data["market"]["offers"], [])


class NextSeason(unittest.TestCase):
    def test_signed_for_next_season(self):
        """From January, both ways; he plays on for his club until the summer."""
        from app.career import market
        c = club_career(seed=8)
        self.addCleanup(drop, c)
        me = c.user_club
        c.clubs[me]["finance"]["cash"] = 50000
        ending = [q for x in c.league_clubs() if x != me for q in c.clubs[x]["squad"]
                  if market.ends_this_season(c, c.players[q])]
        self.assertTrue(ending)
        self.assertFalse(any(market.presign_terms(c, q)["ok"] for q in ending))        # July
        c.data["date"] = "2024-02-10"
        pid = next(q for q in ending if market.presign_terms(c, q)["ok"])
        old = c.players[pid].team_id
        self.assertTrue(market.presign(c, pid, 2)["ok"])
        self.assertFalse(market.presign(c, pid, 2)["ok"])
        self.assertFalse(market.sign_terms(c, pid)["ok"])
        self.assertEqual(c.players[pid].team_id, old)
        self.assertEqual([p.pid for p in market.coming(c, me)], [pid])
        # and one of yours leaves the same way
        mine = c.clubs[me]["squad"][3]
        c.cc(mine)["contract"]["until"] = int(c.season)
        c.cc(mine)["next"] = {"club": old, "wage": 100, "years": 2}
        self.assertFalse(market.renew(c, mine, 2)["ok"])
        market.expire_contracts(c, c.rng("x"))
        self.assertEqual((c.players[pid].team_id, c.players[mine].team_id), (me, old))
        self.assertGreater(c.cc(pid)["contract"]["until"], int(c.season))
        self.assertFalse(c.cc(pid).get("next") or c.cc(mine).get("next"))

    def test_clubs_buy_from_each_other(self):
        from app.career import market
        c = club_career(seed=9)
        self.addCleanup(drop, c)
        mine = set(c.clubs[c.user_club]["squad"])
        for cid in c.league_clubs():
            c.clubs[cid]["finance"]["cash"] = 9000
        rng, moved = c.rng("buy"), 0
        for cid in c.league_clubs():
            if cid == c.user_club:
                continue
            cash = c.clubs[cid]["finance"]["cash"]
            p = market.ai_buy(c, cid, rng)
            if p:
                moved += 1
                self.assertEqual(p.team_id, cid)
                self.assertIn(p.pid, c.clubs[cid]["squad"])
                self.assertEqual(sum(p.pid in x["squad"] for x in c.clubs.values() if x["kind"] != "nation"), 1)
                self.assertLess(c.clubs[cid]["finance"]["cash"], cash)
        self.assertGreater(moved, 2)
        self.assertEqual(set(c.clubs[c.user_club]["squad"]), mine)


class ChampionsCup(unittest.TestCase):
    def test_the_cup(self):
        c = club_career(seed=3)
        self.addCleanup(drop, c)
        cup = next(t for t in c.tournaments if t.template.get("cup_money"))
        self.assertEqual(len(cup.teams), 16)
        mine = [x for x in cup.teams if c.clubs[x]["kind"] == "club"]
        self.assertEqual(len(mine), 6)
        for tid in cup.teams:
            self.assertGreaterEqual(len(c.clubs[tid]["squad"]), 23, tid)
        # nobody plays twice within two days
        days = {}
        for t in c.tournaments:
            for f in t.fixtures:
                for tid in (f.home, f.away):
                    if tid in mine and f.date:
                        days.setdefault(tid, []).append(date.fromisoformat(f.date[:10]))
        for tid, ds in days.items():
            ds.sort()
            self.assertTrue(all((b - a).days > 2 for a, b in zip(ds, ds[1:])), tid)

    def test_not_everywhere(self):
        """No cup in the World League; nor for a league that has none."""
        from app.career import cup, worldleague
        from app.career.tuning import DEFAULTS
        wl = worldleague.create(store(), {"mode": "world_league", "club": "10101", "start_season": "2024"}, DEFAULTS, seed=2)
        self.addCleanup(drop, wl)
        self.assertFalse(cup.plays(wl))
        self.assertFalse(any(c["kind"] == "guest" for c in wl.clubs.values()))


class OldSave(unittest.TestCase):
    def test_a_save_from_before(self):
        """No staff, stands, talks nor record in the file: opened and played."""
        from app.career import calendar, views
        from app.career.model import Career
        from app.career.session import CareerSession
        s = CareerSession(club_career(seed=4))
        c = s.career
        for club in c.clubs.values():
            club.pop("people", None)
            club.pop("ground", None)
        for key in ("staff_market", "manager", "rival", "rivals", "goal", "goal_result", "story", "story_log", "seasons",
                    "legends", "last_places", "rested", "bet"):
            c.data.pop(key, None)
        c.data["market"].pop("talks", None)
        for key in ("goal_money", "cup", "patience", "shop_cost"):
            c.data["tuning"].pop(key)
        s.save()
        s.close()
        s = CareerSession.load(c.id, store())
        self.addCleanup(drop, s.career)
        c = s.career
        self.assertIsInstance(c, Career)
        self.assertEqual(set(c.clubs[c.user_club]["people"]), {"attack", "defence", "fitness", "recruitment"})
        for name in ("home", "transfers", "targets", "club", "staff", "ground", "grounds", "hall", "todo"):
            self.assertIn(name, views.VIEWS)
            s.view(name)
        for _ in range(2):
            calendar.advance(c)
            t, f = s.due()
            s.simulate(t, f)
        self.assertEqual(sum(views.VIEWS["hall"](c)[k] for k in "wdl"), 2)


if __name__ == "__main__":
    unittest.main()
