"""Archives (zip, tar family, single .gz/.bz2/.xz) browsed like directories.

Enter on an archive unpacks it into a temporary directory and the panel shows that copy, so
viewing, quick view, search and F5 work unchanged. Nothing is written back to the archive.
The copies are reused while the archive is unchanged and removed when ncmd quits.
Shift+F9 unpacks for real (unpack), Shift+F5 packs marked items into a new .zip / .tar.* (pack).
"""
import atexit
import bz2
import contextlib
import gzip
import lzma
import logging
import os
import shutil
import tarfile
import tempfile
import time
import zipfile
import zlib

from . import fileops

log = logging.getLogger(__name__)
DAMAGED = (OSError, EOFError, zipfile.BadZipFile, tarfile.TarError, lzma.LZMAError, zlib.error)
CHUNK = 1024 * 1024
TAR = (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tbz", ".tar.xz", ".txz")
SINGLE = {".gz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open}
_copies = {}  # unpacked root -> archive path
_cache = {}  # (archive path, mtime, size) -> unpacked root
_temp = None  # one temporary directory for this ncmd run


def kind(path):
    """'zip', 'tar', 'single' or None, by file name."""
    name = os.path.basename(path).lower()
    if name.endswith(".zip"):
        return "zip"
    if name.endswith(TAR):
        return "tar"
    if os.path.splitext(name)[1] in SINGLE:
        return "single"
    return None


def archive_of(root):
    """The archive a directory was unpacked from (only its top level), else None."""
    return _copies.get(root)


def inside(path):
    """The archive whose unpacked copy contains `path`, else None."""
    for root, arc in _copies.items():
        if path == root or path.startswith(root + os.sep):
            return arc
    return None


def cached(path):
    """The unpacked copy of an unchanged archive, if it is still there."""
    root = _cache.get(_key(path))
    return root if root and os.path.isdir(root) else None


def _key(path):
    st = os.stat(path)
    return path, st.st_mtime_ns, st.st_size


def target(path):
    """A new empty directory for the copy; its name is the archive's name."""
    global _temp
    if _temp is None:
        _temp = os.path.realpath(tempfile.mkdtemp(prefix="ncmd-archives-"))  # long name: Windows TEMP may be 8.3 (RUNNER~1), Qt paths are not
        atexit.register(cleanup)
    root = os.path.join(tempfile.mkdtemp(dir=_temp), os.path.basename(path))
    os.mkdir(root)
    return root


def register(path, root):
    _copies[root] = path
    _cache[_key(path)] = root


def discard(root):
    shutil.rmtree(os.path.dirname(root), ignore_errors=True)


def cleanup():
    global _temp
    if _temp:
        shutil.rmtree(_temp, ignore_errors=True)
    _temp = None
    _copies.clear()
    _cache.clear()


def extract(path, dest, job):
    """Unpack `path` into `dest`; per-entry errors go to job.errors, Cancel raises fileops.Cancelled."""
    k = kind(path)
    try:
        {"zip": _zip, "tar": _tar, "single": _single}[k](path, dest, job)
    except DAMAGED as e:
        job.fail(path, e)  # not an archive / damaged / unreadable as a whole


def _zip(path, dest, job):
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        job.total_files, job.total_bytes = len(infos), sum(i.file_size for i in infos)
        for info in infos:
            job.check()
            try:
                out = zf.extract(info, dest)  # strips '..' and absolute paths
                if not info.is_dir():
                    t = time.mktime(info.date_time + (0, 0, -1))
                    os.utime(out, (t, t))  # zipfile leaves 'now'; compare and sort need the real time
            except (*DAMAGED, RuntimeError, ValueError) as e:  # RuntimeError: encrypted
                job.fail(info.filename, e)
            job.progress(info.file_size, 1, info.filename)


def _tar(path, dest, job):
    with tarfile.open(path) as tf:
        members = tf.getmembers()
        job.total_files, job.total_bytes = len(members), sum(m.size for m in members)
        try:  # tarfile takes a damaged entry for the end; only the checksum at the end of a .gz shows the loss
            while tf.fileobj.read(CHUNK):
                job.check()
        except DAMAGED as e:
            job.fail(path, f"The archive is damaged, files may be missing or wrong: {e}")
        for m in members:
            job.check()
            try:
                tf.extract(m, dest, filter="data")  # refuses '..', absolute paths, links leaving dest, devices
            except DAMAGED as e:
                job.fail(m.name, e)
            job.progress(m.size, 1, m.name)


def _single(path, dest, job):
    base, ext = os.path.splitext(os.path.basename(path))
    job.total_files, job.total_bytes = 1, os.path.getsize(path)
    out = os.path.join(dest, base)
    with SINGLE[ext.lower()](path, "rb") as src, open(out, "wb") as dst:
        while chunk := src.read(CHUNK):
            job.check()
            dst.write(chunk)
            # shortcut: counts unpacked against packed bytes, so the bar fills early; fine as a hint.
            job.progress(len(chunk), 0, base)
    st = os.stat(path)
    os.utime(out, (st.st_atime, st.st_mtime))
    job.progress(0, 1, base)


# --- unpack (Shift+F9) and pack (Shift+F5) ----------------------------------------------
def stem(path):
    """'photos.tar.gz' -> 'photos': the name for the folder an archive is unpacked into."""
    name = os.path.basename(path)
    for ext in (".zip",) + TAR + tuple(SINGLE):
        if name.lower().endswith(ext):
            return name[:-len(ext)] or name
    return name


def unpack(sources, dest_dir, job):
    """Unpack each archive into dest_dir without overwriting anything; job.created lists the results.

    Unpacked into a hidden folder first: one top-level entry is moved out as it is, several go into a
    folder named after the archive; an existing name gets ' (1)'. Cancel leaves nothing behind.
    """
    job.created = []
    for path in sources:
        job.check()
        job.done_bytes = job.done_files = 0  # each archive has its own totals
        tmp = tempfile.mkdtemp(prefix=".ncmd-unpack-", dir=dest_dir)
        try:
            inner = os.path.join(tmp, "x")
            os.mkdir(inner)  # mkdtemp is 0700; this one gets the normal rights (umask)
            extract(path, inner, job)
            names = os.listdir(inner)
            if not names:
                continue
            src, name = (os.path.join(inner, names[0]), names[0]) if len(names) == 1 else (inner, stem(path))
            out = os.path.join(dest_dir, name)
            if os.path.lexists(out):
                out = fileops.unique_name(out)
            os.rename(src, out)
            job.created.append(out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


TAR_MODES = {".tar.gz": "w:gz", ".tgz": "w:gz", ".tar.bz2": "w:bz2", ".tbz2": "w:bz2", ".tbz": "w:bz2",
             ".tar.xz": "w:xz", ".txz": "w:xz", ".tar": "w"}


def _walk(sources, job):
    """(path, name in the archive) for each source and everything below it; links are not followed."""
    for src in sources:
        base = os.path.dirname(src)
        yield src, os.path.relpath(src, base)
        if not fileops._is_dir(src):
            continue
        for root, dirs, files in os.walk(src, onerror=lambda e: job.fail(e.filename, e)):
            links = fileops._prune_links(root, dirs)
            for name in sorted(dirs + links + files):
                path = os.path.join(root, name)
                yield path, os.path.relpath(path, base)


class _Reader:
    """File wrapper for tarfile.addfile: Cancel and progress while a big file is read."""

    def __init__(self, f, job, name):
        self.f, self.job, self.name = f, job, name

    def read(self, n=-1):
        self.job.check()
        data = self.f.read(n)
        self.job.progress(len(data), 0, self.name)
        return data


def _plain_file(path):
    return os.path.isfile(path) and not fileops.is_link(path)  # no fifo (open would block), no link


def _pack_zip(out, sources, job):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for path, name in _walk(sources, job):
            job.check()
            if fileops._is_dir(path):
                zf.write(path, name)
                continue
            if not _plain_file(path):
                job.fail(path, "not stored: zip holds only files and folders (links: use .tar.gz)")
            else:
                try:
                    src = open(path, "rb")
                except OSError as e:
                    job.fail(path, e)
                else:
                    with src:
                        info = zipfile.ZipInfo.from_file(path, name)
                        info.compress_type = zipfile.ZIP_DEFLATED
                        with zf.open(info, "w", force_zip64=True) as dst:
                            while chunk := src.read(CHUNK):
                                job.check()
                                dst.write(chunk)
                                job.progress(len(chunk), 0, name)
            job.progress(0, 1, name)


def _pack_tar(out, sources, job, mode):
    with tarfile.open(out, mode) as tf:
        for path, name in _walk(sources, job):
            job.check()
            # errors before tar writes anything (gone, unreadable) skip the item; one while a file's data
            # is written would leave a broken archive, so that one still ends the job
            f = None
            try:
                if not _plain_file(path):
                    tf.add(path, name, recursive=False)  # folders, links (as links), fifos; lstat fails first
                else:
                    f = open(path, "rb")
            except OSError as e:
                job.fail(path, e)
            if f:
                with f:
                    tf.addfile(tf.gettarinfo(arcname=name, fileobj=f), _Reader(f, job, name))
            if not fileops._is_dir(path):
                job.progress(0, 1, name)


def pack(sources, out, job):
    """Pack sources into the archive out (.zip or a tar kind by its name). Written to out.ncmd-part
    and renamed when complete, so Cancel or an error never leaves half an archive."""
    low = out.lower()
    mode = next((m for ext, m in TAR_MODES.items() if low.endswith(ext)), None)
    job.total_bytes, job.total_files = fileops.measure(sources)
    part = out + fileops.PART
    try:
        if mode:
            _pack_tar(part, sources, job, mode)
        else:
            _pack_zip(part, sources, job)
        os.replace(part, out)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(part)
        raise
