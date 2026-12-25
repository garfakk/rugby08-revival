"""
screens/career/tabs/transfers.py — Transfers: what you can spend, then one
view at a time: TARGETS (your weak spots, three players for one of them), FIND (players you can sign now, every player, or free
agents, by position), YOUR SQUAD (contracts), OFFERS for yours.
A row opens the player sheet (OFFER / SIGN / RENEW / FOR SALE / RELEASE).
"""
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QHBoxLayout, QHeaderView, QVBoxLayout, QWidget

from ui.editor_kit import ChoiceField, Note, SegmentField, compact_button
from ui.theme import FG_MUTED, FG_SECONDARY, FG_TERTIARY, GREEN, WARN

from screens.tournament.common import DataTable, Section, transparent

from ..cards import TileRow, ViewRow, money
from ..pieces import TargetCard

SHOW = {"reach": "In reach", "all": "Everyone", "free": "Free agents"}
TARGETS, FIND, MINE, OFFERS = range(4)
POS_W = 136             # "loosehead prop"


def centred(v, **kw):
    return dict({"text": v, "align": Qt.AlignHCenter}, **kw)


class TransfersTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        self._columns = None
        transparent(self, "careerTransfers")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.tiles = TileRow(3, height=66)
        v.addWidget(self.tiles)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.view_row = ViewRow(["Targets", "Find", "Your squad", "Offers"], screen.focus)
        self.view_row.picked.connect(self.set_view)
        row.addWidget(self.view_row)
        self.position = ChoiceField("Position", allow_blank=True, blank_label="any")
        self.scope = SegmentField("Show", list(SHOW), display=SHOW.get)
        self.scope.set_value("reach")
        for f, stretch in ((self.position, 2), (self.scope, 3)):
            f.label_width = 72
            f.edited.connect(lambda _v: self.refresh())
            row.addWidget(f, stretch=stretch)
            screen.focus.register(f)
        row.addStretch(0)
        v.addLayout(row)
        self.targets = transparent(QWidget(), "careerTargets")
        tv = QVBoxLayout(self.targets)
        tv.setContentsMargins(0, 4, 0, 0)
        tv.setSpacing(12)
        self.spots = ChoiceField("Position", allow_blank=False)
        self.spots.edited.connect(lambda _v: self.refresh())
        screen.focus.register(self.spots)
        tv.addWidget(self.spots)
        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.cards = []
        for _ in range(3):
            card = TargetCard()
            card.activated.connect(lambda card=card: self.screen.open_player(card.data["pid"]))
            screen.focus.register(card)
            cards.addWidget(card, stretch=1)
            self.cards.append(card)
        tv.addLayout(cards)
        self.nobody = Note("Nobody you can sign now.", color=FG_MUTED)
        tv.addWidget(self.nobody)
        self.coming = Note("", color=FG_SECONDARY)
        tv.addWidget(self.coming)
        tv.addStretch(1)
        v.addWidget(self.targets, stretch=1)
        self.table = DataTable(["Name", "Pos", "Age", "Ovr", "Club", "Fee", "Wage"], stretch_col=0)
        self.table.activated_row.connect(lambda _r: self._open())
        screen.focus.register(self.table)
        v.addWidget(self.table, stretch=1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.reject_btn = compact_button("REJECT", "neutral")
        self.reject_btn.clicked.connect(lambda: self._offer(False))
        self.accept_btn = compact_button("ACCEPT", "primary")
        self.accept_btn.clicked.connect(lambda: self._offer(True))
        self.open_btn = compact_button("OPEN PLAYER", "primary")
        self.open_btn.clicked.connect(self._open)
        self.more_btn = compact_button("ASK MORE", "neutral")
        self.more_btn.clicked.connect(self._ask_more)
        for b in (self.reject_btn, self.more_btn, self.accept_btn, self.open_btn):
            b.setMinimumWidth(120)
            buttons.addWidget(b)
            screen.focus.register(b)
        v.addLayout(buttons)

    @property
    def view(self):
        return self.view_row.index()

    def set_session(self):
        self.view_row.set_index(TARGETS)
        self.spots.set_value("")
        self.position.set_value("")
        self.scope.set_value("reach")

    def set_view(self, i):
        self.view_row.set_index(i)
        self.table.verticalScrollBar().setValue(0)
        self.refresh()

    def next_view(self):
        self.set_view(self.view_row.after())

    def open_for(self, kind):
        """The view a to-do line is about."""
        self.view_row.set_index({"offers": OFFERS, "contracts": MINE, "unhappy": MINE}.get(kind, TARGETS))

    def refresh(self):
        s = self.screen
        c = s.career
        self._divisions = c.mode == "world_league"
        data = s.session.view("transfers", position=self.position.value() or "", show=self.scope.value() or "reach")
        self.position.display = lambda g: data["group_names"].get(g, g)
        self.position.set_options(data["groups"])
        win = data.get("window")
        window_tile = {"label": "Transfer window", "value": (win or "closed").capitalize(),
                       "tone": "good" if win else ""}
        self.tiles.set_tiles([{"label": "Funds", "value": money(data["funds"]),
                               "tone": "bad" if data["funds"] < 0 else ""}, window_tile, wage_tile(data)])
        self.view_row.set_count(OFFERS, len(data["offers"]))
        i = self.view
        for w in (self.position, self.scope):
            w.setVisible(i == FIND)
        self._data = data
        self.targets.setVisible(i == TARGETS)
        self.table.setVisible(i != TARGETS)
        if i == TARGETS:
            for b in (self.reject_btn, self.more_btn, self.accept_btn, self.open_btn):
                b.hide()
            self._targets()
            return
        (self._find if i == FIND else self._mine if i == MINE else self._offers)(data)
        some = any(k is not None for k in self.table.keys)
        self.reject_btn.setVisible(i == OFFERS and some)
        self.accept_btn.setVisible(i == OFFERS and some)
        self.more_btn.setVisible(i == OFFERS and some)
        self.open_btn.setVisible(i != OFFERS and some)
        if some and self.table.current_key() is None:
            self.table.selectRow(next(r for r, k in enumerate(self.table.keys) if k is not None))

    def _targets(self):
        d = self.screen.session.view("targets", group=self.spots.value() or "")
        level = {s["group"]: f"  ·  {s['yours']} against {s['league']}" for s in d["spots"]}
        self.spots.display = lambda g: d["group_names"].get(g, g) + level.get(g, "")
        self.spots.set_options(d["groups"])
        self.spots.set_value(d["group"])
        for i, card in enumerate(self.cards):
            here = i < len(d["targets"])
            card.setVisible(here)
            if here:
                card.set_data(d["targets"][i])
        self.nobody.setText("Nobody you can sign now." if d["room"] else "No wage room: sell a player first.")
        self.nobody.setVisible(not d["targets"])
        self.coming.setText("Next season: " + ", ".join(x["name"] for x in d["coming"]) if d["coming"] else "")
        self.coming.setVisible(bool(d["coming"]))

    def _set_columns(self, cols, widths, center=()):
        if cols == self._columns:
            return
        self._columns = cols
        t = self.table
        t.setRowCount(0)
        t.setColumnCount(len(cols))
        t.setHorizontalHeaderLabels([x.upper() for x in cols])
        hh = t.horizontalHeader()
        for col, name in enumerate(cols):
            t.horizontalHeaderItem(col).setTextAlignment(
                (Qt.AlignHCenter if name in ("Age", "Ovr", "Form") else Qt.AlignLeft) | Qt.AlignVCenter)
            hh.setSectionResizeMode(col, QHeaderView.Stretch if col == 0 else QHeaderView.Fixed)
            if col:
                t.setColumnWidth(col, widths[col])

    @staticmethod
    def _player(r, dim=None):
        return [(r["name"], dim), (r["position"].replace("_", " "), FG_TERTIARY), centred(r["age"]),
                centred(r["ovr"], bold=True)]

    def _find(self, data):
        rows, keys = [], []
        # the World League: the division a star asks for
        needs = ["Needs"] if self._divisions else []
        self._set_columns(["Name", "Pos", "Age", "Ovr", "Club", "Fee", "Wage"] + needs,
                          {1: POS_W, 2: 56, 3: 56, 4: 180, 5: 90, 6: 110, 7: 110})
        for r in data["find"]:
            div = {"elite": "Elite", "d1": "Division 1", "d2": "Division 2"}.get(r["division"], "")
            rows.append(self._player(r, FG_MUTED if div else None)
                        + [r["club"], money(r["fee"]) if r["fee"] else "free", money(r["wage"])]
                        + ([(div, WARN)] if needs else []))
            keys.append(r["pid"])
        if not rows:
            closed = not data.get("window") and self.scope.value() == "reach"
            rows, keys = [Section("Transfer window closed" if closed else "Nobody")], [None]
        self.table.set_rows(rows, keys)

    def _mine(self, data):
        rows, keys = [], []
        season = int(self.screen.career.season)
        self._set_columns(["Name", "Pos", "Age", "Ovr", "Form", "Status", "Contract"],
                          {1: POS_W, 2: 56, 3: 56, 4: 64, 5: 300, 6: 130})
        for r in data["mine"]:
            status = r["unavailable"] or ("for sale" if r["listed"] else "") or ("wants to leave" if r["asked_out"] else "")
            ending = r.get("until") and int(r["until"]) <= season
            last = (f"{money(r['wage'])} · {r['until']}", WARN if ending else None)
            rows.append(self._player(r) + [centred(r["form"]), (status, WARN), last])
            keys.append(r["pid"])
        self.table.set_rows(rows, keys)

    def _offers(self, data):
        from datetime import date

        from app.tournament.calendar import short_date
        self._set_columns(["Player", "Club", "Fee", "Until"], {1: 220, 2: 110, 3: 130})
        offers = data["offers"]
        c = self.screen.career
        if not offers:
            self.table.set_rows([Section("No offers")], [None])
            return

        def until(o):
            try:
                return short_date(date.fromisoformat(str(o.get("expires"))[:10]))
            except ValueError:
                return ""
        self.table.set_rows([[c.players[o["pid"]].name if o.get("pid") in c.players else o.get("player", ""),
                              o.get("club_name") or c.clubs.get(o.get("club"), {}).get("name", ""),
                              {"text": money(o.get("fee")), "color": GREEN}, until(o)]
                             for o in offers], [o.get("id") for o in offers])

    def _open(self):
        if self.view == OFFERS:
            return
        pid = self.table.current_key()
        if pid:
            self.screen.open_player(pid)

    def _offer(self, accept):
        oid = self.table.current_key()
        if oid:
            self.screen.act("offer", offer=oid, accept=accept)
            if not self.accept_btn.isVisible():
                self.table.setFocus()


    def _ask_more(self):
        oid = self.table.current_key()
        if oid:
            self.screen.act("haggle", offer=oid)
            if not self.accept_btn.isVisible():
                self.table.setFocus()


def wage_tile(v):
    """What is left to pay players with, over how much of it is used."""
    room, frac = v["wage_limit"] - v["wage_bill"], v["wage_bill"] / max(1, v["wage_limit"])
    return {"label": f"Wage room  ·  {money(v['wage_bill'])} of {money(v['wage_limit'])} used", "value": money(room),
            "meter": frac, "tone": "bad" if room < 0 else "warn" if frac > 0.95 else "good"}
