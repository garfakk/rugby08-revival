"""app/tournament/session.py: what the tournament screens drive — saving on
every step, one level of undo, the pre-match crash snapshot, forfeits and
manual results."""
import copy

import pytest

from app.tournament import bridge, persistence, standings
from app.tournament.session import TournamentSession
from backend import game_specific_variables as gsv
from shared.user_prefs import user_prefs

TEMPLATE = {
    "id": "mini_cup", "name": "Mini Cup", "venue": "neutral",
    "stages": [{"id": "pools", "name": "Pool", "kind": "round_robin", "legs": 1}],
    "participants": {"default": {"pools": {"A": ["10002", "10001", "1015", "1010"]}}},
}
HUMAN = "10002"


@pytest.fixture
def session(ds, data_dir):
    return TournamentSession.new(ds, copy.deepcopy(TEMPLATE), "2024", humans=[HUMAN], seed=11)


def _game_result(home_tries, away_tries):
    def side(key, tries):
        rows = [{"id": rid, "tries": 0, "tackles": 0} for rid in gsv.players_roster_id[key]]
        for row in rows[:tries]:
            row["tries"] = 1
        return {"players": rows, "stats": {}}
    return {"team_A": side("team_A", home_tries), "team_B": side("team_B", away_tries)}


def test_new_session_is_saved(session):
    assert [s["id"] for s in persistence.list_saves()] == [session.t.id]
    assert not session.can_undo()


def test_advance_and_undo(session, ds):
    played_before = sum(f.played for f in session.t.fixtures)
    session.advance_to_human()
    fixture = session.human_fixture()
    assert fixture is not None and fixture.involves(HUMAN)
    if sum(f.played for f in session.t.fixtures) > played_before:
        assert session.can_undo()
        assert session.undo()
        assert sum(f.played for f in session.t.fixtures) == played_before
        reloaded = TournamentSession.load(session.t.id, ds)
        assert reloaded.t.to_dict() == session.t.to_dict()
    assert session.undo() is False                       # one level only


def test_begin_and_finish_game(session, monkeypatch):
    monkeypatch.setattr(user_prefs, "wind_mode", "advanced", raising=False)
    session.advance_to_human()
    fixture = session.human_fixture()
    cfg, repairs = session.begin_game(fixture)
    assert persistence.has_snapshot(session.t.id, "prematch")    # crash during the game: recoverable
    assert cfg.wind_power is not None
    again, _ = session.begin_game(fixture)
    assert (again.wind_power, again.wind_dir_deg) == (cfg.wind_power, cfg.wind_dir_deg)  # seeded
    done = session.finish_game(fixture, _game_result(3, 0))
    assert done[0] is fixture and fixture.played
    assert (fixture.result.home.points, fixture.result.away.points) == (15, 0)
    assert not persistence.has_snapshot(session.t.id, "prematch")
    assert all(f.played for f in session.t.fixtures_on(fixture.day))   # rest of the day simulated


def test_undo_last_match_survives_later_rounds(session, ds):
    """Expert mode: back to just before your last match was decided, even
    after the next rounds were simulated (one level)."""
    assert not session.can_undo_match()
    session.advance_to_human()
    fixture = session.human_fixture()
    session.begin_game(fixture)

    def state(t):
        return {k: v for k, v in copy.deepcopy(t.to_dict()).items() if k != "updated"}   # the save's time
    before = state(session.t)
    session.finish_game(fixture, _game_result(3, 0))
    session.advance_to_human()                     # replaces the ordinary undo point
    assert session.can_undo_match()
    assert [f.id for f in session.last_match_undone()][-1] == fixture.id
    assert session.undo_match()
    assert state(session.t) == before
    again = session.human_fixture()
    assert again.id == fixture.id and not again.played
    assert state(TournamentSession.load(session.t.id, ds).t) == before
    assert not session.can_undo_match() and session.undo_match() is False


def test_simulating_your_match_can_be_undone(session):
    session.advance_to_human()
    fixture = session.human_fixture()
    session.simulate(fixture)
    assert session.last_match_undone()[0].id == fixture.id
    session.undo_match()
    assert session.human_fixture().id == fixture.id


def test_standard_wind_leaves_game_wind(session, monkeypatch):
    monkeypatch.setattr(user_prefs, "wind_mode", "standard", raising=False)
    session.advance_to_human()
    cfg, _ = session.begin_game(session.human_fixture())
    assert cfg.wind_power is None
    session.abandon_game()
    assert not persistence.has_snapshot(session.t.id, "prematch")


def test_forfeit(session):
    session.advance_to_human()
    fixture = session.human_fixture()
    session.forfeit(fixture, HUMAN)
    assert fixture.played and fixture.result.winner_id() != HUMAN
    stage = session.t.stage("pools")
    row = {r.team_id: r for r in standings.group_table(session.t, stage, stage.group("A"))}[HUMAN]
    assert row.lost >= 1


def _forced_game(session, home_tries, away_tries, winner_of, forfeit=False, result=True):
    session.advance_to_human()
    fixture = session.human_fixture()
    session.begin_game(fixture)
    winner = winner_of(fixture)
    game = _game_result(home_tries, away_tries) if result else None
    session.finish_forced(fixture, game, winner, forfeit)
    assert fixture.played and fixture.result.winner_id() == winner
    assert not persistence.has_snapshot(session.t.id, "prematch")
    return fixture


def test_forced_win_keeps_a_winning_score(session):
    f = _forced_game(session, 3, 0, lambda f: f.home)
    assert (f.result.home.points, f.result.away.points) == (15, 0)
    assert not f.result.extra.get("forced")


def test_forced_win_overturns_a_loss(session):
    f = _forced_game(session, 0, 3, lambda f: f.home)
    assert f.result.home.penalty_tries == 3 and f.result.home.points == 21
    assert f.result.away.points == 15 and f.result.extra["forced"]


def test_forced_win_overturns_a_draw(session):
    f = _forced_game(session, 1, 1, lambda f: f.home)
    assert (f.result.home.points, f.result.away.points) == (12, 5)


def test_forced_forfeit_is_a_walkover(session):
    f = _forced_game(session, 3, 0, lambda f: f.away, forfeit=True)
    assert f.result.decided_by == "forfeit"


def test_forced_result_left_early(session):
    f = _forced_game(session, 0, 0, lambda f: f.home, result=False)
    assert f.result.decided_by == "forfeit"


def test_simulate_human_fixture_and_to_end(session):
    session.advance_to_human()
    session.simulate(session.human_fixture())
    session.simulate_to_end()
    assert session.t.finished
    assert session.can_undo()


def test_set_selection_and_auto_select(session):
    entry = session.t.teams[HUMAN]
    players = list(reversed(entry.selection["players"]))
    errors, warnings = session.set_selection(HUMAN, players)
    assert errors == [] and session.t.teams[HUMAN].selection["manual"]
    assert warnings                                              # reversed: out of position
    sel = session.auto_select(HUMAN)
    assert sel["manual"] and len(sel["players"]) == 23
    assert persistence.load(session.t.id).teams[HUMAN].selection == sel


def test_double_forfeit_both_sides_lose(ds, data_dir):
    s = TournamentSession.new(ds, copy.deepcopy(TEMPLATE), "2024", humans=["10002", "10001"], seed=11)
    while True:
        s.advance_to_human()
        fixture = s.human_fixture()
        if {fixture.home, fixture.away} == {"10002", "10001"}:
            break
        s.simulate(fixture)
    s.forfeit(fixture, None)                       # both managed, match left
    r = fixture.result
    assert fixture.played and r.winner_id() is None and r.score_text() == "0-0 (forfeit)"
    stage = s.t.stage("pools")
    rows = {row.team_id: row for row in standings.group_table(s.t, stage, stage.group("A"))}
    for tid in ("10002", "10001"):
        assert rows[tid].form[-1] == "L"
    assert rows["10002"].lost + rows["10002"].won + rows["10002"].drawn == rows["10002"].played
    assert rows["10002"].drawn == sum(1 for f in rows["10002"].form if f == "D")


def test_double_forfeit_knockout_sends_one_team_through(ds, data_dir):
    final = {"id": "ko_only", "name": "KO", "venue": "neutral",
             "stages": [{"id": "pools", "name": "Pool", "kind": "round_robin", "legs": 1},
                        {"id": "ko", "name": "Final", "kind": "knockout", "rounds": [
                            {"id": "final", "name": "Final", "final": True,
                             "ties": [["pools:A1", "pools:A2"]]}]}],
             "participants": {"default": {"pools": {"A": ["10002", "10001"]}}}}
    s = TournamentSession.new(ds, final, "2024", humans=["10002", "10001"], seed=11)
    s.advance_to_human()
    s.simulate(s.human_fixture())                  # the pool match
    s.advance_to_human()
    fixture = s.human_fixture()
    assert fixture.knockout
    s.forfeit(fixture, None)
    assert fixture.result.winner_id() in ("10002", "10001")
    assert s.t.champion == fixture.result.winner_id()
