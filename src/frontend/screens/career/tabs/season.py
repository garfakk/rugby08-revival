"""
screens/career/tabs/season.py — Season: one of three views at a time
(Left/Right or a click): COMPETITIONS (the table beside the fixtures),
TROPHIES (the shelf and every season), NEWS (all of it).
"""
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from ui.broadcast import SegmentedToggle
from ui.editor_kit import ChoiceField, Note
from ui.theme import AWAY_TINT, DANGER_LITE, FG_SECONDARY, FG_TERTIARY, GREEN

from screens.tournament.common import YOU_TINT, DataTable, Section, clear_layout

from ..cards import Block
from ..widgets import RESULT_LABEL, shelf_grid

COMPS, TROPHIES, NEWS = range(3)


class SeasonTab(QWidget):
    def __init__(self, screen, parent=None):
        super().__init__(parent)
        self.screen = screen
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.toggle = SegmentedToggle([("Competitions", ""), ("Trophies", ""), ("News", "")])
        self.toggle.changed.connect(lambda i: (self.stack.setCurrentIndex(i), self.refresh()))
        v.addWidget(self.toggle)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, stretch=1)

        comps = QWidget()
        cv = QVBoxLayout(comps)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(8)
        self.pick = ChoiceField("Competition", allow_blank=False)
        self.pick.edited.connect(lambda _v: self.refresh())
        screen.focus.register(self.pick)
        cv.addWidget(self.pick)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.table_block = Block("table")
        self.table = DataTable(["#", "Team", "P", "W", "L", "PD", "Pts"], stretch_col=1,
                               widths={0: 34, 2: 40, 3: 40, 4: 40, 5: 56, 6: 50})
        self.table.set_static()
        self.table_block.body.addWidget(self.table)
        self.champion = Note("", color=AWAY_TINT)
        self.table_block.body.addWidget(self.champion)
        row.addWidget(self.table_block, stretch=5)
        self.fx_block = Block("matches")
        self.fixtures = DataTable(["Date", "Home", "", "Away"], stretch_col=1, widths={0: 96, 2: 70})
        self.fixtures.setColumnWidth(3, 200)
        self.fixtures.set_static()
        self.fx_block.body.addWidget(self.fixtures)
        row.addWidget(self.fx_block, stretch=6)
        cv.addLayout(row, stretch=1)
        self.stack.addWidget(comps)

        trophies = QWidget()
        tv = QVBoxLayout(trophies)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(10)
        self.shelf_holder = QVBoxLayout()
        tv.addLayout(self.shelf_holder)
        self.editions = DataTable(["Season", "Competition", "Team", "Result"], stretch_col=1,
                                  widths={0: 100, 2: 200, 3: 160})
        self.editions.set_static()
        tv.addWidget(self.editions, stretch=1)
        self.stack.addWidget(trophies)

        news = QWidget()
        nv = QVBoxLayout(news)
        nv.setContentsMargins(0, 0, 0, 0)
        self.news = DataTable(["Date", "", "Headline"], stretch_col=2, widths={0: 100, 1: 100})
        self.news.set_static()
        nv.addWidget(self.news)
        self.stack.addWidget(news)

    def keyPressEvent(self, event):
        from app.input import KEYMAP, Action
        a = KEYMAP.get(event.key())
        if a in (Action.NAV_LEFT, Action.NAV_RIGHT) and not self.pick.hasFocus():
            self.toggle.set_index(self.toggle.index() + (1 if a == Action.NAV_RIGHT else -1))
            event.accept()
            return
        super().keyPressEvent(event)

    def refresh(self):
        i = self.toggle.index()
        self.stack.setCurrentIndex(i)
        if i == COMPS:
            self._competitions()
        elif i == TROPHIES:
            self._trophies()
        else:
            self._news()

    def _competitions(self):
        comps = self.screen.session.view("competitions")
        names = {x["id"]: x["name"] for x in comps}
        self.pick.display = lambda tid: names.get(tid, tid)
        self.pick.set_options(list(names))
        if self.pick.value() not in names and names:
            self.pick.set_value(next(iter(names)))
        self.pick.setVisible(len(names) > 1)
        cur = next((x for x in comps if x["id"] == self.pick.value()), None)
        if cur is None:
            return
        rows, tint = [], {}
        zones = cur.get("zones") or {}
        for tab in cur["tables"]:
            if len(cur["tables"]) > 1:
                rows.append(Section(tab["name"]))
            n = len(tab["rows"])
            for r in tab["rows"]:
                if r["mine"]:
                    tint[len(rows)] = YOU_TINT
                zone = (GREEN if r["pos"] <= zones.get("up", 0) else
                        DANGER_LITE if r["pos"] > n - zones.get("down", 0) else None)
                rows.append([(r["pos"], zone) if zone else r["pos"], r["name"], r["p"], r["w"], r["l"], f"{r['pd']:+}" if r["p"] else "0",
                             {"text": r["pts"], "bold": True}])
        self.table_block.setVisible(bool(rows))
        self.table.set_rows(rows, tint=tint)
        self.champion.setText(f"Champions: {cur['champion']}" if cur.get("champion") else "")
        self.champion.setVisible(bool(cur.get("champion")))
        frows, bold, last, current, section = [], set(), None, None, 0
        for f in cur["fixtures"]:
            if f["round"] != last:
                section = len(frows)
                frows.append(Section(f["round"] or ""))
                last = f["round"]
            if current is None and not f["played"]:
                current = section
            if f["mine"]:
                bold.add(len(frows))
            frows.append([f["date"][5:] if f["date"] else "", f["home_name"],
                          {"text": f["score"] or "v", "color": FG_SECONDARY if f["score"] else FG_TERTIARY,
                           "align": Qt.AlignHCenter}, f["away_name"]])
        self.fixtures.set_rows(frows, bold=bold)
        if current is not None:
            from PyQt5.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.fixtures.item(current, 0) and self.fixtures.scrollToItem(
                self.fixtures.item(current, 0), self.fixtures.PositionAtTop))
        self.fx_block.set_right(cur.get("round") or "")

    def _trophies(self):
        cab = self.screen.session.view("cabinet")
        clear_layout(self.shelf_holder)
        if cab["shelves"]:
            self.shelf_holder.addWidget(shelf_grid(self.screen.ds, cab["shelves"], columns=5))
        else:
            self.shelf_holder.addWidget(Note("No trophies yet", color=FG_TERTIARY))
        eds = sorted((e for g in cab["shelves"] for e in g["editions"]), key=lambda e: e["season"], reverse=True)
        self.editions.set_rows([[e["season"], e["competition"], e["team_name"],
                                 (RESULT_LABEL.get(e["result"], e["result"]).capitalize()
                                  + (f" ({e['place']})" if e["result"] == "pool" and e.get("place") else ""),
                                  GREEN if e["result"] == "winner" else FG_SECONDARY)] for e in eds])

    def _news(self):
        items = self.screen.session.view("news")
        self.news.set_rows([[n["date"], (n["kind"], FG_TERTIARY), n["text"]] for n in items])
