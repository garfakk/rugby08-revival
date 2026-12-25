"""
screens/career/tabs/nation.py — Nation: the players you can call (tick
to call or drop), the national team's matches.
"""
from datetime import date

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QHBoxLayout, QWidget

from ui.editor_kit import compact_button
from ui.theme import FG_TERTIARY, GREEN

from screens.tournament.common import DataTable, transparent

from ..cards import Block


def when(day):
    from app.tournament.calendar import short_date
    return short_date(date.fromisoformat(day[:10])) if day else ""


class NationTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        transparent(self, "careerNation")
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(28)
        self.pool_block = Block("players")
        self.pool = DataTable(["", "Name", "Pos", "Age", "Ovr", "Club", "Caps"], stretch_col=1,
                              widths={0: 34, 2: 136, 3: 50, 4: 50, 5: 130, 6: 60})
        self.pool.activated_row.connect(lambda _r: self._toggle())
        screen.focus.register(self.pool)
        self.pool_block.body.addWidget(self.pool, stretch=1)
        row = QHBoxLayout()
        row.addStretch(1)
        auto = compact_button("AUTO PICK", "neutral")
        auto.clicked.connect(lambda: screen.act("calls", auto=True))
        call = compact_button("CALL / DROP", "primary")
        call.clicked.connect(self._toggle)
        for b in (auto, call):
            row.addWidget(b)
            screen.focus.register(b)
        self.pool_block.body.addLayout(row)
        h.addWidget(self.pool_block, stretch=3)
        self.fx_block = Block("matches")
        self.fixtures = DataTable(["Date", "Home", "", "Away"], stretch_col=1, widths={0: 104, 2: 72, 3: 140})
        self.fixtures.set_static()
        self.fx_block.body.addWidget(self.fixtures, stretch=1)
        h.addWidget(self.fx_block, stretch=2)

    def refresh(self):
        v = self.screen.session.view("nation")
        if not v.get("nation"):
            return
        self._v = v
        self.pool_block.set_right(f"{len(v['calls'])} called")
        self.pool.set_rows([[("✔", GREEN) if r["called"] else "", r["name"], r["position"].replace("_", " "), r["age"],
                             {"text": r["ovr"], "bold": True}, r["club"], r.get("caps", 0)] for r in v["pool"]],
                           [r["pid"] for r in v["pool"]], bold={i for i, r in enumerate(v["pool"]) if r["called"]})
        self.fixtures.set_rows([[(when(f["date"]), FG_TERTIARY), f["home_name"],
                                 {"text": f["score"] or "v", "align": Qt.AlignHCenter, "bold": bool(f["score"])}, f["away_name"]]
                                for f in v["fixtures"]])

    def _toggle(self):
        pid = self.pool.current_key()
        if not pid:
            return
        calls = list(self._v["calls"])
        calls = [x for x in calls if x != pid] if pid in calls else calls + [pid]
        self.screen.act("calls", players=calls)
