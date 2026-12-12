"""Archives (zip, tar family, single .gz/.bz2/.xz) browsed like directories.

Enter on an archive unpacks it into a temporary directory and the panel shows that copy, so
viewing, quick view, search and F5 work unchanged. Nothing is written back to the archive.
The copies are reused while the archive is unchanged and removed when ncmd quits.
"""
import atexit
import bz2
import gzip
import lzma
import logging
import os
import shutil
import tarfile
import tempfile
import time
import zipfile

log = logging.getLogger(__name__)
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
        _temp = tempfile.mkdtemp(prefix="ncmd-archives-")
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
    except (OSError, EOFError, zipfile.BadZipFile, tarfile.TarError, lzma.LZMAError) as e:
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
            except (OSError, RuntimeError, zipfile.BadZipFile, ValueError) as e:  # RuntimeError: encrypted
                job.fail(info.filename, e)
            job.progress(info.file_size, 1, info.filename)


def _tar(path, dest, job):
    with tarfile.open(path) as tf:
        members = tf.getmembers()
        job.total_files, job.total_bytes = len(members), sum(m.size for m in members)
        for m in members:
            job.check()
            try:
                tf.extract(m, dest, filter="data")  # refuses '..', absolute paths, links leaving dest, devices
            except (OSError, tarfile.TarError) as e:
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
