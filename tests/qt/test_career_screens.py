"""The career and World League screens on the real data pack, in the real
main window at 1280x690 (a 1080p laptop at 150 %): every tab fits without
scrolling the page. R08_SHOTS=<folder> also saves a PNG of each."""
import os
import tempfile
import time

import pytest

from conftest import REAL_DATA, point_config
from shared.config import config

pytestmark = [pytest.mark.qt, pytest.mark.data]

SIZE = (1280, 690)


def _wait(qapp, pred, timeout=120):
    end = time.monotonic() + timeout
    while not pred():
        assert time.monotonic() < end
        qapp.processEvents()
        time.sleep(0.005)


def _pump(qapp, n=30):
    for _ in range(n):
        qapp.processEvents()


def _play(s, weeks):
    for _ in range(weeks):
        if s.advance()["stop"] == "human":
            t, f = s.due()
            s.simulate(t, f)


def test_every_tab_fits(qapp):
    mp = pytest.MonkeyPatch()
    point_config(mp, data_dir=REAL_DATA)
    mp.setattr(config, "directory_career_saves", tempfile.mkdtemp())
    shots = os.environ.get("R08_SHOTS")
    from main import MainWindow
    from app.career.session import CareerSession
    from screens.career.dashboard import TABS, SQUAD
    w = MainWindow()
    try:
        _wait(qapp, lambda: w._boot_done)
        w._intro.hide()
        w._on_intro_finished()
        _wait(qapp, lambda: w._menus_ready)
        w.resize(*SIZE)
        w.show()
        setups = {"career": {"role": "both", "league_family": "5002", "start_season": "2024", "club": "10101",
                             "nation": "10001", "preset": "standard"},
                  "world_league": {"mode": "world_league", "club": "10101", "start_season": "2024"}}
        scrolled = []
        for mode, setup in setups.items():
            s = CareerSession.new(w.data, setup, seed=11)
            _play(s, 6)
            w.open_career(s)
            _pump(qapp, 60)
            scr = w.screen_career
            seen = 0
            for i, name in enumerate(TABS):
                if i in scr.tabs.hidden:
                    continue
                scr.tabs.set_index(i)
                _pump(qapp, 40)
                seen += 1
                if shots:
                    os.makedirs(shots, exist_ok=True)
                    w.grab().save(os.path.join(shots, f"{mode}_{i}_{name}.png"))
                if i != SQUAD and scr.pages[i].verticalScrollBar().maximum() > 0:
                    scrolled.append(f"{mode} {name}")
            assert seen == (6 if mode == "career" else 4)
            w.show_career_hub(mode)
            _pump(qapp)
            assert [x for x in w.screen_career_hub._saves if x.get("mode") == mode]
        assert not scrolled, scrolled
    finally:
        w._menus_ready = True
        w.close()
        mp.undo()
