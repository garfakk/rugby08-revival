"""app/matchday.py: squads of 23 (from the season they came in, with six
front-row players) or 22, through the match data, tournaments and the roster."""
import copy

import pytest

from app import matchday
from app.tournament import engine, lineups, selection
from shared.user_prefs import user_prefs
from tests.unit.test_tournament import TEMPLATE


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setattr(user_prefs, "squad_23", True)


def test_the_23rd_came_with_the_seasons():
    assert [matchday.in_era(s, "club") for s in ("2009", "2010", "2024")] == [False, True, True]
    assert [matchday.in_era(s, "international") for s in ("2008", "2012", "2013")] == [False, False, True]
    assert matchday.in_era("", "club")


def test_match_size(monkeypatch):
    new, old = ("2024", "international"), ("2008", "international")
    assert matchday.match_size(None, [new, new]) == 23
    assert matchday.match_size(None, [new, old]) == 22          # an old side: both have 22
    assert matchday.match_size(True, [new, old]) == 23
    assert matchday.match_size(False, [new, new]) == 22
    monkeypatch.setattr(user_prefs, "squad_23", False)
    assert matchday.match_size(True, [new, new]) == matchday.largest() == 22


def test_a_23_is_given_its_six_front_row_players():
    where = {i: ["prop"] if i < 5 else ["centre"] for i in range(23)}
    where.update({30: ["winger"], 31: ["prop"], 32: ["hooker"]})
    ids = list(range(23))
    # the 23rd makes way, for a hooker first (the squad has none on the bench)
    assert matchday.squad(ids, 23, where.get, [30, 31, 32]) == ids[:22] + [32]
    assert matchday.squad(ids[:22], 23, where.get, [30, 31, 32]) == ids[:22] + [32]
    where[4] = ["centre"]                                       # two short: 22 and 23
    assert matchday.squad(ids, 23, where.get, [30, 31, 32]) == ids[:21] + [31, 32]
    where[4] = ["prop"]
    where[21] = ["centre", "hooker"]                            # any of his positions counts
    assert matchday.squad(ids, 23, where.get, [30, 31, 32]) == ids      # the 23rd is a centre: allowed
    assert matchday.squad(ids[:22], 23, where.get, [30, 31]) == ids[:22] + [30]
    assert matchday.squad(ids, 22, where.get, [31]) == ids[:22]
    where[21] = ["centre"]
    assert matchday.squad(ids, 23, where.get, [30]) == ids      # nobody in the team: still 23


def _tournament(ds, season="2024", **options):
    return engine.create_tournament(ds, copy.deepcopy(TEMPLATE), season, humans=["10001"], seed=1,
                                    options=options)


def test_tournament_squads(ds, monkeypatch):
    t = _tournament(ds)
    sel = t.teams["10001"].selection
    assert len(sel["players"]) == len(sel["positions"]) == len(set(sel["players"])) == 23
    assert selection.validate(t, "10001", sel)[0] == []
    old = _tournament(ds, law_squad_23=False)
    assert {len(e.selection["players"]) for e in old.teams.values()} == {22}
    monkeypatch.setattr(user_prefs, "squad_23", False)
    selection.prepare(t, "10001")
    assert len(t.teams["10001"].selection["players"]) == 22


def test_a_saved_lineup_of_22_gets_its_23rd(ds):
    t = _tournament(ds)
    entry = t.teams["10001"]
    sel = dict(entry.selection, players=entry.selection["players"][:22],
               positions=entry.selection["positions"][:22])
    lineups.set_default(entry, sel)
    selection.prepare(t, "10001")
    now = entry.selection["players"]
    assert now[:22] == sel["players"] and len(set(now)) == 23
    assert len(lineups.default(entry)["players"]) == 22         # the saved one is left alone


def _front_row_left(t, tid, keep):
    """Only `keep` of the team's players are front-row ones."""
    for p in t.players.values():
        if p.team_id == tid and p.pid not in keep:
            for key in ("position1", "position2", "position3"):
                if matchday.FRONT_ROW & {p.base.get(key)}:
                    p.base[key] = "second_row"


def test_always_23_even_without_front_row_cover(ds):
    t = _tournament(ds)
    _front_row_left(t, "10001", t.teams["10001"].selection["players"][:5])
    assert len(selection.auto_select(t, "10001")["players"]) == 23


def test_a_short_front_row_is_completed_before_the_match(ds):
    t = _tournament(ds)
    entry, front = t.teams["10001"], selection._positions_of(t)
    props = [p for p in entry.squad if matchday.FRONT_ROW & set(front(p))]
    others = [p for p in entry.squad if p not in props]
    pids = props[:3] + others[:20]
    sel = dict(entry.selection, players=pids)
    errors, _warnings = selection.validate(t, "10001", sel)
    assert any("front-row" in e for e in errors)
    lineups.set_default(entry, sel)
    changes = selection.prepare(t, "10001")
    now = entry.selection
    assert len(now["players"]) == len(now["positions"]) == len(set(now["players"])) == 23
    assert not matchday.lacks_front_row(now["players"], front) and now["players"][:15] == pids[:15]
    assert {b for _a, b in changes} <= set(props)


def test_a_lineup_of_22_always_gets_a_23rd(ds):
    t = engine.create_tournament(ds, copy.deepcopy(TEMPLATE), "2024", seed=5)
    front = selection._positions_of(t)
    for tid, entry in t.teams.items():
        sel = selection.auto_select(t, tid)
        out = selection.resized(t, tid, dict(sel, players=sel["players"][:22], positions=sel["positions"][:22]))
        assert len(set(out["players"])) == len(out["positions"]) == 23
        assert not matchday.lacks_front_row(out["players"], front) or matchday.front_row_count(entry.squad, front) < 6
