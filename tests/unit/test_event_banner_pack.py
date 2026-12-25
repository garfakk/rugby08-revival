"""The World Cup 2007 banner of the game's scene packs, found, left out of
the previews and replaced: set R08_GAME to a game folder (skipped without)."""
import os
import shutil

import numpy as np
import pytest
from PIL import Image

from shared.config import config

GOB = os.path.join(os.environ.get("R08_GAME", ""), "Data", "data.gob")


@pytest.mark.skipif(not os.path.isfile(GOB), reason="no game folder (R08_GAME)")
@pytest.mark.parametrize("scene, has", [("stadiums/stademunicipal.overcast", True), ("stadiums/twickenham.day", False)])
def test_event_banner(scene, has, tmp_path, monkeypatch):
    from backend import mod_utils, stadium_scene
    from shared.omodel.bigfile import BigArchive
    from shared.omodel.olib import parse_o
    monkeypatch.setattr(config, "R08_data_gob_filepath", GOB)
    monkeypatch.setattr(config, "temp_directory", str(tmp_path))
    path = str(tmp_path / "scene.big")
    shutil.copy(stadium_scene.stock_pack_path(scene), path)
    big = BigArchive.open(path)
    tag = stadium_scene.event_tag(parse_o(big.read("Stadium.o")))
    assert bool(tag) is has
    red = Image.new("RGBA", (256, 512), (255, 0, 0, 255))
    assert stadium_scene.set_event_banner(path, red) is has
    parts = stadium_scene.read(path).parts
    assert not has or all(p.tag != tag for p in parts)
    for p in parts:                                # nothing hangs between the posts
        assert p.tag or p.model != "Stadium.o" or len(p.buf) > 12 or np.abs(p.buf[:, 0]).max() >= 160
    if has:
        entries = dict(mod_utils.fsh_entries(BigArchive.open(path).read("Textures.fsh")))
        assert mod_utils.fsh_entry_image(entries[tag]).convert("RGB").getpixel((9, 9))[0] > 240
