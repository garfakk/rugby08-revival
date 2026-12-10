"""
screens/career/tabs/transfers.py — Transfers: what you can spend, then one
list at a time: FIND (players you can sign now, every player, or free
agents, by position), YOUR SQUAD (contracts / values), OFFERS for yours.
A row opens the player sheet (SIGN / RENEW / SELL / RELEASE).
"""
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ui.broadcast import SegmentedToggle
from ui.editor_kit import ChoiceField, Note, SegmentField, compact_button
from ui.theme import FG_MUTED, FG_TERTIARY, GREEN, WARN

from screens.tournament.common import DataTable, Section

from ..cards import Meter, TileRow, money

SHOW = {"reach": "In reach", "all": "Everyone", "free": "Free agents"}
FIND, MINE, OFFERS = range(3)


class TransfersTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.tiles = TileRow(3, height=70)
        top.addWidget(self.tiles, stretch=3)
        self.wages = Meter("wage bill")
        wbox = QWidget()
        wl = QVBoxLayout(wbox)
        wl.setContentsMargins(12, 14, 12, 0)
        wl.addWidget(self.wages)
        top.addWidget(wbox, stretch=2)
        v.addLayout(top)
        self.toggle = SegmentedToggle()
        self.toggle.changed.connect(lambda _i: self.refresh())
        v.addWidget(self.toggle)
        filters = QHBoxLayout()
        filters.setSpacing(10)
        self.position = ChoiceField("Position", allow_blank=True, blank_label="any")
        self.show = SegmentField("Show", list(SHOW), display=SHOW.get)
        self.show.set_value("reach")
        for f in (self.position, self.show):
            f.edited.connect(lambda _v: self.refresh())
            filters.addWidget(f, stretch=1)
            screen.focus.register(f)
        v.addLayout(filters)
        self.filters = filters
        self.table = DataTable(["Name", "Pos", "Age", "Ovr", "Club", "Fee", "Wage"], stretch_col=0,
                               widths={1: 120, 2: 56, 3: 56, 4: 170, 5: 90, 6: 90})
        self.table.activated_row.connect(lambda _r: self._open())
        screen.focus.register(self.table)
        v.addWidget(self.table, stretch=1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.reject_btn = compact_button("REJECT", "neutral")
        self.reject_btn.clicked.connect(lambda: self._offer(False))
        self.accept_btn = compact_button("ACCEPT", "primary")
        self.accept_btn.clicked.connect(lambda: self._offer(True))
        self.open_btn = compact_button("PLAYER", "primary")
        self.open_btn.clicked.connect(self._open)
        for b in (self.reject_btn, self.accept_btn, self.open_btn):
            buttons.addWidget(b)
            screen.focus.register(b)
        v.addLayout(buttons)

    def keyPressEvent(self, event):
        from app.input import KEYMAP, Action
        a = KEYMAP.get(event.key())
        if a in (Action.NAV_LEFT, Action.NAV_RIGHT) and self.table.hasFocus():
            self.toggle.set_index(self.toggle.index() + (1 if a == Action.NAV_RIGHT else -1))
            event.accept()
            return
        super().keyPressEvent(event)

    def refresh(self):
        s = self.screen
        c = s.career
        wl = c.mode == "world_league"
        i = self.toggle.index()
        data = s.session.view("transfers", position=self.position.value() or "", show=self.show.value() or "reach")
        self.position.display = lambda g: data["group_names"].get(g, g)
        self.position.set_options(data["groups"])
        win = data.get("window")
        window_tile = {"label": "Transfer window", "value": (win or "closed").capitalize(),
                       "tone": "good" if win else ""}
        if wl:
            self.tiles.set_tiles([{"label": "Points", "value": str(data["points"])}, window_tile,
                                  {"label": "Squad", "value": f"{len(data['mine'])}",
                                   "note": f"{data['squad_min']}-{data['squad_max']} players"}])
            self.wages.parentWidget().hide()
        else:
            room = data["wage_limit"] - data["wage_bill"]
            self.tiles.set_tiles([{"label": "Funds", "value": money(data["funds"]),
                                   "tone": "bad" if data["funds"] < 0 else ""}, window_tile,
                                  {"label": "Wage room", "value": money(room), "tone": "bad" if room < 0 else ""}])
            self.wages.parentWidget().show()
            frac = data["wage_bill"] / max(1, data["wage_limit"])
            self.wages.set_value(frac, f"{money(data['wage_bill'])} of {money(data['wage_limit'])}",
                                 "bad" if frac > 1 else "warn" if frac > 0.95 else "good")
        segs = [("Find", len(data["find"])), ("Your squad", len(data["mine"]))]
        if not wl:
            segs.append(("Offers", len(data["offers"])))
        self.toggle.set_segments(segs)
        i = min(i, len(segs) - 1)
        for w in (self.position, self.show):
            w.setVisible(i == FIND)
        self.reject_btn.setVisible(i == OFFERS)
        self.accept_btn.setVisible(i == OFFERS)
        self.open_btn.setVisible(i != OFFERS)
        self._data = data
        if i == FIND:
            self._find(data, wl)
        elif i == MINE:
            self._mine(data, wl)
        else:
            self._offers(data)

    def _set_columns(self, cols, widths):
        t = self.table
        t.setColumnCount(len(cols))
        t.setHorizontalHeaderLabels([x.upper() for x in cols])
        from PyQt5.QtWidgets import QHeaderView
        hh = t.horizontalHeader()
        for col in range(len(cols)):
            if col == 0:
                hh.setSectionResizeMode(col, QHeaderView.Stretch)
            else:
                hh.setSectionResizeMode(col, QHeaderView.Fixed)
                t.setColumnWidth(col, widths.get(col, 90))

    def _find(self, data, wl):
        rows, keys = [], []
        if wl:
            self._set_columns(["Name", "Pos", "Age", "Ovr", "Club", "Cost", "Needs"],
                              {1: 120, 2: 56, 3: 56, 4: 170, 5: 80, 6: 120})
            for r in data["find"]:
                lock = {"elite": "Elite", "d1": "Division 1", "d2": "Division 2"}.get(r["lock"], "")
                dim = None if r["ok"] else FG_MUTED
                rows.append([(r["name"], dim) if dim else r["name"], r["position"].replace("_", " "), r["age"],
                             {"text": r["ovr"], "bold": True}, r["club"], f"{r['cost']} pts", (lock, WARN) if lock else ""])
                keys.append(r["pid"])
        else:
            self._set_columns(["Name", "Pos", "Age", "Ovr", "Club", "Fee", "Wage"],
                              {1: 120, 2: 56, 3: 56, 4: 170, 5: 90, 6: 90})
            for r in data["find"]:
                rows.append([r["name"], r["position"].replace("_", " "), r["age"], {"text": r["ovr"], "bold": True},
                             r["club"], money(r["fee"]) if r["fee"] else "free", money(r["wage"])])
                keys.append(r["pid"])
        if not rows:
            closed = not data.get("window") and self.show.value() == "reach"
            rows, keys = [Section("Transfer window closed" if closed else "Nobody")], [None]
        self.table.set_rows(rows, keys)

    def _mine(self, data, wl):
        rows, keys = [], []
        season = int(self.screen.career.season)
        if wl:
            self._set_columns(["Name", "Pos", "Age", "Ovr", "Form", "Status", "Sells for"],
                              {1: 120, 2: 56, 3: 56, 4: 64, 5: 150, 6: 100})
        else:
            self._set_columns(["Name", "Pos", "Age", "Ovr", "Form", "Status", "Contract"],
                              {1: 120, 2: 56, 3: 56, 4: 64, 5: 150, 6: 130})
        for r in data["mine"]:
            status = r["unavailable"] or ("for sale" if r["listed"] else "") or ("wants to leave" if r["asked_out"] else "")
            if wl:
                last = f"{r['value']} pts"
            else:
                ending = r.get("until") and int(r["until"]) <= season
                last = (f"{money(r['wage'])} · {r['until']}", WARN if ending else None)
            rows.append([r["name"], r["position"].replace("_", " "), r["age"], {"text": r["ovr"], "bold": True},
                         r["form"], (status, WARN) if status else "", last])
            keys.append(r["pid"])
        self.table.set_rows(rows, keys)

    def _offers(self, data):
        self._set_columns(["Player", "Club", "Fee", "Until"], {1: 200, 2: 100, 3: 120})
        offers = data["offers"]
        c = self.screen.career
        if not offers:
            self.table.set_rows([Section("No offers")], [None])
            return
        self.table.set_rows([[c.players[o["pid"]].name if o.get("pid") in c.players else o.get("player", ""),
                              o.get("club_name") or c.clubs.get(o.get("club"), {}).get("name", ""),
                              {"text": money(o.get("fee")), "color": GREEN}, o.get("expires", "")]
                             for o in offers], [o.get("id") for o in offers])

    def _open(self):
        if self.toggle.index() == OFFERS:
            return
        pid = self.table.current_key()
        if pid:
            self.screen.open_player(pid)

    def _offer(self, accept):
        oid = self.table.current_key()
        if oid:
            self.screen.act("offer", offer=oid, accept=accept)
