"""screens/about.py — About screen

The mod's name and version, then the credits read from CREDITS.MD (src/):
its opening paragraphs, a heading per top-level "- Topic: ..." item with
its sub-items as lines under it, one column, and the closing paragraph as
small print at the bottom. Links open in the browser.
"""
import html
import re
import sys
from pathlib import Path

from PyQt5.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

sys.path.append(str(Path(__file__).parent.parent.parent))
from shared.config import config
from shared.version import APP_VERSION
from app.input import Action, KEYMAP
from app.screen_base import Screen
from ui.broadcast import HintBar, display_label, eyebrow_label, page_header, scroll_wrap
from ui.editor_kit import Note
from ui import skin
from ui.theme import (ACCENT, DIVIDER, FG_MUTED, FG_PRIMARY, FG_SECONDARY, FG_TERTIARY, INFO,
                      PAGE_MARGIN, T_LABEL, T_SMALL)

SCROLL_STEP = 120       # px per Up/Down
CONTENT_WIDTH = 860

CREDITS_PATH = Path(config.mod_src_directory) / "CREDITS.MD"

_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
# "Topic (note): text" — the topic of a top-level credits item
_TOPIC = re.compile(r"^([^:\[\(]+?)\s*(?:\((.*)\))?\s*:\s*(.*)$")
# "Lead: text" — a short plain lead of a sub-item ("2021-2025", "Interface")
_LEAD = re.compile(r"^([^:\[\]\(\)]{1,32}):\s+(.+)$")
_MUSIC = re.compile(r"^Title:\s*(.+?)\s*,\s*Artist:\s*(.+?)\s*,\s*License:\s*(.+)$")


def inline_html(text):
    """CREDITS.MD inline markdown (links only) as rich text."""
    out, pos = [], 0
    for m in _LINK.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        out.append(f"<a href=\"{html.escape(m.group(2))}\" style=\"color:{INFO};"
                   f" text-decoration:none;\">{html.escape(m.group(1))}</a>")
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out).strip()


def parse_credits(text):
    """(intro paragraphs, [(topic, note, text, [sub-items])], closing
    paragraphs) from CREDITS.MD. A "Credits:" line alone is dropped."""
    intro, sections, outro = [], [], []
    para = []

    def flush():
        if para:
            (outro if sections else intro).append(" ".join(para))
            para.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if stripped.startswith("- "):
            flush()
            item = stripped[2:].strip()
            if line.startswith((" ", "\t")) and sections:
                sections[-1][3].append(item)
                continue
            m = _TOPIC.match(item)
            if m:
                sections.append((m.group(1).strip(), m.group(2) or "", m.group(3).strip(), []))
            else:
                sections.append(("", "", item, []))
            continue
        if stripped.rstrip(":").lower() == "credits" and not sections:
            flush()
            continue
        para.append(stripped)
    flush()
    return intro, sections, outro


def item_html(item):
    """One credits line: a music track as title · artist · licence, else a
    short lead ("2021-2025:") in bold."""
    m = _MUSIC.match(item)
    if m:
        return (f"<span style=\"color:{FG_PRIMARY};\">{inline_html(m.group(1))}</span>"
                f"<br><span style=\"color:{FG_TERTIARY};\">{inline_html(m.group(2))}"
                f"  ·  {inline_html(m.group(3))}</span>")
    m = _LEAD.match(item)
    if m and not m.group(2).startswith("//"):
        return (f"<b style=\"color:{FG_PRIMARY};\">{html.escape(m.group(1))}</b>"
                f"&nbsp;&nbsp;{inline_html(m.group(2))}")
    return inline_html(item)


def _rich(text, color=FG_SECONDARY, size=T_LABEL):
    label = Note(text, color=color, size=size)
    label.setTextFormat(Qt.RichText)
    label.setOpenExternalLinks(True)
    label.setTextInteractionFlags(Qt.TextBrowserInteraction)
    label.setFocusPolicy(Qt.NoFocus)        # Up/Down scroll the page
    return label


def _section(layout, topic, note, text, items):
    """One credits topic: a red heading over a hairline, then its lines."""
    head = QHBoxLayout()
    head.setSpacing(10)
    head.addWidget(eyebrow_label(topic, color=ACCENT, size=11))
    if note:
        head.addWidget(_rich(inline_html(note), color=FG_TERTIARY, size=T_SMALL), stretch=1)
    else:
        head.addStretch(1)
    layout.addSpacing(18)
    layout.addLayout(head)
    rule = QWidget()
    rule.setFixedHeight(1)
    rule.setStyleSheet(f"background: {DIVIDER};")
    layout.addWidget(rule)
    layout.addSpacing(4)
    for line in ([inline_html(text)] if text else []) + [item_html(i) for i in items]:
        layout.addWidget(_rich(line, size=12))


class AboutScreen(Screen):
    """Up/Down scroll the credits; A or B goes back."""

    def __init__(self, back_callback):
        super().__init__(on_back=back_callback)
        self.back_callback = back_callback
        self._init_ui()

    def keyPressEvent(self, event):
        action = KEYMAP.get(event.key())
        if action in (Action.NAV_UP, Action.NAV_DOWN):
            bar = self.scroll.verticalScrollBar()
            bar.setValue(bar.value() + (SCROLL_STEP if action == Action.NAV_DOWN else -SCROLL_STEP))
        elif action == Action.CONFIRM:
            self.back_callback()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(page_header("About", on_back=self.back_callback))

        content = QWidget()
        content.setMaximumWidth(CONTENT_WIDTH)
        content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        skin.on_panel(content, "aboutPanel")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(PAGE_MARGIN, 30, PAGE_MARGIN, 96)   # clear of the now-playing card
        cl.setSpacing(6)

        try:
            intro, sections, outro = parse_credits(CREDITS_PATH.read_text(encoding="utf-8"))
        except OSError:
            intro, sections, outro = [f"Credits file not found: {CREDITS_PATH}"], [], []

        self._hero(cl, intro)
        for section in sections:
            _section(cl, *section)
        cl.addSpacing(26)
        for paragraph in outro:
            cl.addWidget(_rich(inline_html(paragraph), color=FG_MUTED, size=T_SMALL))
        cl.addStretch(1)

        inner = QWidget()
        center = QHBoxLayout(inner)
        center.setContentsMargins(0, 0, 0, 0)
        center.addStretch()
        center.addWidget(content, stretch=1)
        center.addStretch()
        scroll = self.scroll = scroll_wrap(inner, horizontal=False)
        scroll.setFocusPolicy(Qt.NoFocus)       # the screen takes the keys
        root.addWidget(scroll, stretch=1)

        hints = HintBar()
        hints.set_hints([("↕", "scroll"), ("B", "back")])
        root.addWidget(hints)

    @staticmethod
    def _hero(layout, intro):
        """RUGBY 08 / REVIVAL with the version beside it, then the opening
        paragraphs."""
        brand = QHBoxLayout()
        brand.setSpacing(18)
        brand.addWidget(display_label("RUGBY 08", 40, QFont.Bold, track=2.5), alignment=Qt.AlignBottom)
        tag = QVBoxLayout()
        tag.setSpacing(2)
        tag.addStretch(1)
        tag.addWidget(display_label("REVIVAL", 14, QFont.DemiBold, track=6.0, color=ACCENT))
        tag.addWidget(eyebrow_label(f"Version {APP_VERSION}", color=FG_TERTIARY, size=10))
        brand.addLayout(tag)
        brand.addStretch(1)
        layout.addLayout(brand)
        layout.addSpacing(12)
        for paragraph in intro:
            layout.addWidget(_rich(inline_html(paragraph), color=FG_PRIMARY, size=13))


AboutMenu = AboutScreen
