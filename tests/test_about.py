"""About dialog: logo, name and version; closes itself at start; opened from the settings dialog."""
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel

from conftest import wait_until
from ncmd import about, applog, main
from ncmd.settingsdlg import SettingsDialog
from test_main import win  # noqa: F401 (fixture)


def texts(dialog):
    return " ".join(label.text() for label in dialog.findChildren(QLabel))


def test_logo_and_version(win):  # noqa: F811
    assert not about.logo().isNull()
    d = about.show(win)
    assert d.isVisible() and "NiceCMD" in texts(d) and f"Version {applog.version()}" in texts(d)
    d.reject()


def test_start_dialog_closes_itself_and_keeps_focus(win):  # noqa: F811
    d = about.show(win, timeout=100)
    assert d.isVisible()
    QApplication.processEvents()
    assert QApplication.activeWindow() is win  # typing at start still goes to the panels
    wait_until(lambda: not d.isVisible())


def test_start_window_can_be_turned_off(qapp):
    s = main.settings()
    d = SettingsDialog(s, False)
    assert d.about_at_start.isChecked()  # default: on
    d.about_at_start.setChecked(False)
    d.accept()
    assert s.value("about_at_start", True, type=bool) is False
    assert not SettingsDialog(s, False).about_at_start.isChecked()


def test_settings_button_opens_about(qapp):
    s = SettingsDialog(main.settings(), False)
    button = next(b for b in s.buttons.buttons() if s.buttons.buttonRole(b) == QDialogButtonBox.ActionRole)
    assert button.text() == "About NiceCMD…"
    button.click()
    dialogs = [w for w in QApplication.topLevelWidgets() if w.windowTitle() == "About NiceCMD" and w.isVisible()]
    assert dialogs
    dialogs[0].reject()
