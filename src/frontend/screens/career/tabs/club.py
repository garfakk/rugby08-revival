"""
screens/career/tabs/club.py — Club: money and the board on the left; the
four upgrade tracks, the main sponsor and the ground on the right.
"""
from PyQt5.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ui.broadcast import eyebrow_label
from ui.editor_kit import Note, compact_button
from ui.theme import DANGER_LITE, FG_PRIMARY, FG_SECONDARY, FG_TERTIARY, GREEN

from screens.tournament.common import DataTable, clear_layout

from ..cards import Block, Meter, TileRow, TrackTile, money


class ClubTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(10)
        self.money_block = Block("money")
        self.tiles = TileRow(2, height=70)
        self.money_block.body.addWidget(self.tiles)
        self.wages = Meter("wage bill")
        self.money_block.body.addWidget(self.wages)
        self.lines = DataTable(["", ""], stretch_col=0, widths={1: 110})
        self.lines.horizontalHeader().hide()
        self.lines.set_static()
        self.lines.ROW_H = 28
        self.money_block.body.addWidget(self.lines)
        left.addWidget(self.money_block)
        self.board = Block("board")
        self.security = Meter("job security")
        self.board.body.addWidget(self.security)
        self.objectives = QVBoxLayout()
        self.objectives.setSpacing(2)
        self.board.body.addLayout(self.objectives)
        left.addWidget(self.board)
        left.addStretch(1)
        h.addLayout(left, stretch=1)

        right = QVBoxLayout()
        right.setSpacing(10)
        self.tracks_block = Block("club")
        grid = QGridLayout()
        grid.setSpacing(8)
        self.tracks = {}
        from app.career import club as C
        for i, key in enumerate(C.TRACKS):
            t = TrackTile(key)
            t.upgrade.connect(self._upgrade)
            screen.focus.register(t.button)
            grid.addWidget(t, i // 2, i % 2)
            self.tracks[key] = t
        self.tracks_block.body.addLayout(grid)
        right.addWidget(self.tracks_block)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.sponsor = Block("main sponsor")
        self.sponsor_name = eyebrow_label("", color=FG_PRIMARY, size=16)
        self.sponsor.body.addWidget(self.sponsor_name)
        self.sponsor_terms = Note("", color=FG_SECONDARY)
        self.sponsor.body.addWidget(self.sponsor_terms)
        self.sponsor_btn = compact_button("CHOOSE", "primary")
        self.sponsor_btn.clicked.connect(self.choose_sponsor)
        screen.focus.register(self.sponsor_btn)
        self.sponsor.body.addWidget(self.sponsor_btn)
        self.sponsor.body.addStretch(1)
        row.addWidget(self.sponsor, stretch=1)
        self.ground = Block("ground")
        self.ground_lines = DataTable(["", ""], stretch_col=1, widths={0: 80})
        self.ground_lines.horizontalHeader().hide()
        self.ground_lines.set_static()
        self.ground_lines.ROW_H = 28
        self.ground.body.addWidget(self.ground_lines)
        row.addWidget(self.ground, stretch=1)
        right.addLayout(row)
        right.addStretch(1)
        h.addLayout(right, stretch=1)

    def refresh(self):
        v = self.screen.session.view("club")
        self._v = v
        room = v["wage_limit"] - v["wage_bill"]
        self.tiles.set_tiles([{"label": "Funds", "value": money(v["funds"]), "tone": "bad" if v["funds"] < 0 else ""},
                              {"label": "Wage room", "value": money(room), "tone": "bad" if room < 0 else ""}])
        frac = v["wage_bill"] / max(1, v["wage_limit"])
        self.wages.set_value(frac, f"{money(v['wage_bill'])} of {money(v['wage_limit'])}",
                             "bad" if frac > 1 else "warn" if frac > 0.95 else "good")
        rows = [[m["what"], (money(m["amount"]), GREEN if m["amount"] >= 0 else DANGER_LITE)] for m in v["money"]]
        self.lines.set_rows(rows)
        self.lines.setFixedHeight(self.lines.ROW_H * max(1, len(rows)) + 4)
        self.money_block.set_right("this season")
        sec = v["security"]
        self.security.set_value(sec / 100, v["security_word"],
                                "bad" if sec < 25 else "warn" if sec < 45 else "good")
        clear_layout(self.objectives)
        for o in v["objectives"]:
            self.objectives.addWidget(Note(o["text"], color=FG_SECONDARY))
        for t in v["tracks"]:
            self.tracks[t["key"]].set_track(t)
        sp = v["sponsor"]
        main = sp["main"]
        if sp["choice"]:
            self.sponsor_name.setText("CHOOSE A SPONSOR")
            self.sponsor_terms.setText(f"{len(sp['choice'])} offers")
            self.sponsor_btn.show()
        else:
            self.sponsor_btn.hide()
            self.sponsor_name.setText((main or {}).get("name", "–").upper())
            self.sponsor_terms.setText(self._terms(main) if main else "")
        g = v["ground"]
        seats = f"{g['capacity']:,}" if g.get("capacity") else "–"
        if g.get("fill") is not None:
            seats += f"  ·  {round(g['fill'] * 100)}%"
        grows = [["Stadium", g["name"]], ["Seats", seats],
                 ["Pitch", f"{'Good' if g['pitch'] >= 80 else 'Fair' if g['pitch'] >= 60 else 'Poor'}"
                           f"  ·  {g['surface']}"]]
        self.ground_lines.set_rows(grows)
        self.ground_lines.setFixedHeight(self.ground_lines.ROW_H * len(grows) + 4)

    @staticmethod
    def _terms(o):
        bonus = o.get("bonus") or {}
        bits = [f"{money(o.get('fixed'))} a season"]
        if bonus.get("amount"):
            bits.append(f"+{money(bonus['amount'])} {bonus.get('label', '')}")
        if o.get("until"):
            bits.append(f"until {o['until']}")
        elif o.get("years"):
            bits.append(f"{o['years']} years")
        return "  ·  ".join(bits)

    def _upgrade(self, key):
        t = next(x for x in self._v["tracks"] if x["key"] == key)
        from ui.editor_kit import ConfirmDialog
        ConfirmDialog(self.screen, f"Upgrade {t['label']}?", f"{money(t['cost'])}  ·  {t['effect']}",
                      [("CANCEL", "neutral", "cancel"), ("UPGRADE", "primary", "ok")],
                      lambda r: r == "ok" and self.screen.act("upgrade", track=key))

    def choose_sponsor(self):
        from ui.editor_kit import ConfirmDialog
        offers = self.screen.session.view("club")["sponsor"]["choice"]
        if not offers:
            return
        content = QWidget()
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        for o in offers:
            cv.addWidget(eyebrow_label(o["name"].upper(), color=FG_PRIMARY, size=14))
            cv.addWidget(Note(self._terms(o), color=FG_TERTIARY))
        buttons = [("LATER", "neutral", "cancel")] + [(o["name"].upper(), "primary" if i == 0 else "neutral", o["id"])
                                                      for i, o in enumerate(offers)]
        ConfirmDialog(self.screen, "Main sponsor", "", buttons,
                      lambda r: r != "cancel" and self.screen.act("main_sponsor", offer=r), content=content, width=720)
