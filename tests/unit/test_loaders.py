"""team/stadium/competition loaders and the config parser."""
import configparser
import json
import os
import re

import pytest

from conftest import SRC
from shared.config import Config, config
from stadium_data_loader import StadiumDataLoader
from team_data_loader import TeamDataLoader
from tournament_data_loader import TournamentDataLoader, _parse_relaxed_json


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


# ── teams ────────────────────────────────────────────────────────────────
@pytest.fixture
def teams_tree(tmp_path):
    t = tmp_path / "teams"
    _write(str(t / "France" / "france.json"),
           {"10001": {"2024": {"name": "France"}, "2008": {"name": "France", "enabled": False}}})
    _write(str(t / "France" / "france (copy).json"), {"10001": {"2024": {"name": "Old"}}})
    _write(str(t / "France" / "france.json.deleted-20260101-000000"), {"999": {}})
    _write(str(t / "Ghost" / "ghost.json"), {"2001": {"2008": {"name": "G", "enabled": False}}})
    _write(str(t / "Nojson" / "other.json"), {"2002": {"2024": {"name": "N"}}})
    _write(str(t / "New Team" / "new_team.json"), {"2003": {"2024": {"name": "New"}}})
    _write(str(t / "Broken" / "broken.json"), "{oops")
    p = tmp_path / "players"
    _write(str(p / "a.json"), {"1": {"display_name": "A1"}, "2": {"display_name": "A2"}})
    _write(str(p / "b.json"), {"2": {"display_name": "B2"}})
    _write(str(p / "c.json"), [{"id": 3, "display_name": "C3"}])
    return tmp_path


def test_load_teams(teams_tree):
    loader = TeamDataLoader(str(teams_tree / "teams"), str(teams_tree / "players"))
    teams = loader.load_teams()
    assert teams["10001"] == {"2024": {"name": "France"}}           # only <folder>.json, disabled dropped
    assert "2001" not in teams                                      # no enabled season
    assert "2002" not in teams                                      # folder without its json
    assert teams["2003"]["2024"]["name"] == "New"                   # "New Team" -> new_team.json
    assert "999" not in teams
    ids = {os.path.basename(k): v for k, v in loader.team_json_ids.items()}
    assert ids["other.json"] == ["2002"] and ids["france (copy).json"] == ["10001"]
    assert loader.teams_folder_path["10001"].endswith("France")


def test_drafts_are_kept_for_the_editor_only(tmp_path):
    """A season saved with errors ("draft": true) is not one of the mod's teams;
    the editor gets it from team_drafts. A team with only drafts is not loaded."""
    t = tmp_path / "teams"
    _write(str(t / "Mixed" / "mixed.json"),
           {"5": {"2024": {"name": "Mixed"}, "2025": {"name": "Mixed", "draft": True},
                  "2008": {"name": "Mixed", "enabled": False, "draft": True}}})
    _write(str(t / "Only" / "only.json"), {"6": {"2024": {"name": "Only", "draft": True}}})
    loader = TeamDataLoader(str(t), str(tmp_path / "players"))
    teams = loader.load_teams()
    assert list(teams["5"]) == ["2024"] and "6" not in teams
    assert list(loader.team_drafts["5"]) == ["2025"]                # disabled wins over draft
    assert list(loader.team_drafts["6"]) == ["2024"]
    assert loader.teams_raw["5"]["2025"]["draft"] is True


def _kit(folder):
    return {"home": {"frontKitFile": f"{folder}/home_front.webp"},
            "away": {"frontKitFile": f"{folder}/away_front.webp"}}


BLANK_KITS = {"home": {"frontKitFile": ""}, "away": {"frontKitFile": ""}}


def _kitless_team(tmp_path):
    t = tmp_path / "teams"
    _write(str(t / "K" / "k.json"), {"8": {
        "2018": {"name": "K", "kits": _kit("kits_2018"), "logos": {"main": "l18.png"}, "ball": "b18"},
        "2019": {"name": "K", "kits": _kit("kits_2019"), "logos": {"main": "l19.png"}},
        "2020": {"name": "K", "kits": BLANK_KITS, "logos": {"main": ""}, "noKit": True},
        "2021": {"name": "K", "kits": BLANK_KITS, "logos": {"main": "own.png"}, "noKit": True},
        "2022": {"name": "K", "kits": _kit("kits_2022"), "enabled": False},
        "2023": {"name": "K", "kits": BLANK_KITS, "noKit": True, "draft": True}}})
    _write(str(t / "E" / "e.json"), {"9": {
        "2010": {"name": "E", "kits": BLANK_KITS, "noKit": True},
        "2012": {"name": "E", "kits": _kit("kits_2012")}}})
    _write(str(t / "N" / "n.json"), {"10": {"2010": {"name": "N", "kits": BLANK_KITS, "noKit": True}}})
    return t


def test_kitless_seasons_hidden_by_default(tmp_path):
    loader = TeamDataLoader(str(_kitless_team(tmp_path)), str(tmp_path / "players"))
    teams = loader.load_teams()
    assert list(teams["8"]) == ["2018", "2019"]
    assert list(loader.team_no_kit["8"]) == ["2020", "2021"]
    assert list(loader.team_drafts["8"]) == ["2023"]                  # a draft stays a draft
    assert "10" not in teams and list(loader.team_no_kit["10"]) == ["2010"]


def test_kitless_seasons_shown_in_nearest_kit(tmp_path):
    loader = TeamDataLoader(str(_kitless_team(tmp_path)), str(tmp_path / "players"), show_no_kit=True)
    teams = loader.load_teams()
    assert list(teams["8"]) == ["2018", "2019", "2020", "2021"]
    s20, s21 = teams["8"]["2020"], teams["8"]["2021"]
    assert s20["kits"] == _kit("kits_2019")                             # previous, not the disabled 2022
    assert s20["logos"] == {"main": "l19.png"} and "ball" not in s20    # blank crest borrowed
    assert s21["kits"] == _kit("kits_2019") and s21["logos"] == {"main": "own.png"}
    assert teams["9"]["2010"]["kits"] == _kit("kits_2012")              # none earlier: the later one
    assert "10" not in teams and "10" in loader.team_no_kit            # nothing to borrow
    assert "8" not in loader.team_no_kit
    assert loader.teams_raw["8"]["2020"]["kits"] == BLANK_KITS          # stored as it was


def test_strip_borrowed_gives_the_stored_season(tmp_path):
    from app import game_data as G
    loader = TeamDataLoader(str(_kitless_team(tmp_path)), str(tmp_path / "players"), show_no_kit=True)
    teams = loader.load_teams()
    assert G.strip_borrowed(teams["8"]["2020"]) == loader.teams_raw["8"]["2020"]
    assert G.strip_borrowed(teams["9"]["2010"]) == loader.teams_raw["9"]["2010"]
    assert G.strip_borrowed(teams["8"]["2019"]) is teams["8"]["2019"]


def test_load_players_last_duplicate_wins(teams_tree):
    loader = TeamDataLoader(str(teams_tree / "teams"), str(teams_tree / "players"))
    players = loader.load_players()
    assert players["2"]["display_name"] == "B2"
    assert players["3"]["display_name"] == "C3"
    assert [os.path.basename(p) for p in loader.players_sources["2"]] == ["a.json", "b.json"]
    assert loader.players_file_path["2"].endswith("b.json")


def test_missing_dirs(tmp_path):
    loader = TeamDataLoader(str(tmp_path / "x"), str(tmp_path / "y"))
    assert loader.load_teams() == {} and loader.load_players() == {}
    assert StadiumDataLoader(str(tmp_path / "z")).load_stadiums() == {}
    assert TournamentDataLoader(str(tmp_path / "z")).load_tournaments() == {}


def test_team_json_name():
    assert TeamDataLoader.team_json_name("New Zealand") == "new_zealand.json"


# ── stadiums / competitions ──────────────────────────────────────────────
def test_fixture_stadiums_load():
    stadiums = StadiumDataLoader(config.directory_stadiums).load_stadiums()
    assert stadiums and all(isinstance(v, dict) for v in stadiums.values())


def test_relaxed_json():
    assert _parse_relaxed_json('{"a": [1, 2,], "b": {"c": 1,},}') == {"a": [1, 2], "b": {"c": 1}}


def test_competitions_seasonal_override_and_filter(tmp_path):
    _write(str(tmp_path / "cup" / "cup.json"),
           '{"id": "cup", "name": "Cup", "seasonal": true, "ball": "b.png",'
           ' "seasons": {"2007": {"logo": "l.png",}, "2023": {"ball": "",}, "2011": {"name": "Cup 11"}},}')
    _write(str(tmp_path / "plain" / "plain.json"), {"id": "5002", "name": "P", "pads": "p.fsh",
                                                     "template": {"id": "x"}})
    _write(str(tmp_path / "empty" / "empty.json"), {"id": "e", "name": "E"})
    _write(str(tmp_path / "named" / "named.json"), {"id": "n", "name": "N", "logo": "missing.png"})
    for f in ("cup/b.png", "cup/l.png", "plain/p.fsh"):
        (tmp_path / f).write_bytes(b"x")
    loader = TournamentDataLoader(str(tmp_path))
    out = loader.load_tournaments()
    assert set(out["cup"]) == {"2007", "2011"}                       # 2023 has no asset left
    assert "n" not in out                                            # names a file not on disk
    assert out["cup"]["2007"] == {"name": "Cup", "ball": "b.png", "logo": "l.png"}
    assert out["cup"]["2011"]["name"] == "Cup 11"
    assert out["5002"] == {"": {"name": "P", "pads": "p.fsh"}}       # template not branding
    assert "e" not in out
    assert loader.tournaments_folder_path["cup"].endswith("cup")


# ── config ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("raw,expected", [("1", True), ("yes", True), (" On ", True),
                                          ("false", False), ("0", False), ("", False), (True, True)])
def test_parse_bool(raw, expected):
    assert config._parse_bool(raw) is expected


@pytest.mark.parametrize("raw,expected", [("a, b,c", ["a", "b", "c"]), ("a|b", ["a", "b"]),
                                          ("one", ["one"]), ("", []), (["x"], ["x"])])
def test_parse_list(raw, expected):
    assert config._parse_list(raw) == expected


def test_parse_env_assignments_and_file(tmp_path):
    assert config._parse_env_assignments("A=1, B = two, junk, =x") == {"A": "1", "B": "two"}
    env = tmp_path / "x.env"
    env.write_text('# c\nexport A=1\nB="two words"\nC=three # note\nD=\'q\'\nnoequals\n')
    assert config._load_env_file(str(env)) == {"A": "1", "B": "two words", "C": "three", "D": "q"}
    assert config._load_env_file(str(tmp_path / "missing")) == {}


def test_options_override_with_types(tmp_path, monkeypatch):
    ini = tmp_path / "c.ini"
    ini.write_text("[Options]\nembed_game = false\nreveal_screen_id = 0x79\n"
                   "exclude_static_files = a.dll, b.dll\nlog-level = DEBUG\n"
                   "memory_addresses = 5\nboot_counter_max = notanumber\nunknown_key = 1\n")
    for attr in ("embed_game", "reveal_screen_id", "exclude_static_files", "log_level",
                 "memory_addresses", "boot_counter_max"):
        monkeypatch.setattr(config, attr, getattr(config, attr))
    assert config._load_config_file(str(ini), "Options")
    assert config.embed_game is False
    assert config.reveal_screen_id == 0x79
    assert config.exclude_static_files == ["a.dll", "b.dll"]
    assert config.log_level == "DEBUG"
    assert isinstance(config.memory_addresses, dict)                 # dicts never overwritten
    assert config.boot_counter_max == 20736                          # bad value: default kept
    assert not hasattr(config, "unknown_key")


def test_every_documented_option_exists():
    """Every key config.ini.example documents is a real Config attribute
    (a typo there is silently ignored by _load_config_file)."""
    cp = configparser.ConfigParser()
    with open(os.path.join(SRC, "config.ini.example"), encoding="utf-8") as f:
        text = f.read()
    # documented options may be commented out: "# key = value"
    options = re.split(r"^\[", text.split("\n[Options]\n", 1)[1], maxsplit=1, flags=re.M)[0]  # up to the next section
    keys = set(re.findall(r"^[#;]? ?([A-Za-z_][A-Za-z0-9_]*) *=", options, re.M))
    missing = sorted(k for k in keys if not hasattr(config, k))
    assert not missing, missing


def test_derived_paths_follow_data_directory():
    assert config.directory_players == os.path.join(config.mod_data_directory, "players")
    assert config.templates_directory == os.path.join(config.mod_src_directory, "assets", "templates")
    assert not config.temp_directory.startswith(config.R08_directory)


def test_data_version_read(tmp_path, monkeypatch):
    (tmp_path / "VERSION").write_text("data_version=2026.10.1\nschema=3\n")
    monkeypatch.setattr(config, "mod_data_directory", str(tmp_path))
    assert config._read_data_version() == ("2026.10.1", 3)
    (tmp_path / "VERSION").write_text("schema=abc\n")
    assert config._read_data_version() == ("unknown", 0)


def test_config_is_valid(tmp_path):
    ini = tmp_path / "c.ini"
    assert not Config._config_is_valid(str(ini))
    ini.write_text(f"[Main]\nR08_directory = {tmp_path}\nR08_filename = Rugby08.exe\n")
    assert not Config._config_is_valid(str(ini))
    (tmp_path / "Rugby08.exe").write_bytes(b"")
    assert Config._config_is_valid(str(ini))


def test_competition_menu_logo_alone_is_branding(tmp_path):
    _write(str(tmp_path / "cup" / "cup.json"), {"id": "cup", "name": "Cup", "logo_frontend": "m.png"})
    (tmp_path / "cup" / "m.png").write_bytes(b"x")
    assert TournamentDataLoader(str(tmp_path)).load_tournaments()["cup"][""]["logo_frontend"] == "m.png"


def _custom_stadium(tmp_path, info, files=("s.day.big",)):
    folder = tmp_path / "stadiums" / "Eden Park"
    folder.mkdir(parents=True)
    (tmp_path / "stadiums" / "stadiums.json").write_text(
        json.dumps({"49": {"name": "Auckland", "game_id": 49, "is_custom": False,
                           "environments": ["day", "night"]}}))
    for name in files:
        (folder / name).write_bytes(b"BIGF")
    (folder / "eden_park.json").write_text(json.dumps(info))
    return StadiumDataLoader(str(tmp_path / "stadiums")).load_stadiums()


def test_custom_stadium_folder_adds_a_stadium_on_a_stock_slot(tmp_path):
    stadiums = _custom_stadium(tmp_path, {"eden_park": {
        "name": "Eden Park", "game_id": 49,
        "scenes": {"day": "s.day.big", "night": "missing.big", "rainy": "s.day.big"},
        "files": {"frontend/textures/stadiums/auckland.d.fsh": "s.day.big"}}})
    assert stadiums["49"]["name"] == "Auckland"              # stadiums.json still loaded
    eden = stadiums["eden_park"]
    assert eden["is_custom"] and eden["game_id"] == 49
    assert eden["scenes"] == {"day": "stadiums/Eden Park/s.day.big"}   # missing file, bad env dropped
    assert eden["environments"] == ["day"]
    assert eden["files"] == {"frontend/textures/stadiums/auckland.d.fsh": "stadiums/Eden Park/s.day.big"}


def test_custom_stadium_needs_a_stock_slot_and_can_replace_one(tmp_path):
    stadiums = _custom_stadium(tmp_path, {
        "bad": {"name": "Nowhere", "game_id": 999, "scenes": {"day": "s.day.big"}},
        "49": {"name": "Eden Park", "game_id": 49, "scenes": {"day": "s.day.big"}}})
    assert "bad" not in stadiums
    assert stadiums["49"]["name"] == "Eden Park" and stadiums["49"]["is_custom"]
