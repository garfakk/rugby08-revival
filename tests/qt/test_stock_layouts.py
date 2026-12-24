"""The screens laid out as the stock game's in the Rugby 08 menu style
(ui/stock_screens.py), used with a gamepad alone. The style is fixed when the
program starts: test_menu_style.test_in_its_own_process runs this file."""
import pytest
from PyQt5.QtWidgets import QApplication, QWidget

from test_pad_navigation import _open, _pump, pad, window  # noqa: F401  (fixtures)
from test_tournament_ux import TEMPLATE, _close_all, dash, expert, no_motion, session  # noqa: F401  (fixtures)
from ui.theme import STOCK

pytestmark = [pytest.mark.qt, pytest.mark.skipif(not STOCK, reason="needs the Rugby 08 style from the start")]
SIZES = [(1000, 640), (1280, 690), (1920, 1030)]


def _focus():
    return QApplication.focusWidget()


def _inside(widget, screen):
    """Whole, on the screen."""
    from PyQt5.QtCore import QRect
    at = QRect(widget.mapTo(screen, widget.rect().topLeft()), widget.size())
    return widget.isVisible() and screen.rect().contains(at) and widget.visibleRegion().boundingRect() == widget.rect()


def _entry(pad, menu, key):  # noqa: F811
    """Up or down to an entry of a competition's menu."""
    for way in ("down", "up"):
        for _ in range(len(menu)):
            if _focus() is menu[key]:
                return
            pad(way)
    raise AssertionError(f"{key} not reached")


def test_quick_match_by_pad(window, pad):  # noqa: F811
    s = _open(window, "show_match_setup", "screen_match_setup").setup_screen
    launched = []
    s.play_btn.clicked.disconnect()
    s.play_btn.clicked.connect(lambda: launched.append(1))
    assert _focus() is s.continue_btn and s.body_scroll.isVisible() and not s.stadium_page.isVisible()
    pad("lb")                                               # the home side
    assert s.home_col.isAncestorOf(_focus())
    pad.to(lambda w: w is s.continue_btn)
    pad("a")
    assert s.stadium_page.isVisible() and not s.body_scroll.isVisible() and _focus() is s.play_btn
    pad.to(lambda w: w is s.half_row)
    before = s.half_row.current()
    pad("right")
    assert s.half_row.current() != before
    pad("left")
    pad.to(lambda w: w is s.advanced_entry)
    pad("a")
    panel = next(w for w in s.findChildren(QWidget, "advancedPanel"))
    for keys in ("down down", "left", "rt rt", "up"):
        pad(keys)
        assert panel.isAncestorOf(_focus())                 # never behind the panel
    pad("b")
    assert not panel.isVisible() and s.stadium_page.isAncestorOf(_focus())
    pad.to(lambda w: w is s.play_btn)
    pad("a")
    assert launched == [1]
    pad("b")                                                # to the teams, not out
    assert s.body_scroll.isVisible() and _focus() is s.continue_btn
    pad("b")
    assert window.screens.currentWidget() is not window.screen_match_setup


@pytest.mark.parametrize("size", SIZES)
def test_quick_match_fits(window, size):  # noqa: F811
    from ui import stock_screens
    try:
        window.resize(*size)
        s = _open(window, "show_match_setup", "screen_match_setup").setup_screen
        assert s.body_scroll.verticalScrollBar().maximum() == 0
        assert s.body_scroll.horizontalScrollBar().maximum() == 0
        for w in (s.continue_btn, s.home_col.kit_row, s.away_col.kit_row, s.home_col.crest_lbl, s.away_col.crest_lbl):
            assert _inside(w, s)
        for part in (s.home_col._chrome_top, s.away_col._chrome_top):       # nothing of the mod's own layout left over
            strays = [w for w in part.findChildren(QWidget) if w.isVisible() and w.x() == 0 and w.y() == 0
                      and w.parentWidget() is part]
            assert not strays, [type(w).__name__ for w in strays]
        mid = [w.mapTo(s, w.rect().center()).y() for w in (s.continue_btn, s.home_col.kit_row)]
        assert abs(mid[0] - mid[1]) <= 3                    # on the kits' line
        stock_screens.match_step(s, stock_screens.STADIUM)
        _pump(10)
        shown = [r for r in s.stadium_rows if not r.isHidden()]     # Wind follows a setting
        assert len(shown) >= 5
        for w in (*shown, s.play_btn, s.advanced_entry):
            assert _inside(w, s), (type(w).__name__, w.geometry(), w.visibleRegion().boundingRect())
    finally:
        window.resize(1280, 720)
        _pump(10)


def _presentation(briefing="", calls=None):
    from screens.match_presentation import Choice, Presentation, SideSpec
    calls = calls if calls is not None else []
    return Presentation("Challenge Mode", SideSpec("10002", "2024", "home"), SideSpec("10001", "2024", "away"),
                        heading="The final", briefing=briefing, details=["Round 1"],
                        objectives=["Win the match"] if briefing else [],
                        choices=[Choice("half length", [5, 10], 5)] if briefing else [],
                        on_kickoff=lambda: calls.append("kickoff"), on_back=lambda: calls.append("back"),
                        controlled=lambda: ["home"], controller_sides={"home"},
                        on_edit_squad=lambda side: calls.append(side))


def test_challenge_information_then_controllers(window, pad):  # noqa: F811
    window.activateWindow()
    s, calls = window.screen_presentation, []
    s.present(_presentation("Down by three.", calls))
    window.screens.show_screen(s)
    _pump(20)
    assert s.info_page.isVisible() and not s.sides_page.isVisible() and _focus() is s.continue_btn
    pad.to(lambda w: w in s._choice_rows)
    pad("right")
    assert s._choice_rows[0].current() == 10
    pad.to(lambda w: w is s.continue_btn)
    pad("a")
    assert s.sides_page.isVisible() and not s.info_page.isVisible() and _focus() is s.play_btn
    pad.to(lambda w: w is s.home_card.squad_btn)
    pad("a")
    pad.to(lambda w: w is s.play_btn)
    pad("a b")
    assert calls == ["home", "kickoff"] and s.info_page.isVisible() and _focus() is s.continue_btn
    pad("b")
    assert calls[-1] == "back"
    # nothing to read: the controllers at once, and B leaves
    calls.clear()
    s.present(_presentation(calls=calls))
    _pump(10)
    assert s.sides_page.isVisible() and _focus() is s.play_btn
    pad("b")
    assert calls == ["back"]
    window.show_main()


@pytest.mark.parametrize("size", SIZES)
def test_controller_select_fits_and_comes_back_after_kickoff(window, size):  # noqa: F811
    s = window.screen_presentation
    try:
        window.resize(*size)
        s.present(_presentation())
        window.screens.show_screen(s)
        _pump(20)
        for card in (s.home_card, s.away_card):
            assert _inside(card.kit_row, s) and _inside(card.crest_lbl, s)
            card.stage.setParent(s)                         # as the kickoff sequence does
            card.restore_stage()
            _pump()
            assert card.stage.parentWidget() is card.pitch and card.stage.isVisible()
        assert _inside(s.play_btn, s) and _inside(s.home_card.squad_btn, s)
    finally:
        window.resize(1280, 720)
        window.show_main()
        _pump(10)


def test_competitions_list_then_settings(window, pad, monkeypatch):  # noqa: F811
    from app.tournament import formats
    two = {key: dict(TEMPLATE, id=key, name=key) for key in ("cup_one", "cup_two")}
    monkeypatch.setattr(formats, "load_templates", lambda *a, **k: two)
    s = _open(window, "show_tournament_wizard", "screen_tournament_wizard")
    assert _focus() is s._comp_cards[0] and s.emblem.pixmap is not None and not s.next_btn.isVisible()
    pad("down")
    assert _focus() is s._comp_cards[1]
    pad("a")
    assert s.stack.currentIndex() == 1 and s._comp_cards[1].selected and s.next_btn.isVisible()
    pad("b")
    assert s.stack.currentIndex() == 0 and _focus() is s._comp_cards[1]
    pad("b")
    assert window.screens.currentWidget() is not s


@pytest.fixture
def menu(dash, session, pad):  # noqa: F811
    """A competition's menu with the user's match next; the pad on it."""
    left = []
    dash.on_back = dash.on_back_cb = lambda: left.append(1)
    dash.left = left
    session.advance_to_human()
    dash.refresh()
    dash.activateWindow()
    QApplication.setActiveWindow(dash)
    dash.on_show()
    _pump(10)
    pad.nav._fallback = lambda: dash
    return dash


def test_competition_menu_opens_every_page_and_returns(menu, pad, expert):  # noqa: F811
    from screens.tournament import dashboard as d
    menu.refresh()
    assert not menu.tabs.isVisible() and _focus() is menu.menu["play"] and menu.menu["play"].title == "PLAY MATCH"
    for key, tab, view in (("squad", d.TEAM, None), ("fixtures", d.COMP, d.FIXTURES), ("table", d.COMP, d.TABLE),
                           ("bracket", d.COMP, d.BRACKET), ("stats", d.STATS, None), ("news", d.NEWS, None),
                           ("rules", d.RULES, None), ("prefs", d.PREFS, None)):
        _entry(pad, menu.menu, key)
        pad("a")
        assert menu.tabs.index() == tab and (view is None or menu._view == view), key
        assert _focus() is menu or menu.stack.currentWidget().isAncestorOf(_focus()), key
        pad("b")
        assert menu.tabs.index() == d.HOME and _focus() is menu.menu[key], key
    assert not menu.left
    _entry(pad, menu.menu, "more")
    pad("a")
    assert menu._more_popup.isVisible()
    pad("b")
    _entry(pad, menu.menu, "play")
    pad("a")
    assert len(menu.played) == 1
    pad("b")                                                # asks first
    assert not menu.left
    pad("a")
    assert menu.left == [1]


def test_competition_strip_follows_the_tournament(menu, session):  # noqa: F811
    strip, f = menu.next_match, session.human_fixture()
    assert [strip.home[0], strip.away[0]] == [session.t.team_name(f.home), session.t.team_name(f.away)]
    assert strip.lines[0] == f.label
    menu._run(lambda: session.simulate(f))
    _pump()
    assert "MatchdayRecap" in _close_all(QApplication.instance(), menu)
    assert menu.menu["play"].isVisible() and menu.menu["play"].title == menu.primary_btn.text()


@pytest.mark.parametrize("size", SIZES)
def test_competition_menu_fits(menu, size, expert):  # noqa: F811
    menu.refresh()
    menu.resize(*size)
    _pump(20)
    assert all(_inside(t, menu) for t in menu.menu.values() if not t.isHidden())
