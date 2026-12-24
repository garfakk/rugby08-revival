"""
screens/career/tabs/nation.py — Nation: the players you can call (tick
to call or drop), the national team's matches.
"""
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ui.editor_kit import compact_button
from ui.theme import FG_SECONDARY, GREEN

from screens.tournament.common import DataTable

from ..cards import Block


class NationTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        self.pool_block = Block("players")
        self.pool = DataTable(["", "Name", "Pos", "Age", "Ovr", "Club", "Caps"], stretch_col=1,
                              widths={0: 30, 2: 110, 3: 50, 4: 50, 5: 160, 6: 56})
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
        self.fixtures = DataTable(["Date", "Home", "", "Away"], stretch_col=1, widths={0: 96, 2: 64, 3: 150})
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
        self.fixtures.set_rows([[f["date"][5:], f["home_name"], (f["score"] or "v", FG_SECONDARY), f["away_name"]]
                                for f in v["fixtures"]])

    def _toggle(self):
        pid = self.pool.current_key()
        if not pid:
            return
        calls = list(self._v["calls"])
        calls = [x for x in calls if x != pid] if pid in calls else calls + [pid]
        self.screen.act("calls", players=calls)
