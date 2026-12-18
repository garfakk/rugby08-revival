"""
ui/i18n_qt.py — every text the screens show, in the chosen language.

The screens are written with English texts. install() wraps the Qt calls that
put a text on screen (QLabel.setText, a button's text, tooltips, combo box
items, QPainter.drawText, the font metrics measuring a text before it is
drawn...) so the text goes through shared.i18n.tr() on its way to Qt. The
calls that read a text back (QLabel.text(), QComboBox.currentText()...)
give the English text again, so the code comparing texts keeps working.

Installed once, at startup, before any screen is built, and only for a
language other than English: English runs Qt untouched.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from shared import i18n

_installed = False


def _t(value):
    return i18n.tr(value) if isinstance(value, str) else value


def _tl(values):
    if isinstance(values, (list, tuple)):
        return type(values)(_t(v) for v in values) if isinstance(values, tuple) else [_t(v) for v in values]
    return values


def _wrap_args(cls, name, positions=None, lists=()):
    """cls.name with its text argument translated: the first str argument
    (those at `positions` when given), and the list arguments at `lists`.
    Only the first: a later one is item data (QComboBox.addItem(text, data)),
    never shown."""
    orig = getattr(cls, name, None)
    if orig is None:
        return

    def wrapper(self, *args, **kwargs):
        if args:
            args = list(args)
            first = True
            for i, a in enumerate(args):
                if i in lists:
                    args[i] = _tl(a)
                elif isinstance(a, str) and (i in positions if positions is not None else first):
                    args[i] = i18n.tr(a)
                    first = False
        for k in ("text", "title", "label", "caption", "toolTip"):
            if isinstance(kwargs.get(k), str):
                kwargs[k] = i18n.tr(kwargs[k])
        return orig(self, *args, **kwargs)

    wrapper.__name__ = name
    wrapper._i18n_orig = orig
    setattr(cls, name, wrapper)


def _wrap_static(cls, name, positions):
    orig = getattr(cls, name, None)
    if orig is None:
        return

    def wrapper(*args, **kwargs):
        args = [i18n.tr(a) if isinstance(a, str) and i in positions else a for i, a in enumerate(args)]
        return orig(*args, **kwargs)

    wrapper.__name__ = name
    setattr(cls, name, staticmethod(wrapper))


def _wrap_result(cls, name):
    """cls.name giving the English text back for a translated one."""
    orig = getattr(cls, name, None)
    if orig is None:
        return

    def wrapper(self, *args, **kwargs):
        return i18n.original(orig(self, *args, **kwargs))

    wrapper.__name__ = name
    setattr(cls, name, wrapper)


def _wrap_metrics(cls):
    for name in ("horizontalAdvance", "width", "boundingRect", "tightBoundingRect", "size"):
        _wrap_args(cls, name)
    orig = cls.elidedText

    def elided(self, text, *args, **kwargs):
        return orig(self, _t(text), *args, **kwargs)
    cls.elidedText = elided


def install():
    """Wrap Qt's text calls (once). Nothing to do for English."""
    global _installed
    if _installed or i18n.language() == "en":
        return
    _installed = True
    W, G, C = QtWidgets, QtGui, QtCore

    # constructors taking a text
    for cls in (W.QLabel, W.QPushButton, W.QCheckBox, W.QRadioButton, W.QGroupBox,
                W.QTableWidgetItem, W.QListWidgetItem, G.QStandardItem, W.QAction, W.QMenu):
        _wrap_args(cls, "__init__")
    _wrap_args(W.QTreeWidgetItem, "__init__", positions=(), lists=(0, 1))
    _wrap_args(W.QMessageBox, "__init__", positions=(1, 2))

    # setters
    for cls, names in (
        (W.QLabel, ("setText",)),
        (W.QAbstractButton, ("setText",)),
        (W.QWidget, ("setToolTip", "setWindowTitle", "setStatusTip", "setWhatsThis", "setAccessibleName")),
        (W.QLineEdit, ("setPlaceholderText",)),
        (W.QTextEdit, ("setPlaceholderText", "setHtml")),
        (W.QPlainTextEdit, ("setPlaceholderText",)),
        (W.QComboBox, ("addItem", "insertItem", "setItemText", "setCurrentText", "findText",
                       "setPlaceholderText")),
        (W.QTabWidget, ("addTab", "insertTab", "setTabText", "setTabToolTip")),
        (W.QTabBar, ("addTab", "insertTab", "setTabText", "setTabToolTip")),
        (W.QGroupBox, ("setTitle",)),
        (W.QMessageBox, ("setText", "setInformativeText", "setDetailedText", "addButton")),
        (W.QAction, ("setText", "setToolTip", "setIconText")),
        (W.QMenu, ("addAction", "addMenu", "setTitle", "addSection")),
        (W.QTableWidgetItem, ("setText", "setToolTip")),
        (W.QListWidgetItem, ("setText", "setToolTip")),
        (W.QTreeWidgetItem, ("setText", "setToolTip")),
        (G.QStandardItem, ("setText", "setToolTip")),
        (W.QListWidget, ("addItem", "insertItem", "findItems")),
        (W.QProgressBar, ("setFormat",)),
        (W.QAbstractSpinBox, ("setSpecialValueText",)),
        (W.QSpinBox, ("setSuffix", "setPrefix")),
        (W.QDoubleSpinBox, ("setSuffix", "setPrefix")),
        (W.QTreeWidget, ("setHeaderLabel",)),
        (G.QPainter, ("drawText",)),
        (G.QPainterPath, ("addText",)),
        (G.QStaticText, ("setText", "__init__")),
        (G.QTextDocument, ("setHtml", "setPlainText")),
    ):
        for name in names:
            _wrap_args(cls, name)
    _wrap_args(W.QComboBox, "addItems", positions=(), lists=(0,))
    _wrap_args(W.QComboBox, "insertItems", positions=(), lists=(1,))
    _wrap_args(W.QListWidget, "addItems", positions=(), lists=(0,))
    _wrap_args(W.QTableWidget, "setHorizontalHeaderLabels", positions=(), lists=(0,))
    _wrap_args(W.QTableWidget, "setVerticalHeaderLabels", positions=(), lists=(0,))
    _wrap_args(W.QTreeWidget, "setHeaderLabels", positions=(), lists=(0,))
    _wrap_args(G.QStandardItemModel, "setHorizontalHeaderLabels", positions=(), lists=(0,))
    _wrap_metrics(G.QFontMetrics)
    _wrap_metrics(G.QFontMetricsF)

    # static dialogs: (title, text) after the parent
    for name in ("information", "warning", "question", "critical", "about"):
        _wrap_static(W.QMessageBox, name, positions=(1, 2))
    for name in ("getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory"):
        _wrap_static(W.QFileDialog, name, positions=(1, 3))
    for name in ("getText", "getItem", "getInt", "getDouble", "getMultiLineText"):
        _wrap_static(W.QInputDialog, name, positions=(1, 2))
    _wrap_static(W.QToolTip, "showText", positions=(1,))

    # getters: the English text back
    for cls, names in (
        (W.QLabel, ("text",)),
        (W.QAbstractButton, ("text",)),
        (W.QWidget, ("toolTip", "windowTitle")),
        (W.QComboBox, ("currentText", "itemText")),
        (W.QTabWidget, ("tabText",)),
        (W.QTabBar, ("tabText",)),
        (W.QGroupBox, ("title",)),
        (W.QAction, ("text",)),
        (W.QMenu, ("title",)),
        (W.QTableWidgetItem, ("text",)),
        (W.QListWidgetItem, ("text",)),
        (W.QTreeWidgetItem, ("text",)),
        (G.QStandardItem, ("text",)),
        (W.QMessageBox, ("text", "informativeText")),
    ):
        for name in names:
            _wrap_result(cls, name)


def installed():
    return _installed
