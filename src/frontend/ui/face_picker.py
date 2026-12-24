"""
ui/face_picker.py — browse & pick a player's head, stock or custom
=======================================================================
One modal, one grid, two sources: the ~550 stock faces
app.stock_faces.load_stock_faces() lists (id + the real player name it was
modelled on, where known) or the mod's own custom players/heads/*.big
files (app.player_ops.head_options). A STOCK/CUSTOM toggle swaps which one
the grid shows; in both a click assigns the head (the 3D preview beside
the grid shows it) and a double-click assigns it and closes.

Thumbnails are never bulk-extracted: each is decoded lazily, only once its
cell actually scrolls into view, off the GUI thread (QThreadPool) — see
face_png_bytes() in ui.face_thumbs for why that split exists. It already
handles both shapes a head comes in (a standalone portrait .fsh for stock,
backend.mod_utils.stock_portrait_path — or a full head_<n>.big for custom),
and both land in their usual disk caches under config.temp_directory, so
re-opening the picker, or picking a head browsed before, costs no re-decode.

An optional skin-tone filter narrows the STOCK grid — see
app.stock_faces.available_attributes(): the filter row is built entirely
from whatever assets/stock_game/faces.json actually defines, so
it only appears once there's data, and only for whichever category(ies)
are tagged. tools/classify_stock_faces.py only tags the ~192 generic
filler faces (from the developers' own ethnicity label in each one's
name), not the ~345 real named players — no hair_color, beard or
headgear either, all tried and dropped as unreliable pixel guesses; see
that script's docstring.

Modelled on ui.editor_kit.ConfirmDialog's modal-overlay mechanics (dimmed
backdrop, centered card, Escape to close) but self-contained rather than
routed through a screen's show_dialog/_dialog bookkeeping — the same
choice ui.editor_kit.browse_assets makes for its own PopupList, since this
is a free-form "browse and pick" flow, not a button-choice confirmation.

The whole window dims, same as any other modal here — but if `screen` has
borrow_stage()/reclaim_stage() (PlayerEditorScreen's 3D preview), the
picker pulls that stage out of its normal spot for the duration and shows
it in its own undimmed holder beside the grid, so a candidate can be
compared against a full backdrop without the preview itself going dark
too. reclaim_stage() puts it back on close, picked or not.
"""
import os

from PyQt5 import sip
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea, QLineEdit,
)
from PyQt5.QtGui import QPainter, QColor, QFont, QPixmap
from PyQt5.QtCore import (
    Qt, QRect, QPoint, QTimer, QEvent, QObject, QThreadPool, QRunnable, pyqtSignal,
)

from app import gamepad, player_ops as P
from app.input import reveal
from app.stock_faces import load_stock_faces, search_stock_faces, available_attributes
from backend.mod_utils import stock_head_path, stock_portrait_path
from ui.broadcast import Card, HintBar, display_label, eyebrow_label
from ui.editor_kit import Thumb, Note, ChoiceField, SegmentField, compact_button, load_from_disk
from ui.face_thumbs import face_png_bytes
from ui.overlay_nav import OverlayNav
from ui.theme import (
    BG_HIGHLIGHT, BORDER, ACCENT, FG_PRIMARY, FG_SECONDARY, FG_TERTIARY,
    FONT_BODY, T_TITLE, T_SMALL,
)
from shared.config import config
from shared.log import get_logger

log = get_logger(__name__)

CELL_W, CELL_H = 108, 132
THUMB_SIZE = 88
COLUMNS = 5
SEARCH_DEBOUNCE_MS = 150
REFEREE_HEADS = (45000, 45005)   # the game's referee heads (stock face ids)
REFEREE_PREFIX = "referee_"      # a mod head file named referee_<name>.big is a referee's


class _ThumbSignals(QObject):
    done = pyqtSignal(object, bytes)   # key (int id or path str), PNG bytes (empty = none found)


class _ThumbJob(QRunnable):
    """Resolve (if needed) + decode one head's thumbnail off the GUI
    thread. Both steps already cache themselves to disk (by face id /
    archive mtime), so a repeat job (re-opening the picker, scrolling back
    up) is a cheap cache hit, not a re-read of data.gob / the mod folder."""

    def __init__(self, key, resolve_path, thumb_dir, signals):
        super().__init__()
        self.key = key
        self.resolve_path = resolve_path
        self.thumb_dir = thumb_dir
        self.signals = signals

    def run(self):
        try:
            path = self.resolve_path(self.key)
            data = face_png_bytes(self.thumb_dir, path) if path else None
        except Exception as e:   # a thumbnail is never worth crashing a worker thread
            log.warning(f"head {self.key} thumbnail: {e}")
            data = None
        self.signals.done.emit(self.key, data or b"")


class _FaceCell(QWidget):
    """One grid cell: thumbnail + title + subtitle. A click assigns the
    head (the picker stays open); a double-click assigns it and closes."""

    clicked = pyqtSignal()
    activated = pyqtSignal()
    pad_control = True                  # for ui.overlay_nav

    def __init__(self, key, title, subtitle, selected=False, parent=None):
        super().__init__(parent)
        self.key = key
        self.loading = False
        self.has_thumb = False
        self.setFixedSize(CELL_W, CELL_H)
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 4, 4, 2)
        v.setSpacing(2)
        self.thumb = Thumb(THUMB_SIZE, THUMB_SIZE)
        self.thumb.set_text("…")
        # Thumb takes mouse presses itself (own clicked signal): let them reach
        # the cell, so clicking / double-clicking the image picks the head.
        self.thumb.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.set_selected(selected)
        thumb_row = QHBoxLayout()
        thumb_row.addStretch(1)
        thumb_row.addWidget(self.thumb)
        thumb_row.addStretch(1)
        v.addLayout(thumb_row)
        title_lbl = Note(str(title), color=FG_SECONDARY, size=T_SMALL)
        title_lbl.setAlignment(Qt.AlignCenter)
        v.addWidget(title_lbl)
        sub_lbl = Note(subtitle or "—", color=FG_TERTIARY, size=T_SMALL)
        sub_lbl.setAlignment(Qt.AlignCenter)
        v.addWidget(sub_lbl)

    def set_selected(self, selected):
        self.thumb.set_border(ACCENT if selected else BORDER)

    def set_thumb(self, data):
        self.has_thumb = True
        self.loading = False
        if data:
            pix = QPixmap()
            pix.loadFromData(data)
            self.thumb.set_pixmap(pix, "NO FACE")
        else:
            self.thumb.set_text("NO FACE")

    def mousePressEvent(self, event):
        self.clicked.emit()

    def mouseDoubleClickEvent(self, event):
        self.activated.emit()


class FacePicker(QWidget):
    """Modal grid of heads — stock faces or the mod's own custom
    players/heads/*.big files, switched with a STOCK/CUSTOM toggle. A click
    emits `picked` (str: a digit id for stock, a mod-relative .big path for
    custom) and keeps the grid open, so several can be tried in turn; a
    double-click also closes. Closing with nothing picked calls `on_cancel`.

    `current` is the record's raw `face` value (a digit string, a
    mod-relative .big path, or blank) — it picks the toggle's starting
    side and the initially-highlighted cell."""

    picked = pyqtSignal(str)

    def __init__(self, screen, current="", on_preview=None, on_cancel=None, referees=False):
        """`referees`: a REFEREES side first (the game's referee heads and
        the mod's players/heads/referee_*.big), the one it opens on."""
        super().__init__(screen)
        self._referees = referees
        self._screen = screen
        self._cells = {}          # key -> _FaceCell, for the CURRENT filter/mode only
        self._on_preview = on_preview
        self._on_cancel = on_cancel
        current = str(current or "")
        if referees:
            self._mode = "referees"
            self._current = int(current) if current.isdigit() else (current or None)
        elif current.isdigit():
            self._mode = "stock"
            self._current = int(current)
        elif current:
            self._mode = "custom"
            self._current = current
        else:
            self._mode = "stock"
            self._current = None
        self._pool = QThreadPool.globalInstance()
        # QThreadPool.start() doesn't itself keep a Python reference to the
        # QRunnable it's handed, and _load_visible() below builds one fresh
        # per call with nothing else holding onto it — occasionally (rare,
        # timing-dependent) that let a job get garbage collected before a
        # worker thread ever ran it: silently, no error, that cell's
        # thumbnail just never arrives, indistinguishable from a slow
        # network/disk until you scroll away and back and the next
        # _load_visible() pass — which skips it, since `cell.loading` was
        # already set and never got cleared — never retries it either.
        # Held here until each job's own done signal reports back.
        self._active_jobs = set()
        self._signals = _ThumbSignals()
        self._signals.done.connect(self._on_thumb_ready)
        self._portraits_dir = os.path.join(config.temp_directory, "stock_portraits")
        self._thumb_dir = os.path.join(config.temp_directory, "head_thumbs")
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self._apply_search)

        self.setGeometry(screen.rect())
        self.card = Card(stripe=ACCENT, solid=True)
        self.card.setParent(self)
        self.card.setFixedSize(660, 600)
        v = QVBoxLayout(self.card)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(display_label("head", T_TITLE, QFont.Bold, track=0.8, upper=False))
        head.addStretch(1)
        self.mode_seg = SegmentField("", (["referees"] if referees else []) + ["stock", "custom"])
        self.mode_seg.label_width = 0
        self.mode_seg.setFixedWidth(270 if referees else 180)
        self.mode_seg.set_value(self._mode)
        self.mode_seg.edited.connect(self._on_mode_changed)
        head.addWidget(self.mode_seg)
        head.addStretch(1)
        self._assigned = False
        close_btn = compact_button("CLOSE", "neutral")
        close_btn.clicked.connect(lambda: self._close(committed=self._assigned))
        head.addWidget(close_btn)
        v.addLayout(head)

        self.search = QLineEdit()
        self.search.setStyleSheet(
            f"QLineEdit {{ background: {BG_HIGHLIGHT}; color: {FG_PRIMARY}; border: 1px solid {BORDER};"
            f" border-radius: 3px; padding: 6px 8px; font-family: '{FONT_BODY}'; font-size: 12pt; }}")
        self.search.textEdited.connect(lambda _: self._search_timer.start(SEARCH_DEBOUNCE_MS))
        v.addWidget(self.search)

        # Attribute filters — stock only, and only for whichever categories
        # assets/stock_game/faces.json actually has values for
        # (skin_tone, for ~192 of the 557 faces, as of writing).
        self._filter_fields = {}
        self.filter_row = QHBoxLayout()
        self.filter_row.setSpacing(10)
        for name, values in available_attributes().items():
            f = ChoiceField(name.replace("_", " "), values, allow_blank=True, blank_label="all")
            f.label_width = 72
            f.edited.connect(lambda _v: self._apply_search())
            self.filter_row.addWidget(f, stretch=1)
            self._filter_fields[name] = f
        if self._filter_fields:
            v.addLayout(self.filter_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setStyleSheet(f"background: {BG_HIGHLIGHT}; border: 1px solid {BORDER};")
        self.scroll.viewport().setStyleSheet(f"background: {BG_HIGHLIGHT};")
        self._grid_host = QWidget()
        self._grid_host.setStyleSheet(f"background: {BG_HIGHLIGHT};")
        self._grid = QGridLayout(self._grid_host)
        self._grid.setSpacing(4)
        self._grid.setContentsMargins(6, 6, 6, 6)
        self.scroll.setWidget(self._grid_host)
        self.scroll.verticalScrollBar().valueChanged.connect(self._load_visible)
        v.addWidget(self.scroll, stretch=1)

        foot = QHBoxLayout()
        self.count_note = Note("", color=FG_TERTIARY, size=T_SMALL)
        foot.addWidget(self.count_note, stretch=1)
        for label, folder in (("LOAD FILE…", False), ("LOAD FOLDER…", True)):
            b = compact_button(label)
            b.clicked.connect(lambda _c=False, f=folder: self._load(f))
            foot.addWidget(b)
        v.addLayout(foot)
        hints = HintBar(framed=False)
        hints.set_hints([("A", "use this head"), ("X", "search"), ("START", "done"), ("B", "close")])
        v.addWidget(hints)

        # Borrow the screen's 3D stage for the duration, if it has one to
        # lend — shown undimmed in its own holder beside the grid. See
        # PlayerEditorScreen.borrow_stage/reclaim_stage.
        self._preview_holder = None
        borrow = getattr(screen, "borrow_stage", None)
        if callable(borrow):
            self._preview_holder = Card(stripe=ACCENT, solid=True)
            self._preview_holder.setParent(self)
            ph_v = QVBoxLayout(self._preview_holder)
            ph_v.setContentsMargins(14, 14, 14, 12)
            ph_v.setSpacing(8)
            ph_v.addWidget(eyebrow_label("preview", color=FG_TERTIARY, size=11))
            ph_v.addWidget(borrow(self._preview_holder), stretch=1)
            self._preview_holder.show()

        self._update_mode_chrome()
        self._place()
        self._rebuild(self._entries())   # schedules its own first _load_visible
        self.show()
        self.raise_()
        self._nav = OverlayNav(self)
        # on a pad the search box would open the keyboard at once: the heads first
        start = self._cells.get(self._current) or next(iter(self._cells.values()), None)
        if gamepad.in_use() and start is not None:
            QTimer.singleShot(0, lambda: self._go_to(start))
        else:
            self.search.setFocus()
        screen.installEventFilter(self)

    def _go_to(self, cell):
        if not sip.isdeleted(cell) and cell.isVisible():
            cell.setFocus()
            reveal(cell)

    # ── layout / overlay mechanics (mirrors ConfirmDialog) ─────────────────
    def _place(self):
        self.setGeometry(self.parentWidget().rect())
        self.card.move((self.width() - self.card.width()) // 2,
                       max(30, (self.height() - self.card.height()) // 2))
        if self._preview_holder is not None:
            gap = 16
            x = self.card.x() + self.card.width() + gap
            w = max(0, min(340, self.width() - x - 20))
            visible = w >= 160
            self._preview_holder.setVisible(visible)
            if visible:
                self._preview_holder.setGeometry(x, self.card.y(), w, self.card.height())

    def eventFilter(self, watched, event):
        if watched is self._screen and event.type() == QEvent.Resize:
            self._place()
            self._load_visible()
        return False

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 170))

    def mousePressEvent(self, event):
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._close(committed=self._assigned)
        elif event.key() == Qt.Key_F and gamepad.in_use():
            self._close(committed=self._assigned)
        elif event.key() == Qt.Key_X and gamepad.in_use():
            self.search.setFocus()
        event.accept()

    def _close(self, committed=False):
        if not committed and self._on_cancel is not None:
            self._on_cancel()
        if self._preview_holder is not None:
            reclaim = getattr(self._screen, "reclaim_stage", None)
            if callable(reclaim):
                reclaim()
        self._screen.removeEventFilter(self)
        self.hide()
        self.deleteLater()

    # ── mode / source ───────────────────────────────────────────────────
    def _resolve_stock(self, key):
        return stock_portrait_path(key, self._portraits_dir)

    def _resolve_custom(self, key):
        path = os.path.join(config.mod_data_directory, key)
        return path if os.path.isfile(path) else None

    def _resolve_referee(self, key):
        if isinstance(key, int):
            # the game's referees have no menu portrait: their head's own face
            return (self._resolve_stock(key)
                    or stock_head_path(key, os.path.join(config.temp_directory, "stock_heads")))
        return self._resolve_custom(key)

    def _resolver(self):
        return {"stock": self._resolve_stock, "referees": self._resolve_referee}.get(
            self._mode, self._resolve_custom)

    def _referee_entries(self):
        """The game's referee heads, then the mod's referee_*.big heads."""
        out = [{"id": f["id"], "name": f["name"].replace(" (referee)", ""), "where": "stock"}
               for f in load_stock_faces() if REFEREE_HEADS[0] <= f["id"] <= REFEREE_HEADS[1]]
        for rel in P.head_options(config.mod_data_directory):
            base = os.path.basename(rel)[:-4]
            if base.lower().startswith(REFEREE_PREFIX):
                out.append({"id": rel, "where": "custom",
                            "name": base[len(REFEREE_PREFIX):].replace("_", " ").title()})
        return out

    def _update_mode_chrome(self):
        self.search.setPlaceholderText(
            "search by id or player name…" if self._mode == "stock" else
            "search by name…" if self._mode == "referees" else "search by file name…")
        for f in self._filter_fields.values():
            f.setVisible(self._mode == "stock")

    def _on_mode_changed(self, mode):
        self._mode = mode
        self._update_mode_chrome()
        self._apply_search()

    # ── grid / search ────────────────────────────────────────────────────
    def _entries(self):
        query = self.search.text()
        if self._mode == "referees":
            q = query.strip().lower()
            return [e for e in self._referee_entries()
                    if not q or q in e["name"].lower() or q in str(e["id"]).lower()]
        if self._mode == "stock":
            filters = {name: f.value() for name, f in self._filter_fields.items()}
            return search_stock_faces(query, filters)
        q = query.strip().lower()
        out = []
        for rel in P.head_options(config.mod_data_directory):
            label = os.path.basename(rel).replace("head_", "Head ").replace(".big", "")
            if q and q not in label.lower() and q not in rel.lower():
                continue
            out.append({"id": rel, "name": label})
        return out

    def _load(self, folder):
        """Heads from disk into players/heads/, then shown in CUSTOM."""
        rels = load_from_disk(self, config.mod_data_directory, "players/heads", (".big",),
                              folder=folder, flatten=True)
        if not rels:
            return
        self.mode_seg.set_value("custom")
        self._mode = "custom"
        self.search.clear()
        self._update_mode_chrome()
        self._apply_search()
        self._arm(rels[0])

    def _apply_search(self):
        self._rebuild(self._entries())

    def _rebuild(self, entries):
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()                 # kept by the grid until deleted: it may be the one clicked
                w.deleteLater()
        self._cells = {}
        subtitle_of = ((lambda e: e["name"]) if self._mode == "stock" else
                       (lambda e: e["where"]) if self._mode == "referees" else
                       (lambda e: os.path.dirname(e["id"])))
        title_of = ((lambda e: e["id"]) if self._mode == "stock" else (lambda e: e["name"]))
        for i, entry in enumerate(entries):
            key = entry["id"]
            cell = _FaceCell(key, title_of(entry), subtitle_of(entry), selected=(key == self._current))
            cell.clicked.connect(lambda k=key: self._arm(k))
            cell.activated.connect(lambda k=key: self._arm(k, confirm=True))
            self._grid.addWidget(cell, i // COLUMNS, i % COLUMNS)
            self._cells[key] = cell
        total = (len(search_stock_faces("")) if self._mode == "stock"
                 else len(self._referee_entries()) if self._mode == "referees"
                 else len(P.head_options(config.mod_data_directory)))
        self.count_note.setText(f"{len(entries)} of {total} heads"
                                if len(entries) != total else f"{total} heads")
        QTimer.singleShot(0, self._load_visible)

    def _load_visible(self):
        # Layout activation is lazy — adding cells to the grid doesn't
        # position them immediately, only on Qt's own next internal
        # layout pass, and the QTimer.singleShot(0, ...) that schedules a
        # call here isn't guaranteed to run after that pass rather than
        # before it. When it runs first, every cell still reports its
        # layout's untouched default geometry (0,0,w,h) — so every one of
        # them "intersects" the viewport at (0,0) and this loads the
        # entire catalog at once instead of just what's on screen.
        # activate() alone turned out not to be enough on its own — the
        # grid's HOST widget (what the scroll area resizes to fit the
        # content, via setWidgetResizable(True)) hadn't been resized to
        # match yet either, a chicken-and-egg the two calls below
        # resolve: adjust the host to the now-activated layout's real
        # size hint, then activate again so cell positions are correct
        # against THAT.
        self._grid.activate()
        self.scroll.widget().adjustSize()
        self._grid.activate()
        viewport = self.scroll.viewport().rect()
        resolver = self._resolver()
        for key, cell in self._cells.items():
            if cell.has_thumb or cell.loading:
                continue
            top_left = cell.mapTo(self.scroll.viewport(), QPoint(0, 0))
            if not viewport.intersects(QRect(top_left, cell.size())):
                continue
            cell.loading = True
            job = _ThumbJob(key, resolver, self._thumb_dir, self._signals)
            self._active_jobs.add(job)
            self._pool.start(job)

    def _on_thumb_ready(self, key, data):
        cell = self._cells.get(key)
        if cell is None:
            return   # filtered out (a different search/mode) since the job started
        cell.set_thumb(data)

    def _arm(self, key, confirm=False):
        """A click assigns the head (the picker stays open to try others);
        a double-click assigns it and closes."""
        if key != self._current or not self._assigned:
            old = self._cells.get(self._current)
            if old is not None:
                old.set_selected(False)
            self._current = key
            cell = self._cells.get(key)
            if cell is not None:
                cell.set_selected(True)
            self._assigned = True
            self.picked.emit(str(key))
        if confirm:
            self._close(committed=True)
