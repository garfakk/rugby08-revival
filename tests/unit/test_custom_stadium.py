"""Custom stadiums: the files a match at one puts over its stock slot, the
name it shows in the game, and the clean-up at the next match."""
import os
import struct

from app.match_data_builder import _custom_stadium, _stadium_stripes
from app.state import MatchConfig
from backend import game_files_processor as GFP
from backend import pitch_stripes
from shared.omodel.bigfile import pack_big
from conftest import point_config

EDEN = {"name": "Eden Park", "game_id": 49, "is_custom": True, "environments": ["day", "night"],
        "scenes": {"day": "stadiums/Eden/day.big", "night": "stadiums/Eden/night.big"},
        "files": {"frontend/textures/stadiums/auckland.d.fsh": "stadiums/Eden/p.fsh"}}


def _cfg(info, env="day"):
    cfg = MatchConfig()
    cfg.stadium = {"stadium_id": info["game_id"], "data": info}
    cfg.environment = env
    return cfg


def test_match_files_and_name():
    files, name = _custom_stadium(_cfg(EDEN, "night"))
    assert files == {"stadiums/auckland.night": "stadiums/Eden/night.big",
                     "frontend/textures/stadiums/auckland.d.fsh": "stadiums/Eden/p.fsh"}
    assert name == {"string_id": 2184, "name": "Eden Park"}
    # an environment without its own scene: the slot's stock scene
    files, _ = _custom_stadium(_cfg(dict(EDEN, scenes={}), "day"))
    assert list(files) == ["frontend/textures/stadiums/auckland.d.fsh"]
    # Millennium roof closed: its own pack name
    files, _ = _custom_stadium(_cfg(dict(EDEN, game_id=32, scenes={"cold": "c.big"}), "cold"))
    assert "stadiums/milleniumcovered.cold" in files


def test_club_ground_and_stock_keep_their_names():
    _files, name = _custom_stadium(_cfg(dict(EDEN, game_id=26)))      # Clermont: the away team's string
    assert name is None
    assert _custom_stadium(_cfg(dict(EDEN, is_custom=False))) == ({}, None)


def test_deploy_replaces_then_cleans_up(tmp_path, monkeypatch):
    data, game = tmp_path / "data", tmp_path / "game"
    (data / "stadiums" / "Eden").mkdir(parents=True)
    game.mkdir()
    (data / "stadiums" / "Eden" / "day.big").write_bytes(b"EDEN")
    point_config(monkeypatch, data_dir=str(data), game_dir=str(game))
    hand_made = game / "474d8471765e6d21f94690212c3f893a.big"        # a forum stadium dropped by hand
    hand_made.write_bytes(b"x")
    GFP.deploy_stadium_files({"stadium_files": {"stadiums/auckland.day": "stadiums/Eden/day.big"}})
    scene = game / "aee3684b4499d255320af73ab7b8ffe2.big"            # md5("stadiums/auckland.day")
    assert scene.read_bytes() == b"EDEN"
    GFP.deploy_stadium_files({"stadium_files": {}})                    # next match, stock stadium
    assert not scene.exists() and not (game / GFP.STADIUM_MANIFEST).exists()
    assert hand_made.exists()


DAY = "aee3684b4499d255320af73ab7b8ffe2.big"                            # md5("stadiums/auckland.day")


def _scene(height):
    """A scene pack whose crowd pictures are `height` pixels high."""
    picture = struct.pack("<IHH", 0x62, 1024, height)
    return pack_big([("Crowd.fsh", b"SHPI" + struct.pack("<II4s4sI", 40, 1, b"GIMX", b"lo00", 24) + picture)])


def test_a_match_cut_short_leaves_nothing_behind(tmp_path, monkeypatch):
    data, game = tmp_path / "data", tmp_path / "game"
    data.mkdir()
    game.mkdir()
    (data / "day.big").write_bytes(b"EDEN")
    point_config(monkeypatch, data_dir=str(data), game_dir=str(game))

    def cut_short(*_args):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(GFP, "_deploy_crowd", cut_short)
        try:
            GFP.deploy_stadium_files({"stadium_files": {"stadiums/auckland.day": "day.big"}})
        except KeyboardInterrupt:
            pass
    assert (game / DAY).exists()
    GFP.deploy_stadium_files({})
    assert os.listdir(game) == []


def test_a_file_still_in_use_goes_at_the_next_match(tmp_path, monkeypatch):
    point_config(monkeypatch, game_dir=str(tmp_path))
    (tmp_path / DAY).write_bytes(b"x")
    (tmp_path / GFP.STADIUM_MANIFEST).write_text(DAY + "\n")

    def in_use(_path):
        raise PermissionError
    with monkeypatch.context() as m:
        m.setattr(GFP.os, "remove", in_use)
        GFP.deploy_stadium_files({})
    assert (tmp_path / DAY).exists()
    GFP.deploy_stadium_files({})
    assert os.listdir(tmp_path) == []


def test_a_scene_left_with_an_old_crowd_goes(tmp_path, monkeypatch):
    point_config(monkeypatch, game_dir=str(tmp_path))
    (tmp_path / DAY).write_bytes(_scene(1024))
    GFP.deploy_stadium_files({})
    assert os.listdir(tmp_path) == []


def test_a_kept_scene_with_an_old_crowd_goes_too(tmp_path, monkeypatch):
    point_config(monkeypatch, game_dir=str(tmp_path))
    (tmp_path / (DAY + GFP.OWN_SCENE)).write_bytes(_scene(1024))
    GFP.deploy_stadium_files({})
    assert os.listdir(tmp_path) == []


def test_the_3d_crowd_of_another_match_goes(tmp_path, monkeypatch):
    """Not in the list of the last match's files: its seats fit no other ground."""
    point_config(monkeypatch, game_dir=str(tmp_path))
    (tmp_path / GFP.crowd_3d.FILE).write_bytes(b"x")
    GFP.deploy_stadium_files({})
    assert os.listdir(tmp_path) == []


def test_a_scene_dropped_by_hand_comes_back_as_it_was(tmp_path, monkeypatch):
    point_config(monkeypatch, game_dir=str(tmp_path))
    (tmp_path / DAY).write_bytes(_scene(128))

    def dress(_spec, _match, game_dir, _deployed):
        with open(GFP._loose_copy("stadiums/auckland.day", game_dir)[1], "wb") as fh:
            fh.write(_scene(1024))
        return []
    with monkeypatch.context() as m:
        m.setattr(GFP, "_deploy_crowd", dress)
        for _match in range(2):
            GFP.deploy_stadium_files({})
            assert (tmp_path / DAY).read_bytes() == _scene(1024)
    GFP.deploy_stadium_files({})
    assert os.listdir(tmp_path) == [DAY] and (tmp_path / DAY).read_bytes() == _scene(128)


def test_stadium_name_written_over_its_slots(tmp_path, monkeypatch):
    point_config(monkeypatch, game_dir=str(tmp_path))
    GFP.edit_teams_name({"team_A": {"name": "Blues"}, "team_B": {"name": "Chiefs"},
                         "stadium_name": {"string_id": 2184, "name": "Eden Park"}})
    from backend import game_strings
    assert game_strings.read(tmp_path / GFP.game_filenames["game_strings_english"])[2184] == "Eden Park"


def test_stripes_of_the_matchs_environment_are_written_in_the_deployed_scene(tmp_path, monkeypatch):
    info = dict(EDEN, stripes={"night": {"opacity": 70}})
    files, _ = _custom_stadium(_cfg(info, "night"))
    assert _stadium_stripes(_cfg(info, "night"), files) == {"scene": "stadiums/auckland.night",
                                                             "values": {"opacity": 70}}
    assert _stadium_stripes(_cfg(info, "day"), files) is None          # that environment keeps its own
    data, game = tmp_path / "data", tmp_path / "game"
    (data / "stadiums" / "Eden").mkdir(parents=True)
    game.mkdir()
    config = bytearray(600)
    struct.pack_into("<I", config, 0, pitch_stripes.MAGIC)
    (data / "stadiums" / "Eden" / "night.big").write_bytes(pack_big([("Config.bin", bytes(config))]))
    point_config(monkeypatch, data_dir=str(data), game_dir=str(game))
    GFP.deploy_stadium_files({"stadium_files": {"stadiums/auckland.night": "stadiums/Eden/night.big"},
                              "stadium_stripes": {"scene": "stadiums/auckland.night", "values": {"opacity": 70}}})
    scene = game / GFP.stadium_game_filename("stadiums/auckland.night")
    assert pitch_stripes.read(str(scene))["opacity"] == 70


def test_a_hand_dropped_scene_is_kept_from_before_the_match(tmp_path):
    """Several steps change the same scene: the copy kept is the first one's."""
    from backend import game_files_processor as gfp
    path = tmp_path / gfp.stadium_game_filename("stadiums/x.day")
    path.write_text("mine")
    for step in ("stripes", "crowd", "boards"):
        gfp._loose_copy("stadiums/x.day", str(tmp_path))
        path.write_text(step)
    assert open(str(path) + gfp.OWN_SCENE).read() == "mine"
