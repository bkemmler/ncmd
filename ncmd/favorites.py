"""Favourite directories as a tree of groups, stored in favorites.json next to ncmd.ini.

File format (human-editable): a list of nodes; a node is either an entry
{"name": "Projects", "path": "/home/me/projects"} or a group {"name": "Work", "children": [...]}.
"""
import json
import logging
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QInputDialog, QLineEdit, QMessageBox, QPushButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout)

from .settingsdlg import config_dir

log = logging.getLogger(__name__)
SEP = " / "  # group path separator in the "Add" dialog; plain "/" stays usable in names
TOP = "(top level)"
GROUP = "group"  # UserRole marker of group items in the manage dialog


def file_path():
    return os.path.join(config_dir(), "favorites.json")


def _check(nodes):
    if not isinstance(nodes, list):
        raise ValueError("expected a list of favourites")
    for n in nodes:
        if not isinstance(n, dict) or not isinstance(n.get("name"), str):
            raise ValueError(f"not a favourite: {n!r}")
        if "children" in n:
            _check(n["children"])
        elif not isinstance(n.get("path"), str):
            raise ValueError(f"favourite without path: {n!r}")


def load():
    """-> (tree, problem). Missing file = empty; a broken file is kept as favorites.json.bak."""
    path = file_path()
    try:
        with open(path, encoding="utf-8") as f:
            tree = json.load(f)
        _check(tree)
        return tree, None
    except FileNotFoundError:
        return [], None
    except (OSError, ValueError) as e:  # json.JSONDecodeError is a ValueError
        backup = path + ".bak"
        try:
            os.replace(path, backup)
        except OSError as e2:
            backup = f"not possible ({e2})"
        log.warning("Favorites file %s unreadable (%s); backup: %s", path, e, backup)
        return [], f"Favorites file was unreadable ({e}), backup: {backup}"


def save(tree):
    """Write atomically (temp file + rename) so a crash never leaves half a file. Raises OSError."""
    path = file_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(tree, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def groups(nodes, prefix=""):
    """All group paths as 'A / B' labels, depth first."""
    out = []
    for n in nodes:
        if "children" in n:
            label = prefix + n["name"]
            out.append(label)
            out += groups(n["children"], label + SEP)
    return out


def add(tree, group_label, name, path):
    """Add an entry under group_label ('A / B', created if missing; '' or TOP = top level)."""
    nodes = tree
    if group_label.strip() not in ("", TOP):
        for part in (p.strip() for p in group_label.split(SEP)):
            if not part:
                continue
            group = next((n for n in nodes if "children" in n and n["name"] == part), None)
            if group is None:
                group = {"name": part, "children": []}
                nodes.append(group)
            nodes = group["children"]
    nodes.append({"name": name, "path": path})


def menu_name(name):
    """A file or volume name for a menu entry or tab: Qt reads a single & as the mark of a shortcut letter."""
    return name.replace("&", "&&")


def fill_menu(menu, nodes, navigate):
    """Groups become submenus (any depth); entries whose folder is gone are greyed out."""
    menu.setToolTipsVisible(True)
    for n in nodes:
        if "children" in n:
            fill_menu(menu.addMenu(menu_name(n["name"])), n["children"], navigate)
        else:
            action = menu.addAction(menu_name(n["name"]), lambda p=n["path"]: navigate(p))
            action.setToolTip(n["path"])
            action.setEnabled(os.path.isdir(n["path"]))


def _save_or_warn(parent, tree):
    try:
        save(tree)
        return True
    except OSError as e:
        log.error("Could not save favorites to %s: %s", file_path(), e)
        QMessageBox.warning(parent, "Favorites", f"Could not save {file_path()}:\n{e}")
        return False


class AddDialog(QDialog):
    def __init__(self, path, tree, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add to favorites")
        self.setMinimumWidth(420)
        self.name = QLineEdit(os.path.basename(path.rstrip(os.sep)) or path)
        self.group = QComboBox(editable=True)
        self.group.addItems([TOP] + groups(tree))
        self.group.setToolTip(f"Choose a group, or type a new one; '{SEP.strip()}' with spaces makes sub-groups")
        form = QFormLayout(self)
        form.addRow("Folder:", QLineEdit(path, readOnly=True))
        form.addRow("Name:", self.name)
        form.addRow("Group:", self.group)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.name.textChanged.connect(
            lambda t: self.buttons.button(QDialogButtonBox.Ok).setEnabled(bool(t.strip())))
        self.name.selectAll()


def add_dialog(parent, path):
    """Ctrl+D: ask for name and group, then add path. Returns True if saved."""
    tree, problem = load()
    if problem:
        QMessageBox.warning(parent, "Favorites", problem)
    dialog = AddDialog(path, tree, parent)
    if not dialog.exec() or not dialog.name.text().strip():
        return False
    add(tree, dialog.group.currentText(), dialog.name.text().strip(), path)
    log.info("Favorite added: %s -> %s", dialog.name.text().strip(), path)
    return _save_or_warn(parent, tree)


class ManageDialog(QDialog):
    """Tree of favourites: move by drag & drop, Alt+Up/Down or *Move to…*; new group, rename
    (F2 / double click), delete (Del)."""

    def __init__(self, tree, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Manage favorites")
        self.resize(640, 420)
        self.view = QTreeWidget()
        self.view.setHeaderLabels(["Name", "Folder"])
        self.view.setDragDropMode(QAbstractItemView.InternalMove)
        self.view.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self._grey = self.view.palette().brush(QPalette.Disabled, QPalette.Text)
        self._add_items(self.view.invisibleRootItem(), tree)
        self.view.expandAll()
        self.view.resizeColumnToContents(0)

        buttons = QHBoxLayout()
        for label, slot, tip in (("&New group", self.new_group, ""), ("&Rename", self.rename, "F2"),
                                 ("&Move to…", self.move_to, "into another group; Alt+↑ / Alt+↓ move up / down"),
                                 ("&Delete", self.delete, "Del")):
            b = QPushButton(label, toolTip=tip)
            b.clicked.connect(lambda _=False, s=slot: s())  # clicked's bool must not reach delete(confirm)
            buttons.addWidget(b)
        # widget shortcuts: while a name is being edited, Del and Alt+arrows belong to the line edit
        for keys, slot in (("Del", self.delete), ("Alt+Up", lambda: self.move_by(-1)),
                           ("Alt+Down", lambda: self.move_by(1))):
            QShortcut(QKeySequence(keys), self.view, slot, context=Qt.WidgetShortcut)
        buttons.addStretch()
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.view)
        layout.addLayout(buttons)
        layout.addWidget(box)

    def _item(self, node):
        item = QTreeWidgetItem([node["name"], node.get("path", "")])
        flags = Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable | Qt.ItemIsDragEnabled
        if "children" in node:
            item.setData(0, Qt.UserRole, GROUP)
            item.setFlags(flags | Qt.ItemIsDropEnabled)  # only groups take children
        else:
            item.setFlags(flags)
            item.setToolTip(1, node["path"])
            if not os.path.isdir(node["path"]):
                item.setForeground(0, self._grey)
                item.setForeground(1, self._grey)
        return item

    def _add_items(self, parent, nodes):
        for n in nodes:
            item = self._item(n)
            parent.addChild(item)
            if "children" in n:
                self._add_items(item, n["children"])

    def tree(self, parent=None):
        """Back to the JSON structure; an emptied name falls back to the folder name / 'Group'."""
        parent = parent or self.view.invisibleRootItem()
        out = []
        for i in range(parent.childCount()):
            item = parent.child(i)
            name = item.text(0).strip()
            if item.data(0, Qt.UserRole) == GROUP:
                out.append({"name": name or "Group", "children": self.tree(item)})
            else:
                path = item.text(1)
                out.append({"name": name or os.path.basename(path) or path, "path": path})
        return out

    def _target_parent(self):
        cur = self.view.currentItem()
        if cur is None:
            return self.view.invisibleRootItem()
        if cur.data(0, Qt.UserRole) == GROUP:
            return cur
        return cur.parent() or self.view.invisibleRootItem()

    def new_group(self):
        item = self._item({"name": "New group", "children": []})
        parent = self._target_parent()
        parent.addChild(item)
        parent.setExpanded(True)
        self.view.setCurrentItem(item)
        self.view.editItem(item, 0)

    def rename(self):
        if self.view.currentItem():
            self.view.editItem(self.view.currentItem(), 0)

    def _place(self, item, parent, row=None):
        """Take item (with what is inside) out of its group, put it into parent at row (None: last)."""
        root = self.view.invisibleRootItem()
        (item.parent() or root).removeChild(item)
        parent.insertChild(parent.childCount() if row is None else row, item)
        parent.setExpanded(True)
        self.view.expandRecursively(self.view.indexFromItem(item))  # removing collapsed it
        self.view.setCurrentItem(item)

    def move_by(self, step):
        """Alt+Up / Alt+Down: one place up or down inside its group."""
        item = self.view.currentItem()
        if item is None:
            return
        parent = item.parent() or self.view.invisibleRootItem()
        row = parent.indexOfChild(item) + step
        if 0 <= row < parent.childCount():
            self._place(item, parent, row)

    def _groups(self, parent, prefix, skip):
        """(path label, item) of every group below parent, leaving out skip and what is inside it."""
        out = []
        for i in range(parent.childCount()):
            item = parent.child(i)
            if item is not skip and item.data(0, Qt.UserRole) == GROUP:
                label = prefix + item.text(0)
                out.append((label, item))
                out += self._groups(item, label + SEP, skip)
        return out

    def move_to(self):
        """The keyboard way of drag & drop: pick the group the cursor item goes to (at its end)."""
        item = self.view.currentItem()
        if item is None:
            return
        targets = [(TOP, self.view.invisibleRootItem())] + self._groups(self.view.invisibleRootItem(), "", item)
        labels = [t[0] for t in targets]
        label, ok = QInputDialog.getItem(self, "Move to", f"Move '{item.text(0)}' into:", labels, 0, False)
        if ok:  # shortcut: two sibling groups with the same name give the first one; rename to tell them apart
            self._place(item, targets[labels.index(label)][1])

    def delete(self, confirm=True):
        item = self.view.currentItem()
        if item is None:
            return
        if confirm and item.childCount() and QMessageBox.question(
                self, "Delete group", f"Delete group '{item.text(0)}' with {item.childCount()} item(s)?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        (item.parent() or self.view.invisibleRootItem()).removeChild(item)


def manage_dialog(parent):
    tree, problem = load()
    if problem:
        QMessageBox.warning(parent, "Favorites", problem)
    dialog = ManageDialog(tree, parent)
    if dialog.exec():
        log.info("Favorites changed in the manage dialog")
        return _save_or_warn(parent, dialog.tree())
    return False
