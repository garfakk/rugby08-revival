"""
ui/skin.py — the Rugby 08 menu style
====================================
Settings > Menu Style "Rugby 08": the mod's screens dressed as the stock
game's menus. Only a skin: the same screens, widgets, keys and layouts, with
    - ui/theme.py's stock colours and font (theme.STOCK, fixed at start),
    - Backdrop: the game's menu photos behind the see-through screens,
    - the black bars and the entry list of the stock main menu, drawn by the
      widgets themselves (ui/broadcast.py) with the helpers below,
    - Sounds: the game's own menu sounds.
Pictures and sounds are read from the player's game (shared/stock_menu.py);
without them the style still works, on black and silent.

Sizes follow the stock layouts (xml/frontend/*.rfe), drawn 480 units high.
"""
import os
import random
import threading

from PyQt5 import sip
from PyQt5.QtCore import QEasingCurve, QEvent, QObject, QPointF, QRectF, Qt, QTimer, QUrl, QVariantAnimation
from PyQt5.QtGui import QColor, QCursor, QFont, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PyQt5.QtWidgets import QAbstractButton, QApplication, QLabel, QScrollArea, QSizePolicy, QWidget

from app.input import Action, KEYMAP
from shared.log import get_logger
from ui import motion
from ui.theme import ACCENT, ACCENT_DIM, BORDER, FONT_BODY, FONT_DISPLAY, FONT_MENU, STOCK

log = get_logger(__name__)

try:
    from PyQt5.QtMultimedia import QSoundEffect
except ImportError:
    QSoundEffect = None

UNITS = 480.0                     # the stock layouts' height
LINE = "#d2d2d2"                  # the hairline of the black bars
TEXT = "#bfbfbf"                  # a menu entry at rest
TEXT_ON = "#ffffff"               # the one selected
PANEL = QColor(0, 0, 0, 128)      # behind the entries
HEADER_HEIGHT = 76                # every screen's top bar (page_header)
ITEM = 25                         # one entry's height, in units
INDENT = 22                       # room left of an entry's text, to slide in from
PHOTO_MS, PHOTO_FADE_MS = 9000, 1600
SWITCH_MS = 200                   # one screen fading into the next

# The game's photo categories (shared/stock_menu.py) for our screens, by class.
MENU_PHOTOS = 0
PHOTOS = {
    "MatchSetupContainer": 3, "MatchPresentationScreen": 3, "PostMatchScreen": 13,
    "ChallengeModeScreen": 2, "ChallengeResultScreen": 13,
    "TournamentHubScreen": 8, "TournamentWizardScreen": 8, "TournamentIntroScreen": 6,
    "TournamentDashboardScreen": 6,
    "CareerHubScreen": 8, "CareerSetupScreen": 8, "CareerDashboardScreen": 6,
    "TeamEditorScreen": 10, "PlayerEditorScreen": 10, "SquadEditorScreen": 10,
    "GameRosterScreen": 10, "ChallengeEditorScreen": 10, "TournamentEditorScreen": 10,
    "StadiumEditorScreen": 7, "RefereeEditorScreen": 10, "UserEditsScreen": 10,
}
PLAIN = ("MainMenuScreen", "GameModesScreen", "ToolsScreen")      # photo at full strength
READABLE = 38                     # the others are full of text: this dark on average (0-255)

_assets = None
_pixmaps = {}


def assets():
    global _assets
    if _assets is None:
        from shared.app_paths import user_data_directory
        from shared.config import config
        from shared.stock_menu import StockMenu
        _assets = StockMenu(config.R08_data_gob_filepath,
                            os.path.join(config.R08_directory, "Audio", "aems.big"),
                            os.path.join(user_data_directory(), "cache", "stock_menu"))
    return _assets


def texture(name, package="frontend/textures/fe_common"):
    """A stock menu texture; a null pixmap when the game's file can't be read."""
    if name not in _pixmaps:
        path = assets().texture(name, package)
        _pixmaps[name] = QPixmap(path) if path else QPixmap()
    return _pixmaps[name]


def medal():
    return texture("eamedal", "frontend/textures/frame")


# ── photos ───────────────────────────────────────────────────────────────
class Backdrop(QWidget):
    """The window's background: a menu photo filling it, on the menus the
    three photos of its set fading into one another as in the game."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stockBackdrop")
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self._category = None
        self._set, self._photo = None, 1
        self._dark, self._cycle = False, False
        self._now, self._next, self._mix = None, None, 1.0
        self._scaled = {}
        self._fade = QVariantAnimation(self)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.valueChanged.connect(self._set_mix)
        self._fade.finished.connect(self._faded)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._next_photo)

    def show_for(self, screen):
        name = type(screen).__name__
        category = PHOTOS.get(name, MENU_PHOTOS)
        plain = name in PLAIN
        self._dark, self._cycle = not plain, plain
        if category != self._category:
            sets = assets().background_sets(category)
            self._category = category
            self._set, self._photo = (random.choice(sets) if sets else None), 1
            self._change(self._load(), SWITCH_MS * 2)
            if plain and self._set is not None:
                self._decode_ahead(category, self._set)
        self._run()
        self.update()

    @staticmethod
    def _decode_ahead(category, number):
        """The set's other photos into the cache, off the GUI thread."""
        from shared.stock_menu import PHOTOS_PER_SET
        source = assets()
        threading.Thread(target=lambda: [source.background(category, number, n)
                                         for n in range(2, PHOTOS_PER_SET + 1)],
                         name="menu-photos", daemon=True).start()

    def _run(self):
        if self._cycle and self._set is not None and self.isVisible() and motion.enabled():
            self._timer.start(PHOTO_MS)
        else:
            self._timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        self._run()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def _load(self):
        if self._set is None:
            return None
        path = assets().background(self._category, self._set, self._photo)
        return path or None

    def _next_photo(self):
        from shared.stock_menu import PHOTOS_PER_SET
        if not self.window().isActiveWindow() and QApplication.activeWindow() is None:
            return                          # nobody is watching
        self._photo = self._photo % PHOTOS_PER_SET + 1
        path = self._load()
        if path is None and self._photo != 1:        # sets with a single photo
            self._photo = 1
            path = self._load()
        if path != self._now:
            self._change(path, PHOTO_FADE_MS)

    def _change(self, path, ms):
        self._fade.stop()
        if self._now is None or not motion.enabled() or not self.isVisible():
            self._now, self._next, self._mix = path, None, 1.0
            self.update()
            return
        self._next, self._mix = path, 0.0
        self._fade.setDuration(ms)
        self._fade.start()

    def _set_mix(self, value):
        self._mix = float(value)
        self.update()

    def _faded(self):
        self._now, self._next, self._mix = self._next, None, 1.0
        self.update()

    def _picture(self, path):
        """The photo covering the widget, scaled once per size."""
        ratio = self.devicePixelRatioF()
        size = (round(self.width() * ratio), round(self.height() * ratio))
        key = (path, size, self._dark)
        if key not in self._scaled:
            photo = QPixmap(path)
            if photo.isNull() or not all(size):
                return None
            photo = photo.scaled(size[0], size[1], Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            photo = photo.copy((photo.width() - size[0]) // 2, (photo.height() - size[1]) // 2, *size)
            if self._dark:
                p = QPainter(photo)
                p.fillRect(photo.rect(), QColor(0, 0, 0, _shade(photo)))
                p.end()
            photo.setDevicePixelRatio(ratio)
            keep = (self._now, self._next)
            self._scaled = {k: v for k, v in self._scaled.items() if k[1] == size and k[0] in keep}
            self._scaled[key] = photo
        return self._scaled[key]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setClipRegion(event.region())
        now = self._picture(self._now) if self._now else None
        if now is None:
            p.fillRect(event.rect(), Qt.black)
        else:
            p.drawPixmap(0, 0, now)
        if self._next and self._mix > 0:
            coming = self._picture(self._next)
            if coming is not None:
                p.setOpacity(self._mix)
                p.drawPixmap(0, 0, coming)
                p.setOpacity(1.0)


def _shade(photo):
    """How much black (0-255) makes text readable over a photo: a night match
    needs little, a bright sky a lot. Judged on its brightest third."""
    small = photo.toImage().scaled(24, 18, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    thirds = []
    for top in (0, 6, 12):
        grey = [QColor(small.pixel(x, y)).lightness() for y in range(top, top + 6) for x in range(24)]
        thirds.append(sum(grey) / len(grey))
    return round(255 * max(0.3, min(0.85, 1 - READABLE / max(1.0, *thirds))))


class SwitchFade(QWidget):
    """The picture of the screen being left, fading away over the new one."""

    def __init__(self, over, picture):
        super().__init__(over)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("switchFade")
        self.setStyleSheet("QWidget#switchFade { background: transparent; }")
        self._picture, self._alpha = picture, 1.0
        self.setGeometry(over.rect())
        self.show()
        self.raise_()
        self._anim = motion.track(QVariantAnimation(self))
        self._anim.setDuration(SWITCH_MS)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.OutQuad)
        self._anim.valueChanged.connect(self._step)
        self._anim.finished.connect(self._done)
        self._anim.start()

    def _step(self, value):
        self._alpha = float(value)
        self.update()

    def _done(self):
        self.hide()
        self.deleteLater()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setOpacity(self._alpha)
        p.drawPixmap(0, 0, self._picture)


# ── the menus' own widgets ───────────────────────────────────────────────
def paint_bar(p, rect, line):
    """A black bar with its grey hairline: `line` "top" or "bottom"."""
    r = QRectF(rect)
    p.fillRect(r, Qt.black)
    p.fillRect(QRectF(r.x(), r.y() if line == "top" else r.bottom() - 2, r.width(), 2), QColor(LINE))


def face(family, size, track):
    """(family, spacing) for a text the mod's style sets in condensed capitals
    spaced out by `track`: the stock menus set wide capitals close together.
    The widest cut that takes no more room, so no layout changes."""
    if family != FONT_DISPLAY or track < 0.5:
        return family, track
    letter = size * 0.62                        # a condensed capital's advance, about, in px
    room = (letter + track) / letter
    for name, wider in (("R08 Menu Wide", 1.37), ("R08 Menu Book", 1.27), ("R08 Menu Narrow", 1.15)):
        if room >= wider:
            return name, 0.0
    return family, min(track, 0.4)


def frame(p, rect, color):
    """What stands for a 1 px outline: a panel has a light line along its top
    dying away at both ends, the focused one a white line under a lit body.
    False: a coloured outline that says something, drawn as it is."""
    r = QRectF(rect)
    if QColor(color) == QColor(ACCENT):
        p.fillRect(r, QColor(255, 255, 255, 26))
        fading_line(p, r.x(), r.bottom() - 2, r.width(), 2, "#ffffff", solid=0.08)
        return True
    if QColor(color) in (QColor(BORDER), QColor(ACCENT_DIM)):
        fading_line(p, r.x(), r.y(), r.width(), 1, "#8cffffff", solid=0.3)
        return True
    return False


def focus_button(p, rect):
    """The focused push button: lit, underlined."""
    r = QRectF(rect)
    p.fillRect(r, QColor(255, 255, 255, 34))
    fading_line(p, r.x(), r.bottom() - 2, r.width(), 2, "#ffffff", solid=0.12)


def pad_glyph(p, rect, glyph, color):
    """A button of the hint bar: a dark glossy cap with its letter, as the
    game's own pad icons."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    cap = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    cap.setColorAt(0.0, QColor("#5a5a5a"))
    cap.setColorAt(0.5, QColor("#242424"))
    cap.setColorAt(1.0, QColor("#0c0c0c"))
    p.setPen(QPen(QColor("#9a9a9a"), 1))
    p.setBrush(cap)
    p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    p.setPen(QColor(color))
    p.drawText(rect, Qt.AlignCenter, glyph)
    p.restore()


def brand(p, rect, left):
    """The game's logo at the right end of the bottom bar, when there is room
    right of `left`."""
    logo = texture("title")
    if logo.isNull():
        return
    h = rect.height() - 10
    w = logo.width() * h / logo.height()
    if rect.width() - w - 24 < left:
        return
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setOpacity(p.opacity() * 0.9)
    p.drawPixmap(QRectF(rect.width() - w - 20, 6, w, h), logo, QRectF(logo.rect()))
    p.restore()


def spaced(text):
    """A screen's title as the stock writes it: T E A M · S E L E C T."""
    return " · ".join(" ".join(word) for word in text.upper().replace("·", " ").split())


def tri(p, x, y, size, side, color):
    """The stock's silver arrow, pointing "left" or "right", centred on x, y."""
    d = -1 if side == "left" else 1
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 160))
    shape = [QPointF(x - d * size * 0.6, y - size), QPointF(x + d * size * 0.8, y),
             QPointF(x - d * size * 0.6, y + size)]
    p.drawPolygon(QPolygonF([q + QPointF(1.5, 1.5) for q in shape]))
    silver = QLinearGradient(0, y - size, 0, y + size)
    silver.setColorAt(0.0, QColor(color).lighter(115))
    silver.setColorAt(1.0, QColor(color).darker(135))
    p.setBrush(silver)
    p.drawPolygon(QPolygonF(shape))
    p.restore()


def menu_font(px, bold=True):
    font = QFont(FONT_MENU if bold else FONT_BODY)
    font.setPixelSize(max(9, round(px)))
    font.setWeight(QFont.Bold if bold else QFont.Medium)
    font.setStyleStrategy(QFont.PreferAntialias)
    return font


def shadow_text(p, rect, flags, text, color):
    p.setPen(QColor(0, 0, 0, 200))
    p.drawText(QRectF(rect).translated(1.5, 1.5), flags, text)
    p.setPen(QColor(color))
    p.drawText(QRectF(rect), flags, text)


def fitted(p, text, px, width):
    """The menu font at `px`, smaller when `text` is wider than `width`."""
    font = menu_font(px)
    p.setFont(font)
    wide = p.fontMetrics().horizontalAdvance(text)
    if wide > width > 0:
        font = menu_font(max(9, px * width / wide))
        p.setFont(font)
        text = p.fontMetrics().elidedText(text, Qt.ElideRight, int(width))
    return text


def toggle(p, w, h, text, align="centre", focused=False, enabled=True, arrows="both", px=None, warn=None):
    """A stock toggle: the value between two arrows, at the left, the right or
    the middle of w x h; underlined with the focus. `arrows`: "both", "down"
    (it opens a list) or "". Gives the x where a click stops meaning "previous"."""
    size = max(5, min(9, h * 0.22))
    side = size * 2 + 8 if arrows else 4
    px = px or min(20, h * 0.5)
    text = fitted(p, text.upper(), px, w - 2 * side)
    used = p.fontMetrics().horizontalAdvance(text)
    x = {"left": side, "right": w - side - used}.get(align, (w - used) / 2)
    ink = warn or ("#ffffff" if focused else LINE if enabled else "#6e6e6e")
    shadow_text(p, QRectF(x, 0, used + 4, h - 2), Qt.AlignLeft | Qt.AlignVCenter, text, ink)
    if arrows == "both" and enabled:
        tri(p, x - side / 2, h / 2 - 1, size, "left", ink)
        tri(p, x + used + side / 2, h / 2 - 1, size, "right", ink)
    elif arrows == "down" and enabled:
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ink))
        cx, cy = x + used + side / 2, h / 2 + 1
        p.drawPolygon(QPolygonF([QPointF(cx - 5, cy - 3), QPointF(cx + 5, cy - 3), QPointF(cx, cy + 4)]))
    if focused:
        fading_line(p, x - side, h - 2, used + 2 * side, 2, "#ffffff", solid=0.08)
    return x


def form_row(p, w, h, label, value, focused=False, enabled=True, split=0.46, warn=None, arrows=True, status=None):
    """A line of the stock's settings: the label up to `split`, right-aligned,
    the value after it, underlined with the focus."""
    x = round(w * split)
    ink = "#ffffff" if focused else LINE
    p.setFont(menu_font(min(15, h * 0.4)))
    text = p.fontMetrics().elidedText(label.upper(), Qt.ElideRight, x - 14)
    shadow_text(p, QRectF(0, 0, x - 8, h - 2), Qt.AlignRight | Qt.AlignVCenter, text,
                warn or ("#6e6e6e" if not enabled else ink if focused else "#bfbfbf"))
    chip = 0
    if status:
        words, color = status
        p.setFont(menu_font(9))
        chip = p.fontMetrics().horizontalAdvance(words) + 10
        p.setPen(QColor(color))
        p.drawText(QRectF(w - chip, 0, chip - 4, h - 2), Qt.AlignRight | Qt.AlignVCenter, words)
    room = w - x - 34 - chip
    text = fitted(p, value.upper(), min(17, h * 0.45), room)
    shadow_text(p, QRectF(x + 4, 0, room + 8, h - 2), Qt.AlignLeft | Qt.AlignVCenter, text,
                ink if enabled else "#6e6e6e")
    if focused:
        used = p.fontMetrics().horizontalAdvance(text)
        fading_line(p, x - 6, h - 3, max(used + 34, min(w - x, 240)), 2, "#ffffff", solid=0.06)
        if arrows and enabled:
            tri(p, x + used + 18, h / 2 - 1, 5, "right", ink)


class SpacedTitle(QLabel):
    """An editor's title in the stock's spaced capitals."""

    def __init__(self):
        super().__init__()
        font = QFont(FONT_MENU, 13)
        font.setWeight(QFont.Bold)
        self.setFont(font)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet(f"color: {LINE}; background: transparent;")

    def setText(self, text):
        super().setText(spaced(text))


class HeaderBar(QWidget):
    """page_header's bar with its title in the middle, as the stock menus have
    it; moved right when BACK and the title would touch."""

    def __init__(self):
        super().__init__()
        self._middle = None

    def paintEvent(self, event):
        paint_bar(QPainter(self), self.rect(), "bottom")

    def centre(self, widget):
        self._middle = widget
        widget.setParent(self)
        widget.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event):
        super().showEvent(event)
        self._place()

    def _place(self):
        if self._middle is None:
            return
        layout = self.layout()
        layout.activate()
        left, right = 0, self.width()
        for i in range(layout.count()):
            w = layout.itemAt(i).widget()
            if w is not None and not w.isHidden():
                if w.geometry().center().x() < self.width() / 2:
                    left = max(left, w.geometry().right() + 16)
                else:
                    right = min(right, w.x() - 16)
        size = self._middle.sizeHint()
        w = min(size.width(), max(60, right - left))
        x = max(left, min((self.width() - w) // 2, right - w))
        self._middle.setGeometry(x, self.height() - 38, w, 30)


def bar_css(edge, mod_style):
    """Style rules of a screen's top or bottom bar: `mod_style`, or the stock
    black bar with its hairline on `edge` ("top" / "bottom")."""
    return f"background: #000000; border: none; border-{edge}: 2px solid {LINE};" if STOCK else mod_style


def on_panel(widget, name):
    """Text laid straight on the page gets the stock's see-through panel."""
    if STOCK:
        widget.setObjectName(name)
        widget.setAttribute(Qt.WA_StyledBackground, True)
        widget.setStyleSheet(f"QWidget#{name} {{ background: #96000000; }}")


def fading_line(p, x, y, w, h, color=LINE, solid=0.2):
    """The stock "titline" / "underline": a line dying away at its ends."""
    grad = QLinearGradient(x, 0, x + w, 0)
    clear = QColor(color)
    clear.setAlpha(0)
    grad.setColorAt(0.0, clear)
    grad.setColorAt(solid, QColor(color))
    grad.setColorAt(1 - solid, QColor(color))
    grad.setColorAt(1.0, clear)
    p.fillRect(QRectF(x, y, w, h), grad)


class MenuPanel(QWidget):
    """The see-through black panel holding a menu's entries, on the left under
    the top bar. Sizes its MenuTiles to the window, as the stock menu scales."""

    def __init__(self, tiles, top=0):
        super().__init__()
        self.setObjectName("menuPanel")
        self.setStyleSheet("QWidget#menuPanel { background: transparent; }")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Maximum)
        self._tiles, self._top = tiles, top       # `top`: units above the first entry
        self.fit(720)

    def setLayout(self, layout):
        super().setLayout(layout)
        self.fit(self._height)

    def fit(self, height):
        self._height = height
        unit = max(1.35, min(2.4, height / UNITS))
        self._unit = unit
        self.setFixedWidth(round(330 * unit))
        for tile in self._tiles:
            tile.setFixedHeight(round(ITEM * unit))
        if self.layout() is not None:
            self.layout().setContentsMargins(round((70 - INDENT) * unit), round(self._top * unit), round(18 * unit),
                                             round(14 * unit))

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), PANEL)
        fading_line(p, 0, self.height() - 2, self.width(), 2)


def menu_panel(entries, body):
    """A menu screen's column of MenuTiles (`entries`, a layout) in a panel at
    the left of its `body` layout, sized with the window."""
    from ui.broadcast import MenuTile
    tiles = [entries.itemAt(i).widget() for i in range(entries.count())]
    panel = MenuPanel([t for t in tiles if isinstance(t, MenuTile)], top=14)
    entries.setSpacing(0)
    panel.setLayout(entries)
    panel.follow = _FollowHeight(panel)
    body.setContentsMargins(0, 0, 0, 0)
    body.addWidget(panel, 0, Qt.AlignLeft | Qt.AlignTop)
    return panel


class _FollowHeight(QObject):
    """Refits a panel when its window is resized (or it first gets one)."""

    def __init__(self, panel):
        super().__init__(panel)
        self._panel, self._window = panel, None
        panel.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Show and watched is self._panel and self._window is not self._panel.window():
            self._window = self._panel.window()
            self._window.installEventFilter(self)
            self._panel.fit(self._window.height())
        elif event.type() == QEvent.Resize and watched is self._window:
            self._panel.fit(self._window.height())
        return False


def paint_tile(p, tile, chosen=False):
    """A MenuTile (or what has its title, subtitle and _entrance) as an entry of the stock menus: capitals, white and
    underlined when selected."""
    h = tile.height()
    if tile._entrance < 1.0:                # MenuItem…TransIn: 20 units from the left
        p.setOpacity(tile._entrance)
        p.translate(-20 * h / ITEM * (1.0 - tile._entrance), 0)
    on = tile.isEnabled() and (chosen or tile.hasFocus() or tile.underMouse())
    font = QFont(FONT_MENU)
    font.setPixelSize(max(12, round(h * 0.74)))
    font.setWeight(QFont.Bold)
    font.setStyleStrategy(QFont.PreferAntialias)
    x = INDENT * h / ITEM
    room = tile.width() - x - 4
    p.setFont(font)
    text = tile.title.upper()
    wide = p.fontMetrics().horizontalAdvance(text)
    if wide > room:
        font.setPixelSize(max(12, int(font.pixelSize() * room / wide)))
        p.setFont(font)
    rect = QRectF(x, 0, tile.width() - x, h * 0.92)
    p.setPen(QColor(0, 0, 0, 200))          # DropShadow
    p.drawText(rect.translated(1.5, 1.5), Qt.AlignLeft | Qt.AlignVCenter, text)
    p.setPen(QColor(TEXT_ON if on else TEXT if tile.isEnabled() else "#6e6e6e"))
    p.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, text)
    if tile.subtitle:
        used = p.fontMetrics().horizontalAdvance(text)
        font.setPixelSize(max(10, round(h * 0.36)))
        p.setFont(font)
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(x + used + 14, 0, max(0, room - used - 14), h * 0.92),
                   Qt.AlignLeft | Qt.AlignVCenter, tile.subtitle.upper())
    if on:
        fading_line(p, x - 10, h - 3, min(room, 164 * h / ITEM), max(2, h / 18), solid=0.06)


class TitleBar(QWidget):
    """The top of the stock main menu: the black bar, the medal and the game's
    logo sitting across its line."""

    def __init__(self, fallback="RUGBY 08"):
        super().__init__()
        self.setObjectName("titleBar")
        self.setStyleSheet("QWidget#titleBar { background: transparent; }")
        self._fallback = fallback
        self.fit(720)

    def fit(self, height):
        self.setFixedHeight(HEADER_HEIGHT)

    def paintEvent(self, event):
        paint_bar(QPainter(self), self.rect(), "bottom")


class TitleLogo(QWidget):
    """Over the title bar and the panel: medal and logo (a child of the body)."""

    def __init__(self, parent, fallback="RUGBY 08"):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("titleLogo")
        self.setStyleSheet("QWidget#titleLogo { background: transparent; }")
        self._fallback = fallback

    def fit(self, height):
        self._unit = u = max(1.35, min(2.4, height / UNITS))
        self.setGeometry(0, HEADER_HEIGHT - round(18 * u), round(420 * u), round(78 * u))
        self.raise_()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        u, logo = self._unit, texture("title")
        emblem = medal()
        if not emblem.isNull():
            p.drawPixmap(QRectF(34 * u, 7 * u, 64 * u, 64 * u), emblem, QRectF(emblem.rect()))
        if not logo.isNull():
            p.drawPixmap(QRectF(100 * u, 3 * u, 256 * u, 64 * u), logo, QRectF(logo.rect()))
        else:
            font = QFont(FONT_MENU)
            font.setPixelSize(round(44 * u))
            font.setWeight(QFont.Bold)
            p.setFont(font)
            p.setPen(QColor(LINE))
            p.drawText(QRectF(106 * u, 3 * u, 300 * u, 56 * u), Qt.AlignLeft | Qt.AlignVCenter, self._fallback)


# ── sounds ───────────────────────────────────────────────────────────────
class Sounds(QObject):
    """The stock menu sounds on what the user does, watched from outside: no
    screen or widget knows about them.

        move    the arrows (or a pad) went to another control
        change  a value, a tab or a list stepped
        select  a button or an entry was pressed
        back    Back
        alert   a question came up
        wipe    into a match, and back from it
    """
    WATCHED = (QEvent.KeyPress, QEvent.MouseButtonPress, QEvent.Enter)

    def __init__(self, active=lambda: True, parent=None):
        super().__init__(parent)
        self._active = active               # False during a match
        self._effects = {}
        self._turn = False                  # an input is being handled
        self._hover = None
        self.last = None                    # for the tests
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def load(self):
        """Decode and open the clips ahead of the first press."""
        from shared.stock_menu import SOUNDS
        for event in SOUNDS:
            self._clips(event)

    def _clips(self, event):
        if event not in self._effects:
            effects = []
            if QSoundEffect is not None:
                for path in assets().sounds(event):
                    effect = QSoundEffect(self)
                    effect.setSource(QUrl.fromLocalFile(path))
                    effects.append(effect)
            self._effects[event] = effects
        return self._effects[event]

    @staticmethod
    def volume():
        """Settings > Audio > Menu Sounds, the game's own setting."""
        from shared.game_profile import game_profile
        try:
            return max(0.0, min(1.0, int(game_profile.get("vol_menu")) / 100.0))
        except (KeyError, TypeError, ValueError):
            return 1.0

    def play(self, event):
        self.last = event
        volume = self.volume()
        clips = self._clips(event)
        if not clips or volume <= 0:
            return
        clip = random.choice(clips)
        clip.setVolume(volume)
        clip.play()

    # ── what happened ──
    def eventFilter(self, watched, event):
        kind = event.type()
        if kind not in self.WATCHED or not isinstance(watched, QWidget):
            return False
        try:
            if kind == QEvent.Enter:
                self._entered(watched)
            elif not self._turn and self._active():
                if kind == QEvent.KeyPress:
                    self._key(event)
                elif event.button() == Qt.LeftButton:
                    self._click(watched)
        except RuntimeError:                # a widget deleted meanwhile
            pass
        return False

    def _later(self, judge):
        """`judge` once the input has been handled; one sound per input."""
        self._turn = True

        def run():
            self._turn = False
            judge()
        QTimer.singleShot(0, run)

    def _key(self, event):
        action = KEYMAP.get(event.key())
        focus = QApplication.focusWidget()
        if action is None or event.modifiers() & (Qt.ControlModifier | Qt.AltModifier) or _typing(focus, event):
            return
        if action in (Action.NAV_UP, Action.NAV_DOWN, Action.NAV_LEFT, Action.NAV_RIGHT):
            sideways = action in (Action.NAV_LEFT, Action.NAV_RIGHT)

            def moved():
                now = QApplication.focusWidget()
                if now is not None and now is not focus and not _is_screen(now):
                    self.play("move")
                elif now is focus and _has_value(focus) and (sideways or not _is_row(focus)):
                    self.play("change")
            self._later(moved)
        elif action in (Action.TAB_PREV, Action.TAB_NEXT):
            self._later(lambda: self.play("change"))
        elif action == Action.BACK:
            self._later(lambda: self.play("back"))
        elif action == Action.CONFIRM and focus is not None and not _is_screen(focus):
            self._later(lambda: self.play("select"))

    def _click(self, watched):
        w = watched
        for _ in range(5):
            if w is None or _is_screen(w) or isinstance(w, QScrollArea):
                return
            if isinstance(w, QAbstractButton):
                if w.isEnabled():
                    back = w.text().lstrip().startswith("‹")
                    self._later(lambda: self.play("back" if back else "select"))
                return
            if _is_tile(w):
                if w.isEnabled():
                    self._later(lambda: self.play("select"))
                return
            if w.focusPolicy() != Qt.NoFocus and w.isEnabled():
                self._later(lambda: self.play("change"))
                return
            w = w.parentWidget()

    def _entered(self, watched):
        """The mouse on another menu entry: highlighted as in the game."""
        if _is_tile(watched) and watched.isEnabled() and watched is not self._hover and self._active():
            self._hover = watched
            self.play("move")


def _is_screen(w):
    from app.screen_base import Screen
    return isinstance(w, Screen) or w.isWindow()


def _is_tile(w):
    from ui.broadcast import MenuTile
    return isinstance(w, MenuTile)


def _is_row(w):
    """Up / Down leave it, Left / Right change its value."""
    from ui.broadcast import SelectorRow, TeamNamePicker
    from ui.widgets import SettingRow
    return isinstance(w, (SettingRow, SelectorRow, TeamNamePicker))


def _has_value(w):
    return w is not None and not isinstance(w, (QAbstractButton, QScrollArea, QLabel)) \
        and not _is_tile(w) and not _is_screen(w)


def _typing(focus, event):
    from PyQt5.QtWidgets import QAbstractSpinBox, QLineEdit, QPlainTextEdit, QTextEdit
    if not isinstance(focus, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
        return False
    return event.key() not in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape)


_sounds = None


def play(event):
    """A sound asked for by name (alert, wipe); nothing in the mod's own style."""
    if _sounds is not None and not sip.isdeleted(_sounds):
        _sounds.play(event)


# ── the window ───────────────────────────────────────────────────────────
def dress(window, screens, backdrop):
    """Hook the style to the main window: photos and fades between screens,
    the sounds and the game's mouse pointer."""
    global _sounds

    def in_match(screen=None):
        return (screen or screens.currentWidget()) is getattr(window, "screen_ingame", None)

    _sounds = Sounds(lambda: window._menus_ready and not in_match(), window)

    def leaving(old, new):
        if (old is None or old is new or in_match(old) or in_match(new)
                or not motion.enabled() or not window._menus_ready or not old.isVisible()):
            return None
        return old.grab()                   # its own pixels only: the photo shows through

    def arrived(old, new, picture):
        if in_match(new) or (old is not None and in_match(old)):
            if window._menus_ready:
                play("wipe")
            if in_match(new):
                return
        backdrop.show_for(new)
        if picture is not None:
            SwitchFade(screens, picture)
        entrance = getattr(new, "play_entrance", None)
        if entrance is not None and window._menus_ready:
            entrance()

    screens.leaving, screens.arrived = leaving, arrived
    pointer = texture("curs")
    if not pointer.isNull():
        window.setCursor(QCursor(pointer, 1, 1))
    QTimer.singleShot(0, _sounds.load)
    return _sounds


def stylesheet():
    """Added to the app's: the pieces a colour token can't reach."""
    if not STOCK:
        return ""
    return """
QToolTip { background-color: #101010; color: #d2d2d2; border: 1px solid #8c8c8c; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background: #bfbfbf; border-radius: 0px; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background: #ffffff; }
"""
