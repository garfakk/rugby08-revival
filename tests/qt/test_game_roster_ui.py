"""Tools › GAME ROSTER driven through its widgets: open the original
roster, tick, change a row's target, import + undo, export to the game's
save folder. No slot may raise (an exception in a Qt slot ends the app)."""
import os
import sys
import time

import pytest

pytestmark = pytest.mark.qt


def _settle(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()
        time.sleep(0.01)


@pytest.fixture
def screen(qapp, data_dir, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *exc: errors.append(exc))
    saves = tmp_path / "EA SPORTS(TM) Rugby 08"
    saves.mkdir()
    import screens.game_roster as G
    monkeypatch.setattr(G, "game_save_directory", lambda create=False: str(saves))
    monkeypatch.setattr(G, "EXPORT_MEMORY", str(tmp_path / "roster_export.json"))
    from app.state import DataStore
    ds = DataStore()
    w = G.GameRosterScreen(ds, lambda: None)
    w.resize(1280, 720)
    w.show()
    w.on_show()
    _settle(qapp)
    w.errors, w.saves = errors, saves
    yield w
    w.close()
    assert not errors, errors


def _open_stock(w, qapp):
    from app.roster_import.export_plan import stock_roster_path
    w.open_roster(stock_roster_path())
    _settle(qapp)


def test_import_starts_with_browse_alone(screen, qapp, tmp_path, monkeypatch):
    """Nothing but BROWSE until a roster is read; a bad file changes nothing."""
    import screens.game_roster as G
    from app.roster_import.export_plan import stock_roster_path
    w = screen
    bad = tmp_path / "bad.ros"
    bad.write_bytes(b"nope")
    picked = [str(bad), "", stock_roster_path()]
    monkeypatch.setattr(G.FileDialog, "getOpenFileName", lambda *a, **k: (picked.pop(0), ""))
    for _ in range(2):                                     # unreadable, then cancelled
        assert w.i_start_btn.isVisible() and not w.i_list.isVisible() and not w.primary.isVisible()
        w.i_start_btn.click()
        _settle(qapp)
    assert w.imp is None and not w.i_list.isVisible()
    w.i_start_btn.click()
    _settle(qapp)
    assert w.imp is not None and w.i_list.isVisible() and w.primary.isVisible()


def test_export_starts_from_the_original_game(screen, qapp):
    """Nothing to open, and one button: EXPORT. What was saved before from
    another roster comes back without its slots."""
    import json
    import screens.game_roster as G
    from PyQt5.QtWidgets import QPushButton
    from app.roster_import.export_plan import stock_roster_path
    w = screen
    w.tabs.set_index(1)
    _settle(qapp)
    assert w.exp.base_path == stock_roster_path()
    texts = {b.text() for b in w.findChildren(QPushButton) if b.isVisible()}
    assert "EXPORT" in texts and not texts & {"BROWSE…", "SAVE TO GAME", "SAVE AS FILE…"}
    w.e_team.set_value("France")
    w.fill_export()
    w.e_list.check_shown()
    w._pin(next(s.index for s in w.exp.slots if s.empty), w.exp.ticked[0])
    w.remember_export()
    memory = G.load_export_memory()
    assert memory["pins"]
    memory["into"] = "/gone/other.rdf"
    with open(G.EXPORT_MEMORY, "w", encoding="utf-8") as f:
        json.dump(memory, f)
    again = G.GameRosterScreen(w.ds, lambda: None)
    again.on_show()
    again.tabs.set_index(1)
    assert again.exp.base_path == stock_roster_path() and again.exp.ticked and not again.exp.pinned
    again.close()


def test_import_ticks_targets_and_undo(screen, qapp):
    w = screen
    _open_stock(w, qapp)
    assert not w.primary.isEnabled()                       # nothing ticked
    w.i_team.set_value("New Zealand")
    w.fill_import()
    w.i_list.check_shown()
    _settle(qapp)
    n = len(w.i_list.ticked)
    assert n >= 22 and w.primary.text() == f"IMPORT {n} PLAYERS"
    w.i_show.set_value("ticked")                           # ticks survive the filter swaps
    w.fill_import()
    w.i_team.set_value("")
    w.fill_import()
    assert len(w.i_list.ticked) == n
    w.i_list.clear_ticks()
    _settle(qapp)
    assert not w.i_list.ticked and not w.primary.isEnabled()

    # two file players, one target: the second row takes it, the first becomes new
    rids = [r for r, c in w.imp.players.items() if c.decision == "update"][:2]
    target = w.imp.players[rids[0]].pid
    w.i_list.select_data(rids[1])
    w._set_import_target(None, rids[0])
    w._set_import_target(target, rids[0])
    w._set_import_target(target, rids[1])
    assert w.imp.players[rids[1]].target() == target
    assert w.imp.players[rids[0]].target() is None
    w.pick_import_target()                                  # the popup opens and closes cleanly
    _settle(qapp)
    from ui.dropdown import PopupList
    assert PopupList.any_open()
    popup = PopupList._open_stack[-1]
    popup.picked.emit("__new__")                            # "New player" picked
    popup.close_popup()
    _settle(qapp)
    assert w.imp.players[rids[1]].target() is None
    w._set_import_target(target, rids[1])

    players_before = set(w.ds.players)
    replaced = w.imp.players[rids[1]].decision == "replace"
    w.do_import()
    _settle(qapp)
    # rids[0] is a new player; rids[1] a new one too when it's another person
    assert len(w.ds.players) == len(players_before) + 1 + replaced
    assert w.undo_btn.isVisible()
    w.undo_import()
    _settle(qapp)
    assert set(w.ds.players) == players_before
    assert not w.undo_btn.isVisible()


def test_export_saves_a_file(screen, qapp, tmp_path, monkeypatch):
    w = screen
    w.tabs.set_index(1)
    _settle(qapp)
    assert w.exp is not None
    w.e_team.set_value("France")
    w.fill_export()
    w.e_list.check_shown()
    _settle(qapp)
    n = len(w.exp.ticked)
    assert n and w.e_count.text().startswith(f"{n} / 2000")
    pid = w.e_list.highlighted_data()
    w.pick_export_slot()
    _settle(qapp)
    from app.roster_import import container as C
    empty = next(s.index for s in w.exp.slots if s.empty)
    w._pin(empty, pid)
    assert w.exp.describe(pid)[0] == "empty" and w.e_auto_btn.isEnabled()
    import screens.game_roster as G
    asked = []
    monkeypatch.setattr(G.FileDialog, "getSaveFileName",
                        lambda _p, _t, start, _f: (asked.append(start), (str(tmp_path / "out"), ""))[1])
    w.primary.click()
    _settle(qapp)
    path = tmp_path / "out.ros"
    assert os.path.basename(asked[0]) == "R08REV.ros"             # a name to start from
    assert path.is_file() and C.load(str(path))[1] == "ros"
    assert not list(w.saves.iterdir())                      # nothing in the game's own folder


def test_export_is_remembered(screen, qapp, tmp_path, monkeypatch):
    """Saved once, the next visit comes back with the same season, base,
    name, ticks, slots and filter, ready to save again; the team goes too."""
    import screens.game_roster as G
    w = screen
    w.tabs.set_index(1)
    _settle(qapp)
    w.e_team.set_value("England")
    w.fill_export()
    w.e_list.check_shown()
    _settle(qapp)
    ticked = list(w.exp.ticked)
    assert "team" in w.e_count.text()
    pid = ticked[0]
    empty = next(s.index for s in w.exp.slots if s.empty)
    w._pin(empty, pid)
    monkeypatch.setattr(G.FileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "ENG.ros"), ""))
    w.export_file()
    _settle(qapp)
    assert "1 team" in w.status.text()
    memory = G.load_export_memory()
    assert memory["name"] == "ENG" and memory["players"] == ticked and memory["team"] == "England"

    again = G.GameRosterScreen(w.ds, lambda: None)
    again.resize(1280, 720)
    again.show()
    again.on_show()
    again.tabs.set_index(1)
    _settle(qapp)
    try:
        assert again.exp_name == "ENG" and again.e_season.value() == w.e_season.value()
        assert again.e_team.value() == "England"
        assert again.exp.ticked == ticked and again.exp.pinned == {pid: empty}
        assert again.primary.isEnabled()
    finally:
        again.close()
