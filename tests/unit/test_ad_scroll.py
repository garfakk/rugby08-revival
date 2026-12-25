"""Ad boards made still or scrolling (backend/ad_scroll), on the game's own
scene packs: set R08_GAME to a game folder (skipped without one)."""
import os

import pytest

from backend import ad_scroll
from shared.config import config
from shared.omodel.bigfile import BigArchive

GOB = os.path.join(os.environ.get("R08_GAME", ""), "Data", "data.gob")


@pytest.mark.skipif(not os.path.isfile(GOB), reason="no game folder (R08_GAME)")
@pytest.mark.parametrize("scene", ["stadiums/twickenham.day", "stadiums/stademunicipal.overcast"])
def test_both_ways(scene, tmp_path, monkeypatch):
    import shutil

    from backend import stadium_scene
    monkeypatch.setattr(config, "R08_data_gob_filepath", GOB)
    monkeypatch.setattr(config, "temp_directory", str(tmp_path))
    path = str(tmp_path / "scene.big")
    shutil.copy(stadium_scene.stock_pack_path(scene), path)

    def mode():
        with open(path, "rb") as fh:
            big = BigArchive(fh.read())
        return ad_scroll.mode_of(big.read(big.find("Stadium.o")))
    first = mode()
    other = "static" if first == "scrolling" else "scrolling"
    assert not ad_scroll.apply(path, first)                 # nothing to change
    for want in (other, first):
        assert ad_scroll.apply(path, want) and mode() == want
