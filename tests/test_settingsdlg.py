"""WP25: settings dialog with input validation; repair of a hand-edited ncmd.ini."""
import sys

import pytest
from PySide6.QtWidgets import QDialogButtonBox

from ncmd import main, settingsdlg
from ncmd.settingsdlg import SettingsDialog, check_dir, check_editor
from test_main import win  # noqa: F401 (fixture)
from test_settings import shown


@pytest.mark.parametrize("text, ok", [
    ("", True),
    ("sh", True),
    ("sh -c 'x y'", True),
    (sys.executable, True),
    ("no-such-editor-xyz", False),
    ("/no/such/editor", False),
    ("/etc/hostname", False),  # exists, not executable
    ("code 'unclosed", False),
])
def test_check_editor(text, ok):
    assert (check_editor(text) == "") is ok


def test_check_dir(tmp_path):
    assert check_dir("") == "" and check_dir(str(tmp_path)) == "" and check_dir("~") == ""
    assert check_dir("relative/dir") == "Use an absolute path"
    assert check_dir(str(tmp_path / "missing")).startswith("Not a directory")
    (tmp_path / "f").write_text("")
    assert check_dir(str(tmp_path / "f")).startswith("Not a directory")


def ok_button(d):
    return d.buttons.button(QDialogButtonBox.Ok)


def test_invalid_input_blocks_ok(qapp, tmp_path):
    s = main.settings()
    d = SettingsDialog(s, False)
    editor, err = d.fields["editor"][0], d.fields["editor"][2]
    assert ok_button(d).isEnabled()
    editor.setText("no-such-editor-xyz")
    assert not ok_button(d).isEnabled() and "Command not found" in err.text()
    d.accept()  # Enter must not save either
    assert not s.contains("editor")
    editor.setText("sh")
    d.fields["left/start"][0].setText(str(tmp_path / "missing"))
    assert not ok_button(d).isEnabled() and not d.fields["left/start"][2].isHidden()


def test_valid_input_saved_and_empty_removed(qapp, tmp_path):
    s = main.settings()
    s.setValue("right/start", str(tmp_path))
    d = SettingsDialog(s, False)
    d.fields["editor"][0].setText("sh -e")
    d.fields["left/start"][0].setText(str(tmp_path))
    d.fields["right/start"][0].setText("")
    d.hidden.setChecked(True)
    assert not d.verify_copy.isChecked()  # WP81: default off
    d.verify_copy.setChecked(True)
    d.accept()
    s = main.settings()
    assert s.value("verify_copy", type=bool) and SettingsDialog(s, False).verify_copy.isChecked()
    assert s.value("editor") == "sh -e" and s.value("left/start") == str(tmp_path)
    assert not s.contains("right/start")
    assert s.value("show_hidden", type=bool)


def test_no_text_cut_off_at_the_smallest_width(qapp):
    d = SettingsDialog(main.settings(), False)
    d.show()
    d.resize(d.minimumWidth(), d.height())
    qapp.processEvents()
    for box in (d.hidden, d.about_at_start, d.git_status, d.verify_copy):
        assert box.width() >= box.sizeHint().width(), box.text()
    d.close()


def test_cancel_keeps_old_values(qapp):
    s = main.settings()
    s.setValue("editor", "sh")
    d = SettingsDialog(s, False)
    d.fields["editor"][0].setText("ls")
    d.reject()
    assert main.settings().value("editor") == "sh"


def test_dialog_applies_hidden_at_once(win, monkeypatch):
    def fake_exec(dialog):
        dialog.hidden.setChecked(True)
        dialog.accept()
        return True

    monkeypatch.setattr(SettingsDialog, "exec", fake_exec)
    win.edit_settings()
    assert win.left.show_hidden and win.right.show_hidden


def test_fixed_start_dir_beats_last_used(qapp, tree):
    shown(str(tree / "sub"), str(tree / "zdir")).close()
    main.settings().setValue("left/start", str(tree))
    w = main.MainWindow()
    try:
        assert w.left.cwd == str(tree) and w.right.cwd == str(tree / "zdir")
    finally:
        w.close()


def test_broken_ini_values_reset_logged_and_shown(qapp, tree, caplog):
    s = main.settings()
    for key, value in (("editor", "no-such-editor-xyz"), ("left/start", "/no/such/dir"),
                       ("left/sort_column", "banana"), ("right/sort_order", "7")):
        s.setValue(key, value)
    s.sync()
    w = main.MainWindow(str(tree), str(tree))
    try:
        s = main.settings()
        assert not any(s.contains(k) for k in ("editor", "left/start", "left/sort_column", "right/sort_order"))
        assert w.left.status.text().startswith("Invalid settings reset to defaults: editor: Command not found")
        assert "Invalid setting reset to default: left/sort_column" in caplog.text
        assert w.left.view.header().sortIndicatorSection() == 0
    finally:
        w.close()


def test_repair_keeps_valid_values():
    s = main.settings()
    s.setValue("editor", "sh")
    s.setValue("left/sort_column", 2)
    assert settingsdlg.repair(s) == []
    assert s.value("editor") == "sh" and str(s.value("left/sort_column")) == "2"
