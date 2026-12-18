"""WP52: checksum of the cursor file, compared with a sidecar file, the clipboard or a pasted value."""
import hashlib

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from ncmd import checksum, fileops
from test_copypath import cursor_to
from test_main import win  # noqa: F401 (fixture)

DATA = b"ncmd checksum test\n"
SHA256, MD5 = hashlib.sha256(DATA).hexdigest(), hashlib.md5(DATA).hexdigest()


@pytest.fixture
def iso(tmp_path):
    f = tmp_path / "image.iso"
    f.write_bytes(DATA)
    return f


def test_parse():
    assert checksum.parse(f"SHA256: {SHA256.upper()} ") == SHA256
    assert checksum.parse(f"md5 {MD5}") == MD5
    assert checksum.parse("abc123") is None and checksum.parse("") is None
    assert checksum.parse("f" * 65) is None  # no known length


def test_compute_and_cancel(iso):
    job = fileops.Job()
    checksum.compute(str(iso), "sha256", job)
    assert job.digest == SHA256 and job.done_bytes == len(DATA)
    job = fileops.Job()
    job.cancel.set()
    with pytest.raises(fileops.Cancelled):
        checksum.compute(str(iso), "sha256", job)


def test_expected_from_sidecar_and_sums(iso, tmp_path):
    assert checksum.expected(str(iso)) is None
    (tmp_path / "SHA256SUMS").write_text(f"{'0' * 64}  other.iso\n{SHA256} *image.iso\n")
    assert checksum.expected(str(iso)) == (SHA256, "SHA256SUMS")
    (tmp_path / "SHA256SUMS").write_text(f"{SHA256}  other.iso\n")  # lists another file only
    assert checksum.expected(str(iso)) is None
    (tmp_path / "MD5SUMS").write_text(f"MD5 (./image.iso) = {MD5}\n")  # BSD style
    assert checksum.expected(str(iso)) == (MD5, "MD5SUMS")
    (tmp_path / "image.iso.sha256").write_text(f"{SHA256}  image (1).iso\n")  # own sidecar: any name
    assert checksum.expected(str(iso)) == (SHA256, "image.iso.sha256")


def test_dialog_matches_differs_rehash_copy(qapp, iso):
    d = checksum.ChecksumDialog(str(iso), "sha256", SHA256, SHA256.upper(), "SHA256SUMS")
    assert d.result.text() == "✓ matches (SHA256SUMS)" and d.copy.isDefault()
    d.compare.setText("1" * 64)
    d.edited()
    assert d.result.text() == "✗ differs" and not d.timer.isActive()
    d.compare.setText("nonsense")
    d.edited()
    assert d.result.text().startswith("not an")
    d.compare.setText(MD5)
    d.edited()
    assert d.timer.isActive() and d.result.text() == "computing MD5…"
    d.timer.stop()
    d.rehash()
    assert d.algo_label.text() == "MD5" and d.value.text() == MD5 and d.result.text() == "✓ matches"
    d.show()
    QTest.keyClick(d.compare, Qt.Key_Return)  # Enter copies, also from the field
    assert QApplication.clipboard().text() == MD5 and d.isVisible() and d.copy.text() == "&Copied"
    QTest.keyClick(d.compare, Qt.Key_Escape)
    assert not d.isVisible()


def test_show_uses_sidecar_then_clipboard(qapp, iso, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(checksum.ChecksumDialog, "exec",
                        lambda d: shown.append((d.algo, d.value.text(), d.result.text())) or QDialog.Rejected)
    QApplication.clipboard().setText(f"MD5: {MD5}")
    checksum.show(None, str(iso))
    assert shown.pop() == ("md5", MD5, "✓ matches (clipboard)")
    (tmp_path / "image.iso.sha256").write_text(SHA256)
    checksum.show(None, str(iso))
    assert shown.pop() == ("sha256", SHA256, "✓ matches (image.iso.sha256)")
    QApplication.clipboard().setText("no hash")
    (tmp_path / "image.iso.sha256").unlink()
    checksum.show(None, str(iso))
    assert shown.pop() == ("sha256", SHA256, "")


def test_context_menu_entry(win, tree, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(checksum, "show", lambda parent, path: calls.append(path))
    cursor_to(win.left, 1)  # sub: a folder
    entry = next(a for a in win._menu(win.left).actions() if a.text() == "Checksum…")
    assert not entry.isEnabled()
    cursor_to(win.left, 5)  # b.txt
    next(a for a in win._menu(win.left).actions() if a.text() == "Checksum…").trigger()
    assert calls == [str(tree / "b.txt")]
