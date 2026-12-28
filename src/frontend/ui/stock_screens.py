"""
ui/stock_screens.py — the stock game's screen layouts, with the mod's widgets
=============================================================================
Rugby 08 menu style only (ui/theme.STOCK). A screen builds itself as usual and
then hands itself over here: its own widgets, with everything they do, are put
where the game's screen of the same name has them (its .rfe layouts, 640 x 480
units, of which 348 lie between the two black bars):

    match_setup    Team Select (two strips across the screen, the devices in
                   the middle), then Stadium Select (a panel bottom left)
    dashboard      a competition's menu: the next match over a list
    career         the same for a career
    wizard         the competitions as a list, the emblem of the one selected

    presentation   the match before a challenge or a tournament game, as the
                   game's Challenge Information, then Controller Select
    challenges     Select Challenge: a line per challenge with its start
    hub            the saved tournaments under NEW TOURNAMENT

Nothing here holds state of the match or the tournament.
"""
from PyQt5 import sip
from PyQt5.QtCore import QEvent, QObject, QRect, Qt
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from app.input import Action, KEYMAP
from ui import skin
from ui.pixmap_utils import draw_fitted
from ui.broadcast import MenuTile, display_label
from ui.theme import FONT_MENU

BODY = 348          # units between the bars


def free(widget):
    """Takes the layout off `widget`, its children staying where they are."""
    if widget.layout() is not None:
        sip.delete(widget.layout())


def _placed(layout):
    """The widgets in a layout and the ones inside it."""
    out = set()
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is not None:
            out.add(item.widget())
        elif item.layout() is not None:
            out |= _placed(item.layout())
    return out


def hide_the_rest(*parents):
    """Hides what the new arrangement left out: a widget no layout holds
    would stay painted where it last was."""
    for parent in parents:
        placed = _placed(parent.layout())
        for w in parent.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            if w not in placed:
                w.hide()


def clear_bg(widget, name):
    widget.setObjectName(name)
    widget.setStyleSheet(f"QWidget#{name} {{ background: transparent; }}")
    return widget


def box(kind, owner, margins=(0, 0, 0, 0), spacing=0):
    lay = kind(owner) if owner is not None else kind()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return lay


def set_title(screen_header, text):
    """The page header's title, in the stock's spaced capitals."""
    screen_header.title.setText(skin.spaced(text))
    screen_header._place()


class Strips(QWidget):
    """See-through black bands across the screen, each ending on a line that
    dies away. `bands`: called with the size, gives (rect, dark, line)."""

    def __init__(self, bands, name="stockStrips"):
        super().__init__()
        clear_bg(self, name)
        self.bands = bands
        self.opacity = 1.0

    def paintEvent(self, event):
        p = QPainter(self)
        for rect, alpha, line in self.bands(self.width(), self.height()):
            p.fillRect(rect, QColor(0, 0, 0, alpha))
            if line:
                skin.fading_line(p, rect.x(), rect.bottom() - 1, rect.width(), 2)


class Resized(QObject):
    """Calls `fit` each time `widget` changes size."""

    def __init__(self, widget, fit):
        super().__init__(widget)
        self._fit = fit
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize:
            self._fit()
        return False


class Entry(MenuTile):
    """A line of a stock menu; it answers A itself, on any screen."""

    def keyPressEvent(self, event):
        if KEYMAP.get(event.key()) == Action.CONFIRM:
            self.activate()
        else:
            super().keyPressEvent(event)


def entry(title, action, focus=None):
    tile = Entry(title)
    tile.activated.connect(action)
    if focus is not None:
        focus.register(tile)
    return tile


def as_entry(button, px=25):
    """A push button that starts the match, in the entries' letters."""
    button.setStyleSheet(
        f"QPushButton {{ background: transparent; border: none; padding: 0 14px; color: {skin.LINE};"
        f" font-family: '{FONT_MENU}'; font-weight: bold; font-size: {px}px; }}"
        " QPushButton:hover, QPushButton:focus { color: #ffffff; }"
        " QPushButton:disabled { color: #6e6e6e; }")


# ── Quick match ──────────────────────────────────────────────────────────
TEAMS, STADIUM = 0, 1
TOP, GAP, KIT = 115, 6, 28          # the names' strip, the gap, the kit line


def _bands(h):
    """(names, players, kits): the heights of the team select's bands."""
    u = h / BODY
    top = max(150, round(TOP * u))
    kit = max(42, round(KIT * u))
    foot = round(14 * u)
    return top, h - top - round(GAP * u) - kit - foot, kit


def team_column(col):
    """A side of the team select: name, group and season on the first strip,
    crest behind the player on the second, the kit under them."""
    side = "left" if col.side == "home" else "right"
    align = Qt.AlignLeft if side == "left" else Qt.AlignRight
    col.card.bare = True
    for w in (col._chrome_top, col._chrome_bottom, col.card):
        free(w)
    v = box(QVBoxLayout, col.card)

    edge = (56, 0) if side == "left" else (0, 56)
    top = box(QVBoxLayout, col._chrome_top, (edge[0], 10, edge[1], 8), 2)
    label = display_label(col.side, 11, color="#999999", track=0, family=FONT_MENU)
    label.setContentsMargins(26, 0, 26, 0)
    top.addWidget(label, alignment=align)
    col.name_picker.stock_align = col.group_picker.stock_align = side
    top.addWidget(col.name_picker)
    line = box(QHBoxLayout, None, spacing=6)
    for row in (col.category_row, col.season_row, col.season_row2):
        row.stock_align = side
        row.setMinimumWidth(130)
        row.setMaximumWidth(230)
    group = [col.group_picker, col.category_row]
    col.group_picker.setMaximumWidth(300)
    seasons = [col.season_row, col.season_row2]
    if side == "left":
        for w in group:
            line.addWidget(w, 3)
        for w in seasons:
            line.addWidget(w, 2)
        line.addStretch(1)
    else:
        line.addStretch(1)
        for w in seasons:
            line.addWidget(w, 2)
        for w in group:
            line.addWidget(w, 3)
    top.addLayout(line)
    top.addStretch(1)
    v.addWidget(col._chrome_top)
    v.addSpacing(4)

    col.pitch = clear_bg(QWidget(), f"stockMid{col.side}")
    col.crest_lbl.setParent(col.pitch)
    col.stage.setParent(col.pitch)
    col.stage.setMinimumHeight(0)
    col.stage.setMaximumHeight(16777215)
    v.addWidget(col.pitch, 1)

    foot = box(QHBoxLayout, col._chrome_bottom, (edge[0], 0, edge[1], 0), 8)
    col.kit_row.stock_align = col.kit_variant_row.stock_align = side
    col.kit_row.stock_named = True
    col.edit_squad_btn.setText("STARTING XV")
    col.edit_squad_btn.setMinimumHeight(0)
    # the variants' place is not kept here: nothing under them moves
    keep = col.kit_variant_row.sizePolicy()
    keep.setRetainSizeWhenHidden(False)
    col.kit_variant_row.setSizePolicy(keep)
    parts = [(col.kit_row, 3), (col.kit_variant_row, 3), (None, 1), (col.edit_squad_btn, 0)]
    for w, stretch in parts if side == "left" else reversed(parts):
        if w is None:
            foot.addStretch(stretch)
        else:
            foot.addWidget(w, stretch, Qt.AlignVCenter)
    v.addWidget(col._chrome_bottom)
    col.kit_foot = QWidget()
    clear_bg(col.kit_foot, f"stockFoot{col.side}")
    v.addWidget(col.kit_foot)
    hide_the_rest(col._chrome_top, col._chrome_bottom, col.card)

    Resized(col.pitch, lambda: place_players(col))


def fit_column(col, h):
    if h <= 0:
        return
    top, _mid, kit = _bands(h)
    col._chrome_top.setFixedHeight(top)
    col.name_picker.setFixedHeight(max(44, min(70, round(top * 0.34))) + (18 if col.style == "classic" else 0))
    col._chrome_bottom.setFixedHeight(kit)
    for row in (col.kit_row, col.kit_variant_row):
        row.setFixedHeight(min(44, kit - 4))
    col.edit_squad_btn.setFixedHeight(min(40, kit - 6))
    col.kit_foot.setFixedHeight(max(0, round(14 * h / BODY)))
    place_players(col)


def place_players(col):
    """The crest at the outer side, the player over its inner edge."""
    w, h = col.pitch.width(), col.pitch.height()
    if w <= 0 or h <= 0:
        return
    crest = int(min(h * 0.62, w * 0.42))
    wide = int(min(w * 0.6, h * 0.9))
    left = col.side == "home"
    x = int(w * 0.11) if left else int(w * 0.89) - crest
    col.crest_lbl.setFixedSize(crest, crest)
    col.crest_lbl.move(x, int((h - crest) * 0.5))
    if crest != col._crest_size:
        col._crest_size = crest
        col._apply_crest()
    if col.stage.parentWidget() is col.pitch:
        sx = x + int(crest * 0.62) if left else x + int(crest * 0.38) - wide
        col.stage.setGeometry(sx, 4, wide, h - 8)
        col.stage.raise_()


def match_setup(screen):
    """Quick match as the game's two screens."""
    body = screen.body_scroll.takeWidget()
    lay = screen._body_layout
    while lay.count():
        lay.takeAt(0)
    free(body)

    def bands(w, h):
        top, mid, kit = _bands(h)
        y = h - kit - mid - round(14 * h / BODY)
        return ((QRect(0, 0, w, top), 128, True), (QRect(0, y, w, mid + kit), 128, True),
                (QRect(0, y + mid, w, kit), 90, False))

    strips = Strips(bands, "matchSetupBody")
    lay = screen._body_layout = box(QHBoxLayout, strips)

    # the middle: the devices between the two sides, CONTINUE under them
    middle = clear_bg(QWidget(), "stockMiddle")
    mv = box(QVBoxLayout, middle)
    mv.addStretch(3)
    mv.addWidget(screen.controller_board)
    mv.addStretch(2)
    screen.continue_btn = entry("Continue", lambda: match_step(screen, STADIUM), screen.focus)
    screen.continue_btn.setFixedWidth(200)
    mv.addWidget(screen.continue_btn, alignment=Qt.AlignHCenter)
    screen.stock_foot = QWidget()
    clear_bg(screen.stock_foot, "stockMiddleFoot")
    mv.addWidget(screen.stock_foot)

    # stadium select: the settings, label against value
    panel = Strips(lambda w, h: ((QRect(0, 0, w, h), 128, True),), "stadiumPanel")
    pv = box(QVBoxLayout, panel, (20, 18, 20, 16), 2)
    rows = [screen.stadium_row, screen.environment_row, screen.wind_power_row, screen.weather_row,
            screen.half_row, screen.difficulty_row]
    for row in rows:
        if hasattr(row, "set_compact"):
            row.set_compact(False)
        row.setMinimumHeight(0)
        pv.addWidget(row)
    pv.addSpacing(10)
    screen.advanced_btn.setParent(panel)
    screen.advanced_btn.hide()                  # its entry stands for it
    screen.advanced_entry = entry("Advanced", screen.toggle_advanced, screen.focus)
    # the button stays what the match launch enables and presses
    screen.play_btn.setParent(panel)
    screen.play_btn.setText("KICK OFF")
    as_entry(screen.play_btn, 28)
    last = box(QHBoxLayout, None, spacing=12)
    last.addWidget(screen.advanced_entry, 1)
    last.addWidget(screen.play_btn)
    pv.addLayout(last)
    screen.stadium_panel, screen.stadium_rows = panel, rows

    old = screen.mid_col
    lay.addWidget(screen.home_col, 1)
    lay.addWidget(middle)
    lay.addWidget(screen.away_col, 1)
    screen.mid_col = middle
    old.setParent(None)
    old.deleteLater()

    page = clear_bg(QWidget(), "stadiumPage")
    ph = box(QVBoxLayout, page, (0, 0, 0, 14))
    ph.addStretch(1)
    ph.addWidget(panel, 0, Qt.AlignLeft)
    screen.stadium_page = page
    screen.body_scroll.setWidget(strips)
    root = screen.layout()
    root.insertWidget(root.indexOf(screen.body_scroll) + 1, page, 1)
    for col in (screen.home_col, screen.away_col):
        team_column(col)
    screen.stock_step = None
    match_step(screen, TEAMS)
    Resized(strips, lambda: fit_match(screen))


def fit_match(screen):
    h = screen.card_height()
    if h <= 0:
        return
    _top, _mid, kit = _bands(h)
    line = min(38, kit - 4)
    screen.continue_btn.setFixedHeight(line)
    screen.stock_foot.setFixedHeight(round(14 * h / BODY) + (kit - line) // 2)
    screen.mid_col.setFixedWidth(max(250, min(340, round(screen.width() * 0.21))))
    for col in (screen.home_col, screen.away_col):
        fit_column(col, h)
    unit = max(1.35, min(2.4, screen.height() / 480))
    for row in screen.stadium_rows:
        row.setFixedHeight(round(22 * unit))
    screen.advanced_entry.setFixedHeight(round(21 * unit))
    screen.stadium_panel.setFixedWidth(min(screen.width(), max(560, round(screen.width() * 0.56))))


def match_step(screen, step):
    """Shows the team or the stadium select."""
    if step == screen.stock_step:
        return
    first = screen.stock_step is None
    screen.stock_step = step
    screen.body_scroll.setVisible(step == TEAMS)
    screen.stadium_page.setVisible(step == STADIUM)
    set_title(screen.header_widget, "Team select" if step == TEAMS else "Stadium select")
    if not first:
        screen._update_hints()
        (screen.continue_btn if step == TEAMS else screen.play_btn).setFocus()


# ── New tournament: the competitions ─────────────────────────────────────
class Emblem(QWidget):
    """The emblem of the competition under the focus, at the right."""

    def __init__(self):
        super().__init__()
        clear_bg(self, "stockEmblem")
        self.pixmap = None

    def show_card(self, card):
        from screens.tournament.common import competition_emblem
        self.pixmap = competition_emblem(card.ds, card.tpl, 320)
        self.update()

    def paintEvent(self, event):
        if self.pixmap is None or self.pixmap.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        size = min(320, self.width() - 40, self.height() - 40)
        if size > 20:
            draw_fitted(p, QRect((self.width() - size) // 2, 40, size, size), self.pixmap)


def wizard(screen, body_layout):
    """The competitions as the tournaments menu: a list in a panel at the
    left, the emblem of the one under the focus at the right."""
    screen.steps.hide()
    body_layout.setContentsMargins(0, 0, 0, 0)
    area = screen.stack.widget(0)
    page = area.widget()
    grid = screen.comp_grid
    title = page.layout().itemAt(0).widget()
    title.hide()
    page.layout().setContentsMargins(0, 0, 0, 0)
    page.layout().removeItem(grid)
    row = box(QHBoxLayout, None)
    panel = Strips(lambda w, h: ((QRect(0, 0, w, h), 128, True),), "competitions")
    pv = box(QVBoxLayout, panel, (60, 16, 20, 20))
    grid.setVerticalSpacing(0)
    pv.addLayout(grid)
    screen.emblem = Emblem()
    home = screen.stack.parentWidget()          # the other pages: the settings' dark panel over the photo
    screen.page_panel = Strips(lambda w, h: ((QRect(0, 0, w, h), 150, False),), "wizardPages")
    screen.page_panel.setParent(home)
    screen.page_panel.lower()
    Resized(home, lambda: screen.page_panel.setGeometry(home.rect()))
    row.addWidget(panel, 4, Qt.AlignTop)
    row.addWidget(screen.emblem, 3)
    page.layout().insertLayout(0, row, 1)
    Resized(screen, lambda: wizard_cards(screen))


def wizard_cards(screen):
    unit = max(1.35, min(2.4, screen.height() / 480))
    for card in screen._comp_cards:
        card.setFixedHeight(round(25 * unit))
        if not getattr(card, "_shown_by_emblem", False):
            card._shown_by_emblem = True
            card.focused.connect(lambda c=card: screen.emblem.show_card(c))
    if screen._comp_cards and screen.emblem.pixmap is None:
        screen.emblem.show_card(screen._comp_cards[0])


def wizard_page(screen, page):
    """What goes with the page: the title, the button at the bottom."""
    screen.next_btn.setVisible(page != 0)
    screen.page_panel.setVisible(page != 0)
    screen.page_panel.setGeometry(screen.page_panel.parentWidget().rect())
    chosen = next((c for c in screen._comp_cards if c.selected), None)
    set_title(screen.header, "Tournaments" if page == 0 or chosen is None else f"{chosen.title} settings")
    margin = 0 if page == 0 else 70
    lay = screen.next_btn.parentWidget().layout()
    lay.setContentsMargins(margin, 0 if page == 0 else 14, margin, 0 if page == 0 else 16)


# ── A competition's menu ─────────────────────────────────────────────────
class NextMatch(QWidget):
    """The strip over the menu: both teams around the competition's emblem,
    the round and the ground under them; or the news when no match is next."""

    def __init__(self):
        super().__init__()
        clear_bg(self, "stockNextMatch")
        self.emblem = self.home = self.away = None
        self.lines, self.note = [], ""

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        band = QRect(round(w * 0.0625), 0, round(w * 0.875), h - 2)
        p.fillRect(band, QColor(0, 0, 0, 225))
        skin.fading_line(p, band.x(), band.bottom() - 1, band.width(), 2)
        mid, big = w // 2, int(h * 0.66)

        def picture(pix, cx, size, cy):
            draw_fitted(p, QRect(int(cx - size / 2), int(cy - size / 2), size, size), pix)

        if self.home:
            picture(self.emblem, mid, big, h * 0.46)
            room = band.width() / 2 - big / 2 - 40
            for (name, crest), side in ((self.home, -1), (self.away, 1)):
                near = mid + side * (big / 2 + 22)
                size = int(h * 0.5)
                picture(crest, near + side * size / 2, size, h * 0.52)
                x = near - room if side < 0 else near
                align = Qt.AlignRight if side < 0 else Qt.AlignLeft
                text = skin.fitted(p, name.upper(), h * 0.13, room)
                skin.shadow_text(p, QRect(int(x), int(h * 0.05), int(room), int(h * 0.2)),
                                 align | Qt.AlignVCenter, text, "#ffffff")
            if self.lines:
                for text, side in zip(self.lines, (-1, 1)):
                    x = mid - big / 2 - 22 - room if side < 0 else mid + big / 2 + 22
                    text = skin.fitted(p, text.upper(), h * 0.095, room)
                    skin.shadow_text(p, QRect(int(x), int(h * 0.79), int(room), int(h * 0.16)),
                                     (Qt.AlignRight if side < 0 else Qt.AlignLeft) | Qt.AlignVCenter, text, skin.LINE)
        else:
            picture(self.emblem, band.x() + big * 0.75, big, h * 0.48)
            x = band.x() + big * 1.4
            room = band.right() - 24 - x
            for i, (text, px, color) in enumerate(self.lines):
                text = skin.fitted(p, text, px * h, room)
                skin.shadow_text(p, QRect(int(x), int(h * (0.12 + 0.25 * i)), int(room), int(h * 0.24)),
                                 Qt.AlignLeft | Qt.AlignVCenter, text, color)


def _menu(screen, body_layout, items, beside=None):
    """The next match over a list of entries, on the first page of `screen`
    (its `pages`, `stack` and `tabs`), in place of the tabs. `items`:
    (key, title, action); `beside`: a widget at the right of the list."""
    screen.tabs.hide()
    body_layout.setContentsMargins(0, 0, 0, 0)
    body_layout.setSpacing(0)
    page = screen.pages[0].layout_
    page.setContentsMargins(0, 0, 0, 0)
    page.setSpacing(0)
    screen.next_match = NextMatch()
    page.addWidget(screen.next_match)

    panel = Strips(lambda w, h: ((QRect(0, 0, w, h), 128, True),), "competitionMenu")
    pv = box(QVBoxLayout, panel, (24, 8, 16, 12))
    screen.menu = {}

    def item(key, title, action):
        def go():
            screen.menu_at = key
            action()
        screen.menu[key] = tile = entry(title, go, screen.focus)
        pv.addWidget(tile)
    for one in items:
        item(*one)
    screen.menu_at = "play"
    screen.menu_panel = panel
    page.addSpacing(10)
    if beside is None:
        page.addWidget(panel, 0, Qt.AlignHCenter)
    else:
        row = box(QHBoxLayout, None, (60, 0, 60, 0), 24)
        row.addStretch(1)
        row.addWidget(panel, 0, Qt.AlignTop)
        side = box(QHBoxLayout, None)
        side.addWidget(beside, 0, Qt.AlignRight | Qt.AlignTop)
        row.addLayout(side, 1)
        page.addLayout(row)
    page.addStretch(1)
    for i, p in enumerate(screen.pages):
        if i:
            m = p.layout_.contentsMargins()
            p.layout_.setContentsMargins(60, m.top(), 60, m.bottom())
    Resized(screen, lambda: fit_dashboard(screen))


def _unseen(screen):
    """Where what the mod's home shows goes on existing: its buttons are
    what the menu presses."""
    holder = QWidget(screen)
    holder.hide()
    return holder, QVBoxLayout(holder)


def dashboard(screen, body, body_layout):
    """The competition's pages behind a menu, as in the game, not tabs."""
    from screens.tournament import dashboard as d
    page = screen.pages[d.HOME].layout_
    unseen, keep = _unseen(screen)
    page.removeWidget(screen.banner)
    while page.count():
        item = page.takeAt(0)
        if item.layout() is not None:
            item.layout().setParent(None)
            keep.addLayout(item.layout())
        elif item.widget() is not None:
            keep.addWidget(item.widget())
    page.addWidget(screen.banner)
    _menu(screen, body_layout, [
        ("play", "Next match", lambda: screen.primary_btn.click()),
        ("squad", "Starting XV", lambda: screen._go_tab(d.TEAM)),
        ("fixtures", "Fixtures", lambda: screen._open_view(d.FIXTURES)),
        ("table", "Standings", lambda: screen._open_view(d.TABLE)),
        ("bracket", "Finals", lambda: screen._open_view(d.BRACKET)),
        ("stats", "Statistics", lambda: screen._go_tab(d.STATS)),
        ("news", "News", lambda: screen._go_tab(d.NEWS)),
        ("rules", "Rules", lambda: screen._go_tab(d.RULES)),
        ("prefs", "Settings", lambda: screen._go_tab(d.PREFS)),
        ("more", "More", lambda: screen._more_menu()),
        ("quit", "Quit", lambda: screen._leave())])
    for b in screen.view_btns:                  # the menu opens each view
        b.setParent(unseen)


# ── A career's menu ──────────────────────────────
def career(screen, body_layout):
    """As a competition's menu; the numbers of the mod's home at its right."""
    from screens.career import dashboard as d
    from screens.career.tabs import season as v
    unseen, keep = _unseen(screen)
    home = screen.home
    tiles = home.tiles
    tiles.setParent(None)
    tiles.stand_up(200)
    screen.pages[d.HOME].layout_.removeWidget(home)
    keep.addWidget(home)
    _menu(screen, body_layout, [
        ("play", "Next match", lambda: home.primary_btn.click()),
        ("simulate", "Simulate", lambda: home.sim_btn.click()),
        ("goal", "Match goal", lambda: screen.pick_goal()),
        ("story", "Story", lambda: screen.open_story()),
        ("jobs", "Job offers", lambda: screen.job_offers()),
        ("squad", "Starting XV", lambda: screen._go_tab(d.SQUAD)),
        ("transfers", "Transfers", lambda: screen._go_tab(d.TRANSFERS)),
        ("club", "Club", lambda: screen._go_tab(d.CLUB)),
        ("nation", "Nation", lambda: screen._go_tab(d.NATION)),
        ("fixtures", "Fixtures", lambda: screen.open_view(v.FIXTURES)),
        ("table", "Standings", lambda: screen.open_view(v.TABLE)),
        ("bracket", "Finals", lambda: screen.open_view(v.BRACKET)),
        ("trophies", "Trophies", lambda: screen.open_view(v.TROPHIES)),
        ("news", "News", lambda: screen.open_view(v.NEWS)),
        ("career", "Career", lambda: screen.open_view(v.CAREER)),
        ("more", "More", lambda: screen.more_menu()),
        ("quit", "Quit", lambda: screen._leave())], beside=tiles)
    for b in screen.season.view_btns:
        b.setParent(unseen)
    Resized(screen.stack, lambda: fit_dashboard(screen))        # a message over the pages


def refresh_career(screen):
    from screens.career import dashboard as d
    from screens.career.tabs import season as v
    from screens.tournament.common import competition_emblem, tournament_crest
    home, strip, menu = screen.home, screen.next_match, screen.menu
    t, f = home.shown
    if f is not None:
        strip.emblem = competition_emblem(screen.ds, t.template, 160)
        strip.home, strip.away = [(t.team_name(tid), tournament_crest(screen.ds, t, tid, 128))
                                  for tid in (f.home, f.away)]
        strip.lines = [f.label, home.venue.text()]
    else:
        league = screen.career.league
        strip.emblem = competition_emblem(screen.ds, league.template, 160) if league else None
        strip.home = strip.away = None
        strip.lines = [(home.eyebrow.text(), 0.1, skin.TEXT), (home.title.text(), 0.19, "#ffffff"),
                       (home.info.text(), 0.085, skin.LINE)]
    waiting = screen.waiting
    count = lambda title, tab: f"{title}  ({waiting[tab]})" if waiting.get(tab) else title  # noqa: E731
    menu["play"].title = home.primary_btn.text()
    menu["play"].setVisible(not home.primary_btn.isHidden())
    menu["simulate"].setVisible(not home.sim_btn.isHidden())
    menu["jobs"].setVisible(screen.has_job_offers())
    goal = [g.data["text"] for g in home.goals if g.selected and g.data and not g.isHidden()]
    menu["goal"].setVisible(bool(goal) and not home.goal_row.isHidden())
    menu["goal"].title = f"GOAL: {goal[0].upper()}" if goal else "GOAL"
    story = screen.career.data.get("story")
    menu["story"].setVisible(bool(story))
    menu["story"].title = story["title"].upper() if story else "STORY"
    for key, title, tab in (("transfers", "TRANSFERS", d.TRANSFERS), ("club", "CLUB", d.CLUB),
                            ("nation", "NATION", d.NATION)):
        menu[key].title = count(title, tab)
        menu[key].setVisible(tab not in screen.tabs.hidden)
        menu[key].update()
    shown = screen.season.views_shown()
    for key, view in (("table", v.TABLE), ("bracket", v.BRACKET)):
        menu[key].setVisible(view in shown)
    names = {d.SQUAD: "Starting XV", d.TRANSFERS: "Transfers", d.CLUB: "Club", d.NATION: "Nation",
             d.SEASON: {v.TABLE: "Standings", v.FIXTURES: "Fixtures", v.BRACKET: "Finals", v.TROPHIES: "Trophies",
                        v.NEWS: "News", v.CAREER: "Career"}[screen.season.view]}
    set_title(screen.header, f"{screen.title()} {names.get(screen.tabs.index(), '')}".strip())
    fit_dashboard(screen)
    strip.update()


def fit_dashboard(screen):
    room = screen.stack.height()
    if room <= 0:
        return
    shown = sum(not t.isHidden() for t in screen.menu.values()) or 1
    strip = max(round(room * 0.2), min(round(room * 0.31), room - 34 - 24 * shown))      # a long menu: less of it
    screen.next_match.setFixedHeight(strip)
    each = max(19, min(round(25 * room / BODY), (room - strip - 10 - 24) // shown))
    for tile in screen.menu.values():
        tile.setFixedHeight(each)
    screen.menu_panel.setFixedWidth(max(380, round(screen.width() * 0.42)))


def refresh_dashboard(screen):
    """After the mod's home was filled: its state in the strip and the menu."""
    from screens.tournament import dashboard as d
    from screens.tournament.common import competition_emblem, tournament_crest
    from app.tournament import report
    t, strip, menu = screen.t, screen.next_match, screen.menu
    strip.emblem = competition_emblem(screen.ds, t.template, 160)
    f = None if screen.match_view.isHidden() else screen._shown_fixture()
    if f is not None:
        strip.home, strip.away = [(t.team_name(tid), tournament_crest(screen.ds, t, tid, 128))
                                  for tid in (f.home, f.away)]
        venue = report.venue_name(screen.ds, f)
        strip.lines = [f.label, f"at {venue}" if venue else ""]
    else:
        strip.home = strip.away = None
        strip.lines = [(screen.msg_kicker.text() or screen.hero_eyebrow.text(), 0.1, skin.TEXT),
                       (screen.msg_title.text(), 0.19, "#ffffff"), (screen.msg_info.text(), 0.085, skin.LINE)]
    play = screen.primary_btn
    menu["play"].title = play.text()
    menu["play"].setVisible(not play.isHidden())
    menu["table"].setVisible(screen._has_table)
    menu["bracket"].setVisible(screen._has_bracket)
    menu["more"].setVisible(not screen.more_btn.isHidden())
    names = {d.TEAM: "Starting XV", d.STATS: "Statistics", d.NEWS: "News", d.RULES: "Rules", d.PREFS: "Settings",
             d.COMP: {d.TABLE: "Standings", d.FIXTURES: "Fixtures", d.BRACKET: "Finals"}[screen._view]}
    page = names.get(screen.tabs.index(), "")
    set_title(screen.header, f"{t.name} {page}".strip())
    fit_dashboard(screen)
    strip.update()


def focus_dashboard(screen):
    """On the menu: the entry last used; on a page: the page."""
    from screens.tournament import dashboard as d
    if screen.tabs.index() == d.HOME:
        tile = screen.menu.get(screen.menu_at)
        if tile is None or tile.isHidden():
            tile = next(t for t in screen.menu.values() if not t.isHidden())
        tile.setFocus()
    elif screen.tabs.index() == d.TEAM and screen.squad.session:
        screen.squad.enter()
    else:
        inside = screen.focus.alive(screen.stack.currentWidget())
        (inside[0] if inside else screen).setFocus()


# ── The saved tournaments ────────────────────────────────────────────────
def hub(screen, body_layout, top):
    """NEW TOURNAMENT (NEW CAREER) in the menu's panel, the saves under it."""
    body_layout.setContentsMargins(0, 0, 0, 14)
    screen._scroll.setMaximumWidth(16777215)
    holder = screen._scroll.widget()
    lay = holder.layout()
    lay.setContentsMargins(0, 0, 0, 0)
    lay.removeItem(top)
    lay.takeAt(0)                       # the gap that was under it
    panel = Strips(lambda w, h: ((QRect(0, 0, w, h), 128, True),), "tournamentMenu")
    pv = box(QVBoxLayout, panel, (60, 14, 20, 18))
    for tile in (screen.new_tile, screen.create_tile):
        if tile is not None:
            top.removeWidget(tile)
            tile.setFixedHeight(38)
            pv.addWidget(tile)
    line = box(QHBoxLayout, None)
    line.addWidget(panel, 5)
    line.addStretch(3)
    lay.insertLayout(0, line)
    lay.insertSpacing(1, 22)
    for section, _heading, _rows in screen.sections.values():
        section.layout().setContentsMargins(80, 0, 80, 14)


# ── Before a challenge or a tournament match ─────────────────────────────
INFO, SIDES = 0, 1


def side_card(card):
    """A side of the controller select: as team_column, nothing to pick but
    the kit."""
    side = "left" if card.side == "home" else "right"
    align = Qt.AlignLeft if side == "left" else Qt.AlignRight
    card.card.bare = True
    free(card.card)
    v = box(QVBoxLayout, card.card)
    edge = (82, 0) if side == "left" else (0, 82)
    card.top = clear_bg(QWidget(), f"sideTop{card.side}")
    top = box(QVBoxLayout, card.top, (edge[0], 10, edge[1], 8), 4)
    card.eyebrow.setStyleSheet(card.eyebrow.styleSheet().replace(card.tint, "#999999"))
    top.addWidget(card.eyebrow, alignment=align)
    card.name.setAlignment(align | Qt.AlignVCenter)
    card.name.setFont(skin.menu_font(29))
    top.addWidget(card.name)
    top.addStretch(1)
    card.rule.hide()
    v.addWidget(card.top)
    v.addSpacing(4)
    card.pitch = clear_bg(QWidget(), f"sideMid{card.side}")
    card.crest_lbl.setParent(card.pitch)
    card.stage.setParent(card.pitch)
    card.stage.setMinimumHeight(0)
    v.addWidget(card.pitch, 1)
    card.foot = clear_bg(QWidget(), f"sideFoot{card.side}")
    foot = box(QHBoxLayout, card.foot, (max(0, edge[0] - 26), 0, max(0, edge[1] - 26), 0), 8)
    card.kit_row.stock_align = side
    card.kit_row.stock_named = True
    card.squad_btn.setMinimumHeight(0)
    card.squad_btn.setMinimumWidth(0)
    parts = [(card.kit_row, 3), (None, 1), (card.squad_btn, 0)]
    for w, stretch in parts if side == "left" else reversed(parts):
        if w is None:
            foot.addStretch(stretch)
        else:
            foot.addWidget(w, stretch, Qt.AlignVCenter)
    v.addWidget(card.foot)
    card.base = clear_bg(QWidget(), f"sideBase{card.side}")
    v.addWidget(card.base)
    hide_the_rest(card.card)
    Resized(card.pitch, lambda: place_players(card))


def presentation(screen, body, body_layout, bottom):
    """The match-up between the game's two strips; what a challenge has to
    say first (briefing, objectives, choices) on a page before it."""
    root = screen.layout()

    def bands(w, h):
        top, mid, kit = _bands(h)
        y = h - kit - mid - round(14 * h / BODY)
        return ((QRect(0, 0, w, top), 128, True), (QRect(0, y, w, mid + kit), 128, True),
                (QRect(0, y + mid, w, kit), 90, False))

    strips = screen.sides_page = Strips(bands, "presentationSides")
    lay = box(QHBoxLayout, strips)
    middle = screen.middle = clear_bg(QWidget(), "presentationMiddle")
    mv = box(QVBoxLayout, middle)
    screen.round_label = display_label("", 12, track=0, color=skin.LINE, family=FONT_MENU)
    screen.round_label.setAlignment(Qt.AlignCenter)
    screen.round_label.setWordWrap(True)
    mv.addWidget(screen.round_label)
    mv.addStretch(3)
    mv.addWidget(screen.controller_board)
    mv.addStretch(2)
    for button in (screen.referee_btn, screen.play_btn):
        bottom.removeWidget(button)
        as_entry(button)
        button.setMinimumHeight(0)
        button.setMinimumWidth(0)
        mv.addWidget(button)
    screen.stock_foot = clear_bg(QWidget(), "presentationFoot")
    mv.addWidget(screen.stock_foot)
    lay.addWidget(screen.home_card, 1)
    lay.addWidget(middle)
    lay.addWidget(screen.away_card, 1)
    for card in (screen.home_card, screen.away_card):
        bottom.removeWidget(card.squad_btn)
        side_card(card)
    root.removeItem(bottom)

    # the first page: the mod's match card, across the screen
    body_layout.removeWidget(screen.mid_card)
    info = screen.info_page = Strips(lambda w, h: ((QRect(0, 0, w, h), 128, True),), "presentationInfo")
    iv = box(QVBoxLayout, info, (0, 0, 0, 14))
    screen.mid_card.setMaximumWidth(16777215)
    screen.mid_card.bare = True
    screen.mid_card.layout().setContentsMargins(120, 18, 120, 6)
    screen.objectives_box.setStyleSheet(        # words on the panel, no frame
        "QFrame#objectivesBox { background: transparent; border: none; }"
        " QFrame#objectivesBox QLabel { border: none; background: transparent; }")
    screen.objectives_box.layout().setContentsMargins(0, 6, 0, 6)
    iv.addWidget(screen.mid_card, 1)
    screen.continue_btn = entry("Continue", lambda: presentation_step(screen, SIDES), screen.focus)
    screen.continue_btn.setFixedSize(210, 38)
    iv.addWidget(screen.continue_btn, 0, Qt.AlignHCenter)

    at = root.indexOf(body)
    root.removeWidget(body)
    root.insertWidget(at, strips, 1)
    root.insertWidget(at + 1, info, 1)
    text = screen.text_scroll                   # as tall as what it says, no taller
    Resized(text.widget(), lambda: fit_briefing(screen))
    screen.controls_card.setParent(None)
    screen.controls_card.setParent(body)
    body.setParent(screen)
    body.hide()                                 # empty now
    screen.step = SIDES
    Resized(strips, lambda: fit_presentation(screen))


def fit_briefing(screen):
    body = screen.text_scroll.widget()
    tall = body.layout().totalHeightForWidth(max(60, screen.text_scroll.viewport().width()))
    screen.text_scroll.setMaximumHeight(max(60, tall + 4))


def fit_presentation(screen):
    h = screen.sides_page.height()
    if h <= 0:
        return
    top, _mid, kit = _bands(h)
    foot = round(14 * h / BODY)
    line = min(38, kit - 4)
    screen.play_btn.setFixedHeight(line)
    screen.referee_btn.setFixedHeight(line)
    screen.round_label.setFixedHeight(top)
    screen.stock_foot.setFixedHeight(foot + (kit - line) // 2)
    screen.middle.setFixedWidth(max(250, min(340, round(screen.width() * 0.21))))
    for card in (screen.home_card, screen.away_card):
        card.top.setFixedHeight(top)
        card.foot.setFixedHeight(kit)
        card.kit_row.setFixedHeight(min(44, kit - 4))
        card.squad_btn.setFixedHeight(min(38, kit - 6))
        card.base.setFixedHeight(foot)
        place_players(card)


def has_info(p):
    return bool(p and (p.briefing or p.objectives or p.choices))


def presentation_filled(screen):
    """After present(): the first page when it has something on it."""
    p = screen.p
    screen.round_label.setText("" if has_info(p) else "\n".join(x for x in [p.heading, *p.details] if x).upper())
    fit_briefing(screen)
    presentation_step(screen, INFO if has_info(p) else SIDES)


def presentation_step(screen, step):
    screen.step = step
    screen.info_page.setVisible(step == INFO)
    screen.sides_page.setVisible(step == SIDES)
    header = screen.header_holder.itemAt(0)
    if header is not None:
        set_title(header.widget(), "Challenge information" if step == INFO else "Controller select")
    if screen.isVisible():
        (screen.continue_btn if step == INFO else screen.play_btn).setFocus()


# ── Challenges ───────────────────────────────────────────────────────────
def paint_challenge(p, card):
    """A line of Select Challenge: its name, the match-up, the minute and the
    score it starts from."""
    from app import challenges as ch
    d, w, h = card.data, card.width(), card.height()
    on = card.hasFocus() or card.underMouse()
    p.fillRect(QRect(0, 0, w, h - 2), QColor(0, 0, 0, 170 if on else 110))
    skin.fading_line(p, 0, h - 2, w, 2, "#ffffff" if on else "#8c8c8c", solid=0.12 if on else 0.3)
    text = skin.fitted(p, d["name"].upper(), h * 0.19, w - 80)
    skin.shadow_text(p, QRect(40, int(h * 0.06), w - 80, int(h * 0.28)), Qt.AlignLeft | Qt.AlignVCenter, text,
                     "#ffffff" if on else skin.LINE)
    size, y = int(h * 0.5), int(h * 0.38)
    for side, x in (("home", 44), ("away", 44 + size + 54)):
        draw_fitted(p, QRect(x, y, size, size), card._crests[side])
        if d["user_side"] == side:              # yours
            skin.fading_line(p, x, h - 9, size, 3, "#ffffff", solid=0.2)
    p.setFont(skin.menu_font(h * 0.13))
    skin.shadow_text(p, QRect(44 + size, y, 54, size), Qt.AlignCenter, "V", skin.LINE)
    home, away = ch.start_score(d)
    minute = ch.start_minute(d)
    if card.problems:
        text = skin.fitted(p, "Cannot be played: " + "; ".join(card.problems), h * 0.13, w * 0.6)
        skin.shadow_text(p, QRect(int(w * 0.34), y, int(w * 0.62), size), Qt.AlignLeft | Qt.AlignVCenter, text,
                         skin.LINE)
        return
    cells = [("You play", card._names[d["user_side"]]),
             ("Start time", f"{minute}'" if minute is not None else "KICK-OFF"), ("Start score", f"{home} - {away}")]
    left, each = int(w * 0.34), (w * 0.64) / 3
    for i, (label, value) in enumerate(cells):
        cell = QRect(int(left + i * each), y, int(each) - 12, size)
        p.setFont(skin.menu_font(h * 0.11, bold=False))
        skin.shadow_text(p, cell.adjusted(0, 0, 0, -size // 2), Qt.AlignCenter, label.upper(), "#999999")
        value = skin.fitted(p, value, h * 0.15, cell.width())
        skin.shadow_text(p, cell.adjusted(0, size // 2 - 4, 0, 0), Qt.AlignHCenter | Qt.AlignTop, value,
                         "#ffffff" if on else skin.LINE)


# ── Full time ────────────────────────────────────────────────────────────
def full_time(screen, body):
    """The score on a strip under the bar."""
    def bands(w, _h):
        line = screen.report.scoreline
        return ((QRect(0, 0, w, line.mapTo(body, line.rect().bottomLeft()).y() + 8), 150, True),)

    as_entry(screen.menu_btn)
    strip = Strips(bands, "fullTimeStrip")
    strip.setParent(body)
    strip.lower()
    Resized(body, lambda: strip.setGeometry(body.rect()))
