"""
screens/career/cards.py — The career screens' building blocks: a number
with a word (Tile), a bar with a word (Meter), a to-do line, an upgrade
track, a block title, the player sheet.
"""
from PyQt5.QtCore import QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ui.broadcast import draw_frame, tracked_font
from ui.editor_kit import NumberField, SegmentField, compact_button
from ui.theme import (BG_RAISED, BORDER, DANGER_LITE, FG_MUTED, FG_PRIMARY, FG_SECONDARY,
                      FG_TERTIARY, FONT_BODY, FONT_DISPLAY, GREEN, INFO, WARN)

from ui.widgets import style_button

from screens.tournament.common import ActivatableCard, SectionTitle, transparent

TONES = {"good": GREEN, "warn": WARN, "bad": DANGER_LITE, "info": INFO, "": FG_PRIMARY, None: FG_PRIMARY}


def money(v) -> str:
    """The career's money (thousands): 950k, 3.1M."""
    if v is None:
        return "–"
    v = float(v)
    return f"{v / 1000:.1f}M" if abs(v) >= 1000 else f"{round(v)}k"


class Block(QWidget):
    """A titled part of a tab, as the tournament's sections: its widgets go
    in `self.body`."""

    def __init__(self, title="", right="", parent=None):
        super().__init__(parent)
        transparent(self, "careerBlock")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(8)
        self.title = SectionTitle(title, right=right)
        self.body.addWidget(self.title)

    def set_right(self, text):
        self.title.set_right(text)


class ViewRow(QWidget):
    """The views of a tab as buttons, the one shown in the accent."""

    picked = pyqtSignal(int)

    def __init__(self, titles, focus, parent=None):
        super().__init__(parent)
        transparent(self, "viewRow")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.titles = list(titles)
        self.counts = {}
        self._index = 0
        self.buttons = []
        for i, title in enumerate(self.titles):
            b = compact_button(title.upper(), "neutral")
            b.clicked.connect(lambda _=False, i=i: self.picked.emit(i))
            h.addWidget(b)
            focus.register(b)
            self.buttons.append(b)
        self._style()

    def _style(self):
        for i, b in enumerate(self.buttons):
            style_button(b, "primary" if i == self._index else "neutral")
            b.setStyleSheet(b.styleSheet() + "QPushButton { padding: 4px 10px; letter-spacing: 1px; }")

    def index(self):
        return self._index

    def set_index(self, i):
        if i != self._index:
            had = any(b.hasFocus() for b in self.buttons)
            self._index = i
            self._style()
            if had:                             # the focus goes with the view
                self.buttons[i].setFocus()

    def set_shown(self, shown):
        for i, b in enumerate(self.buttons):
            b.setVisible(i in shown)

    def set_count(self, i, n):
        self.buttons[i].setText(self.titles[i].upper() + (f"  ·  {n}" if n else ""))

    def after(self):
        """The next shown view, round and round."""
        shown = [i for i, b in enumerate(self.buttons) if not b.isHidden()]
        return shown[(shown.index(self._index) + 1) % len(shown)] if self._index in shown else shown[0]


class Tile(QWidget):
    """A big number, a caption, an optional bar and a short note."""

    def __init__(self, parent=None, height=74):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.data = {}

    def set_data(self, d):
        self.data = dict(d or {})
        self.setToolTip(self.data.get("tip", ""))
        self.update()

    def paintEvent(self, event):
        d = self.data
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        h = r.height()
        p.fillRect(r, QColor(BG_RAISED))
        tone = TONES.get(d.get("tone"), FG_PRIMARY)
        p.fillRect(QRectF(0, 0, 3, h), QColor(tone if d.get("tone") else BORDER))
        p.setFont(tracked_font(FONT_DISPLAY, 9, QFont.Bold, 1.6))
        p.setPen(QColor(FG_TERTIARY))
        p.drawText(QRectF(14, 5, r.width() - 24, 15), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(str(d.get("label", "")).upper(), Qt.ElideRight, int(r.width() - 24)))
        extra = d.get("meter") is not None or d.get("note")
        big = QRectF(14, 20, r.width() - 24, (h - 38) if extra else (h - 24))
        value = str(d.get("value", "–"))
        for size in range(19 if extra else 22, 10, -1):         # smaller until it fits
            p.setFont(tracked_font(FONT_DISPLAY, size, QFont.Bold, 0.4))
            if p.fontMetrics().horizontalAdvance(value) <= big.width():
                break
        p.setPen(QColor(tone))
        p.drawText(big, Qt.AlignLeft | Qt.AlignVCenter, value)
        if d.get("meter") is not None:
            y = h - 13
            p.fillRect(QRectF(14, y, r.width() - 28, 5), QColor(FG_MUTED).darker(140))
            p.fillRect(QRectF(14, y, (r.width() - 28) * max(0.0, min(1.0, d["meter"])), 5), QColor(tone))
        elif d.get("note"):
            p.setFont(tracked_font(FONT_BODY, 9, QFont.Normal, 0.2))
            p.setPen(QColor(FG_SECONDARY))
            p.drawText(QRectF(14, h - 20, r.width() - 24, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(str(d["note"]), Qt.ElideRight, int(r.width() - 24)))


class TileRow(QWidget):
    def __init__(self, n=4, parent=None, height=74):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.tiles = [Tile(height=height) for _ in range(n)]
        for t in self.tiles:
            h.addWidget(t, stretch=1)

    def stand_up(self, width):
        """The tiles one under the other, `width` wide."""
        self.layout().setDirection(QHBoxLayout.TopToBottom)
        self.setFixedWidth(width)

    def set_tiles(self, rows):
        for i, t in enumerate(self.tiles):
            t.setVisible(i < len(rows))
            if i < len(rows):
                t.set_data(rows[i])


class Meter(QWidget):
    """A label, a bar and a word: JOB SECURITY ▬▬▬▬▬▬░░ Stable."""

    def __init__(self, label="", parent=None):
        super().__init__(parent)
        self.setFixedHeight(40)
        self.label, self.value, self.word, self.tone = label, 0.0, "", ""

    def set_value(self, value, word="", tone=""):
        self.value, self.word, self.tone = max(0.0, min(1.0, float(value or 0))), word, tone
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        r = QRectF(self.rect())
        p.setFont(tracked_font(FONT_DISPLAY, 9, QFont.Bold, 1.6))
        p.setPen(QColor(FG_TERTIARY))
        p.drawText(QRectF(0, 0, r.width(), 16), Qt.AlignLeft | Qt.AlignVCenter, self.label.upper())
        color = QColor(TONES.get(self.tone, FG_PRIMARY))
        p.setFont(tracked_font(FONT_DISPLAY, 12, QFont.Bold, 0.6))
        p.setPen(color)
        p.drawText(QRectF(0, 0, r.width(), 16), Qt.AlignRight | Qt.AlignVCenter, self.word)
        p.fillRect(QRectF(0, 24, r.width(), 8), QColor(FG_MUTED).darker(140))
        p.fillRect(QRectF(0, 24, r.width() * self.value, 8), color)


class TodoRow(ActivatableCard):
    """One thing that wants a decision: a stripe in its colour and the text."""

    def __init__(self, item, parent=None):
        super().__init__(parent, stripe=TONES.get(item.get("severity"), INFO))
        self.item = item
        self.setFixedHeight(38)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, event):
        p = QPainter(self)
        self.paint_background(p)
        p.setFont(tracked_font(FONT_BODY, 11, QFont.DemiBold, 0.2))
        p.setPen(QColor(FG_PRIMARY))
        p.drawText(QRectF(16, 0, self.width() - 44, self.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   self.item.get("text", ""))
        p.setPen(QColor(FG_TERTIARY))
        p.drawText(QRectF(0, 0, self.width() - 14, self.height()), Qt.AlignRight | Qt.AlignVCenter, "›")


class Pips(QWidget):
    """Level as filled squares: ■■■□□."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(14)
        self.level, self.max, self.building = 0, 5, False

    def set_level(self, level, mx, building=False):
        self.level, self.max, self.building = level, mx, building
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        for i in range(self.max):
            r = QRectF(i * 20, 1, 16, 12)
            if i < self.level:
                p.fillRect(r, QColor(GREEN))
            elif i == self.level and self.building:
                p.fillRect(r, QColor(WARN))
            else:
                draw_frame(p, r.toRect(), FG_MUTED)


class TrackTile(QWidget):
    """An upgrade track: name, pips, what it does, the UPGRADE button."""

    upgrade = pyqtSignal(str)

    def __init__(self, key, parent=None):
        super().__init__(parent)
        self.key = key
        self.setFixedHeight(96)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 10, 14, 10)
        v.setSpacing(6)
        top = QHBoxLayout()
        from ui.broadcast import eyebrow_label
        self.name = eyebrow_label("", color=FG_PRIMARY, size=12)
        top.addWidget(self.name)
        top.addStretch(1)
        self.pips = Pips()
        self.pips.setFixedWidth(100)
        top.addWidget(self.pips)
        v.addLayout(top)
        bottom = QHBoxLayout()
        self.effect = eyebrow_label("", color=FG_TERTIARY, size=9)
        bottom.addWidget(self.effect)
        bottom.addStretch(1)
        self.button = compact_button("UPGRADE", "neutral")
        self.button.setToolTip("Upgrade")
        self.button.clicked.connect(lambda: self.upgrade.emit(self.key))
        bottom.addWidget(self.button)
        v.addLayout(bottom)

    def set_track(self, t):
        self.name.setText(t["label"].upper())
        self.pips.set_level(t["level"], t["max"], t.get("building"))
        self.effect.setText(t["effect"])
        if t.get("building"):
            self.button.setText("READY NEXT SEASON")
            self.button.setEnabled(False)
        elif t.get("cost") is None:
            self.button.setText("MAX")
            self.button.setEnabled(False)
        else:
            self.button.setText(f"▲  {money(t['cost'])}")
            self.button.setEnabled(bool(t.get("affordable")))

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(BG_RAISED))


class PlayerHead(QWidget):
    """The player sheet's top: big overall, position · age · club."""

    def __init__(self, p, parent=None):
        super().__init__(parent)
        transparent(self, "playerHead")
        self.p = p
        self.setFixedHeight(64)

    def paintEvent(self, event):
        p, d = QPainter(self), self.p
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(0, 0, 64, 64)
        p.fillRect(box, QColor(BG_RAISED))
        p.setFont(tracked_font(FONT_DISPLAY, 28, QFont.Bold, 0.2))
        p.setPen(QColor(FG_PRIMARY))
        p.drawText(box.adjusted(0, 0, 0, -14), Qt.AlignCenter, str(d.get("ovr", "")))
        p.setFont(tracked_font(FONT_DISPLAY, 9, QFont.Bold, 1.4))
        p.setPen(QColor(FG_TERTIARY))
        p.drawText(QRectF(0, 44, 64, 16), Qt.AlignCenter, "OVR")
        x = 80
        bits = [str(d.get("position", "")).replace("_", " "), f"age {d.get('age')}", d.get("club", "")]
        if d.get("lock"):
            bits.append({"elite": "Elite only", "d1": "Division 1+", "d2": "Division 2+"}.get(d["lock"], ""))
        p.setFont(tracked_font(FONT_BODY, 11, QFont.Normal, 0.2))
        p.setPen(QColor(FG_SECONDARY))
        p.drawText(QRectF(x, 0, self.width() - x, 64), Qt.AlignLeft | Qt.AlignVCenter,
                   "  ·  ".join(b for b in bits if b))


def fee_field(price):
    """The fee to offer, in steps of about a fortieth of his price."""
    step = max(5, int(round(price / 40.0 / 5)) * 5)
    field = NumberField("Offer", 0, max(100, int(price * 2)), allow_blank=False, formatter=money)
    single = field.step
    field.step = lambda d: single(d * step)
    field.set_value(int(price))
    return field


def player_sheet(p, years=True, terms="", fee=None, patience=None):
    """The player sheet's body: (widget, years field or None). `fee`: the
    field of an offer; `patience`: (left, of) in the talks with his club."""
    from screens.tournament.squad import StatTiles
    w = transparent(QWidget(), "playerSheet")
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(10)
    v.addWidget(PlayerHead(p))
    caps = ["Form", "Morale", "Fitness", "Potential"] if p.get("potential") else ["Form", "Morale", "Fitness"]
    tiles = StatTiles(caps)
    vals = [p.get("form"), p.get("morale"), p.get("fitness")] + ([p.get("potential")] if p.get("potential") else [])
    tiles.set_values(vals)
    v.addWidget(tiles)
    line = p.get("season_line") or {}
    if any(line.values()):
        season = StatTiles(["Games", "Tries", "Tackles", "Player of the match"])
        season.set_values([line.get("apps", 0), line.get("tries", 0), line.get("tackles", 0), line.get("motm", 0)])
        v.addWidget(season)
    if terms:
        from ui.editor_kit import Note
        v.addWidget(Note(terms, color=FG_SECONDARY))
    if fee is not None:
        row = QHBoxLayout()
        row.setSpacing(18)
        row.addWidget(fee, stretch=3)
        if patience:
            left, of = patience
            meter = Meter("patience")
            meter.set_value(left / max(1, of), str(left), "bad" if left <= 1 else "warn" if left < of else "good")
            row.addWidget(meter, stretch=2)
        v.addLayout(row)
    field = None
    if years:
        field = SegmentField("Years", [1, 2, 3], display=lambda y: f"{y} year{'s' if y > 1 else ''}")
        field.set_value(2)
        v.addWidget(field)
    return w, field
