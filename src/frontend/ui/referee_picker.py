"""ui/referee_picker.py — the match-setup referee rows (referee, referee kit):
arrows step through the choices as on any row, and a click opens the list
with the one under the cursor shown in 3D above it: a referee with his stats
(ui/referee_card.py), the kits by competition with a small shirt each."""
from PyQt5.QtWidgets import QHBoxLayout, QWidget

from shared.log import get_logger
from ui.broadcast import SelectorRow
from ui.theme import DROPDOWN_BORDER

log = get_logger(__name__)

PREVIEW_H = 210
LIST_H = 330
STAGE_W = 220


class RefereeRow(SelectorRow):
    """`preview(value)` gives the (head, front, back) files to show for a
    value (backend.referee.preview_files), or None for nothing to show (a
    referee drawn at random)."""

    def __init__(self, label, preview, display=lambda v: v[1], parent=None):
        super().__init__(label, display=display, parent=parent)
        self._preview = preview
        # Optional, for the list: stats(value) -> a referee's record (None:
        # nothing to say); section(value) -> title of its group ("" = none);
        # name(value) -> its name in the group; icon(value) -> QPixmap
        self.stats = self.section = self.name = self.icon = None
        self.set_force_popup(True)

    def _open_popup(self):
        if self._mirror or self._disabled or not self._values or self._free_text is not None:
            return
        from ui.dropdown import PopupList          # deferred: ui.dropdown imports ui.broadcast
        from ui.player_stage import KitStage       # GL stack only when actually opened
        from ui.referee_card import RefereeStats
        screen = self.window()
        room = max(140, min(LIST_H, screen.height() - PREVIEW_H - 60))
        popup = PopupList(screen, width=max(540 if self.stats else 340, self.width()), height=room + 78,
                          own_keys=True, show_title=False, list_bg=DROPDOWN_BORDER)
        holder = QWidget()
        holder.setFixedHeight(PREVIEW_H)
        h = QHBoxLayout(holder)
        h.setContentsMargins(0, 4, 8, 4)
        h.setSpacing(14)
        stage = KitStage(default_yaw=15.0)
        h.addWidget(stage, 1)
        card = None
        if self.stats:
            stage.setFixedWidth(STAGE_W)
            card = RefereeStats()
            keep = card.sizePolicy()
            keep.setRetainSizeWhenHidden(True)
            card.setSizePolicy(keep)
            h.addWidget(card, 2)
        popup.set_toolbar_widget(holder)
        shown = [None]

        def show(value):
            if card is not None:
                record = self.stats(value) if value is not None else None
                card.setVisible(record is not None)
                card.set_record(record)
            files = self._preview(value) if value is not None else None
            if files == shown[0]:
                return
            shown[0] = files
            if not files or not files[1]:
                stage.set_placeholder("RANDOM" if files is None else "NO PREVIEW")
                stage._show_flat()
                return
            head, front, back = files
            try:
                stage.update_kit(None, front, back, None, head_path=head or None)
            except Exception as e:
                log.warning(f"referee preview failed: {e}")

        current = self.current()
        current_i, rows, section = None, 0, ""
        for value in self._values:
            title = self.section(value) if self.section else ""
            if title and title != section:
                popup.add_row(title.upper(), None, disabled=True)
                rows += 1
            section = title
            popup.add_row((self.name or self._display)(value).upper(), value, selected=(value == current),
                          icon=self.icon(value) if self.icon else None)
            if value == current:
                current_i = rows
            rows += 1
        popup.size_to(rows)
        popup.hovered.connect(show)
        popup.picked.connect(self._on_popup_picked)
        popup.closed.connect(self._on_popup_closed)
        popup.open_at(self, screen, gap=0, own_toggle=True)
        if current_i is not None:
            popup.set_highlight(current_i, scroll=True)
        show(current)
        self._popup = popup
        self._popup_open = True
        self.update()
