"""WP43 pack / unpack (Shift+F5 / Shift+F9) and WP46 properties and rights (Alt+Enter)."""
import os
import stat
import tarfile
import zipfile

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from ncmd import archive, fileops, props
from test_fkeys import B_TXT, cursor, dialogs  # noqa: F401 (fixture)
from test_main import PROPERTIES, key, win  # noqa: F401 (fixture)
from conftest import posix_only

ARCHIVE = 4  # archive.tar.gz in the left panel


@pytest.fixture
def src(tmp_path):
    """photos/ with a.txt, sub/b.sh (executable), link -> a.txt; plus one.txt"""
    p = tmp_path / "photos"
    (p / "sub").mkdir(parents=True)
    (p / "a.txt").write_text("aaa")
    (p / "sub" / "b.sh").write_text("#!/bin/sh")
    (p / "sub" / "b.sh").chmod(0o755)
    (p / "link").symlink_to("a.txt")
    (tmp_path / "one.txt").write_text("1")
    return tmp_path


def pack(sources, out):
    job = fileops.Job()
    archive.pack([str(s) for s in sources], str(out), job)
    return job


def unpack(sources, dest):
    job = fileops.Job()
    archive.unpack([str(s) for s in sources], str(dest), job)
    return job


def test_stem():
    assert [archive.stem(n) for n in ("/x/photos.tar.gz", "a.ZIP", "b.tgz", "c.log.gz", "d.tar")] == \
        ["photos", "a", "b", "c.log", "d"]


@posix_only
@pytest.mark.parametrize("name", ["out.tar.gz", "out.tar.xz", "out.tar.bz2", "out.tar"])
def test_pack_tar_round_trip_keeps_links_and_rights(src, tmp_path, name):
    job = pack([src / "photos", src / "one.txt"], tmp_path / name)
    assert job.errors == [] and job.done_files == job.total_files == 4
    with tarfile.open(tmp_path / name) as tf:
        assert sorted(tf.getnames()) == ["one.txt", "photos", "photos/a.txt", "photos/link", "photos/sub",
                                         "photos/sub/b.sh"]
    dest = tmp_path / "dest"
    dest.mkdir()
    unpack([tmp_path / name], dest)
    out = dest / name.split(".")[0]  # two top-level entries -> folder named after the archive
    assert (out / "photos" / "a.txt").read_text() == "aaa" and (out / "photos" / "link").is_symlink()
    assert os.stat(out / "photos" / "sub" / "b.sh").st_mode & 0o100
    assert [p.name for p in dest.iterdir()] == ["out"]  # no hidden temp folder left


def test_pack_tar_skips_a_file_that_vanished(src, tmp_path, monkeypatch):
    real = archive._walk

    def walk(sources, job):  # a.txt is deleted between listing and packing (a rotated log)
        for path, name in real(sources, job):
            if name.endswith("a.txt"):
                os.remove(path)
            yield path, name
    monkeypatch.setattr(archive, "_walk", walk)
    job = pack([src / "photos"], tmp_path / "p.tar.gz")
    assert [os.path.basename(p) for p, _ in job.errors] == ["a.txt"]
    with tarfile.open(tmp_path / "p.tar.gz") as tf:
        assert "photos/sub/b.sh" in tf.getnames() and "photos/a.txt" not in tf.getnames()


def test_pack_zip_skips_links_with_an_error_and_unpacks_single_folder_as_is(src, tmp_path):
    job = pack([src / "photos"], tmp_path / "p.zip")
    assert [os.path.basename(p) for p, _ in job.errors] == ["link"]
    with zipfile.ZipFile(tmp_path / "p.zip") as zf:
        assert sorted(zf.namelist()) == ["photos/", "photos/a.txt", "photos/sub/", "photos/sub/b.sh"]
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "photos").mkdir()  # exists: never overwritten, the new one gets ' (1)'
    job = unpack([tmp_path / "p.zip"], dest)
    assert job.created == [str(dest / "photos (1)")]
    assert (dest / "photos (1)" / "sub" / "b.sh").read_text() == "#!/bin/sh"
    assert stat.S_IMODE(os.stat(dest / "photos (1)").st_mode) != 0o700  # not the temp folder's rights


def test_pack_cancel_and_damaged_unpack_leave_nothing(src, tmp_path):
    job = fileops.Job()
    job.cancel.set()
    with pytest.raises(fileops.Cancelled):
        archive.pack([str(src / "photos")], str(tmp_path / "c.zip"), job)
    (tmp_path / "bad.zip").write_text("no zip")
    dest = tmp_path / "dest"
    dest.mkdir()
    assert unpack([tmp_path / "bad.zip"], dest).errors and list(dest.iterdir()) == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bad.zip", "dest", "one.txt", "photos"]


def test_shift_f5_packs_into_other_panel_and_shift_f9_unpacks(win, tree, dialogs):
    cursor(win, B_TXT)
    dialogs["text"] = "sub/b.txt.zip"  # relative to the active panel
    key(win, Qt.Key_F5, Qt.ShiftModifier)
    assert dialogs["asked"] == [str(tree / "sub" / "b.txt.zip")]
    assert zipfile.ZipFile(tree / "sub" / "b.txt.zip").read("b.txt") == b"0123456789"
    dialogs["text"] = "x.rar"
    win.pack()  # the key is proven above; after the progress dialog the window is not active yet
    assert "ending in .zip" in dialogs["warnings"][-1]
    dialogs["text"] = str(tree / "zdir" / "z.zip")
    win.left.set_marks([str(tree / "zdir")])
    win.pack()
    assert "inside a folder" in dialogs["warnings"][-1]
    win.left.clear_marks()
    win.left.navigate(str(tree / "sub"))
    win.right.navigate(str(tree / "zdir"))
    from test_panel import loaded
    loaded(win.left, 3)
    cursor(win, 1)  # b.txt.zip (after .., inner.txt sorts 'b' first)
    assert win.left.current_path() == str(tree / "sub" / "b.txt.zip")
    dialogs["text"] = str(tree / "zdir")
    win.unpack()  # the Shift+F9 key: see the next test
    assert dialogs["asked"][-1] == str(tree / "zdir")  # prefilled with the other panel
    assert (tree / "zdir" / "b.txt").read_text() == "0123456789"


def test_shift_f9_on_a_non_archive_says_so(win, dialogs):
    cursor(win, B_TXT)
    key(win, Qt.Key_F9, Qt.ShiftModifier)
    assert dialogs["asked"] == [] and "No archive" in win.left.status.text()


@posix_only
def test_chmod_recursive_keeps_file_x_and_skips_links(src):
    target = src / "outside.txt"
    target.write_text("t")
    target.chmod(0o644)
    (src / "photos" / "out").symlink_to(target)
    job = fileops.Job()
    fileops.chmod([str(src / "photos")], 0o750, True, job)
    mode = lambda p: stat.S_IMODE(os.lstat(p).st_mode)  # noqa: E731
    assert job.errors == []
    assert mode(src / "photos") == mode(src / "photos" / "sub") == 0o750
    assert mode(src / "photos" / "a.txt") == 0o640 and mode(src / "photos" / "sub" / "b.sh") == 0o750
    assert mode(target) == 0o644  # the link's target outside is untouched


@posix_only
def test_properties_dialog_boxes_octal_and_folder_size(qapp, src):
    d = props.PropertiesDialog(str(src / "photos" / "sub" / "b.sh"))
    assert d.octal.text() == "755" and not d.recursive.isVisibleTo(d)
    d.octal.textEdited.emit("640")
    assert d.mode() == 0o640 and sum(c.isChecked() for c in d.boxes) == 3
    d.boxes[2].setChecked(True)  # owner execute
    assert d.octal.text() == "740"
    d = props.PropertiesDialog(str(src / "photos"))
    assert d.recursive.isVisibleTo(d)
    from conftest import wait_until
    wait_until(lambda: "files" in d.size.text())
    assert d.size.text().startswith("12 bytes, 3 files")  # a.txt + b.sh + the link (not followed)
    d = props.PropertiesDialog(str(src / "photos" / "link"))
    assert not d.boxes[0].isEnabled()


@posix_only
def test_link_target_without_the_windows_prefix(qapp, src, monkeypatch):
    from PySide6.QtWidgets import QLabel
    for raw, shown in ((r"\\?\C:\data\x", r"C:\data\x"), (r"\\?\UNC\server\share", r"\\server\share"),
                       ("../x", "../x")):
        monkeypatch.setattr(props.os, "readlink", lambda path, raw=raw: raw)
        d = props.PropertiesDialog(str(src / "photos" / "link"))
        assert f"Link to {shown}" in [w.text() for w in d.findChildren(QLabel)]


@posix_only
def test_alt_enter_changes_rights_of_the_cursor_item(win, tree, monkeypatch):
    (tree / "b.txt").chmod(0o644)

    def run(self):
        self.octal.setText("600")
        self.octal.textEdited.emit("600")
        return QDialog.Accepted
    monkeypatch.setattr(props.PropertiesDialog, "exec", run)
    cursor(win, B_TXT)
    key(win, *PROPERTIES)
    assert stat.S_IMODE(os.stat(tree / "b.txt").st_mode) == 0o600


def test_windows_attributes_read_only(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(props, "WIN", True)
    f = tmp_path / "f.txt"
    f.write_text("x")
    d = props.PropertiesDialog(str(f))
    assert not d.readonly.isChecked() and not d.hidden.isChecked()
    props.set_attributes(str(f), True, False)
    assert not os.stat(f).st_mode & stat.S_IWRITE
    props.set_attributes(str(f), False, False)
    assert os.stat(f).st_mode & stat.S_IWRITE
