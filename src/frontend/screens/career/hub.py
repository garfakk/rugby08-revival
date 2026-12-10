"""
screens/career/hub.py — Career mode's (or the World League's) front door:
NEW, then the saved ones of that mode, newest first (club, nation or
division, season, date in the career, last played), each with a delete
zone. Pad: A open, X delete, Y new, B back.
"""
from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from app.career.session import CareerSession
from app.input import KEYMAP, Action
from app.screen_base import Screen
from shared.log import get_logger
from ui import motion
from ui.broadcast import HintBar, page_header, tracked_font
from ui.editor_kit import ConfirmDialog
from ui.theme import BG_BASE, FG_MUTED, FG_PRIMARY, FG_SECONDARY, FG_TERTIARY, FONT_DISPLAY, WARN

from screens.tournament.common import ActivatableCard, SectionTitle, clear_layout, transparent
from screens.tournament.hub import DeleteZone, NewTile, relative_time

log = get_logger(__name__)


class CareerCard(ActivatableCard):
    def __init__(self, save, parent=None):
        super().__init__(parent)
        self.save = save
        self.setFixedHeight(96)
        self.delete_zone = DeleteZone(self)
        self.delete_zone.setToolTip("Delete this career")

    def resizeEvent(self, event):
        self.delete_zone.setGeometry(self.width() - DeleteZone.WIDTH, 0, DeleteZone.WIDTH, self.height())
        super().resizeEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.paint_background(p)
        s = self.save
        w = self.width() - DeleteZone.WIDTH
        x = 28
        p.setFont(tracked_font(FONT_DISPLAY, 20, QFont.Bold, 0.8))
        p.setPen(QColor(FG_PRIMARY))
        p.drawText(QRectF(x, 12, w - x - 300, 30), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(s.get("name", "").upper(), Qt.ElideRight, w - x - 300))
        if s.get("error"):
            p.setPen(QColor(WARN))
            p.setFont(tracked_font(FONT_DISPLAY, 11, QFont.DemiBold, 1.4))
            p.drawText(QRectF(x, 50, w - x, 24), Qt.AlignLeft | Qt.AlignVCenter, "SAVE CAN'T BE READ")
            return
        teams = "  ·  ".join(n for n in (s.get("club"), s.get("nation"), s.get("division")) if n)
        p.setFont(tracked_font(FONT_DISPLAY, 12, QFont.Bold, 0.6))
        p.setPen(QColor(FG_SECONDARY))
        p.drawText(QRectF(x, 50, w - x - 300, 26), Qt.AlignLeft | Qt.AlignVCenter, teams.upper())
        rx = w - 300
        p.setFont(tracked_font(FONT_DISPLAY, 11, QFont.Bold, 1.2))
        p.setPen(QColor(FG_TERTIARY))
        season = s.get("season")
        if season:
            p.drawText(QRectF(rx, 14, 280, 20), Qt.AlignRight | Qt.AlignVCenter,
                       f"SEASON {int(season) - 1}-{str(season)[-2:]}  ·  {s.get('date', '')}")
        p.setFont(tracked_font(FONT_DISPLAY, 10, QFont.DemiBold, 1.0))
        p.setPen(QColor(FG_MUTED))
        p.drawText(QRectF(rx, 56, 280, 22), Qt.AlignRight | Qt.AlignVCenter,
                   relative_time(s.get("updated")).upper())


class CareerHubScreen(Screen):
    def __init__(self, ds, on_back, on_new, on_open):
        super().__init__(on_back=on_back)
        self.ds = ds
        self.on_new = on_new
        self.on_open = on_open          # fn(CareerSession, message)
        self._saves = []
        self._cards = []
        self._selected = None
        self.mode = "career"
        self._build()

    def set_mode(self, mode):
        """"career" or "world_league": the saves and the NEW tile of that mode."""
        self.mode = mode
        wl = mode == "world_league"
        self.header_career.setVisible(not wl)
        self.header_wl.setVisible(wl)
        self.new_tile.title = "NEW WORLD LEAGUE" if wl else "NEW CAREER"
        self.new_tile.update()
        self.saves_title.set_title("your world leagues" if wl else "your careers")

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.header_career = page_header("Career", on_back=self.on_back_cb)
        self.header_wl = page_header("World League", on_back=self.on_back_cb)
        self.header_wl.hide()
        root.addWidget(self.header_career)
        root.addWidget(self.header_wl)
        body = QWidget()
        body.setObjectName("careerHubBody")
        body.setStyleSheet(f"QWidget#careerHubBody {{ background: {BG_BASE}; }}")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(80, 28, 80, 24)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.setMaximumWidth(1200)
        holder = transparent(QWidget(), "careerSaves")
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 8, 0)
        hv.setSpacing(10)
        self.new_tile = NewTile(title="NEW CAREER")
        self.new_tile.activated.connect(self.on_new)
        self.new_tile.focused.connect(lambda: self._select(None))
        self.focus.register(self.new_tile)
        hv.addWidget(self.new_tile)
        hv.addSpacing(30)
        self.saves_title = SectionTitle("your careers")
        hv.addWidget(self.saves_title)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(10)
        hv.addLayout(self.rows)
        hv.addStretch(1)
        scroll.setWidget(holder)
        scroll.viewport().setStyleSheet("background: transparent;")
        bl.addStretch(1)
        bl.addWidget(scroll, stretch=100)
        bl.addStretch(1)
        root.addWidget(body, stretch=1)
        self.hints = HintBar()
        root.addWidget(self.hints)

    def on_show(self):
        super().on_show()
        self.reload()
        (self._cards[0] if self._cards else self.new_tile).setFocus()
        motion.stagger_in([self.new_tile] + self._cards[:8], step=55)

    def reload(self):
        self._saves = [s for s in CareerSession.list_saves() if (s.get("mode") or "career") == self.mode]
        for w in self._cards:
            self.focus.unregister(w)
        self._cards = []
        clear_layout(self.rows)
        for s in self._saves:
            card = CareerCard(s)
            card.activated.connect(lambda s=s: (self._select(s), self._continue()))
            card.focused.connect(lambda s=s: self._select(s))
            card.delete_zone.clicked.connect(lambda s=s, c=card: (c.setFocus(), self._select(s), self._delete()))
            self.rows.addWidget(card)
            self.focus.register(card)
            self._cards.append(card)
        self.saves_title.setVisible(bool(self._cards))
        self.saves_title.set_right(str(len(self._cards)))
        self._select(None, force=True)

    def _select(self, s, force=False):
        if s is self._selected and not force:
            return
        self._selected = s
        for c in self._cards:
            c.selected = c.save is s
            c.update()
        self.new_tile.selected = s is None
        self.new_tile.update()
        self.hints.set_hints([("A", "continue"), ("X", "delete"), ("Y", "new"), ("B", "back")] if s
                             else [("A", "new career"), ("B", "back")])

    def keyPressEvent(self, event):
        action = KEYMAP.get(event.key())
        if action == Action.ALT and self._selected:
            self._delete(); event.accept(); return
        if action == Action.AUX:
            self.on_new(); event.accept(); return
        super().keyPressEvent(event)

    def _continue(self):
        s = self._selected
        if not s or s.get("error"):
            return
        try:
            session = CareerSession.load(s["id"], self.ds)
        except Exception as e:
            log.exception("loading career %s", s["id"])
            ConfirmDialog(self, "Can't open this career", str(e), [("OK", "primary", "ok")],
                          lambda _r: None, cancel_role="ok")
            return
        interrupted = session.has_snapshot("prematch")
        if interrupted:
            session.abandon_game()
        self.on_open(session, "Your last match wasn't finished. It's still to play." if interrupted else "")

    def _delete(self):
        s = self._selected
        if not s:
            return

        def done(role):
            if role == "ok":
                CareerSession.delete(s["id"])
                self._selected = None
                self.reload()
                (self._cards[0] if self._cards else self.new_tile).setFocus()
        ConfirmDialog(self, "Delete career?", f"“{s['name']}” and every season of it will be lost.",
                      [("CANCEL", "neutral", "cancel"), ("DELETE", "danger", "ok")], done)
