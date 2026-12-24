"""
screens/game_roster.py — players in and out of the original game's rosters
=============================================================================
One screen, two tabs (Tools › GAME ROSTER):

  IMPORT  pick a roster (.ros saved by the game, .rdf, or the original
          game's), tick players, and for each one: a new player, an update
          of the same person, or a new player who takes another one's
          places in the season's squads (app/roster_import/plan.py)
  EXPORT  tick mod players; each lands in a slot of a roster (the same
          person, a team-mate in his team, an empty slot…), their teams
          take the mod squads, and the roster is saved where the game loads
          it (app/roster_import/export_plan.py). The export's choices
          (season, base roster, name, ticks, slots, filters) are kept in
          roster_export.json and come back next time, ready to save again.

Everything that changes how a row is treated sits in the card beside the
list; the list only ticks.
"""
import json
import os
import re

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QApplication, QHBoxLayout, QLineEdit, QStackedWidget, QVBoxLayout, QWidget,
)

from app.game_data import EditsOffError, SaveError
from app.input import Action, KEYMAP
from app.roster_import import container as C
from app.roster_import import names as N
from app.roster_import import plan as P
from app.roster_import.export_plan import ExportPlan, stock_roster_path
from app.roster_import.reader import read_roster, RosterError
from app.screen_base import Screen
from app.season import season_label
from shared.app_paths import game_save_directory, saved_rosters
from shared.config import config
from shared.user_prefs import PREFS_DIR
from ui.broadcast import HintBar, display_label, page_header
from ui.dropdown import PopupList
from ui.editor_kit import (
    ChoiceField, ConfirmDialog, Note, SectionCard, TabStrip, TextField, compact_button,
)
from ui.file_dialog import FileDialog
from ui.form import SearchList
from ui.team_sheet import POSITION_SHORT
from ui import skin
from ui.theme import (
    BG_PAGE, BG_PANEL, BORDER, DANGER_LITE, FG_PRIMARY, FG_SECONDARY, FG_TERTIARY, FONT_DISPLAY,
    GREEN, INFO, T_LABEL, WARN,
)

TAB_IMPORT, TAB_EXPORT = range(2)
STOCK = "__stock__"
NEW = "__new__"
AUTO = "__auto__"
DEFAULT_NAME = "R08REV"
CARD_W = 300
EXPORT_MEMORY = os.path.join(PREFS_DIR, "roster_export.json")


def load_export_memory(path=None):
    try:
        with open(path or EXPORT_MEMORY, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_export_memory(data, path=None):
    path = path or EXPORT_MEMORY
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1)
        os.replace(tmp, path)
    except OSError:
        pass


def _pos(p):
    return POSITION_SHORT.get(p, "") if p else ""


def default_season(ds):
    """The newest season most teams have (a season with a handful of teams
    is a draft of the next one)."""
    counts = {}
    for seasons in ds.teams.values():
        for s in seasons:
            counts[s] = counts.get(s, 0) + 1
    if not counts:
        return ""
    top = max(counts.values())
    return max(s for s, n in counts.items() if n * 2 >= top)


def roster_file_name(text):
    """What the game accepts as a save name: letters and digits, 8 at most."""
    name = re.sub(r"[^A-Za-z0-9_]", "", text or "")[:8]
    return name or DEFAULT_NAME


class TickList(SearchList):
    """A SearchList that keeps its ticks while the screen swaps the rows
    (team / show filters): `ticked` is the truth, the rows mirror it."""

    def __init__(self, placeholder):
        super().__init__(placeholder)
        self.ticked = set()
        self._quiet = False
        self.set_checkable(True)
        self.checked_changed.connect(self._sync)

    def fill(self, items, search_text=None):
        self._quiet = True
        try:
            self.set_items(items, search_text=search_text)
            shown = {it[0] for it in items}
            self.set_checked(self.ticked & shown)
        finally:
            self._quiet = False

    def _sync(self):
        if self._quiet:
            return
        shown = {it[0] for it in self._items}
        self.ticked = (self.ticked - shown) | set(self.checked_data())

    def clear_ticks(self):
        self.ticked = set()
        self.set_checked(())


class GameRosterScreen(Screen):
    def __init__(self, ds, on_back):
        super().__init__(on_back=on_back)
        self.ds = ds
        self._dialog = None
        self.imp = None                  # ImportPlan of the open roster
        self.imp_roster = None
        self.imp_source = None           # key of the roster dropdown
        self.imp_files = {}              # dropdown key -> path
        self.imp_team_of = {}            # roster id -> team names
        self.undo = None
        self.exp = None                  # ExportPlan
        self.exp_files = {}
        self._memory = None              # the last export's choices, until the plan takes them
        self._memory_read = False
        self._build()

    # ── layout ───────────────────────────────────────────────────────────
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(page_header("Game roster", on_back=self.leave))
        body = QWidget()
        body.setObjectName("rosterBody")
        body.setStyleSheet(f"QWidget#rosterBody {{ background: {BG_PAGE}; }}")
        bv = QVBoxLayout(body)
        bv.setContentsMargins(32, 10, 32, 8)
        bv.setSpacing(8)
        self.tabs = TabStrip(["IMPORT", "EXPORT"])
        self.tabs.changed.connect(self._on_tab)
        self.focus.register(self.tabs)
        bv.addWidget(self.tabs)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_import())
        self.stack.addWidget(self._build_export())
        bv.addWidget(self.stack, stretch=1)
        root.addWidget(body, stretch=1)

        foot = QWidget()
        foot.setObjectName("rosterFoot")
        foot.setAttribute(Qt.WA_StyledBackground, True)
        bar = skin.bar_css("top", f"background: {BG_PANEL}; border-top: 1px solid {BORDER};")
        foot.setStyleSheet(f"QWidget#rosterFoot {{ {bar} }}")
        foot.setFixedHeight(56)
        fh = QHBoxLayout(foot)
        fh.setContentsMargins(0, 0, 20, 0)
        fh.setSpacing(8)
        self.hints = HintBar(framed=False)
        fh.addWidget(self.hints, stretch=2)
        self.status = display_label("", T_LABEL, QFont.DemiBold, track=0.4, color=FG_SECONDARY,
                                    upper=False)
        fh.addWidget(self.status, stretch=3)
        self.undo_btn = compact_button("UNDO")
        self.undo_btn.clicked.connect(self.undo_import)
        self.save_as_btn = compact_button("SAVE AS FILE…")
        self.save_as_btn.clicked.connect(self.save_as_file)
        self.primary = compact_button("", "primary")
        self.primary.setMinimumWidth(200)
        self.primary.clicked.connect(self._primary)
        for b in (self.undo_btn, self.save_as_btn, self.primary):
            fh.addWidget(b)
            self.focus.register(b)
        root.addWidget(foot)
        self._status_fade = QTimer(self)
        self._status_fade.setSingleShot(True)
        self._status_fade.timeout.connect(lambda: self.status.setText(""))

    def _bar(self):
        row = QHBoxLayout()
        row.setSpacing(8)
        return row

    def _button(self, text, slot, variant="neutral"):
        b = compact_button(text, variant)
        b.clicked.connect(slot)
        self.focus.register(b)
        return b

    def _field(self, field, width=None, slot=None):
        if width:
            field.setFixedWidth(width)
        field.label_width = 70
        if slot:
            field.edited.connect(slot)
        self.focus.register(field)
        return field

    def _card(self):
        card = SectionCard("")
        card.setFixedWidth(CARD_W)
        return card

    # ── IMPORT ───────────────────────────────────────────────────────────
    def _build_import(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        top = self._bar()
        self.i_roster = self._field(ChoiceField("Roster", allow_blank=True,
                                                blank_label="choose"), 280,
                                    lambda key: self.open_roster(key))
        self.i_roster.display = self._roster_label
        top.addWidget(self.i_roster)
        top.addWidget(self._button("OPEN FILE…", self.browse_import))
        self.i_season = self._field(ChoiceField("Season", allow_blank=False,
                                                display=season_label), 210, self._on_import_season)
        top.addWidget(self.i_season)
        top.addStretch(1)
        v.addLayout(top)

        filters = self._bar()
        self.i_team = self._field(ChoiceField("Team", allow_blank=True, blank_label="all",
                                              clearable=True), 240, lambda _v: self.fill_import())
        self.i_team.searchable = True
        filters.addWidget(self.i_team)
        self.i_show = self._field(ChoiceField(
            "Show", ["ticked", P.CREATE, P.UPDATE, P.REPLACE], allow_blank=True,
            blank_label="all", clearable=True,
            display=lambda v: {"ticked": "ticked", P.CREATE: "new players",
                               P.UPDATE: "updates", P.REPLACE: "replaces"}.get(v, v)),
            210, lambda _v: self.fill_import())
        filters.addWidget(self.i_show)
        filters.addWidget(self._button("ALL", lambda: self.i_list.check_shown()))
        filters.addWidget(self._button("NONE", lambda: self.i_list.clear_ticks()))
        filters.addStretch(1)
        self.i_count = Note("", color=FG_TERTIARY, size=T_LABEL)
        filters.addWidget(self.i_count)
        v.addLayout(filters)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.i_list = TickList("name, team, position")
        self.i_list.checked_changed.connect(self._on_import_ticks)
        self.i_list.highlighted.connect(self._show_import_row)
        self.focus.register(self.i_list)
        row.addWidget(self.i_list, stretch=1)
        self.i_card = self._card()
        self.i_info = Note("", color=FG_PRIMARY, size=T_LABEL)
        self.i_info.setTextFormat(Qt.RichText)
        self.i_card.add(self.i_info)
        btns = QHBoxLayout()
        self.i_new_btn = self._button("NEW PLAYER", lambda: self._set_import_target(None))
        self.i_pick_btn = self._button("CHOOSE PLAYER…", self.pick_import_target)
        btns.addWidget(self.i_new_btn)
        btns.addWidget(self.i_pick_btn)
        self.i_card.add_layout(btns)
        self.i_card.v.addStretch(1)
        row.addWidget(self.i_card)
        v.addLayout(row, stretch=1)
        return page

    def _roster_label(self, key):
        if key == STOCK:
            return "Original game"
        path = self.imp_files.get(key) or self.exp_files.get(key) or key
        return os.path.splitext(os.path.basename(path))[0]

    def _roster_options(self, extra=None):
        files = {STOCK: stock_roster_path()}
        for name, path in saved_rosters().items():
            files[path] = path
        if extra:
            files[extra] = extra
        return files

    @staticmethod
    def _extra(path):
        """A roster opened from elsewhere, kept in the dropdowns."""
        if not path or path == stock_roster_path() or path in saved_rosters().values():
            return None
        return path

    def refresh_import_sources(self, extra=None):
        self.imp_files = self._roster_options(extra)
        self.i_roster.set_options(list(self.imp_files))

    def browse_import(self):
        start = game_save_directory() or os.path.expanduser("~")
        path, _ = FileDialog.getOpenFileName(self, "Rugby 08 roster", start,
                                              "Rugby 08 roster (*.ros *.rdf);;All files (*)")
        if path:
            self.refresh_import_sources(extra=path)
            self.i_roster.set_value(path)
            self.open_roster(path)

    def open_roster(self, key):
        path = self.imp_files.get(key, key)
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            roster = read_roster(path)
            plan = P.ImportPlan(roster, self.ds, self.i_season.value() or default_season(self.ds))
        except (RosterError, OSError) as e:
            self.set_status(f"Could not read it: {e}", DANGER_LITE)
            return
        finally:
            QApplication.restoreOverrideCursor()
        plan.scope = "picked"
        plan.keep_identity = True
        plan.groups = {k for k, _l, _on in P.GROUPS} - {"squads"}
        self._dedupe(plan)
        self.imp, self.imp_roster, self.imp_source = plan, roster, key
        self.imp_team_of = {}
        for team in sorted(roster["teams"].values(), key=lambda t: (t["type"] != "international",
                                                                    t["team_id"])):
            for rid in team["squad"]:
                self.imp_team_of.setdefault(rid, []).append(team["name"])
        self.i_team.set_options(sorted({n for names in self.imp_team_of.values() for n in names}))
        self.i_team.set_value("")
        self.i_list.clear_ticks()
        self.fill_import()
        self.set_status(f"{len(roster['players'])} players", FG_SECONDARY)

    @staticmethod
    def _dedupe(plan):
        """One file player per mod player: the best-matched keeps it."""
        seen = {}
        for rid, c in plan.players.items():
            if c.decision != P.UPDATE:
                continue
            rank = 0 if c.confidence == "exact" else 1
            if c.pid in seen and seen[c.pid][0] <= rank:
                plan.set_target(rid, None)
                continue
            if c.pid in seen:
                plan.set_target(seen[c.pid][1], None)
            seen[c.pid] = (rank, rid)

    def _import_tag(self, c):
        if c.decision == P.UPDATE:
            return f"UPDATE {self._mod_name(c.pid)}", GREEN
        if c.decision == P.REPLACE:
            return f"REPLACE {self._mod_name(c.pid)}", WARN
        return "NEW", INFO

    def _mod_name(self, pid):
        return (self.ds.players.get(pid) or {}).get("display_name") or str(pid)

    def fill_import(self):
        if self.imp is None:
            self.i_list.fill([])
            self._update_import_count()
            return
        team, show = self.i_team.value(), self.i_show.value()
        items, search = [], []
        for rid, c in sorted(self.imp.players.items(),
                             key=lambda kv: N.parse_name(kv[1].rp["name"]).surname_key):
            teams = self.imp_team_of.get(rid, [])
            if team and team not in teams:
                continue
            if show == "ticked" and rid not in self.i_list.ticked:
                continue
            if show in (P.CREATE, P.UPDATE, P.REPLACE) and c.decision != show:
                continue
            tag, colour = self._import_tag(c)
            pos = _pos(c.rp["positions"][0])
            text = "   ".join(x for x in (c.rp["name"], pos, teams[0] if teams else "") if x)
            items.append((rid, text, tag, colour, False))
            search.append(" ".join(teams) + " " + (c.rp["positions"][0] or ""))
        self.i_list.fill(items, search)
        self._update_import_count()
        self._show_import_row(self.i_list.highlighted_data())

    def _on_import_ticks(self):
        if self.i_list._quiet or self.imp is None:
            return
        # a mod player can take only one file player: a newly ticked row
        # whose target another ticked row already uses becomes a new player
        used = {}
        for rid in self.i_list.ticked:
            target = self.imp.players[rid].target()
            if target is None:
                continue
            if target in used:
                self.imp.set_target(rid, None)
                self._refresh_import_row(rid)
            else:
                used[target] = rid
        self._update_import_count()

    def _refresh_import_row(self, rid):
        self.fill_import()

    def _update_import_count(self):
        n = len(self.i_list.ticked)
        self.i_count.setText(f"{n} ticked" if n else "")
        if self.tabs.index() == TAB_IMPORT:
            self._update_footer()

    def _on_import_season(self, season):
        if self.imp is not None:
            self.imp.season = season

    def _show_import_row(self, rid):
        c = self.imp.players.get(rid) if self.imp is not None and rid is not None else None
        self.i_new_btn.setEnabled(c is not None)
        self.i_pick_btn.setEnabled(c is not None)
        if c is None:
            self.i_card.title_lbl.setText("")
            self.i_info.setText("")
            return
        self.i_card.title_lbl.setText(c.rp["name"].upper())
        rp, off = c.rp, self.imp.birth_offset
        file_col = {
            "Team": ", ".join(self.imp_team_of.get(rid, [])[:2]) or "—",
            "Position": " / ".join(_pos(p) for p in rp["positions"] if p) or "—",
            "Born": str(rp["birth"][0] + off),
            "Nation": ", ".join(rp["nationalities"]) or "—",
            "Height": f"{rp['height_cm']} cm",
            "Weight": f"{rp['weight_kg']} kg",
        }
        mod_col = {}
        rec = self.ds.players.get(c.target()) if c.target() else None
        if rec:
            b = P.latest_block(rec)
            mod_col = {
                "Team": next((m[1] for m in self.ds.memberships(c.target())), "—"),
                "Position": " / ".join(_pos(b.get(k)) for k in ("position1", "position2")
                                       if b.get(k)) or "—",
                "Born": (rec.get("birthdate") or "—")[:4],
                "Nation": b.get("nationality") or "—",
                "Height": f"{b.get('height') or '—'} cm",
                "Weight": f"{b.get('weight') or '—'} kg",
            }
        tag, colour = self._import_tag(c)
        head = (f"<tr><td></td><td style='color:{FG_TERTIARY}'>FILE</td>"
                + (f"<td style='color:{FG_TERTIARY};padding-left:14px'>MOD</td>" if rec else "")
                + "</tr>")
        rows = "".join(
            f"<tr><td style='color:{FG_TERTIARY};padding-right:12px'>{k}</td><td>{v}</td>"
            + (f"<td style='padding-left:14px;color:{FG_SECONDARY}'>{mod_col.get(k, '')}</td>"
               if rec else "") + "</tr>"
            for k, v in file_col.items())
        self.i_info.setText(f"<p style='color:{colour}'><b>{tag}</b></p>"
                            f"<table cellspacing='3'>{head}{rows}</table>")

    def _set_import_target(self, pid, rid=None):
        rid = rid if rid is not None else self.i_list.highlighted_data()
        if self.imp is None or rid is None:
            return
        if pid is not None:
            for other in list(self.i_list.ticked):
                if other != rid and self.imp.players[other].target() == pid:
                    self.imp.set_target(other, None)       # the player moves to this row
        self.imp.set_target(rid, pid)
        if rid not in self.i_list.ticked:
            self.i_list.ticked.add(rid)
        self.fill_import()
        self.i_list.select_data(rid)

    def pick_import_target(self):
        rid = self.i_list.highlighted_data()
        c = self.imp.players.get(rid) if self.imp is not None and rid is not None else None
        if c is None:
            return
        taken = {self.imp.players[o].target() for o in self.i_list.ticked if o != rid}
        first = [p for p in c.candidates if p in self.ds.players]
        rows = [(NEW, "New player", "", "")]
        for pid in first + sorted((p for p in self.ds.players if p not in first),
                                  key=lambda p: N.fold(self._mod_name(p))):
            rec = self.ds.players[pid]
            b = P.latest_block(rec)
            rows.append((pid, rec.get("display_name") or pid, _pos(b.get("position1")),
                         (rec.get("birthdate") or "")[:4]))
        popup = PopupList(self, width=440, height=460, own_keys=True)
        popup.set_title(f"{c.rp['name']} becomes")

        def fill(text=""):
            popup.clear_rows()
            needle = N.fold(text)
            shown = 0
            for data, name, pos, born in rows:
                if needle and data != NEW and needle not in N.fold(name):
                    continue
                if shown >= 300:
                    break
                tag = "taken" if data in taken else ("match" if data in first else pos)
                popup.add_row(name, data, tag=tag, disabled=data in taken,
                              tag_color=GREEN if data in first else None,
                              subtitle=" · ".join(x for x in (pos, born) if x) if data != NEW else "")
                shown += 1
            popup.set_highlight(0)
        popup.add_search_box("Search players…").textChanged.connect(fill)
        fill()
        popup.size_to(10)
        popup.picked.connect(lambda pid: pid and self._set_import_target(
            None if pid == NEW else pid, rid))
        popup.open_at(self.i_pick_btn, self)

    def do_import(self):
        if self.imp is None or not self.i_list.ticked:
            return
        order = [rid for rid in self.imp.players if rid in self.i_list.ticked]
        self.imp.picked = order
        self.imp.season = self.i_season.value() or self.imp.season
        try:
            result = P.apply_import(self.imp)
        except EditsOffError:
            self.ask_edits_on(self.do_import)
            return
        except (SaveError, OSError, ValueError) as e:
            self.set_status(f"Import failed: {e}", DANGER_LITE)
            return
        for pid in result["players_created"] + result["players_updated"]:
            self.ds.events.player_changed.emit(pid)
        for tid in result["teams_updated"]:
            self.ds.events.team_changed.emit(tid)
        self.undo = result["undo"]
        n = len(order)
        self.set_status(f"Imported {n} player{'s' if n != 1 else ''}", GREEN)
        self.open_roster(self.imp_source)        # the new players now match themselves
        self.set_status(f"Imported {n} player{'s' if n != 1 else ''}", GREEN)
        self._update_footer()

    def undo_import(self):
        if not self.undo:
            return
        try:
            P.undo_import(self.ds, self.undo)
        except (SaveError, OSError) as e:
            self.set_status(f"Undo failed: {e}", DANGER_LITE)
            return
        self.undo = None
        if self.imp_source:
            self.open_roster(self.imp_source)
        self.set_status("Import undone", FG_SECONDARY)
        self._update_footer()

    # ── EXPORT ───────────────────────────────────────────────────────────
    def _build_export(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        top = self._bar()
        self.e_season = self._field(ChoiceField("Season", allow_blank=False,
                                                display=season_label), 210,
                                    lambda _v: self.new_export_plan())
        top.addWidget(self.e_season)
        self.e_base = self._field(ChoiceField("Into", allow_blank=False), 280,
                                  lambda _v: self.new_export_plan())
        self.e_base.display = self._roster_label
        top.addWidget(self.e_base)
        top.addWidget(self._button("OPEN FILE…", self.browse_base))
        top.addStretch(1)
        self.e_name = TextField("Name", max_bytes=8)
        self.e_name.setFixedWidth(200)
        self.e_name.label_width = 60
        self.e_name.set_value(DEFAULT_NAME)
        self.focus.register(self.e_name)
        top.addWidget(self.e_name)
        v.addLayout(top)

        filters = self._bar()
        self.e_team = self._field(ChoiceField("Team", allow_blank=True, blank_label="all",
                                              clearable=True), 240, lambda _v: self.fill_export())
        self.e_team.searchable = True
        filters.addWidget(self.e_team)
        self.e_nation = self._field(ChoiceField("Nation", allow_blank=True, blank_label="all",
                                                clearable=True), 210, lambda _v: self.fill_export())
        self.e_nation.searchable = True
        filters.addWidget(self.e_nation)
        filters.addWidget(self._button("ALL", lambda: self.e_list.check_shown()))
        filters.addWidget(self._button("NONE", lambda: self.e_list.clear_ticks()))
        filters.addStretch(1)
        self.e_count = Note("", color=FG_TERTIARY, size=T_LABEL)
        filters.addWidget(self.e_count)
        v.addLayout(filters)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.e_list = TickList("name, team, position")
        self.e_list.checked_changed.connect(self._on_export_ticks)
        self.e_list.highlighted.connect(self._show_export_row)
        self.focus.register(self.e_list)
        row.addWidget(self.e_list, stretch=1)
        self.e_card = self._card()
        self.e_info = Note("", color=FG_PRIMARY, size=T_LABEL)
        self.e_info.setTextFormat(Qt.RichText)
        self.e_card.add(self.e_info)
        btns = QHBoxLayout()
        self.e_auto_btn = self._button("AUTO", lambda: self._pin(None))
        self.e_pick_btn = self._button("CHOOSE SLOT…", self.pick_export_slot)
        btns.addWidget(self.e_auto_btn)
        btns.addWidget(self.e_pick_btn)
        self.e_card.add_layout(btns)
        self.e_card.v.addStretch(1)
        row.addWidget(self.e_card)
        v.addLayout(row, stretch=1)
        return page

    def refresh_export_sources(self, extra=None):
        self.exp_files = self._roster_options(extra)
        self.e_base.set_options(list(self.exp_files))

    def browse_base(self):
        start = game_save_directory() or os.path.expanduser("~")
        path, _ = FileDialog.getOpenFileName(self, "Rugby 08 roster", start,
                                              "Rugby 08 roster (*.ros *.rdf);;All files (*)")
        if path:
            self.refresh_export_sources(extra=path)
            self.e_base.set_value(path)
            self.new_export_plan()

    def new_export_plan(self):
        season = self.e_season.value()
        key = self.e_base.value() or STOCK
        if not season:
            return
        ticked = list(self.e_list.ticked)
        pinned = {}
        if self.exp is not None and self.exp.base_path == self.exp_files.get(key):
            pinned = dict(self.exp.pinned)
        memory, self._memory = self._memory, None
        if memory and memory.get("season") == season:
            ticked = [p for p in memory.get("players", []) if p in self.ds.players]
            self.e_list.ticked = set(ticked)
            into = memory.get("into")
            if (stock_roster_path() if into == STOCK else into) == self.exp_files.get(key, key):
                pinned = {str(p): int(i) for p, i in (memory.get("pins") or {}).items()
                          if str(p) in ticked and isinstance(i, int) and 0 <= i < C.PLAYER_SLOTS}
        try:
            self.exp = ExportPlan(self.ds, season, self.exp_files.get(key, key),
                                  mod_dir=config.mod_data_directory)
        except (RosterError, OSError) as e:
            self.exp = None
            self.set_status(f"Could not read it: {e}", DANGER_LITE)
            self.fill_export()
            return
        self.exp.pinned = pinned
        self.exp.set_ticked(ticked)
        teams = {}
        for pid, tids in self.exp._mod_teams.items():
            for tid in tids:
                teams[tid] = self.ds.teams[tid][season].get("name", tid)
        self._exp_team_names = teams
        self.e_team.set_options(sorted(set(teams.values()), key=str.lower))
        nations = set()
        for pid, rec in self.ds.players.items():
            block = (rec.get("stats") or {}).get(season)
            if block and block.get("nationality"):
                nations.add(block["nationality"])
        self.e_nation.set_options(sorted(nations))
        if memory:
            if memory.get("team") in self.e_team.options:
                self.e_team.set_value(memory["team"])
            if memory.get("nation") in nations:
                self.e_nation.set_value(memory["nation"])
        self.fill_export()

    def _export_rows(self):
        season = self.exp.season
        for pid, rec in self.ds.players.items():
            block = (rec.get("stats") or {}).get(season)
            if block is not None:
                yield pid, rec, block

    def fill_export(self):
        if self.exp is None:
            self.e_list.fill([])
            self._update_export_count()
            return
        team, nation = self.e_team.value(), self.e_nation.value()
        rows = []
        for pid, rec, block in self._export_rows():
            teams = [self._exp_team_names.get(t, t) for t in self.exp._mod_teams.get(pid, [])]
            if team and team not in teams:
                continue
            if nation and block.get("nationality") != nation:
                continue
            name = rec.get("display_name") or pid
            text = "   ".join(x for x in (name, _pos(block.get("position1")),
                                          teams[0] if teams else "") if x)
            tag, colour = self._export_tag(pid)
            rows.append((N.fold(rec.get("last_name") or name), (pid, text, tag, colour, False),
                         " ".join(teams) + " " + (block.get("nationality") or "")))
        rows.sort(key=lambda r: r[0])
        self.e_list.fill([r[1] for r in rows], [r[2] for r in rows])
        self._update_export_count()
        self._show_export_row(self.e_list.highlighted_data())

    def _export_tag(self, pid):
        if self.exp is None or pid not in self.exp.dest:
            return "", None
        kind, text = self.exp.describe(pid)
        return text, {"same": GREEN, "replace": WARN, "empty": INFO, "none": DANGER_LITE}[kind]

    def _on_export_ticks(self):
        if self.e_list._quiet or self.exp is None:
            return
        self.exp.set_ticked([p for p in self.ds.players if p in self.e_list.ticked])
        self._retag_export()

    def _retag_export(self):
        """Tags follow the slots without rebuilding the list order."""
        items = []
        for data, text, _tag, _col, sub in self.e_list._items:
            tag, colour = self._export_tag(data)
            items.append((data, text, tag, colour, sub))
        keep = self.e_list.highlighted_data()
        search = [k[len(it[1]) + 1:] for it, k in zip(self.e_list._items, self.e_list._search_keys)]
        self.e_list._quiet = True
        try:
            self.e_list.set_items(items, keep_data=keep, search_text=search)
            self.e_list.set_checked(self.e_list.ticked & {it[0] for it in items})
        finally:
            self.e_list._quiet = False
        self._update_export_count()
        self._show_export_row(self.e_list.highlighted_data())

    def _update_export_count(self):
        if self.exp is None:
            self.e_count.setText("")
        else:
            n, out = len(self.exp.ticked), len(self.exp.left_out())
            teams = len(self.exp.teams_written()) if n else 0
            self.e_count.setText(f"{n} / {C.PLAYER_SLOTS}"
                                 + (f" · {teams} team{'s' if teams != 1 else ''}" if teams else "")
                                 + (f" · {out} don't fit" if out else ""))
            self.e_count.setStyleSheet(f"color: {DANGER_LITE if out else FG_TERTIARY};"
                                       f" background: transparent;")
        if self.tabs.index() == TAB_EXPORT:
            self._update_footer()

    def _show_export_row(self, pid):
        rec = self.ds.players.get(pid) if pid is not None else None
        ticked = self.exp is not None and pid in (self.exp.dest or {})
        self.e_auto_btn.setEnabled(bool(ticked and pid in self.exp.pinned))
        self.e_pick_btn.setEnabled(rec is not None and self.exp is not None)
        if rec is None:
            self.e_card.title_lbl.setText("")
            self.e_info.setText("")
            return
        self.e_card.title_lbl.setText((rec.get("display_name") or pid).upper())
        lines = []
        if ticked:
            tag, colour = self._export_tag(pid)
            lines.append(f"<p style='color:{colour}'><b>{tag}</b></p>")
            i = self.exp.dest.get(pid)
            if i is not None and not self.exp.slots[i].empty:
                slot = self.exp.slots[i]
                teams = ", ".join(self.exp.teams[t]["name"] for t in slot.teams[:3]) or "—"
                lines.append(f"<p style='color:{FG_SECONDARY}'>{slot.name} · "
                             f"{_pos(slot.position)} · {teams}</p>")
        self.e_info.setText("".join(lines))

    def _pin(self, index, pid=None):
        pid = pid if pid is not None else self.e_list.highlighted_data()
        if self.exp is None or pid is None:
            return
        if pid not in self.e_list.ticked:
            self.e_list.ticked.add(pid)
            self.exp.set_ticked([p for p in self.ds.players if p in self.e_list.ticked])
        self.exp.pin(pid, index)
        self._retag_export()

    def pick_export_slot(self):
        pid = self.e_list.highlighted_data()
        if self.exp is None or pid is None:
            return
        plan = self.exp
        taken = {i: p for p, i in plan.dest.items() if i is not None and p != pid}
        same = plan.same_person(pid)
        game_teams = plan._game_teams(pid)
        mates = []
        for g in game_teams:
            for rid in plan.teams[g]["squad"]:
                slot = plan.by_id.get(rid)
                if slot and slot.index not in mates:
                    mates.append(slot.index)
        empty = next((s.index for s in plan.slots if s.empty and s.index not in taken), None)
        order = ([same] if same is not None else []) + mates
        order += [s.index for s in sorted((s for s in plan.slots if s.rp),
                                          key=lambda s: N.fold(s.name)) if s.index not in order]
        popup = PopupList(self, width=460, height=460, own_keys=True)
        popup.set_title(f"where does {self._mod_name(pid)} go")

        def fill(text=""):
            popup.clear_rows()
            needle = N.fold(text)
            if empty is not None and not needle:
                popup.add_row("Empty slot", empty, tag="new", tag_color=INFO)
            shown = 0
            for i in order:
                slot = plan.slots[i]
                if needle and needle not in N.fold(slot.name):
                    continue
                if shown >= 300:
                    break
                teams = ", ".join(plan.teams[t]["name"] for t in slot.teams[:2])
                tag = ("same" if i == same else "taken" if i in taken else _pos(slot.position))
                popup.add_row(slot.name, i, tag=tag, disabled=i in taken,
                              tag_color=GREEN if i == same else None, subtitle=teams)
                shown += 1
            popup.set_highlight(0)
        popup.add_search_box("Search the roster…").textChanged.connect(fill)
        fill()
        popup.size_to(10)
        popup.picked.connect(lambda i: i is not None and self._pin(i, pid))
        popup.open_at(self.e_pick_btn, self)

    def remember_export(self):
        """Keep the export's choices for next time (load_export_memory)."""
        if self.exp is None:
            return
        save_export_memory({
            "season": self.exp.season,
            "into": STOCK if self.exp.base_path == stock_roster_path() else self.exp.base_path,
            "name": roster_file_name(self.e_name.value()),
            "players": list(self.exp.ticked),
            "pins": {p: i for p, i in self.exp.pinned.items() if i is not None},
            "team": self.e_team.value() or "",
            "nation": self.e_nation.value() or "",
        })

    def _restore_export(self):
        """The last export's season, base roster and name, once per run; its
        ticks and slots follow when the plan is made (new_export_plan)."""
        if self._memory_read:
            return
        self._memory_read = True
        memory = load_export_memory()
        if not memory:
            return
        if memory.get("season") in self.e_season.options:
            self.e_season.set_value(memory["season"])
        if memory.get("name"):
            self.e_name.set_value(roster_file_name(memory["name"]))
        into = memory.get("into")
        if into == STOCK:
            self.e_base.set_value(STOCK)
        elif into and os.path.isfile(into):
            self.refresh_export_sources(self._extra(into))
            self.e_base.set_value(into)
        else:
            memory.pop("pins", None)
        self._memory = memory

    def _export_image(self):
        if self.exp is None or not self.exp.ticked:
            return None
        if self.exp.left_out():
            self.set_status("Some players don't fit: untick some or choose their slot", WARN)
            return None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            rdf, report = self.exp.build()
        finally:
            QApplication.restoreOverrideCursor()
        self._export_teams = report.get("teams", [])
        return rdf

    def _teams_text(self):
        n = len(getattr(self, "_export_teams", []))
        return f" · {n} team{'s' if n != 1 else ''}" if n else ""

    def save_to_game(self):
        folder = game_save_directory(create=True)
        if not folder:
            self.save_as_file()
            return
        name = roster_file_name(self.e_name.value())
        self.e_name.set_value(name)
        path = os.path.join(folder, f"{name}.ros", f"{name}.ros")

        def write():
            rdf = self._export_image()
            if rdf is None:
                return
            try:
                C.write(path, rdf)
            except (OSError, RosterError) as e:
                self.set_status(f"Save failed: {e}", DANGER_LITE)
                return
            self.remember_export()
            self.set_status(f"Saved {name}{self._teams_text()} · in Rugby 08: My Rugby › Load/Save › Load",
                            GREEN)
            self.refresh_import_sources(self._extra(self.imp_files.get(self.imp_source)))
            self.refresh_export_sources(self._extra(self.exp.base_path if self.exp else None))

        if os.path.exists(path):
            self.confirm(f"Replace {name}?", "", "REPLACE", write)
        else:
            write()

    def save_as_file(self):
        rdf = self._export_image()
        if rdf is None:
            return
        name = roster_file_name(self.e_name.value())
        start = os.path.join(game_save_directory() or os.path.expanduser("~"), f"{name}.ros")
        path, chosen = FileDialog.getSaveFileName(
            self, "Save roster", start, "Rugby 08 roster (*.ros);;Raw roster (*.rdf)")
        if not path:
            return
        if not path.lower().endswith((".ros", ".rdf")):
            path += ".rdf" if "rdf" in chosen else ".ros"
        try:
            C.write(path, rdf)
        except (OSError, RosterError) as e:
            self.set_status(f"Save failed: {e}", DANGER_LITE)
            return
        self.remember_export()
        self.set_status(f"Saved {os.path.basename(path)}{self._teams_text()}", GREEN)

    # ── shared ───────────────────────────────────────────────────────────
    def _primary(self):
        if self.tabs.index() == TAB_IMPORT:
            self.do_import()
        else:
            self.save_to_game()

    def _update_footer(self):
        importing = self.tabs.index() == TAB_IMPORT
        self.undo_btn.setVisible(importing and bool(self.undo))
        self.save_as_btn.setVisible(not importing)
        if importing:
            n = len(self.i_list.ticked)
            self.primary.setText(f"IMPORT {n} PLAYER{'S' if n != 1 else ''}" if n else "IMPORT")
            self.primary.setEnabled(bool(n) and self.imp is not None)
        else:
            ok = self.exp is not None and bool(self.exp.ticked) and not self.exp.left_out()
            self.primary.setText("SAVE TO GAME")
            self.primary.setVisible(game_save_directory(create=False) is not None
                                    or self._can_make_save_dir())
            self.primary.setEnabled(ok)
            self.save_as_btn.setEnabled(ok)
        self.hints.set_hints([("A", "tick"), ("X", "filter"), ("RB", "other tab"), ("RT", "next"), ("B", "back")])

    @staticmethod
    def _can_make_save_dir():
        from shared.app_paths import _documents_directories
        return any(os.path.isdir(d) for d in _documents_directories())

    def _on_tab(self, index):
        self.stack.setCurrentIndex(index)
        if index == TAB_EXPORT and self.exp is None:
            self.new_export_plan()
        self._update_footer()

    def set_status(self, text, color=FG_SECONDARY):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {color}; background: transparent;"
                                  f" font-family: '{FONT_DISPLAY}'; font-size: {T_LABEL}pt;"
                                  f" font-weight: 600;")
        self._status_fade.start(8000)

    def confirm(self, title, text, action, then):
        def choice(role):
            self._dialog = None
            if role == "go":
                then()
        self._dialog = ConfirmDialog(self, title, text,
                                     [("CANCEL", "neutral", "cancel"), (action, "primary", "go")],
                                     choice)

    def ask_edits_on(self, retry):
        def choice(role):
            self._dialog = None
            if role == "on":
                self.ds.set_edits_enabled(True)
                retry()
        self._dialog = ConfirmDialog(
            self, "Your edits are turned off", "Importing turns them back on.",
            [("CANCEL", "neutral", "cancel"), ("TURN ON AND IMPORT", "primary", "on")], choice)

    def on_show(self):
        super().on_show()
        seasons = sorted(self.ds.seasons(), reverse=True)
        default = default_season(self.ds)
        for field in (self.i_season, self.e_season):
            field.set_options(seasons)
            if not field.value():
                field.set_value(default)
        self.refresh_import_sources(self._extra(self.imp_files.get(self.imp_source)))
        self.refresh_export_sources(self._extra(self.exp.base_path if self.exp else None))
        self._restore_export()
        if not self.e_base.value():
            self.e_base.set_value(STOCK)
        if self.imp is None:
            self.i_roster.set_value("")
        self._on_tab(self.tabs.index())
        if QApplication.focusWidget() in (None, self):
            self.tabs.setFocus()

    def leave(self):
        self.remember_export()
        if self.on_back_cb:
            self.on_back_cb()

    def keyPressEvent(self, event):
        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit) or PopupList.any_open() or self._dialog is not None:
            super(Screen, self).keyPressEvent(event)
            return
        action = KEYMAP.get(event.key())
        if action in (Action.TAB_NEXT, Action.TAB_PREV):
            self.tabs.set_index(1 - self.tabs.index())
            event.accept()
            return
        if action == Action.BACK and not isinstance(focused, TextField):
            self.leave()
            event.accept()
            return
        super().keyPressEvent(event)
