"""An error in a click or a timer is logged, it doesn't close the program."""
import main


class _Window(main.MainWindow):
    def __init__(self, done):
        main.QMainWindow.__init__(self)
        self._boot_done = done


def _raise(monkeypatch, done):
    ended = []
    monkeypatch.setattr(main.os, "_exit", ended.append)
    monkeypatch.setattr(main.QMessageBox, "critical", lambda *a: ended.append(a[-1]))
    window = _Window(done)
    monkeypatch.setattr(main.QApplication.instance(), "topLevelWidgets", lambda: [window], raising=False)
    main._keep_running(KeyError, KeyError("bug"), None)
    return ended


def test_carries_on_once_started(qapp, monkeypatch, capsys):
    assert _raise(monkeypatch, True) == []
    assert "bug" in capsys.readouterr().err


def test_a_failed_start_says_so(qapp, monkeypatch):
    assert _raise(monkeypatch, False) == ["Rugby 08 Revival can't start:\nKeyError: 'bug'", 1]
