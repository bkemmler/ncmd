"""WP52: checksum of one file for checking downloads, compared with a sidecar file, the clipboard or a pasted value.

SHA-256 by default; MD5 / SHA-1 / SHA-512 only when the expected value has their length (one pass per algorithm).
"""
import hashlib
import logging
import os
import re

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
                               QPushButton)

from . import jobs

log = logging.getLogger(__name__)
ALGOS = {32: "md5", 40: "sha1", 64: "sha256", 128: "sha512"}  # hex length -> hashlib name
NAMES = {"md5": "MD5", "sha1": "SHA-1", "sha256": "SHA-256", "sha512": "SHA-512"}
CHUNK = 1 << 20
HEX = re.compile(r"\b[0-9a-fA-F]{32,128}\b")
# GNU `hash  name` / `hash *name`, BSD `SHA256 (name) = hash`, or a bare hash
LINE = re.compile(r"\s*(?:\w+-?\w* \((?P<bsd>.+)\) = )?(?P<hex>[0-9a-fA-F]+)(?:\s+\*?(?P<gnu>.+?))?\s*$")
OK_COLOR, BAD_COLOR = "#2e9d3a", "#d03030"


def parse(text):
    """First hex token of a known checksum length in text, lower case; None if there is none."""
    for m in HEX.finditer(text or ""):
        if len(m.group()) in ALGOS:
            return m.group().lower()
    return None


def compute(path, algo, job):
    """Worker: job.digest = hex digest of path (progress by bytes, Cancel between chunks)."""
    h = hashlib.new(algo)
    job.total_bytes, job.total_files, job.current = os.path.getsize(path), 1, path
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            job.check()
            h.update(chunk)
            job.progress(len(chunk))
    job.digest = h.hexdigest()


def expected(path):
    """(hex, source file name) from `<name>.sha256` (.sha512 .sha1 .md5) or SHA256SUMS (SHA512SUMS SHA1SUMS
    MD5SUMS) next to path; only lines naming the file count in a SUMS file. None when nothing lists it."""
    folder, name = os.path.split(path)
    for algo in ("sha256", "sha512", "sha1", "md5"):
        for side, own in ((f"{name}.{algo}", True), (f"{algo.upper()}SUMS", False)):
            try:
                with open(os.path.join(folder, side), encoding="utf-8", errors="replace") as f:
                    lines = f.read(1 << 20).splitlines()
            except OSError:
                continue
            for line in lines:
                m = LINE.match(line)
                if not m or len(m["hex"]) != len(hashlib.new(algo).hexdigest()):
                    continue
                listed = m["bsd"] or m["gnu"]
                # a file's own sidecar counts whatever it names (the download may have been renamed)
                if own or listed and os.path.basename(listed.replace("\\", "/")) == name:
                    return m["hex"].lower(), side
    return None


def digest(parent, path, algo):
    """Hex digest with the progress dialog; None when cancelled or unreadable (the error is shown)."""
    log.info("Checksum %s: %s", NAMES[algo], path)
    job = jobs.run_job(parent, f"Checksum {NAMES[algo]}", compute, path, algo)
    jobs.show_errors(parent, "Checksum: errors", job)
    return None if job.cancelled or job.errors else job.digest


class ChecksumDialog(QDialog):
    def __init__(self, path, algo, value, want=None, source="", parent=None):
        super().__init__(parent)
        self.path, self.algo, self.source = path, algo, source
        self.setWindowTitle("Checksum")
        self.setMinimumWidth(620)
        form = QFormLayout(self)
        form.addRow("File:", QLabel(os.path.basename(path)))
        self.algo_label = QLabel(NAMES[algo])
        form.addRow("Algorithm:", self.algo_label)
        self.value = QLineEdit(value, readOnly=True)
        form.addRow("Checksum:", self.value)
        self.compare = QLineEdit(want or "", placeholderText="paste the expected checksum (MD5, SHA-1, SHA-256, SHA-512)")
        form.addRow("Expected:", self.compare)
        self.result = QLabel()
        form.addRow("", self.result)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.copy = QPushButton("&Copy")
        buttons.addButton(self.copy, QDialogButtonBox.ActionRole)
        self.copy.clicked.connect(self.copy_value)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.copy.setDefault(True)  # Enter copies, Esc / Close closes; only once inside the dialog, else Close wins
        # a typed value passes shorter lengths: wait for the end of typing before computing another algorithm
        self.timer = QTimer(self, singleShot=True, interval=700, timeout=self.rehash)
        self.compare.textEdited.connect(self.edited)
        self.show_result()

    def edited(self):
        self.source = ""
        self.show_result()
        want = parse(self.compare.text())
        if want and ALGOS[len(want)] != self.algo:
            self.timer.start()

    def rehash(self):
        want = parse(self.compare.text())
        if not want or ALGOS[len(want)] == self.algo:
            return
        value = digest(self, self.path, ALGOS[len(want)])
        if value:
            self.algo = ALGOS[len(want)]
            self.algo_label.setText(NAMES[self.algo])
            self.value.setText(value)
        self.show_result()

    def show_result(self):
        want = parse(self.compare.text())
        if not self.compare.text().strip():
            text, color = "", ""
        elif not want:
            text, color = "not an MD5, SHA-1, SHA-256 or SHA-512 checksum", ""
        elif ALGOS[len(want)] != self.algo:
            text, color = f"computing {NAMES[ALGOS[len(want)]]}…", ""
        else:
            ok = want == self.value.text()
            text = ("✓ matches" if ok else "✗ differs") + (f" ({self.source})" if self.source else "")
            color = OK_COLOR if ok else BAD_COLOR
        self.result.setText(text)
        self.result.setStyleSheet(f"color: {color}; font-weight: bold" if color else "")

    def copy_value(self):
        QApplication.clipboard().setText(self.value.text())
        self.copy.setText("&Copied")


def show(parent, path):
    """Context menu *Checksum…*: compare with a sidecar file, else a checksum on the clipboard."""
    found = expected(path)
    want, source = found or (parse(QApplication.clipboard().text()), "clipboard")
    algo = ALGOS[len(want)] if want else "sha256"
    value = digest(parent, path, algo)
    if value:
        ChecksumDialog(path, algo, value, want, source if want else "", parent).exec()
