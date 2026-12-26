"""
screens/player_tabs.py — the three tabs of the player editor
==============================================================
Profile (identity + positions + physical), Ratings (24 ratings in six
groups with season-on-season deltas), Appearance (cosmetics + preview).
Identity keys live at the record's top level; everything else belongs to
the season picked in the header. Each season-specific card has an ALL
SEASONS box (on by default): while it is ticked, the card's edits are
written to every season of the record, not only the one shown.
"""
import copy
import os
import re
from datetime import datetime

from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QSizePolicy
from PyQt5.QtGui import QPainter, QColor, QPen, QFont
from PyQt5.QtCore import Qt, QRectF, QTimer, pyqtSignal

from backend import game_specific_variables as gsv
from backend.mod_utils import stock_portrait_path
from app import appearance as A
from app import team_ops as T
from app import player_ops as P
from app import star_classes
from shared.user_prefs import user_prefs
from app.game_data import (
    SQUAD_SIZE,
    POSITIONS, POSITION_ALIASES, SKIN_TONES, TAPES, FEET, SOCKS, BOOT_STYLES,
    SHIRT_POSITIONS, DEFAULT_HEIGHT, DEFAULT_WEIGHT, SaveError, EditsOffError,
)
from app.ratings import GROUPS, LABELS, group_avg, position_overall, previous_season
from app.season import season_label
from app import plugin_lookup
from ui.broadcast import tracked_font, display_label, eyebrow_label
from ui.editor_kit import (
    FieldGrid, SectionCard, TextField, NumberField, RatingField, ChoiceField, SegmentField,
    Note, Thumb, compact_button, browse_assets, load_pixmap, Badge, ToggleGrid,
    LayerStackField, ScopeCheck, LOAD_FILES, LOAD_FOLDER, LOAD_ROWS, load_from_disk,
)
from ui.dropdown import PopupList
from ui.face_picker import FacePicker
from app.tattoos import store as tattoo_store, render as tattoo_render
from ui.team_sheet import SHEET_ROWS, POSITION_NAMES, POSITION_SHORT

LOAD_LABELS = dict(LOAD_ROWS)
#: the dropdown entries that aren't a value
SPECIAL = {"__file__": "Browse file…", **LOAD_LABELS}
from ui.face_thumbs import face_thumbnail
from ui.theme import (
    BG_BASE, BG_RAISED, BORDER, ACCENT, WARN, GREEN, INFO, DANGER_LITE, HOME_TINT,
    FG_PRIMARY, FG_SECONDARY, FG_TERTIARY, FG_MUTED, FONT_DISPLAY,
    T_SMALL, T_LABEL, T_VALUE, T_TITLE,
)
from shared.config import config

TAB_PROFILE, TAB_RATINGS, TAB_APPEARANCE, TAB_SKILLS, TAB_TEAMS = range(5)


from shared.log import get_logger

log = get_logger(__name__)


def position_name(p):
    return POSITION_NAMES.get(p, p.replace("_", " "))


def normalise_birthdate(text):
    t = (text or "").strip()
    digits = "".join(c for c in t if c.isdigit())
    if len(digits) == 8 and not any(c in t for c in "/-."):
        return f"{digits[:4]}/{digits[4:6]}/{digits[6:]}"
    return t.replace("-", "/").replace(".", "/")



#: card name -> whether its ALL SEASONS box is ticked; kept for the whole
#: run so the choice survives switching players
_ALL_SEASONS = {}


def _variant_label(ds, tid, season, variant):
    from app import variants as V
    return V.variant_label(ds.teams.get(tid, {}).get(season, {}), variant)

class PlayerTab:
    def __init__(self, screen, index):
        self.screen = screen
        self.index = index
        self.page = screen.shell.page(index)
        self.body = self.page.layout_
        self._scopes = {}       # stat key -> the ScopeCheck of its card

    def record(self):
        return self.screen.session.working if self.screen.session else {}

    def stats(self):
        return self.screen.stats()

    def edit_identity(self, label, key, value):
        self.screen.edit(label, lambda r: r.__setitem__(key, value),
                         coalesce_key=key, view_hint={"tab": self.index, "field": key})

    def add_scope(self, card, name, keys, below=False):
        """Put an ALL SEASONS box in `card`'s title row (or right under it,
        `below`, for a narrow card); it decides which seasons an edit of any
        of `keys` goes to."""
        box = ScopeCheck(checked=_ALL_SEASONS.get(name, True))
        box.key = f"scope.{name}"
        box.toggled.connect(lambda on: _ALL_SEASONS.__setitem__(name, on))
        self.screen.focus.register(box)
        if below:
            card.v.insertWidget(1, box)
        else:
            card.head.addWidget(box)
        for key in keys:
            self._scopes[key] = box
        return box

    def target_seasons(self, key):
        """The seasons an edit of `key` is written to."""
        box = self._scopes.get(key)
        stats = self.record().get("stats") or {}
        if box is not None and box.checked and len(stats) > 1:
            return sorted(stats)
        return [self.screen.season]

    def edit_seasons(self, label, key, fn, coalesce=True):
        """Apply fn(season_stats) to every season `key` targets."""
        season = self.screen.season
        seasons = self.target_seasons(key)
        many = len(seasons) > 1

        def apply(r):
            for s in seasons:
                fn(r.setdefault("stats", {}).setdefault(s, {}))
        self.screen.edit(label + (" (all seasons)" if many else ""), apply,
                         coalesce_key=f"{'*' if many else season}.{key}" if coalesce else None,
                         view_hint={"season": season, "tab": self.index, "field": key})

    def edit_stat(self, label, key, value, coalesce=True):
        self.edit_seasons(label, key, lambda st: st.__setitem__(
            key, list(value) if isinstance(value, list) else value), coalesce)

    def register(self, key, widget):
        return self.screen.register_field(key, widget, self.index)

    def hints(self, focused):
        return []


# ═════════════════════════════════════════════════════════════════════════
class PitchFit(QWidget):
    """The 15 starting shirts in team-sheet layout, lit where the player's
    positions fit."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(170, 150)
        self.fits = {}      # shirt -> rank (0 primary, 1, 2)

    def set_fits(self, fits):
        self.fits = fits
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#0f1a14"))
        p.setPen(QPen(QColor("#1f3a2a"), 1))
        p.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        rows = len(SHEET_ROWS)
        for r, shirts in enumerate(SHEET_ROWS):
            y = 16 + r * (self.height() - 30) / (rows - 1)
            for c, n in enumerate(shirts):
                x = self.width() * (c + 1) / (len(shirts) + 1)
                rank = self.fits.get(n)
                colour = {0: ACCENT, 1: "#c9a13a", 2: "#8d7a3e"}.get(rank, BG_RAISED)
                p.setBrush(QColor(colour))
                p.setPen(QPen(QColor(BORDER), 1))
                p.drawEllipse(QRectF(x - 9, y - 9, 18, 18))
                p.setPen(QColor(BG_BASE if rank is not None else FG_TERTIARY))
                p.setFont(tracked_font(FONT_DISPLAY, 8, QFont.Bold, 0))
                p.drawText(QRectF(x - 9, y - 9, 18, 18), Qt.AlignCenter, str(n))


class ProfileTab(PlayerTab):
    def __init__(self, screen, index):
        super().__init__(screen, index)
        row = QHBoxLayout()
        row.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(12)
        right = QVBoxLayout()
        right.setSpacing(12)

        # Identity (display name, birthdate, ...) lives in the always-on
        # identity pane above now — see player_editor.py's
        # _build_identity_pane — since it's the same in every season, not a
        # property of whichever one happens to be selected here.

        phys = SectionCard("physical")
        g = FieldGrid(columns=1)
        self.height_f = self.register("height", NumberField("Height (cm)", 100, 230,
                                                            default=DEFAULT_HEIGHT))
        self.height_f.edited.connect(lambda v: self.edit_stat("height", "height", v))
        g.add(self.height_f)
        self.weight_f = self.register("weight", NumberField("Weight (kg)", 40, 160,
                                                            default=DEFAULT_WEIGHT))
        self.weight_f.edited.connect(lambda v: self.edit_stat("weight", "weight", v))
        g.add(self.weight_f)
        self.foot = self.register("foot", SegmentField("Stronger foot", FEET,
                                                        display=lambda v: v.replace("_footed", "")))
        self.foot.edited.connect(lambda v: self.edit_stat("foot", "foot", v, coalesce=False))
        g.add(self.foot)
        self.nationality = self.register("nationality", TextField("Nationality"))
        self.nationality.edited.connect(lambda v: self.edit_stat("nationality", "nationality", v))
        g.add(self.nationality)
        phys.add(g)
        self.add_scope(phys, "physical", ("height", "weight", "foot", "nationality"))
        left.addWidget(phys)

        pos = SectionCard("positions")
        prow = QHBoxLayout()
        prow.setSpacing(14)
        pg = FieldGrid(columns=1)
        self.positions = {}
        for key, label in (("position1", "Primary"), ("position2", "Second"), ("position3", "Third")):
            f = self.register(key, ChoiceField(label, POSITIONS, display=position_name,
                                               allow_blank=(key != "position1"),
                                               blank_label="none", clearable=True))
            f.popup_title = f"{label.lower()} position"
            f.tag_for = lambda v: (POSITION_SHORT.get(v, ""), FG_TERTIARY)
            f.edited.connect(lambda v, k=key: self.edit_stat(k.replace("position", "position "),
                                                              k, v, coalesce=False))
            pg.add(f)
            self.positions[key] = f
        pcol = QVBoxLayout()
        pcol.addWidget(pg)
        self.fit_note = Note("", color=FG_SECONDARY, size=T_LABEL)
        pcol.addWidget(self.fit_note)
        self.fix_btn = compact_button("FIX GENERIC POSITION")
        self.fix_btn.clicked.connect(self._fix_positions)
        screen.focus.register(self.fix_btn)
        pcol.addWidget(self.fix_btn)
        pcol.addStretch(1)
        prow.addLayout(pcol, stretch=1)
        self.pitch = PitchFit()
        prow.addWidget(self.pitch, alignment=Qt.AlignTop)
        pos.add_layout(prow)
        self.add_scope(pos, "positions", tuple(self.positions))
        right.addWidget(pos)

        left.addStretch(1)

        danger = SectionCard("player record")
        self.file_note = Note("", color=FG_TERTIARY)
        danger.add(self.file_note)
        self.delete_btn = compact_button("DELETE PLAYER…", "danger")
        self.delete_btn.clicked.connect(screen.delete_record)
        screen.focus.register(self.delete_btn)
        danger.add(self.delete_btn)
        right.addWidget(danger)
        right.addStretch(1)

        row.addLayout(left, stretch=5)
        row.addLayout(right, stretch=4)
        self.body.addLayout(row)

    @staticmethod
    def _position_fixes(stats):
        return {k: POSITION_ALIASES[stats.get(k)] for k in ("position1", "position2", "position3")
                if stats.get(k) and stats.get(k) not in POSITIONS and stats.get(k) in POSITION_ALIASES}

    def _fix_positions(self):
        fixes = self._position_fixes(self.stats())
        if not fixes:
            return
        self.edit_seasons("fix positions", "position1",
                          lambda st: st.update(self._position_fixes(st)), coalesce=False)
        self.screen.shell.footer.set_status(
            "Rewrote " + ", ".join(f"{k.replace('position', 'position ')} → {position_name(v)}"
                                   for k, v in fixes.items()), GREEN)

    def refresh(self):
        record = self.record()
        stats = self.stats()
        season = self.screen.season
        self.height_f.set_value(stats.get("height", ""))
        self.weight_f.set_value(stats.get("weight", ""))
        self.foot.set_value(stats.get("foot", ""))
        self.nationality.set_value(stats.get("nationality", ""))
        for key, f in self.positions.items():
            f.set_value(stats.get(key, ""))
        fits = {}
        for shirt in range(1, 16):
            rank = T.fit_rank({"stats": {season: stats}}, season, shirt)
            if rank is not None and (stats.get("position1") or stats.get("position2")):
                fits[shirt] = rank
        self.pitch.set_fits(fits)
        shirts = sorted(fits)
        self.fit_note.setText(("Fits shirt" + ("s " if len(shirts) > 1 else " ") +
                               ", ".join(map(str, shirts))) if shirts else
                              "Fits no starting shirt. Check the positions.")
        generic = [stats.get(k) for k in self.positions if stats.get(k) in POSITION_ALIASES]
        self.fix_btn.setVisible(bool(generic))
        if generic:
            self.fix_btn.setText(f"REWRITE “{generic[0]}” AS {position_name(POSITION_ALIASES[generic[0]]).upper()}")
        sources = self.screen.ds.players_sources.get(self.screen.record_id, [])
        self.file_note.setText("Defined in " + ", ".join(os.path.basename(x) for x in sources)
                               + ("  (the last one is used)" if len(sources) > 1 else ""))

    def hints(self, focused):
        if isinstance(focused, NumberField):
            return [("0-9", "type"), ("←→", "adjust"), ("SELECT", "clear")]
        if isinstance(focused, (TextField,)):
            return [("A", "edit")]
        return []


# ═════════════════════════════════════════════════════════════════════════
class RatingsTab(PlayerTab):
    def __init__(self, screen, index):
        super().__init__(screen, index)
        strip = QHBoxLayout()
        strip.setSpacing(14)
        self.ovr = display_label("OVR n/a", T_TITLE, QFont.Bold, track=0.6, upper=False)
        strip.addWidget(self.ovr)
        strip.addStretch(1)
        self.copy_btn = compact_button("COPY RATINGS FROM…")
        self.copy_btn.clicked.connect(self._copy_menu)
        screen.focus.register(self.copy_btn)
        strip.addWidget(self.copy_btn)
        self.body.addLayout(strip)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        self.fields = {}
        self.group_labels = {}
        for i, (name, keys) in enumerate(GROUPS):
            avg = display_label("", T_LABEL, QFont.Bold, track=0.6, color=FG_SECONDARY, upper=False)
            card = SectionCard(name, right=avg)
            fg = FieldGrid(columns=1, v_spacing=2)
            for key in keys:
                f = self.register(key, RatingField(LABELS[key]))
                f.edited.connect(lambda v, k=key: self.edit_stat(LABELS[k].lower(), k, v))
                fg.add(f)
                self.fields[key] = f
            card.add(fg)
            card.v.addStretch(1)
            self.add_scope(card, f"ratings.{name}", keys, below=True)
            self.group_labels[name] = avg
            grid.addWidget(card, i // 3, i % 3)
        self.body.addLayout(grid)
        self.body.addStretch(1)

    def _copy_menu(self):
        from ui.dropdown import PopupList
        seasons = [s for s in (self.record().get("stats") or {}) if s != self.screen.season]
        popup = PopupList(self.screen, width=300, height=260, own_keys=True)
        popup.set_title(f"copy ratings into {season_label(self.screen.season)}")
        for s in sorted(seasons, reverse=True):
            popup.add_row(f"From {season_label(s)}", s,
                         subtitle=f"OVR {position_overall(self.record()['stats'][s])}")
        if not seasons:
            popup.add_row("this player has no other season", None, disabled=True)
        popup.size_to(max(1, len(seasons)))
        popup.picked.connect(self._copy_from)
        popup.open_at(self.copy_btn, self.screen)

    def _copy_from(self, source):
        if not source:
            return
        target = self.screen.season
        counter = {}

        def fn(r):
            counter["n"] = P.copy_ratings(r, source, target)
        self.screen.edit(f"copy ratings from {season_label(source)}", fn,
                         view_hint={"season": target, "tab": self.index})
        self.screen.shell.footer.set_status(
            f"Copied {counter.get('n', 0)} rating(s) from {season_label(source)}", GREEN)

    def copy_previous_value(self, field):
        prev = previous_season(self.record(), self.screen.season)
        if not prev or field.key not in self.fields:
            return False
        value = (self.record()["stats"][prev] or {}).get(field.key, "")
        if value:
            # always into the season shown: copying a season into all of
            # them (that one included) means nothing
            season = self.screen.season
            self.screen.edit(f"{LABELS[field.key].lower()} from {season_label(prev)}",
                             lambda r: r["stats"].setdefault(season, {}).__setitem__(field.key, value),
                             view_hint={"season": season, "tab": self.index, "field": field.key})
        return True

    def refresh(self):
        stats = self.stats()
        record = self.record()
        prev_key = previous_season(record, self.screen.season)
        prev = (record.get("stats") or {}).get(prev_key) if prev_key else None
        for key, f in self.fields.items():
            f.set_value(stats.get(key, ""))
            f.set_reference(prev.get(key) if prev else None)
        for name, keys in GROUPS:
            avg = group_avg(stats, keys)
            text = f"AVG {avg}" if avg is not None else "AVG n/a"
            if prev:
                pavg = group_avg(prev, keys)
                if avg is not None and pavg is not None and avg != pavg:
                    d = avg - pavg
                    text += f"  {'▲' if d > 0 else '▼'}{abs(d)}"
            self.group_labels[name].setText(text)
        pos = stats.get("position1", "")
        ovr = position_overall(stats, pos)
        self.ovr.setText(f"OVR {ovr if ovr is not None else 'n/a'}")
        self.copy_btn.setEnabled(len(record.get("stats") or {}) > 1)

    def hints(self, focused):
        if isinstance(focused, RatingField):
            return [("0-9", "type"), ("←→", "±1"), ("⇧←→", "±5"), ("Y", "previous season")]
        return []


# ═════════════════════════════════════════════════════════════════════════
class AppearanceTab(PlayerTab):
    """Everything the game paints on the player: the skin (a stock tone or a
    custom texture), the layers painted over it bottom to top (strap,
    bottom baselayer, top baselayer, gloves — see LAYER_SECTIONS), the
    boots, and the stock roster bits (face, socks, tapes). All four layer
    kinds still live in the one `skin_overlay` list backend/game_files_processor
    and app/appearance already read — this tab just splits that flat list
    into four dedicated stacks by asset folder (and, for baselayers, by the
    baselayer_top_*/baselayer_bottom_* filename convention) and reassembles
    it in LAYER_SECTIONS order on every edit."""

    #: (zone key, UI label, asset kind) — also the fixed bottom-to-top
    #: compositing order, both on screen and in the reassembled skin_overlay.
    LAYER_SECTIONS = [
        ("straps", "strap", "straps"),
        ("baselayer_bottom", "bottom baselayer", "baselayers"),
        ("baselayer_top", "top baselayer", "baselayers"),
        ("gloves", "gloves", "gloves"),
    ]

    def __init__(self, screen, index):
        super().__init__(screen, index)
        left = QVBoxLayout()
        left.setSpacing(12)

        # ── skin ─────────────────────────────────────────────────────────
        skin_card = SectionCard("skin")
        g = FieldGrid(columns=1)
        self.skin = self.register("skin", ChoiceField("Skin", allow_blank=False))
        # these open a file picker: listed, never stepped onto by Left / Right
        self.skin.actions = tuple(SPECIAL)
        self.register("skin_tone", self.skin)   # same widget answers for both keys
        self.skin.popup_title = "skin"
        self.skin.display = self._skin_display
        self.skin.off_list_badge = False
        self.skin.subtitle_for = lambda v: ("" if v in LOAD_LABELS else
                                            "browse for a file" if v == "__file__" else
                                            "stock skin tone" if v in SKIN_TONES else
                                            "custom texture · 512×256")
        self.skin.section_for = lambda v: "Default" if v in SKIN_TONES else "Custom"
        self.skin.edited.connect(self._on_skin)
        g.add(self.skin)
        skin_card.add(g)
        self.add_scope(skin_card, "skin", ("skin", "skin_tone"))
        adjust_btn = compact_button("SKIN COLOUR…")
        adjust_btn.setToolTip("Brightness, contrast, warmth… of this player's skin")
        adjust_btn.clicked.connect(lambda: self._open_tattoos("skin"))
        self.screen.focus.register(adjust_btn)
        skin_card.add(adjust_btn)

        left.addWidget(skin_card)

        # ── tattoos (one flattened picture, first in skin_overlay) ─────────
        tat_card = SectionCard("tattoos")
        row = QHBoxLayout()
        row.setSpacing(10)
        self.tattoo_thumb = Thumb(128, 64)
        self.tattoo_thumb.clicked.connect(lambda: self._open_tattoos("add"))
        row.addWidget(self.tattoo_thumb)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.tattoo_note = Note("", color=FG_SECONDARY, size=T_LABEL)
        col.addWidget(self.tattoo_note)
        btns = QHBoxLayout()
        btns.setSpacing(6)
        self.tattoo_btn = compact_button("EDIT TATTOOS…")
        self.tattoo_btn.clicked.connect(lambda: self._open_tattoos("add"))
        self.screen.focus.register(self.tattoo_btn)
        btns.addWidget(self.tattoo_btn)
        self.tattoo_remove_btn = compact_button("REMOVE")
        self.tattoo_remove_btn.clicked.connect(self._remove_tattoos)
        self.screen.focus.register(self.tattoo_remove_btn)
        btns.addWidget(self.tattoo_remove_btn)
        btns.addStretch(1)
        col.addLayout(btns)
        row.addLayout(col, stretch=1)
        tat_card.add_layout(row)
        self.add_scope(tat_card, "tattoos", ("tattoos",))
        left.addWidget(tat_card)

        # ── layers: strap, bottom baselayer, top baselayer, gloves ─────────
        # Four dedicated stacks instead of one mixed one, each multi-layer,
        # composited bottom to top in this fixed order onto the skin above.
        self.layer_stacks = {}
        for zone, label, kind in self.LAYER_SECTIONS:
            card = SectionCard(label)
            stack = LayerStackField(show_base=False)
            stack.key = f"skin_overlay_{zone}"
            self.screen.focus.register(stack)
            stack.edited.connect(lambda values, z=zone: self._on_zone_layers(z, values))
            stack.add_requested.connect(lambda z=zone: self._add_zone_layer(z))
            stack.row_activated.connect(lambda idx, z=zone: self._replace_zone_layer(z, idx))
            card.add(stack)
            self.add_scope(card, f"layers.{zone}", (f"skin_overlay_{zone}",))
            left.addWidget(card)
            self.layer_stacks[zone] = stack


        # ── gear ─────────────────────────────────────────────────────────
        gear = SectionCard("General")

        # Head: one button/preview for both stock faces and the mod's own
        # custom heads — the picker itself offers a STOCK/CUSTOM toggle
        # (ui.face_picker.FacePicker), so there's one place to pick either,
        # not two competing controls for the one `face` value.
        head_row = QHBoxLayout()
        head_row.setSpacing(10)
        self.face_thumb = Thumb(72, 72)
        head_row.addWidget(self.face_thumb)
        head_col = QVBoxLayout()
        head_col.setSpacing(4)
        self.face_note = Note("", color=FG_SECONDARY, size=T_LABEL)
        head_col.addWidget(self.face_note)
        self.face_btn = compact_button("CHOOSE HEAD…")
        self.face_btn.clicked.connect(self._open_head_picker)
        self.screen.focus.register(self.face_btn)
        head_col.addWidget(self.face_btn)
        if plugin_lookup.available():
            self.match_face_btn = compact_button("MATCH PHOTO…")
            self.match_face_btn.clicked.connect(self._open_face_match)
            self.screen.focus.register(self.match_face_btn)
            head_col.addWidget(self.match_face_btn)
        head_row.addLayout(head_col, stretch=1)
        gear.add_layout(head_row)

        g2 = FieldGrid(columns=1)
        self.boots = self.register("boot_style", ChoiceField("Boots", allow_blank=False))
        self.boots.popup_title = "boots"
        self.boots.display = self._boot_display
        self.boots.off_list_badge = False
        self.boots.section_for = lambda v: ("" if v == LOAD_FILES
                                            else self._boot_section.get(v, A.CUSTOM_SECTION))
        self.boots.actions = (LOAD_FILES,)
        self.boots.collapsible = True
        self.boots.icon_for = self._boot_icon
        self._boot_section = {}
        self.boots.edited.connect(self._on_boots)
        # Browsing the list tries each style on the 3D preview; closing it
        # goes back to the stored one (or the one just picked).
        self.boots.on_hover = lambda v: (self.screen.refresh_stage() if v == LOAD_FILES
                                         else self.screen.preview_boots(v))
        self.boots.on_popup_closed = self.screen.refresh_stage
        g2.add(self.boots)

        # Goal-kick animation bank (reR08 ENABLE_KICKSTYLE, .rdf +0x50) —
        # code-only on the game side; any player can use any of the 20
        # stock banks via this byte.
        self.goal_kick_style = self.register("goal_kicking_style", ChoiceField(
            "Goal-kick style", list(gsv.goal_kicking_style_values), allow_blank=False,
            display=lambda v: v.replace("_", " ").title()))
        self.goal_kick_style.edited.connect(
            lambda v: self.edit_stat("goal-kick style", "goal_kicking_style", v, coalesce=False))
        g2.add(self.goal_kick_style)

        gear.add(g2)

        # Socks and the three tapes are all short segmented pickers — packed
        # two per row instead of the one-per-row grid above so they don't
        # each burn a full-width line.
        g3 = FieldGrid(columns=2)
        self.socks = self.register("socks", SegmentField("Socks", SOCKS))
        self.socks.edited.connect(lambda v: self.edit_stat("socks", "socks", v, coalesce=False))
        g3.add(self.socks)
        self.tapes = {}
        for key, label in (("wrist_tape", "Wrist tape"), ("tight_tape", "Thigh tape"),
                           ("finger_tape", "Finger tape")):
            f = self.register(key, SegmentField(label, TAPES))
            f.edited.connect(lambda v, k=key, l=label: self.edit_stat(l.lower(), k, v,
                                                                      coalesce=False))
            g3.add(f)
            self.tapes[key] = f
        gear.add(g3)
        self.add_scope(gear, "general", ("face", "boot_style", "goal_kicking_style",
                                         "socks", *self.tapes))
        left.insertWidget(0, gear)      # General first, above the skin
        left.addStretch(1)
        self.body.addLayout(left)

    # ── helpers ──────────────────────────────────────────────────────────
    @property
    def mod_dir(self):
        return config.mod_data_directory

    def _image_display(self, v):
        return SPECIAL.get(v) or A.label_of(v)

    def _skin_display(self, v):
        if v in SPECIAL:
            return SPECIAL[v]
        if v in SKIN_TONES:
            return {"l_medium": "light-med", "d_medium": "dark-med"}.get(v, v)
        src = tattoo_store.skin_source({"skin": v}, self.mod_dir)
        if src["rel"]:
            base = A.normalize_tone(src["skin"]) or (A.label_of(src["skin"]) if src["skin"] else
                                                       A.normalize_tone(self.stats().get("skin_tone")) or "light")
            return f"{self._skin_display(base) if base in SKIN_TONES else base} (adjusted)"
        return A.label_of(v)

    def _boot_icon(self, v):
        return None if str(v).isdigit() or v == LOAD_FILES else load_pixmap(A.abs_path(self.mod_dir, v), 52)

    def _boot_display(self, v):
        if v == LOAD_FILES:
            return "Load from file…"
        return f"Style {v}" if str(v).isdigit() else A.label_of(v)

    def _browse(self, anchor, kind, on_pick, title):
        rel, root = A.asset_dir(self.mod_dir, kind)
        browse_assets(self.screen, anchor, root, {"ext": A.IMAGE_EXTS, "size": A.SPECS[
            "layer" if kind in A.LAYER_KINDS else ("boots" if kind == "boots" else kind)]["size"]},
            "", lambda picked: on_pick(f"{rel}/{picked}" if picked else ""), title=title)

    def _load(self, anchor, kind, folder, on_pick, title):
        """Load from disk into the kind's folder; one file is picked at
        once, several are offered in the browser. Runs once the popup that
        asked for it has closed."""
        def run():
            rel_dir, _root = A.asset_dir(self.mod_dir, kind)
            rels = load_from_disk(self.screen, self.mod_dir, rel_dir, A.IMAGE_EXTS, folder=folder)
            if len(rels) == 1:
                on_pick(rels[0])
            elif rels:
                self._browse(anchor, kind, on_pick, title)
        QTimer.singleShot(0, run)

    # ── skin base ────────────────────────────────────────────────────────
    def _on_skin(self, value):
        def image(rel):
            self._skin_edit("skin image", lambda st: st.__setitem__("skin", rel))
        if value in LOAD_LABELS:
            self.refresh()
            self._load(self.skin, "skins", value == LOAD_FOLDER, image, "custom skin texture")
            return
        if value == "__file__":
            self._browse(self.skin, "skins", image, "custom skin texture")
            self.refresh()
            return
        if value in SKIN_TONES:
            self._skin_edit("skin tone", lambda st: st.update({"skin_tone": value, "skin": ""}))
            return
        image(value)

    def _skin_edit(self, label, update):
        """A new skin, with the tattoos re-inked on it in the same step: their ink takes the colour of the
        skin under it, so tattoos flattened on the old skin would look pasted on."""
        stats = copy.deepcopy(self.stats())
        update(stats)
        tattoo = self._reinked(stats)

        def apply(st):
            update(st)
            if tattoo and tattoo_store.tattoo_of(st):
                tattoo_store.put_on(st, tattoo)
        self.edit_seasons(label, "skin", apply, coalesce=False)

    # ── tattoos & skin colour ────────────────────────────────────────────
    def _library(self):
        return tattoo_store.Library(self.mod_dir)

    def _pid(self):
        return str(self.screen.record_id)

    def _reinked(self, stats):
        """The player's tattoos flattened again on the skin of `stats` (a new path), or None when there is
        nothing to redo (no tattoos, or only a picture made elsewhere)."""
        rel = tattoo_store.tattoo_of(stats)
        if not rel:
            return None
        lib = self._library()
        design = tattoo_store.load_design(stats, self.mod_dir, lib)
        if not any(L["motif"] != tattoo_render.ATLAS_MOTIF for L in design["layers"]):
            return None
        from ui.skin_preview import _stock_image
        try:
            base = tattoo_store.source_image(stats, self.mod_dir, str(stats.get("skin") or ""), _stock_image)
            return tattoo_store.write_tattoos(self.mod_dir, self._pid(), design, base, lib) or None
        except Exception as e:
            log.warning(f"tattoos not re-inked on the new skin: {e}")
            return None

    def _open_tattoos(self, start="add"):
        if not self.screen.session or not self.screen.season:
            return
        try:
            self._open_tattoo_editor(start)
        except Exception as e:                 # a button slot must never raise
            log.error(f"tattoo editor: {e}", exc_info=True)
            self.screen.shell.footer.set_status(f"Could not open the tattoos: {e}", DANGER_LITE)

    def _open_tattoo_editor(self, start):
        from ui.tattoo_editor import TattooEditor, covered_by_kit
        from ui.skin_preview import _stock_image
        stats = self.stats()
        lib = self._library()
        design = tattoo_store.load_design(stats, self.mod_dir, lib)
        src = tattoo_store.skin_source(stats, self.mod_dir)
        base = tattoo_store.source_image(stats, self.mod_dir, src["skin"], _stock_image)
        others = tattoo_store.other_layers(stats, self.mod_dir)
        rec = self.record()
        name = rec.get("display_name") or f"{rec.get('first_name', '')} {rec.get('last_name', '')}".strip()
        many = len(rec.get("stats") or {}) > 1
        TattooEditor(self.screen, f"Tattoos and skin — {name}" if name else "Tattoos and skin", design,
                     src["adjust"], base, others, lib,
                     on_save=lambda d, a: self._save_tattoos(d, a, src, base, lib),
                     on_close=self.screen.refresh_stage,
                     scope_box=self._scopes.get("tattoos") if many else None, start=start,
                     covered=covered_by_kit(stats))

    def _save_tattoos(self, design, adjust, src, base, lib):
        mod, pid = self.mod_dir, self._pid()
        adjust = tattoo_render.clean_adjust(adjust)
        skin_value = None
        if adjust != src["adjust"]:
            skin_value = tattoo_store.write_skin(mod, pid, src["skin"], adjust, base) or src["skin"]
        tattoo = tattoo_store.write_tattoos(mod, pid, design, tattoo_render.adjust_skin(base, adjust), lib)
        self.edit_seasons("tattoos", "tattoos", lambda st: tattoo_store.put_on(st, tattoo, skin_value),
                          coalesce=False)
        self._cleanup_tattoos()
        self.refresh()

    def _remove_tattoos(self):
        if not tattoo_store.tattoo_of(self.stats()):
            return
        self.edit_seasons("remove tattoos", "tattoos", lambda st: tattoo_store.put_on(st, ""), coalesce=False)

    def _cleanup_tattoos(self):
        """Delete this player's earlier tattoo / skin versions nothing uses any more (the saved players,
        this edit and its undo history all count)."""
        session = self.screen.session
        records = list(getattr(self.screen.ds, "players", {}).values())
        if session is not None:
            records += [session.baseline, session.working]
            for e in list(getattr(session, "_undo", [])) + list(getattr(session, "_redo", [])):
                records += [getattr(e, "before", None), getattr(e, "after", None)]
        try:
            tattoo_store.cleanup(self.mod_dir, self._pid(), tattoo_store.referenced(records))
        except Exception as e:
            log.warning(f"tattoo cleanup: {e}")

    def _refresh_tattoos(self, stats):
        rel = tattoo_store.tattoo_of(stats)
        path = A.abs_path(self.mod_dir, rel) if rel else ""
        has = bool(rel) and os.path.isfile(path)
        self.tattoo_remove_btn.setEnabled(bool(rel))
        if not has:
            self.tattoo_thumb.set_text("NONE")
            self.tattoo_note.setText("No tattoos." if not rel else f"{rel} not found.")
            self.tattoo_btn.setText("ADD TATTOOS…")
            return
        self.tattoo_btn.setText("EDIT TATTOOS…")
        data = tattoo_store._sidecar(self.mod_dir, rel)
        n = len(data.get("layers") or []) if data else 0
        self.tattoo_note.setText(f"{n} tattoo{'s' if n != 1 else ''}." if n else "Tattoos (one picture).")
        try:
            from PIL import Image
            from PyQt5.QtGui import QImage, QPixmap
            im = Image.open(path).convert("RGBA")
            bg = Image.new("RGBA", im.size, (217, 195, 174, 255))
            im = Image.alpha_composite(bg, im).resize((128, 64))
            q = QImage(im.tobytes("raw", "RGBA"), 128, 64, 512, QImage.Format_RGBA8888).copy()
            self.tattoo_thumb.set_pixmap(QPixmap.fromImage(q), "NONE")
        except Exception:
            self.tattoo_thumb.set_text("?")

    # ── layers ───────────────────────────────────────────────────────────
    def _layers(self, stats=None):
        return A.overlay_list((self.stats() if stats is None else stats).get("skin_overlay"))

    def _zone_info(self, zone):
        return next((label, kind) for z, label, kind in self.LAYER_SECTIONS if z == zone)

    def _overlay_zone(self, rel):
        """Which LAYER_SECTIONS zone a stored skin_overlay path belongs to
        ('' if it's under none of their asset folders — kept in the list,
        just not shown in any of the four stacks)."""
        kind = A.kind_of_path(self.mod_dir, rel)
        if kind == "baselayers":
            return f"baselayer_{A.baselayer_zone(rel)}"
        return kind if kind in ("straps", "gloves") else ""

    def _zone_layers(self, zone, stats=None):
        return [rel for rel in self._layers(stats) if self._overlay_zone(rel) == zone]

    def _zone_options(self, zone):
        _, kind = self._zone_info(zone)
        return [rel for rel in A.asset_options(self.mod_dir, kind)
                if self._overlay_zone(rel) == zone]

    def _on_zone_layers(self, zone, values):
        """Rebuild the one skin_overlay list from all four stacks' current
        values, in LAYER_SECTIONS (bottom-to-top) order, with `zone`'s slice
        replaced by `values`. Anything already in the list that isn't under
        one of the four asset folders is preserved (prepended) rather than
        silently dropped. With the zone's ALL SEASONS box ticked each season
        gets the zone's slice replaced in its own list, its other zones kept."""
        zones = [z for z, *_ in self.LAYER_SECTIONS]

        def rebuild(stats):
            current = {z: self._zone_layers(z, stats) for z in zones}
            current[zone] = list(values)
            other = [rel for rel in self._layers(stats) if self._overlay_zone(rel) == ""]
            stats["skin_overlay"] = other + [rel for z in zones for rel in current[z]]
        self.edit_seasons("skin layers", f"skin_overlay_{zone}", rebuild, coalesce=False)
        self.refresh()

    def _add_zone_layer(self, zone):
        label, kind = self._zone_info(zone)
        stack = self.layer_stacks[zone]
        options = self._zone_options(zone)
        popup = PopupList(self.screen, width=420, height=460, own_keys=True)
        popup.set_title(f"add {label} layer")
        for rel in options:
            popup.add_row(A.label_of(rel), rel, icon=load_pixmap(
                A.abs_path(self.mod_dir, rel), 64), subtitle=os.path.dirname(rel))
        popup.add_row("Browse file…", "__file__")
        for value, label in LOAD_ROWS:
            popup.add_row(label, value)
        popup.size_to(min(14, len(options) + 1 + len(LOAD_ROWS)))
        popup.picked.connect(lambda v: self._zone_layer_picked(zone, v))
        popup.closed.connect(lambda: stack.setFocus())
        popup.open_at(stack, self.screen)

    def _zone_layer_picked(self, zone, value):
        if value is None:
            return
        if value in LOAD_LABELS:
            _, kind = self._zone_info(zone)
            self._load(self.layer_stacks[zone], kind, value == LOAD_FOLDER,
                       lambda rel: self._append_zone_layer(zone, rel), f"{kind} texture")
            return
        if value == "__file__":
            _, kind = self._zone_info(zone)
            self._browse(self.layer_stacks[zone], kind,
                         lambda rel: self._append_zone_layer(zone, rel), f"{kind} texture")
            return
        self._append_zone_layer(zone, value)

    def _append_zone_layer(self, zone, rel):
        if not rel:
            return
        self._on_zone_layers(zone, self._zone_layers(zone) + [rel])
        self.layer_stacks[zone].select_value(rel)

    def _replace_zone_layer(self, zone, index):
        values = self._zone_layers(zone)
        if not 0 <= index < len(values):
            return

        def pick(rel):
            if not rel:
                return
            new = list(values)
            new[index] = rel
            self._on_zone_layers(zone, new)
        label, kind = self._zone_info(zone)
        stack = self.layer_stacks[zone]
        options = self._zone_options(zone)
        popup = PopupList(self.screen, width=420, height=460, own_keys=True)
        popup.set_title(f"replace {label} layer {index + 1}")
        for rel in options:
            popup.add_row(A.label_of(rel), rel, selected=(rel == values[index]),
                          icon=load_pixmap(A.abs_path(self.mod_dir, rel), 64),
                          subtitle=os.path.dirname(rel))
        for value, label in LOAD_ROWS:
            popup.add_row(label, value)
        popup.size_to(min(14, len(options) + len(LOAD_ROWS)))

        def picked(v):
            if v in LOAD_LABELS:
                self._load(stack, kind, v == LOAD_FOLDER, pick, f"{kind} texture")
            elif v:
                pick(v)
        popup.picked.connect(picked)
        popup.closed.connect(lambda: stack.setFocus())
        popup.open_at(stack, self.screen)

    # ── boots / face ─────────────────────────────────────────────────────

    def _on_boots(self, value):
        if value == LOAD_FILES:
            self.refresh()
            self._load(self.boots, "boots", False,
                       lambda rel: self.edit_stat("boots", "boot_style", rel or "0", coalesce=False),
                       "custom boot image")
            return
        self.edit_stat("boots", "boot_style", value, coalesce=False)

    def _open_head_picker(self):
        current = str(self.stats().get("face") or "")
        # on_cancel restores the REAL stored face (self.screen.refresh_stage
        # with no override) — live-previewed candidates never touch it.
        picker = FacePicker(self.screen, current=current,
                            on_preview=self.screen.preview_face,
                            on_cancel=self.screen.refresh_stage)
        picker.picked.connect(
            lambda value: self.edit_stat("face", "face", value, coalesce=False))

    def _open_face_match(self):
        plugin = plugin_lookup.get()
        if plugin is None:
            return
        record = self.record()
        name = f"{record.get('first_name', '')} {record.get('last_name', '')}".strip()
        query = name or record.get("display_name", "")
        plugin.open_face_match(
            self.screen, query=query,
            on_pick=lambda value: self.edit_stat("face", "face", value, coalesce=False),
            on_preview=self.screen.preview_face, on_cancel=self.screen.refresh_stage)

    # ── refresh ──────────────────────────────────────────────────────────
    def refresh(self):
        stats = self.stats()
        mod = self.mod_dir
        skin = str(stats.get("skin") or "")
        custom = bool(skin) and A.normalize_tone(skin) is None
        # adjusted skins belong to one player each: only this one's shows
        skin_opts = [o for o in A.asset_options(mod, "skins")
                     if o == skin or not re.search(r"_tint_[0-9a-f]{10}\.png$", o)]
        self.skin.set_options(list(SKIN_TONES) + skin_opts + ["__file__", *LOAD_LABELS])
        self.skin.set_value(skin if custom else (A.normalize_tone(stats.get("skin_tone")) or "light"))
        self._refresh_tattoos(stats)

        # layer stacks: strap, bottom baselayer, top baselayer, gloves
        for zone, _label, kind in self.LAYER_SECTIONS:
            spec = "gloves" if kind == "gloves" else "layer"
            self.layer_stacks[zone].set_layers(
                [self._layer_row(mod, rel, spec) for rel in self._zone_layers(zone)])

        boot = str(stats.get("boot_style") or "")
        # sections from players/boots/boots.json; the user's own boots last
        sections = A.boot_sections(mod)
        self._boot_section = {v: title for title, values in sections for v in values}
        self.boots.set_options([LOAD_FILES] + [v for _, values in sections for v in values])
        self.boots.set_value(boot)
        self.boots.set_hint("style 0" if not boot else "")
        self.goal_kick_style.set_value(stats.get("goal_kicking_style") or "default")

        self.socks.set_value(stats.get("socks", ""))
        for key, f in self.tapes.items():
            f.set_value(stats.get(key) or "none")

        self._refresh_face_thumb(stats)

    def _layer_row(self, mod, rel, spec="layer"):
        problems = A.asset_problems(mod, rel, spec)
        sev = problems[0][1] if problems else None
        tag = {"error": "MISSING", "warn": "NO ALPHA", "info": "RESIZED"}.get(sev, "")
        if problems and problems[0][0].endswith("is not an image file"):
            tag = "NOT IMAGE"
        return {"value": rel, "label": A.label_of(rel), "thumb": A.abs_path(mod, rel),
                "tag": tag, "tag_color": {"error": DANGER_LITE, "warn": WARN,
                                          "info": INFO}.get(sev)}

    def _refresh_face_thumb(self, stats):
        face = str(stats.get("face") or "")
        if face.endswith(".big"):
            big = os.path.join(self.mod_dir, face)
            pix = (face_thumbnail(os.path.join(config.temp_directory, "head_thumbs"), big)
                   if os.path.isfile(big) else None)
            if pix is not None and not pix.isNull():
                self.face_thumb.set_pixmap(pix, "NO FACE")
                self.face_note.setText(f"Custom head {os.path.basename(face)}")
            else:
                self.face_thumb.set_text("NO FACE")
                self.face_note.setText(f"Custom head {os.path.basename(face)} could not be read")
        elif face.isdigit():
            portrait = stock_portrait_path(face, os.path.join(config.temp_directory, "stock_portraits"))
            pix = (face_thumbnail(os.path.join(config.temp_directory, "head_thumbs"), portrait)
                   if portrait else None)
            if pix is not None and not pix.isNull():
                self.face_thumb.set_pixmap(pix, "NO FACE")
                self.face_note.setText(f"Stock face {face}")
            else:
                self.face_thumb.set_text(f"FACE\n{face}")
                self.face_note.setText(
                    f"Stock face {face} (data.gob not found)"
                    if not os.path.isfile(config.R08_data_gob_filepath) else f"Stock face {face}")
        else:
            self.face_thumb.set_text("GENERIC")
            self.face_note.setText("No head set: generic face (666).")

    def hints(self, focused):
        if isinstance(focused, LayerStackField):
            return [("↑↓", "pick"), ("X", "move"), ("SELECT", "remove"), ("A", "add / replace")]
        if isinstance(focused, SegmentField):
            return [("←→", "change")]
        if isinstance(focused, ChoiceField):
            return [("A", "choose"), ("←→", "step")]
        return []


# ═════════════════════════════════════════════════════════════════════════
TENDENCY_NAMES = ["default", "scrum", "lineout", "tackler", "runner", "passer", "kicker",
                  "crasher", "ruck", "goal kicker", "playmaker"]
# Star player class, written to the roster record's star-flag byte (reR08
# patches_dll ENABLE_STARPLAYERS). Names verified against the game's class
# factory, see app/star_classes.py.
STAR_PLAYER_NAMES = star_classes.NAMES
# Offered in the picker: the 25 named classes (not 1, the generic base
# class). "None" is the field's blank value (its × button), so 0 isn't listed again.
STAR_PLAYER_CHOICES = list(range(2, 27))
SKILLS = [
    ("ss_command", "Command"), ("ss_passer", "Passer"), ("ss_play_maker", "Playmaker"),
    ("ss_scoring", "Try scorer"), ("ss_goal_kicker", "Goal kicker"),
    ("ss_tactical_kicking", "Tactical kicker"), ("ss_crashball", "Crash ball"),
    ("ss_tackle_breaker", "Tackle breaker"), ("ss_tackling", "Big tackler"),
    ("ss_ball_winner", "Ball winner"), ("ss_defensive_organisation", "Defensive organiser"),
    ("ss_scrummager", "Scrummager"), ("ss_jumper", "Line-out jumper"),
]
TRUE_WORDS = {"1", "true", "yes", "on", "up"}


class SkillsTab(PlayerTab):
    """Game data the roster carries beyond the 24 ratings: two extra
    ratings, the AI tendency and the star special skills. Blank means the
    game default (0 / no skill)."""

    def __init__(self, screen, index):
        super().__init__(screen, index)
        row = QHBoxLayout()
        row.setSpacing(14)

        left = SectionCard("extra ratings")
        left.setFixedWidth(400)
        g = FieldGrid(columns=1)
        self.extra = {}
        for key, label in (("crashball", "Crash ball"), ("gap_defense", "Gap defence")):
            f = self.register(key, RatingField(label))
            f.edited.connect(lambda v, k=key, l=label: self.edit_stat(l.lower(), k, v))
            g.add(f)
            self.extra[key] = f
        self.tendency = self.register("special_ability", ChoiceField(
            "AI tendency", [str(i) for i in range(len(TENDENCY_NAMES))], allow_blank=True,
            blank_label="default", clearable=True,
            display=lambda v: TENDENCY_NAMES[int(v)] if str(v).isdigit()
            and int(v) < len(TENDENCY_NAMES) else str(v)))
        self.tendency.edited.connect(lambda v: self.edit_stat("tendency", "special_ability", v,
                                                              coalesce=False))
        g.add(self.tendency)
        # Star player class (reR08 ENABLE_STARPLAYERS, .rdf +0x4e) — grants
        # that class's query-dispatcher abilities (special kicks, tackle
        # breaking, ruck dominance, ...) regardless of ratings. Flag 1 (the
        # generic base class) is not offered.
        self.star_attribute = self.register("star_attribute", ChoiceField(
            "Star player ability", [str(i) for i in STAR_PLAYER_CHOICES], allow_blank=True,
            blank_label=STAR_PLAYER_NAMES[0], clearable=True,
            display=lambda v: STAR_PLAYER_NAMES.get(int(v), v) if str(v).isdigit() else str(v)))
        self.star_attribute.edited.connect(
            lambda v: self.edit_stat("star player ability", "star_attribute", v, coalesce=False))
        g.add(self.star_attribute)
        # The star indicator is separate from the ability: hidden, the player
        # keeps the class's abilities without the yellow star over the head
        # in game (roster flag hide_star, see backend/game_files_processor.py)
        # and without the star marking him in the mod (ui.team_sheet.is_star).
        self.star_marker = self.register("hide_star", ChoiceField(
            "Star indicator", ["yes"], allow_blank=True, blank_label="Shown",
            display=lambda v: "Hidden"))
        self.star_marker.edited.connect(
            lambda v: self.edit_stat("star indicator", "hide_star", v, coalesce=False))
        g.add(self.star_marker)
        # Whose star commentary the player gets ("It's a try for Brian
        # O'Driscoll", ODR_* lines, crowd): .rdf +0x51, read by
        # rugby08patches.dll instead of the star class. Expert mode only.
        self.star_voice = self.register("star_voice", ChoiceField(
            "Star commentary", [str(i) for i in STAR_PLAYER_CHOICES], allow_blank=True,
            blank_label=STAR_PLAYER_NAMES[0], clearable=True,
            display=lambda v: STAR_PLAYER_NAMES.get(int(v), v) if str(v).isdigit() else str(v)))
        self.star_voice.edited.connect(
            lambda v: self.edit_stat("star commentary", "star_voice", v, coalesce=False))
        g.add(self.star_voice)
        left.add(g)
        self.add_scope(left, "extra ratings", ("crashball", "gap_defense", "special_ability",
                                               "star_attribute", "hide_star", "star_voice"))

        left.v.addStretch(1)
        row.addWidget(left)

        right = SectionCard("special skills")
        # 3 columns left several labels ("Defensive organiser", "Tactical
        # kicker"...) clipped mid-word once the mid pane widened. 2 columns
        # in the freed-up width (left card also narrowed, above) comfortably
        # fits the longest label.
        self.skills = ToggleGrid(SKILLS, columns=2)
        self.register("ss_skills", self.skills)
        self.skills.toggled.connect(self._toggle)
        right.add(self.skills)
        right.v.addStretch(1)
        self.add_scope(right, "special skills", [k for k, _ in SKILLS])
        row.addWidget(right, stretch=1)
        self.body.addLayout(row)
        self.body.addStretch(1)

    def _toggle(self, key, on):
        self.edit_stat(dict(SKILLS)[key].lower(), key, "yes" if on else "", coalesce=False)

    def refresh(self):
        stats = self.stats()
        prev_key = previous_season(self.record(), self.screen.season)
        prev = (self.record().get("stats") or {}).get(prev_key) if prev_key else None
        for key, f in self.extra.items():
            f.set_value(stats.get(key, ""))
            f.set_reference(prev.get(key) if prev else None)
        self.tendency.set_value(stats.get("special_ability", ""))
        self.star_attribute.set_value(str(stats.get("star_attribute") or ""))
        self.star_marker.set_value("yes" if str(stats.get("hide_star", "")).strip().lower()
                                   in TRUE_WORDS or stats.get("hide_star") is True else "")
        self.star_voice.setVisible(bool(user_prefs.expert_mode))
        self.star_voice.set_value(str(stats.get("star_voice") or ""))
        self.skills.set_values(k for k, _ in SKILLS
                               if str(stats.get(k, "")).strip().lower() in TRUE_WORDS)

    def hints(self, focused):
        if focused is self.skills:
            return [("←→↕", "move"), ("A", "toggle")]
        if isinstance(focused, RatingField):
            return [("0-9", "type"), ("←→", "±1")]
        return []


class TeamsTab(PlayerTab):
    """Every squad this player is named in, season by season — one season
    can list him in more than one (a club and a country, say)."""

    def __init__(self, screen, index):
        super().__init__(screen, index)
        self.add_btn = compact_button("+ ADD TO A TEAM…")
        self.add_btn.clicked.connect(self._pick_team)
        screen.focus.register(self.add_btn)
        card = SectionCard("teams", right=self.add_btn)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(4)
        card.add_layout(self.rows)
        self.body.addWidget(card)
        self.body.addStretch(1)
        self._row_btns = []

    def refresh(self):
        while self.rows.count():
            item = self.rows.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()                 # kept by its parent until deleted: it may be the one clicked
                w.deleteLater()
        self._row_btns = []

        memberships = sorted(self.screen.ds.memberships(self.screen.record_id, with_variants=True),
                             key=lambda m: m[2], reverse=True)
        if not memberships:
            self.rows.addWidget(Note("Not in any squad yet: + ADD TO A TEAM puts the player in one.",
                                     color=FG_SECONDARY, size=T_LABEL))
        shown = None
        for tid, name, s, shirt, variant in memberships:
            if s != shown:
                shown = s
                head = display_label(season_label(s), T_LABEL, QFont.DemiBold, track=0.6,
                                     color=FG_SECONDARY, upper=False)
                head.setContentsMargins(0, 8 if self.rows.count() else 0, 0, 0)
                self.rows.addWidget(head)
            role = "starter" if shirt <= 15 else ("bench" if shirt <= SQUAD_SIZE else "not loaded")
            tag = f" ({_variant_label(self.screen.ds, tid, s, variant)})" if variant else ""
            b = compact_button(f"{name}{tag}   ·   #{shirt} {role}   →", height=32)
            b.setStyleSheet(b.styleSheet() + "QPushButton { text-align: left; }")
            b.clicked.connect(lambda _=False, t=tid, ss=s, sh=shirt, v=variant:
                              self.screen.open_team(t, ss, sh, v))
            self.screen.focus.register(b)
            self.rows.addWidget(b)
            self._row_btns.append(b)

    def _pick_team(self):
        """Teams with a squad in the season on screen; picking one puts the
        player in its first empty shirt (else after the last player), saved."""
        ds, season, pid = self.screen.ds, self.screen.season, self.screen.record_id
        if not season or pid is None:
            return
        joined = {m[0] for m in ds.memberships(pid) if m[2] == season}
        rows = []
        for tid in ds.team_ids():
            info = ds.team_seasons(tid).get(season)
            if info is not None and tid not in joined:
                n = len([p for p in info.get("players", []) if p])
                rows.append((info.get("name", tid), tid, n))
        popup = PopupList(self.screen, width=360, height=420, own_keys=True)
        popup.set_title(f"add to a team · {season_label(season)}")
        rows.sort(key=lambda r: r[0].lower())

        def fill(text=""):
            popup.clear_rows()
            shown = [r for r in rows if text.strip().lower() in r[0].lower()]
            for name, tid, n in shown:
                popup.add_row(name, tid, tag=f"{n} players")
            if not shown:
                popup.add_row("no team matches" if rows else
                              f"no team has a {season_label(season)} squad", None, disabled=True)
            popup.set_highlight(0)
        popup.add_search_box("Search teams…").textChanged.connect(fill)
        fill()
        popup.size_to(max(1, min(10, len(rows))))
        popup.picked.connect(self._add_to)
        popup.open_at(self.add_btn, self.screen)

    def _add_to(self, tid):
        if not tid:
            return
        screen = self.screen
        team_ed = getattr(screen.window(), "screen_team_editor", None)
        if (team_ed is not None and team_ed.record_id == tid and team_ed.session is not None
                and team_ed.session.is_dirty()):
            screen.shell.footer.set_status(
                "That team has unsaved changes in the team editor: save or revert them first", WARN)
            return
        try:
            shirt = P.add_to_squad(screen.ds, screen.record_id, tid, screen.season)
        except EditsOffError:
            screen.ask_edits_on(lambda: self._add_to(tid), replaces=False)
            return
        except (ValueError, OSError, SaveError) as e:
            screen.shell.footer.set_status(f"Could not add: {e}", DANGER_LITE)
            return
        name = screen.ds.team_seasons(tid)[screen.season].get("name", tid)
        screen.shell.footer.set_status(
            f"Added to {name} as #{shirt}" + (" (replacement)" if 15 < shirt <= SQUAD_SIZE else
                                               " (extra player)" if shirt > SQUAD_SIZE else ""), GREEN)
        screen.reload_list()
        self.refresh()
