"""WP23: favourites tree in the drive menu."""
import json
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu, QMessageBox, QPushButton

from ncmd import favorites
from ncmd.favorites import AddDialog, ManageDialog
from ncmd.panel import menu_label
from test_main import key, win  # noqa: F401 (fixture)


def sample(tree):
    return [{"name": "Work", "children": [
                {"name": "Clients", "children": [{"name": "Sub", "path": str(tree / "sub")}]},
                {"name": "Gone", "path": str(tree / "missing")}]},
            {"name": "Tree", "path": str(tree)}]


def test_load_missing_is_empty_and_roundtrip(qapp, tree):
    assert favorites.load() == ([], None)
    favorites.save(sample(tree))
    assert favorites.load() == (sample(tree), None)
    with open(favorites.file_path(), encoding="utf-8") as f:
        assert json.load(f)[1]["name"] == "Tree"  # plain, human-editable JSON


def test_broken_file_gives_empty_and_backup(qapp):
    os.makedirs(os.path.dirname(favorites.file_path()), exist_ok=True)
    for content in ("{not json", '[{"name": "x"}]', '{"name": "x"}'):
        with open(favorites.file_path(), "w", encoding="utf-8") as f:
            f.write(content)
        tree, problem = favorites.load()
        assert tree == [] and "backup" in problem
        assert not os.path.exists(favorites.file_path())
        with open(favorites.file_path() + ".bak", encoding="utf-8") as f:
            assert f.read() == content


def test_groups_and_add_creates_nested_groups(tree):
    t = sample(tree)
    assert favorites.groups(t) == ["Work", "Work / Clients"]
    favorites.add(t, "Work / Clients", "A", "/a")
    favorites.add(t, "Private / Photos", "B", "/b")
    favorites.add(t, favorites.TOP, "C", "/c")
    assert t[0]["children"][0]["children"][-1] == {"name": "A", "path": "/a"}
    assert t[2] == {"name": "Private", "children": [{"name": "Photos", "children": [{"name": "B", "path": "/b"}]}]}
    assert t[3] == {"name": "C", "path": "/c"}


def test_menu_tree_and_missing_greyed(qapp, tree):
    menu = QMenu()
    navigated = []
    favorites.fill_menu(menu, sample(tree), navigated.append)
    work, top = menu.actions()
    assert work.menu() and work.text() == "Work" and top.text() == "Tree"
    clients, gone = work.menu().actions()
    assert not gone.isEnabled() and gone.toolTip() == str(tree / "missing")
    clients.menu().actions()[0].trigger()
    assert navigated == [str(tree / "sub")]


def test_drive_menu_shows_favorites_and_navigates(win, tree):
    favorites.save([{"name": "Zdir", "path": str(tree / "zdir")}])
    menu = win.right._drive_menu()
    acts = {a.text(): a for a in menu.actions() if not a.isSeparator()}
    assert menu_label("Add current directory to favorites…\tCtrl+D") in acts and "Manage favorites…" in acts
    acts["Zdir"].trigger()
    assert win.right.cwd == str(tree / "zdir")


def test_drive_menu_reports_broken_file(win):
    os.makedirs(os.path.dirname(favorites.file_path()), exist_ok=True)
    with open(favorites.file_path(), "w", encoding="utf-8") as f:
        f.write("{")
    win.left._drive_menu()
    assert win.left.status.text().startswith("favorites.json was unreadable")


def test_ctrl_d_adds_active_dir(win, tree, monkeypatch):
    def fake_exec(dialog):
        assert dialog.name.text() == "sub"  # prefilled with the folder name
        dialog.group.setEditText("Work / New")
        return True

    monkeypatch.setattr(AddDialog, "exec", fake_exec)
    key(win, Qt.Key_Tab)  # right panel = tree/sub
    key(win, Qt.Key_D, Qt.ControlModifier)
    assert favorites.load()[0] == [{"name": "Work", "children": [
        {"name": "New", "children": [{"name": "sub", "path": str(tree / "sub")}]}]}]


def test_add_dialog_ok_needs_a_name(qapp, tree):
    d = AddDialog(str(tree), [])
    ok = d.buttons.button(d.buttons.StandardButton.Ok)
    d.name.setText("  ")
    assert not ok.isEnabled()
    d.name.setText("x")
    assert ok.isEnabled()


def test_manage_roundtrip_move_rename_delete(qapp, tree, monkeypatch):
    d = ManageDialog(sample(tree))
    assert d.tree() == sample(tree)
    root = d.view.invisibleRootItem()
    work, top = root.child(0), root.child(1)
    gone = work.child(1)
    assert gone.foreground(0) == d._grey
    assert not top.flags() & Qt.ItemIsDropEnabled and work.flags() & Qt.ItemIsDropEnabled
    # move "Tree" into Work (what drag & drop does), rename it, delete "Gone"
    root.removeChild(top)
    work.addChild(top)
    top.setText(0, "Renamed")
    d.view.setCurrentItem(gone)
    d.delete()
    assert d.tree() == [{"name": "Work", "children": [
        sample(tree)[0]["children"][0], {"name": "Renamed", "path": str(tree)}]}]


def test_manage_new_group_and_group_delete_asks(qapp, tree, monkeypatch):
    d = ManageDialog(sample(tree))
    d.view.setCurrentItem(d.view.invisibleRootItem().child(1))  # entry at top level
    d.new_group()
    assert d.tree()[-1] == {"name": "New group", "children": []}
    d.view.setCurrentItem(d.view.invisibleRootItem().child(0))  # Work, has children
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    d.delete()
    assert d.tree()[0]["name"] == "Work"
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    d.delete()
    assert [n["name"] for n in d.tree()] == ["Tree", "New group"]


def test_manage_by_keyboard_move_and_delete(qapp, tree, monkeypatch):
    """WP78: what drag & drop does, by keyboard: Alt+Up/Down within a group, Move to… between groups, Del."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QInputDialog
    d = ManageDialog(sample(tree))
    d.show()
    d.activateWindow()
    QTest.qWaitForWindowActive(d)  # shortcuts only fire in the active window
    try:
        root = d.view.invisibleRootItem()
        work, top = root.child(0), root.child(1)
        d.view.setFocus()
        d.view.setCurrentItem(top)
        QTest.keyClick(d.view, Qt.Key_Up, Qt.AltModifier)
        assert [n["name"] for n in d.tree()] == ["Tree", "Work"]
        QTest.keyClick(d.view, Qt.Key_Up, Qt.AltModifier)  # already first: stays
        QTest.keyClick(d.view, Qt.Key_Down, Qt.AltModifier)
        assert [n["name"] for n in d.tree()] == ["Work", "Tree"] and d.view.currentItem() is top
        offered = []

        def pick(parent, title, label, items, current, editable):
            offered.append(items)
            return items[-1], True

        monkeypatch.setattr(QInputDialog, "getItem", pick)
        d.view.setCurrentItem(work)  # a group never offers itself or what is inside it
        d.move_to()
        assert offered == [[favorites.TOP]]
        assert [n["name"] for n in d.tree()] == ["Tree", "Work"]  # top level, at the end
        d.view.setCurrentItem(root.child(0))  # Tree into Work / Clients
        d.move_to()
        assert offered[-1] == [favorites.TOP, "Work", "Work / Clients"]
        clients = d.tree()[0]["children"][0]
        assert [n["name"] for n in clients["children"]] == ["Sub", "Tree"]
        assert d.view.currentItem().text(0) == "Tree" and work.child(0).isExpanded()
        QTest.keyClick(d.view, Qt.Key_Delete)
        assert [n["name"] for n in d.tree()[0]["children"][0]["children"]] == ["Sub"]
    finally:
        d.reject()


def test_manage_delete_button_asks_for_a_group(qapp, tree, monkeypatch):
    """The button's clicked(False) must not switch off the question (delete(confirm=False))."""
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a) or QMessageBox.No)
    d = ManageDialog(sample(tree))
    d.view.setCurrentItem(d.view.invisibleRootItem().child(0))
    next(b for b in d.findChildren(QPushButton) if b.text() == "&Delete").click()
    assert asked and d.tree() == sample(tree)


def test_empty_names_fall_back(qapp, tree):
    d = ManageDialog(sample(tree))
    root = d.view.invisibleRootItem()
    root.child(0).setText(0, "")
    root.child(1).setText(0, " ")
    t = d.tree()
    assert t[0]["name"] == "Group" and t[1]["name"] == os.path.basename(str(tree))


def test_manage_dialog_saves_on_ok_only(qapp, tree, monkeypatch):
    favorites.save(sample(tree))
    monkeypatch.setattr(ManageDialog, "exec", lambda d: (d.delete(), False)[1])
    assert not favorites.manage_dialog(None)
    assert favorites.load()[0] == sample(tree)

    def ok(d):
        d.view.setCurrentItem(d.view.invisibleRootItem().child(1))
        d.delete()
        return True

    monkeypatch.setattr(ManageDialog, "exec", ok)
    assert favorites.manage_dialog(None)
    assert [n["name"] for n in favorites.load()[0]] == ["Work"]
