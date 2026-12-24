"""Synchronize two directory trees (WP83): find the differences, plan an action for each, carry them out. No Qt.

scan() lists what differs, plan() turns that into rows for a mode, apply() does what the rows say.

Data safety rules:
- what cannot be judged (unreadable, almost the same name, file against folder) gets a row that can only be skipped;
- a folder is only handled as a whole when nothing inside is excluded, hidden from the scan or unreadable;
- before each action both sides must still be as the preview showed them;
- deleting comes last, only to the trash, and not at all once anything failed.
"""
import fnmatch
import logging
import os
import re
import shutil
import stat
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import NamedTuple

from . import fileops

log = logging.getLogger(__name__)
LEFT, RIGHT, SKIP, DELETE = "left", "right", "skip", "delete"  # copy to that side, leave, trash
BOTH, ONEWAY, MIRROR = "both", "oneway", "mirror"
SLACK = 2 * 10 ** 9  # ns: FAT (USB sticks) stores times in 2 s steps
# the systems' own folders (a stick's trash!) and our unfinished copies: never copied, never deleted
ALWAYS_EXCLUDED = ("*" + fileops.PART, ".trash", ".trash-*", ".trashes", "$recycle.bin", "system volume information",
                   "lost+found", ".spotlight-v100", ".fseventsd")


class Entry(NamedTuple):
    kind: str  # file, dir, link, other
    size: int = 0
    mtime: int = 0  # ns; 0 for folders
    target: str = ""  # of a link
    files: int = 1
    items: frozenset = frozenset()  # folder handled as a whole: (relative path, Entry) of itself and all below


class Diff(NamedTuple):
    rel: str
    left: Entry | None
    right: Entry | None
    problem: str = ""  # set: can only be skipped
    newer: str = ""  # LEFT or RIGHT; empty with both sides there: same time, but different


@dataclass
class Row:
    diff: Diff
    action: str
    choices: tuple
    note: str = ""


class Stopped(Exception):
    pass


def _other(side):
    return RIGHT if side == LEFT else LEFT


def _look(path):
    st = os.lstat(path)  # not DirEntry.stat: Windows answers that from the folder, sometimes with old values
    if fileops.is_link(path):
        return Entry("link", 0, st.st_mtime_ns, os.readlink(path))
    if stat.S_ISDIR(st.st_mode):
        return Entry("dir", files=0)
    if stat.S_ISREG(st.st_mode):
        return Entry("file", st.st_size, st.st_mtime_ns)
    return Entry("other")


def _fold(name):
    """Names that are the same file on some system: case, and umlauts composed (Linux) or not (macOS)."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def exclude_patterns(text):
    """Patterns of an Exclude field (names with a space in double quotes), plus ALWAYS_EXCLUDED."""
    # not shlex: it eats backslashes and refuses a quote that is still being typed
    return [(quoted or plain).lower() for quoted, plain in re.findall(r'"([^"]+)"|(\S+)', text)] + list(ALWAYS_EXCLUDED)


def excluded(name, patterns):
    return any(fnmatch.fnmatchcase(name.lower(), p) for p in patterns)


def is_hidden(path):
    if os.path.basename(path).startswith("."):
        return True
    try:  # Windows has an attribute for it
        return bool(getattr(os.lstat(path), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN)
    except OSError:
        return False  # gets its row as "not readable"


class Scan:
    """run() fills diffs; the dialog reads seen meanwhile and sets stop to end it early."""

    def __init__(self, left, right, content=False, hidden=True, exclude=""):
        self.roots = {LEFT: left, RIGHT: right}
        self.content, self.hidden = content, hidden
        self.exclude = exclude_patterns(exclude)
        self.diffs, self.seen, self.error = [], 0, ""
        self.free = {}  # side -> free bytes
        self.one_drive = False  # both sides share the free space
        self.stop = threading.Event()

    def run(self):
        try:
            for side, root in self.roots.items():
                os.listdir(root)  # an unreadable root is an error, not a row
                self.free[side] = shutil.disk_usage(root).free
            self.one_drive = len({os.stat(root).st_dev for root in self.roots.values()}) == 1
            self._pair_dirs("")
        except Stopped:
            pass
        except OSError as e:
            self.error = f"Could not compare: {e.strerror} ({e.filename})"
        except Exception as e:  # a bug must not look like "no differences"
            log.exception("sync scan failed")
            self.error = f"Could not compare: {e}"

    def _path(self, side, rel):
        return os.path.join(self.roots[side], rel)

    def _check(self):
        if self.stop.is_set():
            raise Stopped()

    def _names(self, side, rel):
        """(names to compare, names left out)"""
        folder = self._path(side, rel)
        every = set(os.listdir(folder))
        names = {n for n in every if not excluded(n, self.exclude)
                 and (self.hidden or not is_hidden(os.path.join(folder, n)))}
        return names, every - names

    def _problem(self, rel, sides, text):
        entries = {}
        for side in sides:
            try:
                entries[side] = _look(self._path(side, rel))
            except OSError:
                entries[side] = Entry("other")
        return Diff(rel, entries.get(LEFT), entries.get(RIGHT), text)

    def _pair_dirs(self, rel):
        try:
            (left, left_out), (right, right_out) = self._names(LEFT, rel), self._names(RIGHT, rel)
        except OSError:  # its content would look like "missing"
            self.diffs.append(self._problem(rel, (LEFT, RIGHT), "not readable"))
            return
        # the hidden attribute can be set on one side only: the other side's file is not "only there"
        out = set(map(_fold, left_out | right_out))
        left, right = ({n for n in names if _fold(n) not in out} for names in (left, right))
        alike = Counter(map(_fold, left | right))
        for name in sorted(left | right, key=lambda n: (n.lower(), n)):
            self._check()
            path = os.path.join(rel, name)
            if name in left and name in right:
                self._pair(path)
                continue
            side = LEFT if name in left else RIGHT
            if alike[_fold(name)] > 1:
                self.diffs.append(self._problem(path, (side,), "name differs"))
            else:
                self.diffs += self._single(path, side)[0]

    def _pair(self, rel):
        self.seen += 1
        try:
            a, b = _look(self._path(LEFT, rel)), _look(self._path(RIGHT, rel))
            if a.kind != b.kind:
                self.diffs.append(Diff(rel, a, b, f"{a.kind} against {b.kind}".replace("dir", "folder")))
            elif a.kind == "dir":
                self._pair_dirs(rel)
            elif a.kind != "other" and not self._same(rel, a, b):
                newer = "" if abs(a.mtime - b.mtime) <= SLACK else LEFT if a.mtime > b.mtime else RIGHT
                self.diffs.append(Diff(rel, a, b, newer=newer))
        except OSError:
            self.diffs.append(self._problem(rel, (LEFT, RIGHT), "not readable"))

    def _same(self, rel, a, b):
        if a.kind == "link":
            return a.target == b.target
        if a.size != b.size:
            return False
        return self._same_content(rel) if self.content else abs(a.mtime - b.mtime) <= SLACK

    def _same_content(self, rel):
        with open(self._path(LEFT, rel), "rb") as a, open(self._path(RIGHT, rel), "rb") as b:
            while True:
                self._check()
                chunk = a.read(fileops.CHUNK)
                if chunk != b.read(fileops.CHUNK):
                    return False
                if not chunk:
                    return True

    def _single(self, rel, side):
        """Something only on one side -> (diffs, items); a folder is one diff, unless something inside must
        not be touched: then one for each part, and items is None."""
        self._check()
        self.seen += 1

        def diff(entry):
            return Diff(rel, entry if side == LEFT else None, entry if side == RIGHT else None)

        try:
            entry = _look(self._path(side, rel))
            if entry.kind == "other":
                return [self._problem(rel, (side,), "not a regular file")], None
            if entry.kind != "dir":
                return [diff(entry)], [(rel, entry)]
            names, left_out = self._names(side, rel)
        except OSError:
            return [self._problem(rel, (side,), "not readable")], None
        diffs, items, whole = [], [(rel, entry)], not left_out
        alike = Counter(map(_fold, names))
        for name in sorted(names, key=lambda n: (n.lower(), n)):
            path = os.path.join(rel, name)
            if alike[_fold(name)] > 1:  # one file on a stick or a Mac
                below, inside = [self._problem(path, (side,), "name differs")], None
            else:
                below, inside = self._single(path, side)
            diffs += below
            if inside is None:
                whole = False
            else:
                items += inside
        if not whole:
            return diffs, None
        parts = [e for _, e in items if e.kind != "dir"]
        return [diff(Entry("dir", sum(e.size for e in parts), files=len(parts), items=frozenset(items)))], items


def plan(diffs, mode, active):
    """(rows, number of files only in the target that ONEWAY leaves alone); active: LEFT or RIGHT, the source."""
    rows, only_there = [], 0
    there = _other(active)  # both the target side and the action "copy to it"
    for d in diffs:
        if d.problem:
            rows.append(Row(d, SKIP, (SKIP,), d.problem))
        elif d.left is None or d.right is None:
            side = LEFT if d.left else RIGHT
            if mode == BOTH or side == active:
                rows.append(Row(d, _other(side), (_other(side), SKIP)))
            elif mode == MIRROR:
                rows.append(Row(d, DELETE, (DELETE, SKIP)))
            else:
                only_there += count(d)
        else:
            conflict = not d.newer
            note = "same time, but different" if conflict else "newer there" if d.newer == there else ""
            if mode == BOTH:
                rows.append(Row(d, SKIP if conflict else _other(d.newer), (RIGHT, LEFT, SKIP), note if conflict else ""))
            else:
                keep = mode == ONEWAY and d.newer == there
                rows.append(Row(d, SKIP if keep else there, (there, SKIP), note))
    return rows, only_there


def count(diff):
    """Files a row stands for; an empty folder counts as one."""
    return max(1, (diff.left or diff.right).files)


def totals(rows):
    """Numbers for the line above the start button; need: bytes more on each side afterwards."""
    t = {"new": 0, "replaced": 0, "newer": 0, "deleted": 0, "skipped": 0, "need": {LEFT: 0, RIGHT: 0}}
    for r in rows:
        if r.action == SKIP:
            t["skipped"] += 1
        elif r.action == DELETE:
            t["deleted"] += count(r.diff)
        else:
            source, old = (r.diff.left, r.diff.right) if r.action == RIGHT else (r.diff.right, r.diff.left)
            t["need"][r.action] += source.size - (old.size if old else 0)
            t["replaced" if old else "new"] += count(r.diff)
            t["newer"] += bool(old) and r.diff.newer == r.action
    return t


def _tree(path, rel, job):
    def fail(e):
        raise e
    items = {(rel, _look(path))}
    for top, dirs, files in os.walk(path, onerror=fail):
        for name in dirs + files:
            job.check()
            full = job.current = os.path.join(top, name)
            items.add((os.path.join(rel, os.path.relpath(full, path)), _look(full)))
        fileops._prune_links(top, dirs)
    return items


def _unchanged(path, rel, entry, job):
    if entry is None:
        return not os.path.lexists(path)
    try:
        return _tree(path, rel, job) == entry.items if entry.kind == "dir" else _look(path) == entry
    except OSError:
        return False


def apply(rows, left, right, trash, job):
    """Copy, then delete with trash(path) -> bool. Sets job.new, job.over, job.deleted (paths) and
    job.kept, the number of rows not deleted because something had failed before."""
    roots = {LEFT: left, RIGHT: right}
    rows = [r for r in rows if r.action != SKIP]
    copies = [r for r in rows if r.action != DELETE]
    deletes = [r for r in rows if r.action == DELETE]
    job.new, job.over, job.deleted, job.kept = 0, 0, [], len(deletes)
    job.total_files = sum(count(r.diff) for r in rows)
    job.total_bytes = sum((r.diff.left if r.action == RIGHT else r.diff.right).size for r in copies)

    def appeared(src, dst):  # inside a folder that was missing a moment ago
        job.fail(dst, "Appeared since the preview, not replaced")
        return fileops.SKIP, False
    job.on_conflict = appeared

    def ready(r):
        if all(_unchanged(os.path.join(roots[side], r.diff.rel), r.diff.rel, entry, job)
               for side, entry in ((LEFT, r.diff.left), (RIGHT, r.diff.right))):
            return True
        job.fail(r.diff.rel, "Changed since the preview, skipped")
        return False

    created = []  # (source folder, new folder) of folders that are copied in parts, parents first

    def make_parents(rel, side):
        rel = os.path.dirname(rel)
        path = os.path.join(roots[side], rel)
        if rel and not os.path.isdir(path):  # never the root itself: a missing one is an unplugged drive
            make_parents(rel, side)
            os.mkdir(path)
            created.append((os.path.join(roots[_other(side)], rel), path))

    try:
        for r in copies:
            job.check()
            if not ready(r):
                continue
            src, dst = (os.path.join(roots[side], r.diff.rel) for side in (_other(r.action), r.action))
            log.info("Synchronize: %s -> %s", src, dst)
            before = len(job.errors)
            try:
                make_parents(r.diff.rel, r.action)
            except OSError as e:
                job.fail(dst, e)
                continue
            fileops._copy(src, dst, job, ask=False)
            if len(job.errors) == before:
                if r.diff.left and r.diff.right:
                    job.over += 1
                else:
                    job.new += count(r.diff)
    finally:  # also after a cancel: a private folder must not stay open to others
        for src, dst in reversed(created):  # last, so read-only folders do not block their content
            try:
                shutil.copystat(src, dst)
            except OSError as e:
                job.fail(dst, e)
    if job.errors:
        return
    job.kept = 0
    for r in deletes:
        job.check()
        if not ready(r):
            continue
        path = os.path.join(roots[LEFT if r.diff.left else RIGHT], r.diff.rel)
        log.info("Synchronize, trash: %s", path)
        if trash(path):
            job.deleted.append(path)
        else:
            job.fail(path, "Could not move to the trash (no trash on this volume?), kept")
        job.progress(files=count(r.diff), current=path)
