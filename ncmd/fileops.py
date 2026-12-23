"""File operations for ncmd: copy, move, mkdir, rename, permanent delete. No Qt.

Every bulk operation takes a Job. The Job asks on_conflict about existing targets,
reports progress, honours job.cancel (a threading.Event, so a UI thread can set it) and
collects per-item errors instead of stopping at the first one.

Data safety rules:
- files are copied to "<target>.ncmd-part" and then atomically renamed over the target,
  so an existing target survives a failed or cancelled copy;
- a move across filesystems deletes the source only after the copy is complete (names and sizes);
- with job.verify the content is compared too, before the part file replaces the target;
- symlinks are copied/moved/deleted as links, never followed;
- a directory is never overwritten by a file or vice versa.
Trash (F8) is done in the UI with QFile.moveToTrash, not here.
"""
import contextlib
import errno
import logging
import os
import shutil
import stat
import threading
from dataclasses import dataclass, field
from typing import Callable

OVERWRITE, SKIP, RENAME, CANCEL = "overwrite", "skip", "rename", "cancel"
CHUNK = 1024 * 1024
SYNC_EVERY = 64 * CHUNK  # verify: flush in steps, one flush of several GB would block progress and Cancel
PART = ".ncmd-part"
log = logging.getLogger(__name__)


class Cancelled(Exception):
    pass


def _skip_all(src, dst):
    return SKIP, True


@dataclass
class Job:
    on_conflict: Callable = _skip_all  # (src, dst) -> (decision, apply_to_all)
    on_progress: Callable | None = None  # (job) -> None, called from the worker thread
    cancel: threading.Event = field(default_factory=threading.Event)
    errors: list = field(default_factory=list)  # [(path, message)]
    total_bytes: int = 0
    total_files: int = 0
    done_bytes: int = 0
    done_files: int = 0
    current: str = ""
    moved: list = field(default_factory=list)  # [(src, final)] that really moved, for undo (WP68)
    removed_dirs: list = field(default_factory=list)  # source folders emptied by a merge and removed
    replaced: list = field(default_factory=list)  # targets an existing file was overwritten at
    verify: bool = False  # setting verify_copy: compare every copied file with its source (WP81)
    verified: int = 0  # files that passed
    verifying: bool = False  # current is being compared, for the progress text
    _sticky: str | None = None

    def check(self):
        if self.cancel.is_set():
            raise Cancelled()

    def progress(self, nbytes=0, files=0, current=None):
        self.done_bytes += nbytes
        self.done_files += files
        if current:
            self.current = current
        if self.on_progress:
            self.on_progress(self)

    def decide(self, src, dst):
        if self._sticky:
            return self._sticky
        decision, for_all = self.on_conflict(src, dst)
        log.info("Target exists: %s -> %s%s", dst, decision, " (for all)" if for_all else "")
        if decision == CANCEL:
            raise Cancelled()
        if for_all:
            self._sticky = decision
        return decision

    def fail(self, path, exc):
        self.errors.append((path, str(exc)))
        log.error("Failed: %s: %s", path, exc)


# --- helpers ------------------------------------------------------------------------
def is_link(path):
    """Symlink, or a Windows junction (C:\\Users\\x\\Application Data …), which islink misses."""
    return os.path.islink(path) or os.path.isjunction(path)


def _is_dir(path):
    """Real directory, not a symlink or junction to one."""
    return os.path.isdir(path) and not is_link(path)


def _prune_links(root, dirs):
    """For os.walk: never descend into linked directories (os.walk follows junctions)."""
    links = [d for d in dirs if is_link(os.path.join(root, d))]
    dirs[:] = [d for d in dirs if d not in links]
    return links


def _lsize(path):
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    return st.st_size if stat.S_ISREG(st.st_mode) else 0


def measure(paths):
    """(bytes, files) of all non-directory entries below paths; symlinks are not followed."""
    total = files = 0
    for p in paths:
        if not _is_dir(p):
            total, files = total + _lsize(p), files + 1
            continue
        for root, dirs, names in os.walk(p):
            links = _prune_links(root, dirs)
            files += len(names) + len(links)
            total += sum(_lsize(os.path.join(root, n)) for n in names)
    return total, files


def unique_name(path):
    """'dir/b.txt' -> 'dir/b (1).txt', 'dir/b (2).txt', ... first one that does not exist."""
    folder, name = os.path.split(path)
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem or _is_dir(path):
        stem, dot, ext = name, "", ""
    n = 1
    while True:
        candidate = os.path.join(folder, f"{stem} ({n}){dot}{ext}")
        if not os.path.lexists(candidate):
            return candidate
        n += 1


def _inside(target, src):
    t, s = os.path.realpath(target), os.path.realpath(src)
    return t == s or t.startswith(s.rstrip(os.sep) + os.sep)  # a root ("/", "E:\") already ends in one


def _validate_name(name):
    if not name or name in (".", "..") or "/" in name or os.sep in name or "\0" in name:  # Windows takes "/" too
        raise ValueError(f"Invalid name: {name!r}")


def _remove(path, job=None):
    if _is_dir(path):
        shutil.rmtree(path, onexc=(lambda fn, p, exc: job.fail(p, exc)) if job else None)
    else:
        os.unlink(path)


def _resolve(src, target, job):
    """Target path to write to, or None to skip. Directory onto directory means merge."""
    if not os.path.lexists(target):
        return target
    src_dir, dst_dir = _is_dir(src), _is_dir(target)
    if src_dir and dst_dir:
        return target
    decision = job.decide(src, target)
    if decision == SKIP:
        return None
    if decision == RENAME:
        return unique_name(target)
    if src_dir != dst_dir:
        raise ValueError(f"Cannot overwrite a {'file' if src_dir else 'directory'} "
                         f"with a {'directory' if src_dir else 'file'}: {target}")
    return target


def _same_tree(src, dst):
    """Every entry below src exists in dst, regular files with the same size."""
    pairs = [(src, dst)]
    for root, dirs, names in os.walk(src):  # yields nothing for a file or a symlink
        links = _prune_links(root, dirs)
        for n in dirs + links + names:
            s = os.path.join(root, n)
            pairs.append((s, os.path.join(dst, os.path.relpath(s, src))))
    return all(os.path.lexists(d) and _lsize(s) == _lsize(d) for s, d in pairs)


# --- copy -----------------------------------------------------------------------------
def copy(sources, dest_dir, job):
    """Copy files/directories into dest_dir. Raises Cancelled; other errors go to job.errors."""
    job.total_bytes, job.total_files = measure(sources)
    for src in sources:
        job.check()
        _copy(src, os.path.join(dest_dir, os.path.basename(src)), job)


def _copy(src, target, job, ask=True):
    try:
        if os.path.abspath(src) == os.path.abspath(target):
            target = unique_name(target)  # copy within the same directory = duplicate
        if _is_dir(src) and _inside(target, src):
            raise ValueError(f"Cannot copy a directory into itself: {src} -> {target}")
        if ask:
            target = _resolve(src, target, job)
        if target is None:
            job.progress(nbytes=_lsize(src), files=1, current=src)
            return
        if is_link(src):  # shortcut: a junction is copied as a symlink (needs developer mode on Windows)
            _copy_link(src, target)
        elif _is_dir(src):
            os.makedirs(target, exist_ok=True)
            for name in sorted(os.listdir(src)):
                job.check()
                _copy(os.path.join(src, name), os.path.join(target, name), job)
            shutil.copystat(src, target)  # last, so read-only dirs do not block their content
            return
        else:
            _copy_file(src, target, job)
        job.progress(files=1, current=src)
    except (OSError, ValueError) as e:
        job.fail(src, e)


def _copy_file(src, target, job):
    if not stat.S_ISREG(os.lstat(src).st_mode):
        raise ValueError(f"Not a regular file (device, pipe or socket), skipped: {src}")
    part = target + PART
    try:
        with open(src, "rb") as fi, open(part, "wb") as fo:
            while chunk := fi.read(CHUNK):
                job.check()
                fo.write(chunk)
                # with verify, copying is the first half of the file's progress, reading back the second
                job.progress(nbytes=len(chunk) // 2 if job.verify else len(chunk), current=src)
                if job.verify and fo.tell() % SYNC_EVERY == 0:
                    _sync(fo)
            if job.verify:
                _sync(fo)
        if job.verify:
            _verify(src, part, job)
        shutil.copystat(src, part)
        os.replace(part, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(part)
        raise


def _sync(f):
    f.flush()
    os.fsync(f.fileno())


def _verify(src, part, job):
    """WP81: read both files again and compare them byte by byte; OSError if they differ."""
    job.verifying = True
    try:
        with open(src, "rb") as a, open(part, "rb") as b:
            if hasattr(os, "posix_fadvise"):  # Linux: drop the cached pages, so the disk answers and not the memory
                for f in (a, b):
                    with contextlib.suppress(OSError):  # not every filesystem supports it
                        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            while True:
                job.check()
                want = a.read(CHUNK)
                if want != b.read(CHUNK):
                    raise OSError("Verification failed: the copy differs from the source")
                if not want:
                    break
                job.progress(nbytes=len(want) - len(want) // 2, current=src)
        job.verified += 1
    finally:
        job.verifying = False


def _copy_link(src, target):
    part = target + PART
    os.symlink(os.readlink(src), part)
    try:
        os.replace(part, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(part)
        raise


# --- move -----------------------------------------------------------------------------
def move(sources, dest_dir, job):
    """Move files/directories into dest_dir. Raises Cancelled; other errors go to job.errors."""
    job.total_bytes, job.total_files = measure(sources)
    for src in sources:
        job.check()
        _move(src, os.path.join(dest_dir, os.path.basename(src)), job)


def _move(src, target, job):
    try:
        if os.path.abspath(src) == os.path.abspath(target):
            job.progress(files=measure([src])[1], current=src)
            return
        if _is_dir(src) and _inside(target, src):
            raise ValueError(f"Cannot move a directory into itself: {src} -> {target}")
        if _is_dir(src) and _is_dir(target):  # merge, conflicts are decided per entry
            for name in sorted(os.listdir(src)):
                job.check()
                _move(os.path.join(src, name), os.path.join(target, name), job)
            with contextlib.suppress(OSError):
                os.rmdir(src)  # stays if something inside was skipped or failed
                job.removed_dirs.append(src)
            return
        wanted, existed = target, os.path.lexists(target)
        target = _resolve(src, target, job)
        if target is None:
            job.progress(nbytes=_lsize(src), files=1, current=src)
            return
        nbytes, files = measure([src])
        try:
            # shortcut: lexists check + replace is not atomic; a file created in between is replaced.
            # replace, not rename: Windows' rename refuses an existing target (Overwrite)
            os.replace(src, target)
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            if not _move_across(src, target, job):
                return
        else:
            job.progress(nbytes=nbytes, files=files, current=src)
        job.moved.append((src, target))
        if existed and target == wanted:
            job.replaced.append(target)
    except (OSError, ValueError) as e:
        job.fail(src, e)


def _move_across(src, target, job):
    """Different filesystem: copy, verify, and only then delete the source. True if it moved."""
    errors_before = len(job.errors)
    _copy(src, target, job, ask=False)
    if len(job.errors) == errors_before and _same_tree(src, target):
        _remove(src, job)
        return True
    job.fail(src, ValueError(f"Copy incomplete, source kept: {src}"))
    return False


def move_back(moves, removed_dirs, job):
    """Undo a move (WP68): each (old, new) goes back to exactly old, never over something else.
    Folders a merge removed come back first. Raises Cancelled; returns the old paths restored."""
    job.total_bytes, job.total_files = measure([new for _, new in moves if os.path.lexists(new)])
    for d in sorted(removed_dirs, key=len):  # outer folders first
        with contextlib.suppress(FileExistsError, FileNotFoundError):  # gone parent: its items fail below
            os.mkdir(d)
    done = []
    for old, new in moves:
        job.check()
        try:
            if not os.path.lexists(new):
                raise FileNotFoundError(f"item is gone: {new}")
            if not os.path.isdir(os.path.dirname(old)):
                raise FileNotFoundError(f"old folder is gone: {os.path.dirname(old)}")
            # case-only changes are renames; their undo goes through multirename.apply, not here
            if os.path.lexists(old):
                raise FileExistsError(f"old path is taken: {old}")
            errors_before = len(job.errors)
            _move(new, old, job)
            if len(job.errors) > errors_before or os.path.lexists(new):  # failed, or skipped (taken meanwhile)
                continue
            log.info("Undo move: %s -> %s", new, old)
            done.append(old)
        except OSError as e:
            job.fail(new, e)
    return done


# --- single-item operations -------------------------------------------------------------
def delete_permanently(paths, job):
    """Delete without trash. Symlinks are removed, never their targets."""
    job.total_files = len(paths)
    for p in paths:
        job.check()
        try:
            _remove(p, job)
        except OSError as e:
            job.fail(p, e)
        job.progress(files=1, current=p)


def chmod(paths, mode, recursive, job):
    """Set rights (Alt+Enter). Each path gets exactly mode; recursive: folders below get mode too,
    files only if they were executable, others mode without x (a folder's x means 'may enter').
    Links are never changed or followed (chmod would change their target)."""
    def one(path, keep_x=False):
        try:
            os.chmod(path, mode & ~0o111 if keep_x and not os.lstat(path).st_mode & 0o111 else mode)
        except OSError as e:
            job.fail(path, e)

    job.total_files = measure(paths)[1] if recursive else len(paths)
    for top in paths:
        one(top)
        if not recursive or not _is_dir(top):
            job.progress(0, 1, top)
            continue
        for root, dirs, files in os.walk(top, onerror=lambda e: job.fail(e.filename, e)):
            _prune_links(root, dirs)
            for name in dirs:
                job.check()
                one(os.path.join(root, name))
            for name in files:
                job.check()
                path = os.path.join(root, name)
                if not os.path.islink(path):
                    one(path, keep_x=True)
                job.progress(0, 1, path)


WIN_NO_LINK = 1314  # ERROR_PRIVILEGE_NOT_HELD: symlinks need developer mode or admin rights


def link(sources, dest, relative, job):
    """WP58: a symlink to each source. One source: dest is the link's path; several: dest is the directory
    and each link gets its source's name. An existing name is refused, never replaced."""
    job.total_files = len(sources)
    for src in sources:
        job.check()
        path = dest if len(sources) == 1 else os.path.join(dest, os.path.basename(src))
        try:
            _validate_name(os.path.basename(path))
            if os.path.lexists(path):
                raise FileExistsError(errno.EEXIST, "Exists, not replaced", path)
            to = os.path.relpath(src, os.path.dirname(path)) if relative else src  # ValueError: other Windows drive
            os.symlink(to, path, target_is_directory=os.path.isdir(src))
            log.info("Link: %s -> %s", path, to)
        except OSError as e:
            if getattr(e, "winerror", None) == WIN_NO_LINK:
                e = "Windows needs developer mode or admin rights for links"
            job.fail(path, e)
        except ValueError as e:
            job.fail(path, e)
        job.progress(files=1, current=path)


def mkdir(parent, name):
    _validate_name(name)
    path = os.path.join(parent, name)
    os.mkdir(path)
    return path


def rename(path, new_name):
    _validate_name(new_name)
    target = os.path.join(os.path.dirname(path), new_name)
    # A case-only rename on a case-insensitive filesystem (macOS) finds the file itself.
    if os.path.lexists(target) and not os.path.samestat(os.lstat(path), os.lstat(target)):
        raise FileExistsError(errno.EEXIST, "File exists", target)
    os.rename(path, target)
    return target
