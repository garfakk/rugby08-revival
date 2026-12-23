"""app/screen_base.py — common keyboard/focus wiring every screen shares."""
from PyQt5 import sip
from PyQt5.QtWidgets import QWidget, QApplication, QAbstractButton, QScrollArea
from PyQt5.QtCore import Qt, QObject, QEvent, QTimer

from app.input import Action, KEYMAP, FocusManager, nearest_in_direction, reveal


_ARROWS = (Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right)


class _PassKeysOn(QObject):
    """On a scroll area: the keys of a widget inside it that the widget left
    unused go on to the screen instead of scrolling the area, so the arrows
    (and a pad) move the focus out of a card list rather than scrolling it.
    The area still scrolls when it has the focus itself, as far as it goes."""

    @staticmethod
    def _scrolls(area, key):
        bar = area.verticalScrollBar() if key in (Qt.Key_Up, Qt.Key_Down) else area.horizontalScrollBar()
        return bar.value() > bar.minimum() if key in (Qt.Key_Up, Qt.Key_Left) else bar.value() < bar.maximum()

    def eventFilter(self, area, event):
        if event.type() == QEvent.KeyPress and event.key() in KEYMAP:
            focus = QApplication.focusWidget()
            if focus is not None and focus is not area and area.isAncestorOf(focus):
                event.ignore()          # skips the area, carries on to its parent
                return True
            if focus is area and event.key() in _ARROWS and not self._scrolls(area, event.key()):
                event.ignore()          # nothing more to show that way: out of the area
                return True
        return False


_PASS_KEYS_ON = _PassKeysOn()


def pass_keys_through_scroll_areas(root):
    """Install _PassKeysOn on every scroll area under `root` (once each)."""
    for area in root.findChildren(QScrollArea):
        if not area.property("passesKeysOn"):
            area.setProperty("passesKeysOn", True)
            area.installEventFilter(_PASS_KEYS_ON)


class Screen(QWidget):
    """Base class for every top-level screen. Handles arrow-key navigation
    (via FocusManager) and Enter/Space/Escape uniformly, so each screen only
    has to register its focusable widgets and handle ALT/AUX/ADVANCED if it
    uses them."""

    def __init__(self, on_back=None, parent=None):
        super().__init__(parent)
        self.focus = FocusManager()
        self.on_back_cb = on_back
        self.setFocusPolicy(Qt.StrongFocus)

    def showEvent(self, event):
        # Scroll areas filled after construction (lists rebuilt on show) too
        pass_keys_through_scroll_areas(self)
        super().showEvent(event)

    def on_show(self):
        # Park focus on the screen itself, not its first widget: a focused
        # widget is drawn red, so focusing one on arrival highlighted a button
        # nobody had picked. Keys still reach keyPressEvent from here, and the
        # first arrow press lands on the first widget (FocusManager.move).
        self.setFocus(Qt.OtherFocusReason)

    def panel_focus(self, panel, is_open):
        """A side panel slid in or out: while it is open the arrows stay in it;
        closed, the focus goes back to where it was."""
        focus = QApplication.focusWidget()
        self.focus.pop_scope(panel)
        if is_open:
            self._panel_from = focus
            self.focus.push_scope(panel)
            self.setFocus(Qt.OtherFocusReason)
            if focus is not None and focus is not self:     # keyboard or pad: straight to its first row
                QTimer.singleShot(0, lambda: self._enter_panel(panel))
        else:
            back, self._panel_from = getattr(self, "_panel_from", None), None
            alive = back is not None and not sip.isdeleted(back) and back.isVisible()
            (back if alive else self).setFocus(Qt.OtherFocusReason)

    def _enter_panel(self, panel):
        if sip.isdeleted(panel) or not panel.isVisible() or QApplication.focusWidget() is not self:
            return
        rows = self.focus.alive()
        if rows:
            first = nearest_in_direction(None, rows, Action.NAV_DOWN)
            first.setFocus()
            reveal(first)

    def remove_focused_row(self):
        """Y: press the remove button (property removesRow) of the row holding
        the focus — it sits past the row's fields, which keep Left/Right for
        their values, so the arrows can't reach it."""
        w = QApplication.focusWidget()
        while w is not None and w is not self:
            for button in w.findChildren(QAbstractButton, options=Qt.FindDirectChildrenOnly):
                if button.property("removesRow") and button.isVisible() and button.isEnabled():
                    # the focus goes to what is above the row, chosen before it goes
                    others = [o for o in self.focus.alive() if not (o is w or w.isAncestorOf(o))]
                    target = nearest_in_direction(QApplication.focusWidget(), others + [QApplication.focusWidget()],
                                                  Action.NAV_UP)
                    button.click()
                    if target is not None:
                        target.setFocus()
                        reveal(target)
                    return True
            w = w.parentWidget()
        return False

    def scroll_page(self, action):
        """Up / Down with no control that way: scroll the page (text, statistics)."""
        key = {Action.NAV_UP: Qt.Key_Up, Action.NAV_DOWN: Qt.Key_Down}.get(action)
        if key is None:
            return
        areas = [a for a in self.findChildren(QScrollArea)
                 if a.isVisible() and not a.visibleRegion().isEmpty() and _PassKeysOn._scrolls(a, key)]
        if areas:
            bar = max(areas, key=lambda a: a.width() * a.height()).verticalScrollBar()
            bar.setValue(bar.value() + (1 if key == Qt.Key_Down else -1) * max(40, bar.pageStep() // 4))

    def focusNextPrevChild(self, forward):
        """Tab / Shift+Tab (a pad's triggers): the screen's own controls, in
        reading order, not every widget Qt could focus."""
        return self.focus.step(1 if forward else -1) is not None

    def keyPressEvent(self, event):
        action = KEYMAP.get(event.key())
        # a screen without tabs: LB / RB go to the column on the left / right,
        # also from a row that keeps Left / Right for its value
        action = {Action.TAB_PREV: Action.NAV_LEFT, Action.TAB_NEXT: Action.NAV_RIGHT}.get(action, action)
        if action in (Action.NAV_UP, Action.NAV_DOWN, Action.NAV_LEFT, Action.NAV_RIGHT):
            if self.focus.move(action) is None:
                self.scroll_page(action)
            event.accept()
            return
        if action == Action.CONFIRM:
            w = QApplication.focusWidget()
            if isinstance(w, QAbstractButton):
                w.click()
                event.accept()
                return
        if action == Action.AUX and self.remove_focused_row():
            event.accept()
            return
        if action == Action.BACK and self.on_back_cb:
            self.on_back_cb()
            event.accept()
            return
        super().keyPressEvent(event)
