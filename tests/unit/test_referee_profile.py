"""What a referee is like (app/referee_profile.py), who gets the close calls,
and what he remembers of a team in a tournament (tournament/officials.py)."""
import copy
import json
import os

import pytest

from app import referee_profile as P
from app import referees as R
from app.tournament import bridge, engine, officials
from app.tournament.model import MatchResult, PlayerLine, SideResult
from app.tournament.session import TournamentSession
from backend import referee as B
from shared.config import config
from shared.user_prefs import user_prefs
from conftest import REAL_DATA

TEMPLATE = {
    "id": "ref_cup", "name": "Ref cup", "venue": "home", "season": "2024",
    "stages": [{"id": "pools", "name": "Pool", "kind": "round_robin", "legs": 2}],
    "participants": {"default": {"pools": {"A": ["10002", "10001", "1015", "1010"]}}},
}
ME = "10002"


@pytest.fixture
def expert(monkeypatch):
    monkeypatch.setattr(user_prefs, "expert_mode", True)
    monkeypatch.setattr(user_prefs, "referee_strictness", True)


@pytest.fixture
def pool(ds, data_dir, expert, monkeypatch):
    refs = {"homer": R.normalise({"name": "Homer", "home_lean": 4, "rules": {"ref_strictness": 90}}),
            "fair": R.normalise({"name": "Fair", "rules": {"ref_strictness": 97}})}
    monkeypatch.setattr(R, "load", lambda: refs)
    monkeypatch.setattr(ds, "referees", refs, raising=False)
    return refs


@pytest.fixture
def session(ds, pool):
    s = TournamentSession.new(ds, copy.deepcopy(TEMPLATE), "2024", humans=[ME], seed=5)
    s.t.options["referee"] = "fair"
    return s


def play(t, f, yellow=None, red=None, shots=None):
    """Record a result of `f`: the team with a card, the one given `shots` at goal."""
    sides = []
    for tid in (f.home, f.away):
        pid = t.teams[tid].squad[0]
        sides.append(SideResult(tid, [PlayerLine(pid, yellow_cards=int(tid == yellow), red_cards=int(tid == red),
                                                 penalties_attempted=4 if tid == shots else 0)]))
    engine.record_result(t, f, MatchResult(*sides))


# ── the profile ──────────────────────────────────────────────────────────

def test_levels_follow_the_rules():
    soft, hard = ({"ref_strictness": n, "ref_high_tackle": n, "ref_advantage": a, "ref_offside": o}
                  for n, a, o in ((80, 30, 0.3), (100, 15, -0.3)))
    assert P.levels(soft) == {"strict": 1, "ruck": 1, "offside": 1, "tackle": 1, "advantage": 5}
    assert P.levels(hard) == {"strict": 5, "ruck": 4, "offside": 5, "tackle": 5, "advantage": 1}
    assert [n for _l, n in P.bars({"rules": soft, "home_lean": 2})] == [1, 1, 1, 1, 5, 3]
    assert P.levels({"ref_strictness": "junk"})["strict"] >= 1
    assert P.lean({"home_lean": 99}) == 4 and P.lean({"home_lean": "x"}) == 0


def test_favour_and_its_rules():
    homer = {"home_lean": 4}
    assert P.favour(homer) == 16 and P.favour(homer, crowd=0.5) == 8 and P.favour(homer, neutral=True) == 0
    assert P.favour(homer, neutral=True, terms=(-3, 3)) == -24 == -P.MAX_FAVOUR
    assert P.favour(None, terms=(3, -3)) == 0                       # the game's own: neutral
    assert P.bias_rules(12) == {"ref_bias_home": 88, "ref_bias_away": 104}
    assert P.bias_rules(-12) == {"ref_bias_home": 104, "ref_bias_away": 88}
    assert P.bias_rules(0) == {}


def test_real_people_are_fair():
    """The pack's real referees: no lean, no grudge, whistling alike."""
    with open(os.path.join(REAL_DATA, "referees", "referees.json"), encoding="utf-8") as fh:
        real = [r for r in map(R.normalise, json.load(fh).values()) if r["real"]]
    assert {r["name"] for r in real} == {"Wayne Barnes", "Jaco Peyper", "Nigel Owens"}
    for r in real:
        assert "Home bias" not in dict(P.bars(r)) and P.favour(dict(r, home_lean=4), terms=(-3, 3)) == 0
    assert len({P.levels(r["rules"])["strict"] for r in real}) == 1


def test_a_real_referee_holds_no_grudge(session, pool):
    pool["fair"]["real"] = True
    mine = [f for f in session.t.fixtures if f.involves(ME)]
    play(session.t, mine[0], red=ME)
    brief = officials.briefing(pool, session.t, mine[1])
    assert brief["favour"] == brief["home"]["terms"] == brief["away"]["terms"] == 0


def test_the_bias_reaches_the_mission(monkeypatch, expert):
    refs = {"homer": R.normalise({"name": "Homer", "home_lean": 4, "rules": {"ref_strictness": 90}})}
    md = {"referee": R.match_data(refs, "homer", favour=P.favour(refs["homer"]))}
    assert B.mission_rules(md) == {"ref_strictness": "90", "ref_bias_home": "84", "ref_bias_away": "105"}
    monkeypatch.setattr(user_prefs, "referee_strictness", False)     # all whistle the same
    assert B.mission_rules(md) == {} and not P.active()


def test_an_edited_pack_referee_keeps_the_lean(tmp_path, monkeypatch):
    (tmp_path / "referees").mkdir()
    (tmp_path / "referees" / "referees.json").write_text(json.dumps({"a": {"name": "A", "home_lean": 3}}))
    monkeypatch.setattr(config, "mod_data_directory", str(tmp_path))
    monkeypatch.setattr(config, "directory_user_edits", str(tmp_path / "edits"))
    R.save("a", dict(R.load()["a"], name="B"))
    assert "home_lean" not in json.load(open(R.edits_file()))["a"]
    assert R.load()["a"]["home_lean"] == 3 and R.load()["a"]["name"] == "B"


# ── his memory ───────────────────────────────────────────────────────────

def test_cards_make_a_grudge_and_undoing_forgets_it(session, pool):
    t = session.t
    mine = [f for f in t.fixtures if f.involves(ME)]
    brief = officials.briefing(pool, t, mine[0])
    assert brief["id"] == "fair" and brief["favour"] == 0 and brief["home"]["matches"] == 0
    play(t, mine[0], red=ME)
    assert mine[0].result.extra["referee"] == "fair"
    assert officials.record(t, "fair", ME) == {"matches": 1, "wins": 0, "yellows": 0, "reds": 1, "terms": -2}
    nxt = mine[1]
    brief = officials.briefing(pool, t, nxt)
    sign = 1 if nxt.home == ME else -1
    other = brief["away" if nxt.home == ME else "home"]["terms"]
    assert brief["favour"] * sign == P.TERMS_STEP * (-2 - other)
    assert officials.record(t, "homer", ME)["matches"] == 0            # the other one saw nothing
    mine[0].result = None
    assert officials.record(t, "fair", ME)["terms"] == 0


def test_one_sided_and_clean_matches(session):
    t = session.t
    mine = [f for f in t.fixtures if f.involves(ME)]
    other = mine[0].away if mine[0].home == ME else mine[0].home
    play(t, mine[0], shots=other)                                     # four shots at goal given away
    assert officials.record(t, "fair", ME)["terms"] == -1 and officials.record(t, "fair", other)["terms"] == 1
    for f in mine[1:]:
        play(t, f, yellow=ME)
    assert officials.record(t, "fair", ME)["terms"] == -officials.WORST


def test_a_played_match_keeps_its_referee(session, ds):
    t = session.t
    f = t.fixtures[0]
    play(t, f)
    t.options["referee"] = "homer"
    assert bridge.fixture_referee(ds, t, f) == "fair" and bridge.fixture_referee(ds, t, t.fixtures[1]) == "homer"


def test_a_referee_is_always_drawn_and_the_card_follows_the_setting(session, ds, monkeypatch):
    t, f = session.t, session.t.fixtures[0]
    assert bridge.referee_briefing(ds, t, f)
    t.options["referee"] = ""                                         # an older tournament: drawn
    drawn = bridge.referee_briefing(ds, t, f)["id"]
    assert drawn in ds.referees
    play(t, f)
    assert f.result.extra["referee"] == drawn
    t.options["referee"] = "fair"
    monkeypatch.setattr(user_prefs, "referee_strictness", False)
    assert bridge.referee_briefing(ds, t, t.fixtures[1]) is None


def test_the_match_gets_what_the_card_says(session, ds, monkeypatch):
    from app.match_data_builder import build_match_data
    t = session.t
    t.options.update(referee="homer", crowd_size="half")
    monkeypatch.setattr(user_prefs, "crowd", "2d")
    f = next(f for f in t.fixtures if f.home == ME)
    engine.prepare_fixture(t, f)
    assert bridge.referee_briefing(ds, t, f)["favour"] == 8            # half a ground, half its weight
    md = build_match_data(ds, bridge.to_match_config(ds, t, f))
    assert md["referee"]["rules"] == {"ref_strictness": 90, "ref_bias_home": 92, "ref_bias_away": 102}


def test_kit_names():
    assert R.kit_names("referees/kits/rwc2007_red.png") == ("World Cup", "2007 Red")
    assert R.kit_label("referees/kits/irb2009_orange.png") == "World Rugby 2009 Orange"
    assert R.kit_label("referees/kits/my kit.png") == "My Kit"


def test_tournament_referees_are_expert_mode_only(ds, session, monkeypatch):
    from app.tournament import bridge
    f = engine.next_human_fixture(session.t)
    assert bridge.to_match_config(ds, session.t, f).referee == "fair"
    monkeypatch.setattr(user_prefs, "expert_mode", False)
    assert bridge.to_match_config(ds, session.t, f).referee == R.STOCK
    assert bridge.referee_briefing(ds, session.t, f) is None
