"""WP84: user commands (F12). The commands are small Python scripts, so the tests run on all three systems."""
import json
import os
import sys

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QMessageBox

from conftest import posix_only, wait_until
from ncmd import usercmd
from ncmd.settingsdlg import save_list
from test_dnd import B_TXT, popup_closer, row
from test_main import win  # noqa: F401 (fixture)

PY = f'"{sys.executable}"'


def script(folder, text):
    """-> start of a command line that runs this Python code"""
    path = folder / "script.py"
    path.write_text("import sys, os, time\n" + text, encoding="utf-8")
    return f'{PY} "{path}"'


def run(win, command, output=False):
    win.run_command({"name": "Test", "command": command, "output": output})


def windows(win):
    return win.findChildren(usercmd.OutputWindow)


def ended(window):
    wait_until(lambda: window.code is not None, 15)


def test_expand_keeps_every_file_one_argument():
    files = ["/x/a b.txt", "/x/it's \"q\".txt", "/x/a;rm -rf.txt", "/x/100%d.txt", "/x/$(id).txt"]
    assert usercmd.expand("tool -o %F end", None, files, "/h", "/o") == ["tool", "-o", *files, "end"]
    assert usercmd.expand("tool --in=%F", None, files[:2], "/h", "/o") == ["tool", "--in=" + files[0], "--in=" + files[1]]
    for file in files:
        assert usercmd.expand('tool "%f" %f.bak', file, [], "/h", "/o") == ["tool", file, file + ".bak"]
    assert usercmd.expand("tool %d %D/x 5%% %%f %x", None, [], "/h h", "/o") == ["tool", "/h h", "/o/x", "5%", "%f", "%x"]
    assert usercmd.expand("tool", "/x/a", ["/x/a"], "/h", "/o") == ["tool"]  # nothing is appended


def test_expand_refuses_what_cannot_be_started():
    for command in ("tool %f", "tool %F", "", 'tool "x'):
        with pytest.raises(ValueError):
            usercmd.expand(command, None, [], "/h", "/o")
    assert usercmd.expand("~/bin/x ~", None, [], "/h", "/o") == [os.path.expanduser("~/bin/x"), "~"]


def test_batch_files_get_no_cmd_characters(monkeypatch):
    """cmd.exe reads the arguments of a batch file again: the file 'a&calc' would start calc."""
    monkeypatch.setattr(usercmd, "WIN", True)
    assert usercmd.expand("x.bat %f", "/x/a b", [], "/h", "/o") == ["x.bat", "/x/a b"]
    with pytest.raises(ValueError, match="batch"):
        usercmd.expand("x.BAT %f", "/x/a&calc", [], "/h", "/o")
    assert usercmd.expand("x.exe %f", "/x/a&calc", [], "/h", "/o") == ["x.exe", "/x/a&calc"]


def test_command_gets_marks_directories_and_runs_in_the_panel(win, tree, tmp_path_factory):
    folder = tmp_path_factory.mktemp("cmd")
    out = folder / "out.json"
    command = script(folder, "import json\njson.dump([os.getcwd()] + sys.argv[2:], open(sys.argv[1], 'w'))")
    win.set_active(win.left)
    win.left.view.setCurrentIndex(row(win.left, B_TXT))
    run(win, f'{command} "{out}" %F %d %D')
    wait_until(lambda: not windows(win), 15)  # hidden and fine: gone without a word
    cwd, *args = json.loads(out.read_text())
    assert os.path.samefile(cwd, tree)
    assert [os.path.normpath(a) for a in args] == [str(tree / "b.txt"), str(tree), str(tree / "sub")]
    win.left.toggle_mark(row(win.left, 3))
    win.left.toggle_mark(row(win.left, B_TXT))
    run(win, f'{command} "{out}" %F')
    wait_until(lambda: not windows(win), 15)
    assert [os.path.basename(a) for a in json.loads(out.read_text())[1:]] == ["a.py", "b.txt"]


def test_no_file_under_the_cursor_starts_nothing(win):
    win.set_active(win.left)
    win.left.view.setCurrentIndex(row(win.left, 0))  # '..'
    for placeholder in ("%f", "%F"):
        run(win, f"{PY} {placeholder}")
        assert not windows(win) and "No file under the cursor" in win.left.status.text()


def test_hidden_command_that_fails_shows_its_output(win, tmp_path):
    run(win, script(tmp_path, "print('before'); print('why', file=sys.stderr); sys.exit(3)"))
    window, = windows(win)
    assert not window.isVisible()
    ended(window)
    assert window.isVisible() and "exit code 3" in window.state.text()
    assert "before" in window.view.toPlainText() and "why" in window.view.toPlainText()
    window.close()
    wait_until(lambda: not windows(win))


def test_missing_program_is_reported(win, monkeypatch):
    shown = []
    monkeypatch.setattr(win, "_error", lambda title, err: shown.append((title, err)))
    run(win, "no-such-program-ncmd x")
    assert shown[0][0] == "Test" and "no-such-program-ncmd" in shown[0][1]
    assert not windows(win)  # nothing half-built is left for closeEvent


def test_output_appears_while_running_and_stop_ends_it(win, tmp_path):
    run(win, script(tmp_path, "print('grün', flush=True)\ntime.sleep(60)" if os.name != "nt" else
                    "print('start', flush=True)\ntime.sleep(60)"), output=True)
    window, = windows(win)
    assert window.isVisible() and window.stop_button.isEnabled()
    wait_until(lambda: window.view.toPlainText(), 15)
    assert window.view.toPlainText().strip() == ("start" if os.name == "nt" else "grün")
    window.stop_button.click()
    ended(window)
    assert window.state.text() == "Stopped" and not window.stop_button.isEnabled()
    window.close_button.click()
    wait_until(lambda: not windows(win))


@posix_only
def test_stop_reaches_children_and_forces_stubborn_ones(win, tmp_path, monkeypatch):
    monkeypatch.setattr(usercmd, "KILL_AFTER", 200)
    run(win, script(tmp_path, "import signal, subprocess\np = subprocess.Popen(['sleep', '60'])\n"
                    "signal.signal(signal.SIGTERM, signal.SIG_IGN)  # after Popen: the child would inherit it\n"
                    "print(p.pid, flush=True)\n"
                    "p.wait(); print('child gone', flush=True)\ntime.sleep(60)"), output=True)
    window, = windows(win)
    wait_until(lambda: window.view.toPlainText().strip(), 15)
    window.stop()
    ended(window)
    assert "child gone" in window.view.toPlainText() and window.code == -9


def test_keys_in_the_output_window_stay_there(win, tmp_path, monkeypatch):
    called = []
    for name in ("trash", "copy_items", "undo"):
        monkeypatch.setattr(win, name, lambda n=name: called.append(n))
    run(win, script(tmp_path, "print('some text')"), output=True)
    window, = windows(win)
    ended(window)
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    window.view.setFocus()
    window.view.selectAll()
    QApplication.clipboard().clear()
    for k, mods in ((Qt.Key_F8, Qt.NoModifier), (Qt.Key_F5, Qt.NoModifier), (Qt.Key_Delete, Qt.NoModifier),
                    (Qt.Key_Z, Qt.ControlModifier), (Qt.Key_C, Qt.ControlModifier)):
        QTest.keyClick(window.view, k, mods)
    assert not called and QApplication.clipboard().text().strip() == "some text"
    QTest.keyClick(window.view, Qt.Key_Escape)
    wait_until(lambda: not windows(win))


def test_flood_of_output_is_cut_not_queued(win, tmp_path, monkeypatch):
    monkeypatch.setattr(usercmd, "MAX_READ", 1000)
    run(win, script(tmp_path, "print('x' * 50000); print('the end')"), output=True)
    window, = windows(win)
    ended(window)
    text = window.view.toPlainText()
    assert "bytes left out" in text and text.strip().endswith("the end") and len(text) < 5000


def test_closing_a_running_command_asks(win, tmp_path, monkeypatch):
    answers = [QMessageBox.No, QMessageBox.Yes]
    monkeypatch.setattr(QMessageBox, "question", lambda *a: answers.pop(0))
    run(win, script(tmp_path, "time.sleep(60)"), output=True)
    window, = windows(win)
    window.close()
    assert window.isVisible() and window.code is None
    window.close()
    assert not answers
    wait_until(lambda: not windows(win), 15)


def test_closing_ncmd_stops_shown_commands_only(win, tmp_path):
    command = script(tmp_path, "time.sleep(60)")
    run(win, command, output=True)
    run(win, command)
    shown, hidden = sorted(windows(win), key=lambda w: not w.show_output)
    try:
        win.close()
        shown.process.wait(15)
        assert hidden.process.poll() is None
    finally:
        hidden.process.kill()
        hidden.process.wait(15)


def test_menu_keys_order_and_damaged_file(win, monkeypatch):
    started = []
    commands = [{"name": f"C&{i}", "command": f"tool {i}"} for i in range(1, 12)]
    save_list(usercmd.file_path(), commands)
    actions = usercmd.build_menu(win, started.append).actions()
    assert [a.text() for a in actions] == [f"&{i}  C&&{i}" for i in range(1, 10)] + ["C&&10", "C&&11", "", "&Manage…"]
    actions[1].trigger()
    assert started == [commands[1]]
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warned.append(a[2]))
    for content in ("[{", '{"name": "x"}', '[{"name": "x"}]', '[{"name": "x", "command": "y", "output": 1}]'):
        with open(usercmd.file_path(), "w", encoding="utf-8") as f:
            f.write(content)
        assert [a.text() for a in usercmd.build_menu(win, started.append).actions()] == ["&Manage…"]
        with open(usercmd.file_path() + ".bak", encoding="utf-8") as f:
            assert f.read() == content
    assert len(warned) == 4 and "commands.json" in warned[0]


def test_f12_and_digit_start_a_command(win, monkeypatch):
    save_list(usercmd.file_path(), [{"name": "One", "command": "a"}, {"name": "Two", "command": "b"}])
    started, shown = [], []
    monkeypatch.setattr(win, "run_command", started.append)
    for press in (lambda: QTest.keyClick(QApplication.activePopupWidget(), Qt.Key_2), popup_closer(shown)):
        win.activateWindow()
        assert QTest.qWaitForWindowActive(win)
        win.set_active(win.right)
        win.right.view.setFocus()
        QTimer.singleShot(100, press)
        QTest.keyClick(win.right.view, Qt.Key_F12)
    assert [c["name"] for c in started] == ["Two"] and shown == [["&1  One", "&2  Two", "", "&Manage…"]]


def test_edit_dialog_blocks_incomplete_commands(qapp):
    dialog = usercmd.EditDialog()
    ok = dialog.buttons.button(QDialogButtonBox.Ok)
    assert not ok.isEnabled()
    dialog.name.setText("Pack")
    assert not ok.isEnabled()
    dialog.command.setText('7z a "x')
    assert not ok.isEnabled() and dialog.message.text()
    dialog.command.setText("7z a x.7z %F")
    dialog.output.setChecked(True)
    assert ok.isEnabled() and not dialog.message.text()
    assert dialog.value() == {"name": "Pack", "command": "7z a x.7z %F", "output": True}


def test_manage_by_keyboard_and_save(win, monkeypatch):
    save_list(usercmd.file_path(), [{"name": n, "command": n.lower(), "note": "kept"} for n in "ABC"])
    new = {"name": "N", "command": "n", "output": True}
    monkeypatch.setattr(usercmd.EditDialog, "exec", lambda self: True)
    monkeypatch.setattr(usercmd.EditDialog, "value", lambda self: new)

    names = []

    def steps(last_key):
        dialog = QApplication.activeModalWidget()
        dialog.activateWindow()
        QTest.qWaitForWindowActive(dialog)
        view = dialog.view
        QTest.keyClick(view, Qt.Key_Down, Qt.AltModifier)  # B A C
        QTest.keyClick(view, Qt.Key_Down)
        QTest.keyClick(view, Qt.Key_Delete)  # B A
        QTest.keyClick(view, Qt.Key_Insert)  # B A N
        QTest.keyClick(view, Qt.Key_Up, Qt.AltModifier)  # B N A
        view.setCurrentItem(view.topLevelItem(0))
        QTest.keyClick(view, Qt.Key_Up, Qt.AltModifier)  # already first
        QTest.keyClick(view, Qt.Key_F2)  # B becomes N
        names.append([c["name"] for c in dialog.commands()])
        QTest.keyClick(view, last_key)

    QTimer.singleShot(100, lambda: steps(Qt.Key_Escape))
    usercmd.manage(win)
    assert names == [["N", "N", "A"]] and [c["name"] for c in usercmd.load()[0]] == ["A", "B", "C"]
    QTimer.singleShot(100, lambda: steps(Qt.Key_Return))
    usercmd.manage(win)
    assert usercmd.load() == ([new | {"note": "kept"}, new, {"name": "A", "command": "a", "note": "kept"}], None)


def test_manage_buttons_and_default(qapp):
    dialog = usercmd.ManageDialog([{"name": "A", "command": "a"}, {"name": "B", "command": "b"}])
    dialog.show()
    buttons = {b.text(): b for b in dialog.findChildren(usercmd.QPushButton)}
    buttons["Move do&wn"].click()
    assert [c["name"] for c in dialog.commands()] == ["B", "A"]
    buttons["&Delete"].click()
    assert [c["name"] for c in dialog.commands()] == ["B"]
    QTest.keyClick(dialog.view, Qt.Key_Return)
    assert dialog.result() == QDialog.Accepted
