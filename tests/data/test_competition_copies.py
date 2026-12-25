"""COPY on a competition of the data: every one gives a design of the user's
own that can be played, with as many games as the real one."""
import copy

import pytest

from app.tournament import custom as C, engine, formats
from conftest import REAL_DATA, point_config

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def real_ds(real_raw):
    from app.state import DataStore
    return DataStore(copy.deepcopy(real_raw))


@pytest.fixture(scope="module")
def templates():
    mp = pytest.MonkeyPatch()
    point_config(mp, data_dir=REAL_DATA)
    try:
        return formats.load_templates(edits=False)
    finally:
        mp.undo()


def test_every_copy_is_playable_and_as_long_as_the_original(real_ds, templates):
    wrong = []
    for tid, tpl in templates.items():
        if not C.can_copy(tpl):
            continue
        d = C.copy_of_template(real_ds, tid, tpl)
        errors = [m for _k, m, s in C.problems(real_ds, d) if s == "error"]
        eds = [e for es in formats.editions(real_ds, {tid: tpl}).values() for e in es]
        t = eds and engine.create_tournament(real_ds, copy.deepcopy(eds[0].template), eds[0].season,
                                             eds[0].participants, humans=[], seed=1)
        games = len(t.fixtures) if t else None
        if errors or (games is not None and games != C.match_count(d)):
            wrong.append((tid, errors, games, C.match_count(d)))
        print(tid, d["season"], d["format"], [len(g["teams"]) for g in d["groups"]], d["legs"], d["playoff_teams"],
              d["qualify"], d["best_extra"], d["seeding"], d["third_place"], d["venue"], d["knockout_venue"],
              len(d["venues"]), d["final_stadium"], d["start"], d["every"], d["discipline"])
    assert wrong == []


@pytest.mark.parametrize("tid", ["rwc_2023", "heineken_cup_2008", "top_14", "tri_nations_2008"])
def test_a_copy_plays_to_a_champion(real_ds, templates, tid):
    d = C.copy_of_template(real_ds, tid, templates[tid])
    tpl = C.compile_template(d, "my_copy")
    assert tpl["discipline"] == templates[tid]["discipline"]
    parts = engine.default_participants(tpl, d["season"])
    t = engine.create_tournament(real_ds, tpl, d["season"], parts, humans=[], seed=3)
    engine.simulate_to_end(t)
    assert t.finished and t.champion in C.all_teams(d)
