"""A career home match goes through the whole match pipeline (no game run):
the club's sponsors reach the ad boards and pitch logo files the game reads,
and the players' looks (a strap after an injury) reach the match data."""
import os

import pytest

from conftest import REAL_DATA, point_config

pytestmark = [pytest.mark.slow, pytest.mark.data]


def test_career_match_files(real_raw, game_dir, tmp_path, monkeypatch):
    import copy
    from app.career import tuning, world
    from app.career.session import CareerSession
    from app.match_data_builder import build_match_data
    from app.state import DataStore
    from backend import adboards, mod_utils
    from backend import game_specific_variables as gsv
    from backend.start_match import start_match
    from shared.config import config

    point_config(monkeypatch, data_dir=REAL_DATA)
    monkeypatch.setattr(config, "directory_career_saves", str(tmp_path / "career"))
    monkeypatch.setattr(config, "directory_custom_tournaments", str(tmp_path / "custom"))
    monkeypatch.setattr(mod_utils, "ensure_wine_d3d8_native_override", lambda *a, **k: None)
    monkeypatch.setattr(mod_utils, "disable_wine_virtual_desktop", lambda *a, **k: None)
    os.makedirs(os.path.join(game_dir, "Data"), exist_ok=True)
    ds = DataStore(copy.deepcopy(real_raw))
    setup = {"name": "pipe", "role": "club", "league": "top_14@2024", "club": "10101", "nation": None,
             "internationals": [], "squads": "real", "preset": "standard"}
    s = CareerSession(world.create(ds, setup, tuning.DEFAULTS, seed=3))
    c = s.career
    c.clubs[c.user_club]["sponsors"] = [{"name": "Volta Energy", "slot": "boards", "fixed": 300},
                                         {"name": "Ember Coffee", "slot": "pitch_logo", "fixed": 200}]
    while True:
        r = s.advance()
        assert r["stop"] == "human"
        t, f = s.due()
        if f.home == c.user_club:
            break
        s.simulate(t, f)
    sel = t.teams[c.user_club].selection["players"]
    c.cc(sel[3])["look"] = {"straps": [{"part": "knee", "side": "left", "matches_left": 2, "why": "sprained knee"}]}
    cfg, _ = s.begin_game(t, f)
    md = s.finish_match_data(build_match_data(ds, cfg))
    assert md["pitch_logos"].endswith("pitch_logo_%.png") and os.path.isabs(md["pitch_logos"])
    assert md["adboards"] == cfg.adboards and os.path.isdir(md["adboards"])
    layers = [x for p in md["team_A"]["players"] for x in (p.get("skin_overlay") or [])]
    assert "players/straps/knee_left.png" in layers
    assert start_match(md, start_R08=False) is None
    for name in (adboards.WC_NAME, adboards.STD_NAME):
        assert os.path.getsize(os.path.join(game_dir, adboards.game_filename(name))) > 1000
    assert os.path.getsize(os.path.join(game_dir, gsv.game_filenames["pitch_logo"])) > 1000
    s.abandon_game()
    s.close()
