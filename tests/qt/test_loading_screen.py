"""The loading screen: the ring's course and the crests' level (screens/ingame.py)."""
import time

import pytest

pytest.importorskip("PyQt5")
from PyQt5.QtCore import QPoint
from PyQt5.QtGui import QColor, QPixmap


@pytest.fixture
def game(qapp, tmp_path, monkeypatch):
    from screens import ingame
    monkeypatch.setattr(ingame, "user_data_directory", lambda: str(tmp_path))
    w = ingame.GameWidget(lambda: None)
    w.resize(1280, 690)
    w.show()
    monkeypatch.setattr(w, "_read_boot_counter", lambda: None)
    monkeypatch.setattr(w, "_own_window_reveal", lambda: False)
    yield w
    w._stop_progress()
    w.close()


def _wait(qapp, seconds, seen=None, w=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if seen is not None:
            seen.append(w._load.shown)
        time.sleep(0.005)


def test_ring_runs_to_the_reveal(qapp, game, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(game, "_show_game", lambda: shown.append(game._load.shown))
    seen = []
    game._start_progress()
    game._on_prep_progress(0.0, 0.1, "Cleaning game files")
    game._on_prep_progress(0.1, 0.5, "Building graphics files")
    _wait(qapp, 0.6, seen, game)
    game.restart_loading_display()                      # it comes into view now
    assert game._load.shown == 0.0
    seen.clear()
    _wait(qapp, 0.4, seen, game)
    game._on_prep_progress(1.0, 1.0, "Starting Rugby 08")
    _wait(qapp, 0.4, seen, game)
    assert 0 < seen[-1] < 0.6 and not shown
    game._reveal_game()
    _wait(qapp, 1.8, seen, game)
    assert shown == [1.0]
    assert all(b >= a for a, b in zip(seen, seen[1:]))
    from app.loading_progress import load_times
    assert load_times(str(tmp_path / "loading_times.json"))["Building graphics files"] == pytest.approx(1.0, abs=0.3)
    game._reset_embed_state()                           # the next match
    assert game._load.shown == 0.0 and not game._progress._celebrating


def test_game_in_its_own_window(qapp, game):
    game._start_progress()
    game._track_boot = False
    game._load.without_game()
    game._on_prep_progress(0.9, 1.0, "Deploying windowing patches")
    game._on_prep_progress(1.0, 1.0, "Starting Rugby 08")
    _wait(qapp, 3.2)
    assert game._load.shown == 1.0 and not game._progress_timer.isActive()


def test_crests_on_one_level(qapp, game, tmp_path, monkeypatch):
    from shared.config import config
    monkeypatch.setattr(config, "mod_data_directory", str(tmp_path), raising=False)
    for name, size in (("wide", (400, 120)), ("tall", (150, 400))):
        pix = QPixmap(*size)
        pix.fill(QColor("red"))
        pix.save(str(tmp_path / f"{name}.png"))
    game._apply_matchup_crests({"team_A": {"name": "Wide", "logo": "wide.png"},
                                "team_B": {"name": "Tall", "logo": "tall.png"}})
    _wait(qapp, 0.1)
    home, away = (game.crest_display_rect(s, game)[0] for s in ("home", "away"))
    assert home.height() < away.height()
    assert abs(home.center().y() - away.center().y()) <= 1
    names = [c._name_label.mapTo(game, c._name_label.rect().topLeft()).y()
             for c in (game._home_crest, game._away_crest)]
    assert names[0] == names[1]


def test_loading_label_fades_in_and_out(qapp, game):
    def brightness():
        spot = game._status.rect().translated(game._status.mapTo(game, QPoint(0, 0)))
        img = game.grab(spot).toImage()
        return max(img.pixelColor(x, y).lightness()
                   for x in range(img.width()) for y in range(img.height()))

    def at(t):
        game._status._pulse.pause()
        game._status._pulse.setCurrentTime(int(t * game._status._pulse.duration()))
        return brightness()

    game._show_message("Match in progress")
    steady = brightness()
    game._show_loading()
    assert abs(at(0.0) - steady) <= 12
    levels = [at(t) for t in (0.0, 0.125, 0.25, 0.375, 0.5)]
    assert all(a > b for a, b in zip(levels, levels[1:])) and levels[-1] > 10
    game._show_loading()                                # a second load goes on
    game._show_message("Match in progress")             # other messages are steady
    assert game._status._pulse is None
    assert abs(brightness() - steady) <= 2


@pytest.mark.parametrize("size", [(1280, 690), (1000, 640)])
@pytest.mark.parametrize("home, away", [("Fiji", "South Africa"), ("London Wasps Rugby Club", "Bath"), ("", "")])
def test_the_ring_is_the_centre_whatever_the_names(qapp, game, size, home, away):
    game.resize(*size)
    game._apply_matchup_crests({"team_A": {"name": home}, "team_B": {"name": away}})
    qapp.processEvents()

    def centre(widget):
        return widget.mapTo(game, QPoint(widget.width() // 2, widget.height() // 2))
    ring, left, right = centre(game._progress), centre(game._home_crest), centre(game._away_crest)
    assert abs(ring.x() - size[0] // 2) <= 1 and abs(ring.y() - size[1] // 2) <= 1
    assert abs((left.x() + right.x()) // 2 - ring.x()) <= 1 and left.y() == right.y()
    assert game._home_crest._name_label.mapTo(game, QPoint(0, 0)).x() >= 0


def test_only_the_game_it_started_is_ended(qapp, monkeypatch):
    """Closing the screen ended any Rugby08.exe, one started outside the mod too."""
    from types import SimpleNamespace
    from screens import ingame
    ended = []
    running = [SimpleNamespace(info={"pid": 111, "name": "Rugby08.exe"})]
    monkeypatch.setattr(ingame.psutil, "process_iter", lambda *_a: list(running))
    monkeypatch.setattr(ingame.psutil, "Process", lambda pid: SimpleNamespace(terminate=lambda: ended.append(pid)))
    monkeypatch.setattr(ingame.GameWidget, "_game_process_name", staticmethod(lambda: "Rugby08.exe"))
    w = ingame.GameWidget(lambda: None)
    w.close()
    assert ended == []                                  # nothing launched from here
    w._pre_launch_pids, w._game_active = {111}, True
    running.append(SimpleNamespace(info={"pid": 222, "name": "Rugby08.exe"}))
    w.close()
    assert ended == [222]
    w.deleteLater()
