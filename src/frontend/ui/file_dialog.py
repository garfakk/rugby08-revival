"""
ui/file_dialog.py — picking files, with a gamepad too
======================================================
The same four calls as QFileDialog's, for every file picker of the program.
With the keyboard or the mouse they open the system's own dialog. On a pad,
which can't drive that one, they open a plain list of folders and files inside
the window (PadFileBrowser).
"""
import fnmatch
import os
import re

from PyQt5 import sip
from PyQt5.QtCore import QDir, QEvent, QEventLoop, QStandardPaths, Qt
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from app import gamepad
from app.input import KEYMAP, Action
from ui.broadcast import Card, HintBar, display_label
from ui.form import SearchList
from ui.theme import ACCENT, FG_TERTIARY, T_LABEL, T_TITLE

OPEN, OPEN_MANY, FOLDER, SAVE = "open", "open many", "folder", "save"
_HERE = "__here__"
_UP = "__up__"


def patterns(name_filter):
    """The file name patterns of a QFileDialog filter: "Zip (*.zip);;All (*)"."""
    first = (name_filter or "").split(";;")[0]
    m = re.search(r"\(([^)]*)\)", first)
    return [p.lower() for p in m.group(1).split()] if m else ["*"]


class PadFileBrowser(QWidget):
    """Folders and files as one list over the dimmed window. `run()` gives the
    path picked (a list of them for OPEN_MANY), None when cancelled."""

    takes_keys = True           # over a panel with an OverlayNav

    def __init__(self, window, mode, title, start="", name_filter=""):
        super().__init__(window)
        self._before = QApplication.focusWidget()       # filling the list below takes the focus
        self.mode = mode
        self.patterns = patterns(name_filter)
        self.result = None
        self._ticked = []
        self._replace = False
        self._loop = QEventLoop(self)
        start = os.path.abspath(start or os.path.expanduser("~"))
        self.name = os.path.basename(start) if mode == SAVE else ""
        self.folder = start if os.path.isdir(start) else os.path.dirname(start)
        while not os.path.isdir(self.folder) and os.path.dirname(self.folder) != self.folder:
            self.folder = os.path.dirname(self.folder)

        self.card = Card(stripe=ACCENT, solid=True)
        self.card.setParent(self)
        v = QVBoxLayout(self.card)
        v.setContentsMargins(24, 18, 24, 10)
        v.setSpacing(8)
        v.addWidget(display_label(title, T_TITLE, QFont.Bold, track=0.8, upper=False))
        self.path_label = display_label("", T_LABEL, color=FG_TERTIARY, upper=False)
        row = QHBoxLayout()
        row.addWidget(self.path_label, stretch=1)
        v.addLayout(row)
        self.list = SearchList("filter")
        self.list.activated.connect(self._activate)
        v.addWidget(self.list, stretch=1)
        self.hints = HintBar(framed=False)
        v.addWidget(self.hints)
        window.installEventFilter(self)
        self._place()
        self.show_folder(self.folder)

    # ── the list ─────────────────────────────────────────────────────────
    @staticmethod
    def places():
        """Where the player's files usually are, then every drive."""
        found = [QStandardPaths.writableLocation(k) for k in
                 (QStandardPaths.DownloadLocation, QStandardPaths.DesktopLocation,
                  QStandardPaths.DocumentsLocation, QStandardPaths.PicturesLocation)]
        found += [os.path.expanduser("~")] + [d.absolutePath() for d in QDir.drives()]
        out = []
        for path in (os.path.normpath(p) for p in found if p):
            if os.path.isdir(path) and path not in out:
                out.append(path)
        return out

    def show_folder(self, folder, keep=None):
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
        except OSError:
            entries = None
        if entries is None:                 # no right to read it: stay
            self._say("This folder can't be opened")
            return
        self.folder = folder
        self._replace = False
        items = []
        if self.mode == FOLDER:
            items.append((_HERE, "USE THIS FOLDER", "", ACCENT, False))
        elif self.mode == SAVE:
            items.append((_HERE, f"SAVE HERE AS  {self.name}", "", ACCENT, False))
        if os.path.dirname(folder) != folder:
            items.append((_UP, "..", "", None, True))
        files = []
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                is_dir = entry.is_dir()
            except OSError:
                continue
            if is_dir:
                items.append((entry.path, entry.name, "FOLDER", None, False))
            elif self.mode in (OPEN, OPEN_MANY) and any(
                    fnmatch.fnmatch(entry.name.lower(), p) for p in self.patterns):
                files.append((entry.path, entry.name, "ADDED" if entry.path in self._ticked else "",
                              ACCENT if entry.path in self._ticked else None, False))
        self.list.clear_filter()
        self.list.set_items(items + files, keep_data=keep)
        if keep is None:
            self.list.set_highlight(0)
        self._say(folder)
        self._update_hints()
        self.list.setFocus()

    def _say(self, text):
        self.path_label.setText(self.path_label.fontMetrics().elidedText(
            text, Qt.ElideLeft, max(200, self.card.width() - 60)))

    def _update_hints(self):
        hints = [("A", "open"), ("←", "folder up"), ("X", "filter"), ("Y", "other places")]
        if self.mode == OPEN_MANY:
            n = len(self._ticked)
            hints = [("A", "add"), ("START", f"load {n}" if n else "load")] + hints[1:]
        self.hints.set_hints(hints + [("B", "cancel")])

    # ── choosing ─────────────────────────────────────────────────────────
    def _activate(self, data):
        if data == _UP:
            self.go_up()
        elif data == _HERE:
            self._use_here()
        elif os.path.isdir(data):
            self.show_folder(data)
        elif self.mode == OPEN_MANY:
            (self._ticked.remove if data in self._ticked else self._ticked.append)(data)
            self.show_folder(self.folder, keep=data)
        else:
            self._finish(data)

    def _use_here(self):
        if self.mode == FOLDER:
            self._finish(self.folder)
            return
        path = os.path.join(self.folder, self.name)
        if os.path.exists(path) and not self._replace:
            self._replace = True
            self._say(f"{self.name} exists: A again replaces it")
            return
        self._finish(path)

    def go_up(self):
        parent = os.path.dirname(self.folder)
        if parent != self.folder:
            self.show_folder(parent, keep=self.folder)

    def next_place(self):
        places = self.places()
        if places:
            i = places.index(self.folder) + 1 if self.folder in places else 0
            self.show_folder(places[i % len(places)])

    def _finish(self, result):
        self.result = result
        self._loop.quit()

    def run(self):
        before = self._before
        self.show()
        self.raise_()
        self.list.setFocus()
        self._loop.exec_()
        self.parentWidget().removeEventFilter(self)
        self.hide()
        self.deleteLater()
        if before is not None and not sip.isdeleted(before) and before.isVisible():
            before.setFocus()
        return self.result

    # ── keys, geometry ───────────────────────────────────────────────────
    def keyPressEvent(self, event):
        action = KEYMAP.get(event.key())
        if action == Action.BACK:
            self._finish(None)
        elif action == Action.NAV_LEFT:
            self.go_up()
        elif action == Action.NAV_RIGHT:
            data = self.list.highlighted_data()
            if data and data not in (_HERE, _UP) and os.path.isdir(data):
                self.show_folder(data)
        elif action == Action.ALT:
            self.list.begin_filter()
        elif action == Action.AUX:
            self.next_place()
        elif action == Action.ADVANCED and self._ticked:
            self._finish(list(self._ticked))
        event.accept()              # nothing reaches the screen behind

    def focusNextPrevChild(self, _forward):
        return True

    def eventFilter(self, _watched, event):
        if event.type() == QEvent.Resize:
            self._place()
        elif event.type() == QEvent.Close:
            self._finish(None)
        return False

    def _place(self):
        self.setGeometry(self.parentWidget().rect())
        self.card.setFixedSize(min(760, self.width() - 40), min(620, self.height() - 40))
        self.card.move((self.width() - self.card.width()) // 2, (self.height() - self.card.height()) // 2)

    def mousePressEvent(self, event):
        event.accept()

    def paintEvent(self, _event):
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, 170))


def _browse(parent, mode, title, start, name_filter=""):
    return PadFileBrowser(parent.window(), mode, title, start, name_filter).run()


class FileDialog:
    """QFileDialog's static calls, same arguments and results."""

    @staticmethod
    def getOpenFileName(parent, title, start="", name_filter=""):
        if gamepad.in_use():
            return _browse(parent, OPEN, title, start, name_filter) or "", name_filter
        return QFileDialog.getOpenFileName(parent, title, start, name_filter)

    @staticmethod
    def getOpenFileNames(parent, title, start="", name_filter=""):
        if gamepad.in_use():
            return _browse(parent, OPEN_MANY, title, start, name_filter) or [], name_filter
        return QFileDialog.getOpenFileNames(parent, title, start, name_filter)

    @staticmethod
    def getExistingDirectory(parent, title, start=""):
        if gamepad.in_use():
            return _browse(parent, FOLDER, title, start) or ""
        return QFileDialog.getExistingDirectory(parent, title, start)

    @staticmethod
    def getSaveFileName(parent, title, start="", name_filter=""):
        if gamepad.in_use():
            return _browse(parent, SAVE, title, start, name_filter) or "", name_filter.split(";;")[0]
        return QFileDialog.getSaveFileName(parent, title, start, name_filter)
