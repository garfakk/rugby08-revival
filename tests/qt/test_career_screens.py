"""The career and World League screens on the real data pack, in the real
main window at 1280x690 (a 1080p laptop at 150 %), in the smallest window and
with a gamepad alone. test_menu_style runs this file in the Rugby 08 style too. R08_SHOTS=<folder> also saves a PNG of each."""
import os
import tempfile
import time

import pytest

from conftest import REAL_DATA, point_config
from shared.config import config
from test_pad_navigation import pad  # noqa: F401  (fixture)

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


SETUPS = {"career": {"role": "both", "league_family": "5002", "start_season": "2024", "club": "10101",
                     "nation": "10001", "preset": "standard"},
          "world_league": {"mode": "world_league", "club": "10101", "start_season": "2024"}}


@pytest.fixture(scope="module")
def window(qapp):
    mp = pytest.MonkeyPatch()
    point_config(mp, data_dir=REAL_DATA)
    mp.setattr(config, "directory_career_saves", tempfile.mkdtemp())
    from main import MainWindow
    from shared.user_prefs import user_prefs
    mp.setattr(user_prefs, "animations", False)
    mp.setattr(user_prefs, "save", lambda *a, **k: None)
    mp.setattr(MainWindow, "_start_gamepads", lambda self: None)
    w = MainWindow()
    _wait(qapp, lambda: w._boot_done)
    if w._intro:
        w._intro.hide()
        w._on_intro_finished()
    _wait(qapp, lambda: w._menus_ready)
    w.resize(*SIZE)
    w.show()
    w.activateWindow()
    yield w
    w._menus_ready = True
    w.close()
    mp.undo()


@pytest.fixture(scope="module", params=list(SETUPS))
def career(request, window, qapp):
    """(mode, the dashboard) of a career six weeks in."""
    from app.career.session import CareerSession
    s = CareerSession.new(window.data, SETUPS[request.param], seed=11)
    _play(s, 6)
    window.open_career(s)
    _pump(qapp, 60)
    return request.param, window.screen_career


@pytest.fixture
def scr(career, window, qapp):
    """The dashboard on its Home, at the laptop's size."""
    window.resize(*SIZE)
    window.activateWindow()
    qapp.setActiveWindow(window)
    s = career[1]
    s.season.set_session()
    s.transfers.set_session()
    s.club.set_session()
    s.tabs.set_index(0)
    s.refresh()
    s._focus_main()
    _pump(qapp)
    return s


def _tabs(scr):
    from screens.career.dashboard import TABS
    return [i for i in range(len(TABS)) if i not in scr.tabs.hidden]


def _places(scr):
    """(tab, view) of every page; view None: the tab has only one."""
    from screens.career.dashboard import CLUB, SEASON, TRANSFERS
    for i in _tabs(scr):
        views = {SEASON: lambda: scr.season.views_shown(), CLUB: lambda: range(4),
                 TRANSFERS: lambda: range(4)}.get(i, lambda: [None])()
        for view in list(views):
            yield i, view


def _open(scr, qapp, place, n=40):
    i, view = place
    scr.tabs.set_index(i)
    if view is not None:
        scr.views[i].set_view(view)
    _pump(qapp, n)


def test_every_tab_fits(career, scr, window, qapp):
    from screens.career.dashboard import SEASON, SQUAD, TABS
    mode, shots = career[0], os.environ.get("R08_SHOTS")
    scrolled = []
    for i, view in _places(scr):
        _open(scr, qapp, (i, view))
        if shots:
            os.makedirs(shots, exist_ok=True)
            window.grab().save(os.path.join(shots, f"{mode}_{i}_{TABS[i]}_{view or 0}.png"))
        page = scr.pages[i]
        assert page.horizontalScrollBar().maximum() == 0, TABS[i]
        # the season's long lists scroll their page, as a tournament's
        if i not in (SQUAD, SEASON) and page.verticalScrollBar().maximum() > 0:
            scrolled.append((TABS[i], view))
    assert len(_tabs(scr)) == (6 if mode == "career" else 5)
    assert not scrolled


def test_the_smallest_window(scr, window, qapp):
    hint = scr.minimumSizeHint()
    assert hint.width() <= 1000 and hint.height() <= 640
    window.resize(1000, 640)
    from screens.career.dashboard import SEASON, SQUAD, TABS
    from screens.career.tabs.season import BRACKET
    shots = os.environ.get("R08_SHOTS")
    for i, view in _places(scr):
        if i == SQUAD or (i, view) == (SEASON, BRACKET):    # the tournaments' own: scroll sideways there too
            continue
        _open(scr, qapp, (i, view))
        if shots:
            window.grab().save(os.path.join(shots, f"small_{scr.career.mode}_{i}_{TABS[i]}_{view or 0}.png"))
        assert scr.width() <= 1000
        assert scr.pages[i].horizontalScrollBar().maximum() == 0, (TABS[i], view)


def test_no_number_is_cut(scr, qapp):
    """Every short cell of the tables has the room its text needs."""
    from PyQt5.QtGui import QFontMetrics
    from screens.tournament.common import DataTable
    cut = []
    for i in _tabs(scr):
        for view in [v for k, v in _places(scr) if k == i]:
            _open(scr, qapp, (i, view), 30)
            for table in scr.pages[i].findChildren(DataTable):
                if not table.isVisible():
                    continue
                for r in range(table.rowCount()):
                    for c in range(table.columnCount()):
                        item = table.item(r, c)
                        text = item.text() if item is not None else ""
                        if any(ch.isdigit() for ch in text) and len(text) <= 7 and table.columnSpan(r, c) == 1:
                            wide = QFontMetrics(item.font()).horizontalAdvance(text)
                            if wide + 6 > table.columnWidth(c):
                                cut.append((i, view, text, table.columnWidth(c)))
    assert not cut, cut[:10]


def test_every_button_by_pad(scr, pad, qapp):
    """RT goes to every button of every tab and view, always in sight."""
    from PyQt5.QtWidgets import QAbstractButton, QApplication
    from screens.career.dashboard import SQUAD
    from screens.career.pieces import PickCard
    from test_pad_navigation import _round
    for i in _tabs(scr):
        if i == SQUAD:                          # its own keys: tournament tests
            continue
        for view in [v for k, v in _places(scr) if k == i]:
            _open(scr, qapp, (i, view), 30)
            reached = _round(pad, limit=400)
            assert not [c for c in scr.findChildren(PickCard) if c.isVisible() and c not in reached], (i, view)
            assert reached and not QApplication.focusWidget().visibleRegion().isEmpty()
            missed = [b.text() for b in scr.findChildren(QAbstractButton)
                      if b.isVisible() and b.isEnabled() and b.text() and "BACK" not in b.text()
                      and not any(w is b or w.isAncestorOf(b) or b.isAncestorOf(w) for w in reached)]
            assert not missed, (i, view)


def test_pad_keys(scr, pad, qapp):
    from PyQt5.QtWidgets import QApplication
    from screens.career.dashboard import HOME, SEASON, TRANSFERS
    from ui.editor_kit import ConfirmDialog
    from ui.theme import STOCK
    pad("y")                                    # MORE, and out of it
    assert scr._more_popup.isVisible()
    pad("b")
    assert QApplication.focusWidget() is (scr.menu["more"] if STOCK else scr.home.more_btn)
    if STOCK:                                   # the squad page keeps LB and RB
        scr.tabs.set_index(TRANSFERS)
    else:
        pad("rb rb")
    assert scr.tabs.index() == TRANSFERS
    pad("x")
    assert scr.transfers.view == 1
    scr.tabs.set_index(SEASON)
    shown = scr.season.views_shown()
    for view in shown[1:] + shown[:1]:
        pad("x")
        assert scr.season.view == view
    if STOCK:                                   # a page goes back to the menu
        pad("b")
        assert scr.tabs.index() == HOME and QApplication.focusWidget() in scr.menu.values()
    pad("b")
    dialog = [d for d in scr.window().findChildren(ConfirmDialog) if d.isVisible()]
    assert dialog
    pad("b")
    assert not [d for d in scr.window().findChildren(ConfirmDialog) if d.isVisible()] and scr.isVisible()


def _dialog(scr):
    from ui.editor_kit import ConfirmDialog
    shown = [d for d in scr.window().findChildren(ConfirmDialog) if d.isVisible()]
    return shown[-1] if shown else None


@pytest.fixture
def fresh(career, window, qapp):
    """The dashboard of the same career on its first day: the window is open."""
    from app.career.session import CareerSession
    before = career[1].session
    window.resize(*SIZE)
    window.open_career(CareerSession.new(window.data, SETUPS[career[0]], seed=11))
    _pump(qapp, 40)
    yield career[0], window.screen_career
    window.open_career(before)
    _pump(qapp)


def test_what_a_manager_does(fresh, window, qapp, pad):
    """A goal, an offer, a hire, a stand, a new ground, a story: by pad, each
    dialog whole at the laptop's size."""
    from PyQt5.QtWidgets import QApplication
    from app.career import market, stories
    from screens.career.dashboard import CLUB, HOME, TRANSFERS
    from ui.theme import STOCK
    mode, scr = fresh
    shots = os.environ.get("R08_SHOTS")
    c = scr.career
    club = c.clubs[c.user_club]
    club["finance"]["cash"] = 90000

    def seen(name):
        _pump(qapp, 20)
        d = _dialog(scr)
        assert d is not None, name
        assert d.card.height() <= d.height() and d.card.width() <= d.width(), name
        if shots:
            window.grab().save(os.path.join(shots, f"dialog_{mode}_{name}.png"))
        return d

    # the goal of the next match (none for a match of your nation)
    goal = scr.session.view("home")["next"]["goal"]
    assert bool(goal) == (mode == "world_league") == scr.home.goals[0].isVisibleTo(scr.home)
    if goal:
        if STOCK:
            scr.menu["goal"].setFocus()
            pad("a down a")
        else:
            scr.home.goals[1].setFocus()
            pad("a")
        _pump(qapp)
        assert goal["picked"] == 1 and scr.home.goals[1].selected

    # a target: a low offer, then his price
    scr.tabs.set_index(TRANSFERS)
    _pump(qapp)
    card = next((x for x in scr.transfers.cards if x.isVisible() and x.data["when"] == "now" and x.data["fee"]), None)
    assert card is not None
    pid = card.data["pid"]
    card.setFocus()
    pad("a")
    d = seen("player")
    fee = scr.session.view("player", pid=pid)["sign"]["fee"]
    from ui.editor_kit import NumberField
    field = d.content.findChildren(NumberField)[0]
    assert field.as_int() == fee
    pad("left")
    assert field.as_int() < fee
    field.set_value(int(market.asking_fee(c, c.players[pid]) * 0.5))
    d.choose("make_offer")
    _pump(qapp, 40)
    d = seen("refused")                                    # the talks go on
    assert c.players[pid].team_id != c.user_club and market.talks(c, pid)["patience"] < 3
    d.content.findChildren(NumberField)[0].set_value(fee)
    d.choose("make_offer")
    _pump(qapp, 40)
    assert c.players[pid].team_id == c.user_club and _dialog(scr) is None

    # staff
    scr.tabs.set_index(CLUB)
    scr.club.set_view(1)
    _pump(qapp)
    before = dict(club["people"])
    scr.club.people[0].setFocus()
    pad("a")
    seen("staff").choose(0)
    _pump(qapp)
    assert club["people"]["attack"] != before["attack"]

    # the ground
    scr.club.set_view(2)
    _pump(qapp)
    scr.club.works["shop"].setFocus()
    pad("a")
    seen("build").choose("ok")
    _pump(qapp)
    assert club["ground"]["works"] and scr.club.works["shop"].data["ready"]
    club["ground"]["works"].clear()
    scr.refresh()
    scr.club.works["move"].setFocus()
    pad("a")
    d = _dialog(scr)
    if d is not None:                                      # none when no bigger one is free
        seen("grounds")
        pad("a")
        _pump(qapp)
        assert club["ground"]["move"] and _dialog(scr) is None

    # the ground's own look
    scr.club.look_btn.setFocus()
    pad("a")
    d = seen("ground_look")
    club["popularity"] = 80
    d.fields["posts"].edited.emit("club")
    d.fields["grass"].edited.emit("bold")
    assert (club["ground"]["posts"], club["ground"]["grass"]) == ("club", "bold")
    pad("b")
    _pump(qapp)
    assert _dialog(scr) is None

    # a pitch sponsor: signed, then his logo put where you want it
    scr.club.show_sponsors()
    _pump(qapp)
    scr.club.spots["pitch_1"].setFocus()
    pad("a")
    seen("sponsor").choose("steady")
    _pump(qapp)
    d = seen("place")
    was = dict(d.pitch.at)
    pad("right right down x")
    assert (d.pitch.at["z"], d.pitch.at["x"], d.pitch.at["angle"]) == (was["z"] - 2, was["x"] + 1, 90)
    d.pitch.go(0, 0)
    d.choose("ok")
    assert _dialog(scr) is d                               # over the competition's logo: not there
    d.pitch.go(20, 10)
    pad("a")
    _pump(qapp)
    assert _dialog(scr) is None and club["pitch_spots"]["pitch_1"]["x"] == 20
    assert scr.club.spots["pitch_1"].data["on"]
    club["popularity"] = 10
    scr.refresh()
    assert scr.club.spots["pitch_4"].data["value"] == "Locked"

    # a story
    rng = c.rng("test")
    kind = "tickets"
    c.data["story"] = dict(stories.STORIES[kind][0](c, rng) or stories.STORIES["school"][0](c, rng),
                           kind=kind, until="2099-01-01")
    scr.tabs.set_index(HOME)
    scr.refresh()
    scr.open_story()
    seen("story")
    pad("a")
    _pump(qapp)
    assert c.data["story"] is None and scr.banner_text.text()
    assert QApplication.focusWidget() is not None


@pytest.mark.parametrize("size", [(1000, 640), (1280, 690), (1920, 1030)])
def test_stock_menu(scr, window, qapp, pad, size):
    """Rugby 08 style: every entry whole on the screen, reached and opening its page."""
    from PyQt5.QtCore import QRect
    from PyQt5.QtWidgets import QApplication
    from ui.theme import STOCK
    if not STOCK:
        pytest.skip("Rugby 08 style only")
    window.resize(*size)
    _pump(qapp, 40)
    shown = [k for k, t in scr.menu.items() if not t.isHidden()]
    for w in [scr.menu[k] for k in shown] + [scr.home.tiles]:
        at = QRect(w.mapTo(scr, w.rect().topLeft()), w.size())
        assert scr.rect().contains(at) and w.visibleRegion().boundingRect() == w.rect()
    for key in shown:
        if key in ("play", "simulate", "more", "quit", "jobs", "goal", "story"):
            continue
        for way in ["down"] * len(shown) + ["up"] * len(shown):
            if QApplication.focusWidget() is scr.menu[key]:
                break
            pad(way)
        assert QApplication.focusWidget() is scr.menu[key], key
        pad("a")
        assert scr.tabs.index() != 0, key
        for _ in range(3):
            if scr.tabs.index() != 0:
                pad("b")
        assert scr.tabs.index() == 0 and QApplication.focusWidget() is scr.menu[key], key


def test_hub_lists_the_saves(career, scr, window, qapp):
    mode = career[0]
    scr.session.save()
    try:
        window.show_career_hub()
        _pump(qapp)
        hub = window.screen_career_hub
        assert [x for x in hub._saves if x.get("mode") == mode]
        assert hub._cards and hub._cards[0].isVisible() and hub._cards[0]._crest is not None
    finally:
        window.open_career(scr.session)
        _pump(qapp)


@pytest.mark.parametrize("size", [(1000, 640), SIZE])
def test_setup_chooses_the_competition(career, scr, window, qapp, size):
    """One form: the World League is a competition with its own choice."""
    from app.career.session import CareerSession
    window.resize(*size)
    window.show_career_setup()
    setup = window.screen_career_setup
    made = []
    try:
        _pump(qapp, 40)
        for family in ("5002", "world_league"):
            setup.league.set_value(family)
            setup._league_changed()
            _pump(qapp)
            wl = family == "world_league"
            assert setup.stars.isVisible() == wl and setup.role.isVisible() != wl and setup.sack.isVisible()
            at = setup.start_btn.mapTo(window, setup.start_btn.rect().bottomRight())
            assert at.y() < window.height() and setup.width() <= size[0]
            if os.environ.get("R08_SHOTS"):
                window.grab().save(os.path.join(os.environ["R08_SHOTS"], f"setup_{family}_{size[0]}.png"))
        setup.preset._emit("relaxed")
        assert setup.sack.value() == "no"
        setup.preset._emit("standard")
        assert setup.sack.value() == "yes"
        setup.stars._emit("no")
        mp = pytest.MonkeyPatch()
        mp.setattr(CareerSession, "new", classmethod(lambda cls, ds, st: made.append(st) or scr.session))
        try:
            setup._start()
            _wait(qapp, lambda: made)
        finally:
            mp.undo()
        assert made[0]["mode"] == "world_league" and made[0]["star_draft"] is False and made[0]["sackable"] is True
    finally:
        setup.stars.set_value("yes")
        window.open_career(scr.session)
        _pump(qapp)


@pytest.mark.parametrize("code", ["fr", "it", "es"])
def test_every_career_text_has_its_translation(code):
    """What a career says most, in the program's other languages."""
    from shared.i18n import Catalog, load_entries
    cat = Catalog(code, load_entries(code))
    for text in ("NEW CAREER", "Can be sacked", "Stars move up", "Wage room", "Under pressure", "2 contracts ending",
                 "1 contract ending", "NEXT SEASON", "Finish in the top 9", "Toulouse: out in the semi-final, Top 14",
                 "183k a season until 2027", "FOR SALE", "Transfer window closed", "Win 29-18 v Paris: +80k.",
                 "Goal met: Score 4 tries  ·  +70k", "Goal kicker +5", "Refused. They want 412k.",
                 "+54k a match", "Toulon want him too", "MAKE OFFER", "HIRE  ›", "WINDOW CLOSED",
                 "Paris buy W.Skelton from La Rochelle (675k).", "Fans find tickets too dear", "Attack coach needed",
                 "Back to the main menu?", "Simulate the rest of the season?", "SUMMER TRANSFER WINDOW"):
        assert cat.tr(text) != text, text
