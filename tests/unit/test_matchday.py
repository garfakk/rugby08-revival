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


def test_23_needs_six_front_row_players():
    where = {i: ["prop"] if i < 5 else ["centre"] for i in range(23)}
    ids = list(range(23))
    assert matchday.squad(ids, 23, where.get) == ids[:22]
    where[22] = ["centre", "hooker"]                            # any of his positions counts
    assert matchday.squad(ids, 23, where.get) == ids
    assert matchday.squad(ids, 22, where.get) == ids[:22]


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


def test_no_23rd_without_front_row_cover(ds):
    t = _tournament(ds)
    for p in t.players.values():
        if p.team_id == "10001" and p.pid not in t.teams["10001"].selection["players"][:5]:
            for key in ("position1", "position2", "position3"):
                if matchday.FRONT_ROW & {p.base.get(key)}:
                    p.base[key] = "second_row"
    assert len(selection.auto_select(t, "10001")["players"]) == 22


def test_a_lineup_of_22_gets_a_23rd_only_when_the_law_allows_him(ds):
    t = engine.create_tournament(ds, copy.deepcopy(TEMPLATE), "2024", seed=5)
    front = selection._positions_of(t)
    for tid in t.teams:
        sel = selection.auto_select(t, tid)
        out = selection.resized(t, tid, dict(sel, players=sel["players"][:22], positions=sel["positions"][:22]))
        assert not matchday.lacks_front_row(out["players"], front)
        assert len(out["players"]) >= len(sel["players"])
