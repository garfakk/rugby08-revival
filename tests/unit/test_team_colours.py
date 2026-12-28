"""The teams' colours (app/team_colours.py) and the game's teaminfo.xml
(backend/team_colours.py)."""
import glob
import json
import os

import pytest

from app import team_colours as TC
from backend import game_files_processor as GFP
from backend import team_colours as B
from backend.game_specific_variables import teams_id
from conftest import REAL_DATA, point_config
from shared.shirt_names import parse_color


pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(REAL_DATA, "team_colours.json")), reason="no data folder")


@pytest.fixture(autouse=True)
def real_data(monkeypatch):
    point_config(monkeypatch, data_dir=REAL_DATA)


def _teams():
    for path in glob.glob(os.path.join(REAL_DATA, "teams", "*", "*.json")):
        with open(path, encoding="utf-8") as fh:
            yield from json.load(fh).items()


def test_every_team_has_two_clear_colours_that_rarely_change():
    for tid, seasons in _teams():
        entries = TC._pack().get(tid)
        assert entries, tid
        assert len(entries) <= 2 and "from" not in entries[0]
        for season in seasons:
            main, second = TC.rgb(tid, season)
            assert B.distance(main, second) >= 25, (tid, season)


def test_a_new_era_starts_at_its_season():
    assert TC.of("10101", "2009")["primary"] == TC.of("10101", "2010")["secondary"]
    assert TC.of("999999", "2024") == {} and TC.rgb("999999", "2024") == []


def test_paris_supporters_wear_mostly_pink():
    main, second = TC.rgb("10102", "2026")
    assert main[2] > main[0] and TC.crowd_rgb("10102", "2026") == [second, main]      # the minimap stays blue
    assert TC.crowd_rgb("10101", "2026") == TC.rgb("10101", "2026")


def test_the_editors_choice_covers_the_seasons_with_the_same_colour():
    w = {"2009": {}, "2010": {}, "2024": {}}
    TC.set_own(w, "10101", "2024", "primary", "#00ff00")
    assert "colours" not in w["2009"] and w["2010"]["colours"] == w["2024"]["colours"] == {"primary": "#00ff00"}
    assert TC.of("10101", "2024", w["2024"])["secondary"] == TC.of("10101", "2024")["secondary"]
    TC.set_own(w, "10101", "2024", "primary", "")
    assert w == {"2009": {}, "2010": {}, "2024": {}}


def test_any_two_teams_are_told_apart():
    sides = {tuple(TC.rgb(tid, max(s))) for tid, s in _teams()}
    for home in sides:
        for away in sides:
            h, a = B.told_apart(home, away)
            assert h in home and a in away and B.distance(h, a) >= 25, (home, away)
    red, white, blue = (200, 30, 40), (240, 240, 240), (30, 60, 160)
    assert B.told_apart([red, white], [blue, white]) == (red, blue)
    assert B.told_apart([red, white], [(210, 32, 44), white]) == (red, white)


XML = b"".join(b'<team Index="%d" TeamName="T" HomeColour="1,2,3,255" AwayColour="4,5,6,255" Logo="x" />\r\n' % i
               for i in (5, 56, 59))


def test_the_matchs_two_slots_get_the_colours(tmp_path, monkeypatch):
    point_config(monkeypatch, game_dir=str(tmp_path))
    path = tmp_path / GFP.stadium_game_filename(B.TEAM_INFO)
    path.write_bytes(XML)
    data = {"team_A": {"colours": [(200, 30, 40), (240, 240, 240)]}, "team_B": {"colours": [(30, 60, 160)]}}
    assert GFP._deploy_team_colours(data, str(tmp_path), []) == []
    lines = {int(line.split(b'"')[1]): line for line in path.read_bytes().splitlines()}
    assert lines[5] == XML.splitlines()[0]
    for team, rgb in (("team_A", b"200,30,40,255"), ("team_B", b"30,60,160,255")):
        assert lines[int(teams_id[team])].count(b'Colour="' + rgb + b'"') == 2
    assert parse_color("#c81e28") == (200, 30, 40)
