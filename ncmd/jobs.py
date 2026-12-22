"""Run a fileops operation in a worker thread behind a modal progress dialog.

The worker never touches Qt. The GUI polls the Job every TICK ms: progress is read from
the Job fields, conflict questions go through two queues (worker asks, GUI answers),
Cancel sets job.cancel. Polling keeps the thread handling trivial and the UI responsive.
"""
import datetime
import logging
import os
import queue
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QCheckBox, QMessageBox, QProgressDialog

from . import applog, fileops
from .panel import format_size
from .settingsdlg import settings

log = logging.getLogger(__name__)
TICK = 50


def _describe(path):
    try:
        st = os.lstat(path)
    except OSError as e:
        return f"{path}\n  ({e.strerror})"
    when = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
    return f"{path}\n  {format_size(st.st_size)}, {when}"


def ask_conflict(parent, src, dst):
    """Modal question for an existing target -> (decision, apply_to_all)."""
    box = QMessageBox(QMessageBox.Warning, "Target exists",
                      f"The target already exists.\n\nSource:\n{_describe(src)}\n\n"
                      f"Target:\n{_describe(dst)}", parent=parent)
    buttons = {box.addButton(label, role): decision for label, role, decision in (
        ("&Overwrite", QMessageBox.AcceptRole, fileops.OVERWRITE),
        ("&Skip", QMessageBox.AcceptRole, fileops.SKIP),
        ("&Rename", QMessageBox.AcceptRole, fileops.RENAME),
        ("Cancel", QMessageBox.RejectRole, fileops.CANCEL))}
    by_decision = {d: b for b, d in buttons.items()}
    box.setEscapeButton(by_decision[fileops.CANCEL])
    box.setDefaultButton(by_decision[fileops.SKIP])  # Enter keeps the target; overwriting needs O or a click
    for_all = QCheckBox("&Apply to all", box)  # parented: PySide would otherwise free it
    box.setCheckBox(for_all)
    # macOS has no Alt mnemonics and Tab skips buttons: plain letters everywhere, buttons in the Tab order
    for button, decision in buttons.items():
        button.setFocusPolicy(Qt.StrongFocus)
        if decision != fileops.CANCEL:
            QShortcut(QKeySequence(button.text()[1]), box, button.click)
    for_all.setFocusPolicy(Qt.StrongFocus)
    QShortcut(QKeySequence("A"), box, for_all.toggle)
    box.setInformativeText("Keys: O overwrite, S or Enter skip, R rename, A apply to all, Esc cancel")
    box.exec()
    return buttons.get(box.clickedButton(), fileops.CANCEL), for_all.isChecked()


def show_errors(parent, title, job):
    """Error list after a job; returns immediately if there were none."""
    if not job.errors:
        return
    box = QMessageBox(QMessageBox.Warning, title,
                      f"{len(job.errors)} item(s) failed.{applog.hint()}", parent=parent)
    box.setDetailedText("\n".join(f"{path}: {msg}" for path, msg in job.errors))
    box.exec()


def _label(job):
    size = f"{format_size(job.done_bytes)} of {format_size(job.total_bytes)}"
    return (f"{'Verifying ' if job.verifying else ''}{os.path.basename(job.current) or job.current}\n"
            f"{job.done_files} of {job.total_files} files, {size}")


def run_job(parent, title, fn, *args, ask=ask_conflict):
    """Run fn(*args, job) in a thread with a modal progress dialog; returns the finished Job.

    job.cancelled tells whether the user stopped it; per-item errors are in job.errors.
    """
    questions, answers = queue.Queue(), queue.Queue()

    def on_conflict(src, dst):  # worker thread: block until the GUI answered
        questions.put((src, dst))
        return answers.get()

    job = fileops.Job(on_conflict=on_conflict, verify=settings().value("verify_copy", False, type=bool))
    job.cancelled = False

    def work():
        try:
            fn(*args, job)
        except fileops.Cancelled:
            job.cancelled = True
        except Exception as e:  # a bug must not leave the dialog open forever
            log.exception("%s failed", title)
            job.fail("", e)

    dialog = QProgressDialog("Starting…", "Cancel", 0, 1000, parent)
    dialog.setWindowTitle(title)
    dialog.setWindowModality(Qt.WindowModal)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    dialog.setMinimumWidth(420)
    dialog.setMinimumDuration(500)  # Qt default 4 s felt like a hang
    dialog.canceled.connect(job.cancel.set)
    thread = threading.Thread(target=work, name=title, daemon=True)

    def tick():
        try:
            src, dst = questions.get_nowait()
        except queue.Empty:
            pass
        else:
            timer.stop()  # the question runs its own event loop; no ticks meanwhile
            answers.put(ask(dialog, src, dst))
            timer.start()
        if job.total_bytes:
            dialog.setValue(min(1000, job.done_bytes * 1000 // job.total_bytes))
        elif job.total_files:
            dialog.setValue(min(1000, job.done_files * 1000 // job.total_files))
        dialog.setLabelText(_label(job))
        if not thread.is_alive():
            timer.stop()
            dialog.accept()

    timer = QTimer(dialog, interval=TICK, timeout=tick)
    thread.start()
    timer.start()
    dialog.exec()
    timer.stop()
    if thread.is_alive():  # closed by Escape/X: stop the worker, never leave it waiting
        job.cancel.set()
    while thread.is_alive():
        try:
            questions.get(timeout=TICK / 1000)
            answers.put((fileops.CANCEL, False))
        except queue.Empty:
            pass
    dialog.deleteLater()
    if job.verified:
        log.info("%s: %d file(s) verified", title, job.verified)
    return job
