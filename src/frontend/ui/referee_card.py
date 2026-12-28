"""ui/referee_card.py — a referee at a glance (app/referee_profile.py): his
levels; and before a tournament match, each team's record with him and who gets the close calls (tournament/officials.py)."""
import os

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPixmap
from PyQt5.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from app import referee_profile as P
from app import referees as R
from shared.config import config
from ui.broadcast import tracked_font
from ui.pixmap_utils import draw_fitted
from ui.theme import ACCENT, AWAY_TINT, BORDER, FG_PRIMARY, FG_TERTIARY, FONT_DISPLAY, HOME_TINT

ROW_H = 24
PIP_W, PIP_GAP = 15, 3


def face_pixmap(face, size=96):
    """The referee's face, from the head he wears."""
    from backend.mod_utils import stock_head_path, stock_portrait_path
    from ui.face_thumbs import face_thumbnail
    face, temp = str(face or "45000"), config.temp_directory
    if face.isdigit():
        # the game's referees have no menu portrait: their head's own face
        path = (stock_portrait_path(face, os.path.join(temp, "stock_portraits"))
                or stock_head_path(face, os.path.join(temp, "stock_heads")))
    else:
        path = os.path.join(config.mod_data_directory, face)
    return face_thumbnail(os.path.join(temp, "head_thumbs"), path, size=size) if path else QPixmap()


def _shirt_path(w, h):
    path = QPainterPath()
    points = ((0.32, 0.04), (0.42, 0.13), (0.58, 0.13), (0.68, 0.04), (1.0, 0.24), (0.88, 0.48), (0.77, 0.40),
              (0.77, 0.97), (0.23, 0.97), (0.23, 0.40), (0.12, 0.48), (0.0, 0.24))
    path.moveTo(points[0][0] * w, points[0][1] * h)
    for x, y in points[1:]:
        path.lineTo(x * w, y * h)
    path.closeSubpath()
    return path


_shirts = {}


def shirt_pixmap(kit, size=64):
    """A small shirt cut from the front of referee kit `kit`."""
    source = os.path.join(config.mod_data_directory, str(kit))
    try:
        key = (kit, size, None if kit in R.STOCK_KITS else os.path.getmtime(source))
    except OSError:
        return QPixmap()
    if key not in _shirts:
        out = QPixmap(size, size)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = _shirt_path(size, size)
        p.fillPath(path, QColor(*(R.kit_colour(kit) or (120, 120, 120))))
        if kit not in R.STOCK_KITS:
            front = QPixmap(source)
            if not front.isNull():        # the shirt's front: the lower half of the texture
                w, h = front.width(), front.height()
                p.setClipPath(path)
                p.drawPixmap(QRectF(size * 0.2, 0, size * 0.6, size), front, QRectF(w * 0.08, h * 0.5, w * 0.84, h * 0.5))
                p.setClipping(False)
        p.setPen(QColor(255, 255, 255, 90))
        p.drawPath(path)
        p.end()
        _shirts[key] = out
    return _shirts[key]


def _text(p, rect, align, text, size, color, weight=QFont.Bold, track=0.6):
    p.setFont(tracked_font(FONT_DISPLAY, size, weight, track=track))
    p.setPen(QColor(color))
    p.drawText(QRectF(rect), align | Qt.AlignVCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, int(rect.width())))


class RefereeStats(QWidget):
    """The levels, in one or two columns."""

    def __init__(self, record=None, columns=1, parent=None):
        super().__init__(parent)
        self.record, self.columns = record, columns
        rows = -(-len(P.bars(None)) // columns)
        self.setMinimumWidth(250 * columns)
        self.setFixedHeight(rows * ROW_H + 4)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_record(self, record):
        self.record = record
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        gap = 36
        col_w = (self.width() - gap * (self.columns - 1)) / self.columns
        bars = P.bars(self.record)
        rows = -(-len(bars) // self.columns)
        pips = P.LEVELS * (PIP_W + PIP_GAP)
        for i, (label, level) in enumerate(bars):
            x, y = (i // rows) * (col_w + gap), (i % rows) * ROW_H
            _text(p, QRectF(x, y, col_w - pips - 6, ROW_H), Qt.AlignLeft, label.upper(), 11, FG_TERTIARY, QFont.DemiBold)
            for k in range(P.LEVELS):
                pip = QRectF(x + col_w - pips + PIP_GAP + k * (PIP_W + PIP_GAP), y + ROW_H / 2 - 4, PIP_W, 8)
                p.fillRect(pip, QColor(ACCENT) if k < level else QColor(255, 255, 255, 34))


class _Terms(QWidget):
    """The two teams' record with him, and the close calls between them."""

    def __init__(self, brief, names, crests, parent=None):
        super().__init__(parent)
        self.brief, self.names, self.crests = brief, names, crests
        self.real = P.is_real(brief["referee"])       # no close calls
        self.setFixedHeight(56 if self.real else 118)

    @staticmethod
    def history(record):
        n, won = record["matches"], record["wins"]
        parts = ["1 match" if n == 1 else f"{n} matches", f"{won} won"]
        if record["yellows"]:
            parts.append(f"{record['yellows']} yellow")
        if record["reds"]:
            parts.append(f"{record['reds']} red")
        return " · ".join(parts)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, half = self.width(), self.width() / 2 - 4
        for side, x, align in (("home", 0, Qt.AlignLeft), ("away", w - half, Qt.AlignRight)):
            record = self.brief[side]
            crest = QRectF(x if side == "home" else x + half - 44, 4, 44, 44)
            draw_fitted(p, crest, self.crests[side])
            tx = x + 56 if side == "home" else x
            _text(p, QRectF(tx, 4, half - 56, 20), align, self.names[side].upper(), 12, FG_PRIMARY)
            _text(p, QRectF(tx, 26, half - 56, 18), align, self.history(record), 10,
                  FG_TERTIARY, QFont.DemiBold, 0)
        if self.real:
            return
        _text(p, QRectF(0, 62, w, 18), Qt.AlignHCenter, "CLOSE CALLS", 11, FG_TERTIARY, QFont.DemiBold)
        track = QRectF(0, 88, w, 8)
        shade = QLinearGradient(track.topLeft(), track.topRight())
        for at, color, alpha in ((0, HOME_TINT, 220), (0.5, BORDER, 120), (1, AWAY_TINT, 220)):
            c = QColor(color)
            c.setAlpha(alpha)
            shade.setColorAt(at, c)
        p.setPen(Qt.NoPen)
        p.setBrush(shade)
        p.drawRoundedRect(track, 4, 4)
        p.fillRect(QRectF(w / 2 - 1, 85, 2, 14), QColor(FG_TERTIARY))
        at = w / 2 - self.brief["favour"] / P.MAX_FAVOUR * (w / 2 - 9)
        p.setBrush(QColor(FG_PRIMARY))
        p.drawEllipse(QRectF(at - 8, 84, 16, 16))


class RefereeBriefing(QWidget):
    """The card shown before a match: stats, records, close calls.
    `brief`: officials.briefing(); names / crests: {"home", "away"}."""

    def __init__(self, brief, names, crests, parent=None):
        super().__init__(parent)
        self.setObjectName("refereeBriefing")
        self.setStyleSheet("QWidget#refereeBriefing { background: transparent; }")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 6)
        v.setSpacing(18)
        self.stats = RefereeStats(brief["referee"], columns=2)
        v.addWidget(self.stats)
        self.terms = _Terms(brief, names, crests)
        v.addWidget(self.terms)


def show_briefing(host, brief, names, crests, on_close=None):
    """The card in a popup over `host`."""
    from ui.editor_kit import ConfirmDialog
    return ConfirmDialog(host, brief["referee"]["name"] or "Referee", "", [("CONTINUE", "primary", "ok")],
                         lambda _role: on_close and on_close(), cancel_role="ok",
                         content=RefereeBriefing(brief, names, crests), width=760)
