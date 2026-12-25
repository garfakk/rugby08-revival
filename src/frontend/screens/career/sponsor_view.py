"""
screens/career/sponsor_view.py — your ground from above with what the match
shows: the ad boards round it, the logos on the grass; and the dialog that
moves a logo.
"""
from functools import lru_cache

from PyQt5.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ui.editor_kit import ConfirmDialog, compact_button
from ui.theme import ACCENT, BORDER_EM, DANGER_LITE

from screens.tournament.common import transparent

from app.career import brands, dressing, sponsors

HALF_L, HALF_W = 62.0, 37.0         # what is shown, metres
BOARD = 5.0                         # a board's depth, metres


def _pixmap(image):
    image = image.convert("RGBA")
    data = image.tobytes("raw", "RGBA")
    return QPixmap.fromImage(QImage(data, image.width, image.height, 4 * image.width, QImage.Format_RGBA8888).copy())


@lru_cache(maxsize=1)
def _turf():
    from ui.dressing_picker import _pitch
    return _pixmap(_pitch(8)[0])


def brand_label(name, size=(108, 36)):
    label = QLabel()
    label.setFixedSize(*size)
    label.setScaledContents(True)
    label.setPixmap(_pixmap(brands.board(name, (size[0] * 2, size[1] * 2))))
    return label


class GroundView(QWidget):
    """The ground; `move` (a pitch spot): its logo can be moved here."""

    placed = pyqtSignal()

    def __init__(self, move=None, parent=None):
        super().__init__(parent)
        self.move_spot = move
        self.at = {}
        self.club = None
        self._boards, self._logos, self._centre = [], {}, None
        self.setMinimumSize(320, 220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        if move:
            self.setFocusPolicy(Qt.StrongFocus)
            self.setCursor(Qt.OpenHandCursor)

    def set_club(self, club, centre=""):
        """`centre`: the picture of the competition's own logo."""
        self.club = club
        self._centre = QPixmap(centre) if centre else None
        self._boards = [_pixmap(im) for im in dressing.board_images(club, (384, 64))]
        self._logos = {spot: _pixmap(brands.painted(d["name"], (256, 128)))
                       for spot, d in ((s, sponsors.deal(club, s)) for s in sponsors.PITCH) if d}
        if self.move_spot:
            self.at = dict(sponsors.place_of(club, self.move_spot))
        self.update()

    # ── moving ───────────────────────────────────────────────────────────
    def clash(self):
        return bool(self.move_spot) and sponsors.clash(self.club, self.move_spot, **self.at)

    def go(self, x, z, turn=0):
        self.at = sponsors.fit(x, z, self.at["angle"] + turn)
        self.update()

    def turn(self):
        self.go(self.at["x"], self.at["z"], 90)

    def keyPressEvent(self, event):
        k = event.key()
        step = {Qt.Key_Left: (0, 1), Qt.Key_Right: (0, -1), Qt.Key_Up: (-1, 0), Qt.Key_Down: (1, 0)}.get(k)
        if not self.move_spot:
            super().keyPressEvent(event)
        elif step:
            self.go(self.at["x"] + step[0], self.at["z"] + step[1])
        elif k == Qt.Key_X:
            self.turn()
        elif k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.placed.emit()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if self.move_spot:
            self.setFocus()
            self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if self.move_spot and event.buttons() & Qt.LeftButton:
            m, c = self._metre(), QRectF(self.rect()).center()
            self.go((event.pos().y() - c.y()) / m, (c.x() - event.pos().x()) / m)

    # ── drawing ──────────────────────────────────────────────────────────
    def _metre(self):
        return min(self.width() / (2 * (HALF_L + BOARD)), self.height() / (2 * (HALF_W + BOARD)))

    def paintEvent(self, event):
        if not self.club:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        m = self._metre()
        p.translate(QRectF(self.rect()).center())
        field = QRectF(-HALF_L * m, -HALF_W * m, 2 * HALF_L * m, 2 * HALF_W * m)
        turf = _turf()
        part = QRectF(0, 0, min(turf.width(), 16 * HALF_L), min(turf.height(), 16 * HALF_W))
        part.moveCenter(QPointF(turf.width() / 2, turf.height() / 2))
        p.drawPixmap(field, turf, part)
        # the boards: along both touch lines, and behind the posts
        wide = field.width() / 4
        p.setPen(QColor(BORDER_EM))
        for y in (field.top() - BOARD * m, field.bottom()):
            for i, pix in enumerate(self._boards):
                box = QRectF(field.left() + i * wide + 1, y + 1, wide - 3, BOARD * m - 3)
                p.drawPixmap(box, pix, QRectF(pix.rect()))
                p.drawRect(box)
        for side in (-1, 1):
            p.save()
            p.translate(side * (field.right() + BOARD * m / 2), 0)
            p.rotate(90 * side)
            for i in range(2):
                pix = self._boards[(i + 1 + side) % len(self._boards)]
                box = QRectF((i - 1) * field.height() / 2 + 1, 1 - BOARD * m / 2, field.height() / 2 - 3, BOARD * m - 3)
                p.drawPixmap(box, pix, QRectF(pix.rect()))
                p.drawRect(box)
            p.restore()
        if self._centre is not None and not self._centre.isNull():
            s = sponsors.CENTRE * m
            p.drawPixmap(QRectF(-s / 2, -s / 2, s, s), self._centre, QRectF(self._centre.rect()))
        for spot, pix in self._logos.items():
            at = self.at if spot == self.move_spot else sponsors.place_of(self.club, spot)
            w, h = sponsors.LONG * m, sponsors.SHORT * m
            p.save()
            p.translate(-at["z"] * m, at["x"] * m)
            p.rotate(at["angle"])
            box = QRectF(-w / 2, -h / 2, w, h)
            p.drawPixmap(box, pix, QRectF(pix.rect()))
            if spot == self.move_spot:
                p.setPen(QPen(QColor(DANGER_LITE if self.clash() else ACCENT), 2))
                p.drawRect(box.adjusted(-3, -3, 3, 3))
            p.restore()


class PlaceDialog(ConfirmDialog):
    """Put a pitch logo where you want it: arrows or drag, X turns it."""

    def __init__(self, screen, club, spot, on_place, centre=""):
        self.pitch = GroundView(move=spot)
        self.pitch.setFixedSize(620, 388)
        self.pitch.set_club(club, centre)
        content = transparent(QWidget(), "placeLogo")
        v = QVBoxLayout(content)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.addWidget(self.pitch)
        row = QHBoxLayout()
        turn = compact_button("TURN  (X)", "neutral")
        turn.setFocusPolicy(Qt.NoFocus)
        turn.clicked.connect(self.pitch.turn)
        row.addWidget(turn)
        row.addStretch(1)
        v.addLayout(row)
        super().__init__(screen, sponsors.SPOTS[spot], "",
                         [("CANCEL", "neutral", "cancel"), ("PLACE", "primary", "ok")],
                         lambda role: role == "ok" and on_place(dict(self.pitch.at)), content=content, width=680)
        self.pitch.placed.connect(lambda: self.choose("ok"))
        self.pitch.setFocus()

    def choose(self, role):
        if role == "ok" and self.pitch.clash():
            return
        super().choose(role)
