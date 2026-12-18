"""WP69: git status of a panel directory for the name colours. No Qt here: runs in a worker thread."""
import functools
import logging
import os
import shutil
import subprocess
import sys
import unicodedata

from . import remote

log = logging.getLogger(__name__)
TIMEOUT = 10  # s; a repo slower than this just stays uncoloured
_warned = set()  # work tree tops whose git error was logged already


def git():
    """Path of a usable git, or None. macOS: /usr/bin/git without Command Line Tools would ask to install them."""
    if sys.platform != "darwin":
        return shutil.which("git")
    exe = shutil.which("git", path=remote.BREW) or shutil.which("git")
    return exe if exe != "/usr/bin/git" or _xcode() else None


@functools.cache
def _xcode():
    try:
        return subprocess.run(["xcode-select", "-p"], capture_output=True).returncode == 0
    except OSError:
        return False


def key(path):
    """Paths as dict keys: one separator style and case rule (Windows), NFC (macOS names may be NFD)."""
    return os.path.normcase(unicodedata.normalize("NFC", os.path.normpath(path)))


def git_dir(folder):
    """The repository of a work tree root: its .git (a folder, or a file in worktrees/submodules), else a
    `.sync*` folder holding a git directory (HEAD + objects: a renamed .git); None for any other folder."""
    if os.path.exists(os.path.join(folder, ".git")):
        return os.path.join(folder, ".git")
    try:
        names = sorted(e.name for e in os.scandir(folder) if e.name.startswith(".sync") and e.is_dir())
    except OSError:
        return None
    return next((os.path.join(folder, n) for n in names if os.path.isfile(os.path.join(folder, n, "HEAD"))
                 and os.path.isdir(os.path.join(folder, n, "objects"))), None)


def top_of(path):
    """The work tree root: nearest folder with a git_dir; None outside.
    Walked in Python: no process outside a repo, and the top keeps the panel's path form (symlinks, 8.3 names)."""
    while not git_dir(path):
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent
    return path


def status(cwd):
    """(top, {key: 'M' | '?' | '!'}, {keys of folders below cwd with a change inside}) or None."""
    exe = git()
    top = exe and top_of(cwd)
    if not top:
        return None
    repo = git_dir(top)
    where = [] if os.path.basename(repo) == ".git" else [f"--git-dir={repo}", f"--work-tree={top}"]
    try:
        # --no-optional-locks: no index refresh write racing the user's own git; no --untracked-files so a
        # dotfile repo's status.showUntrackedFiles=no holds; `-- .`: only this directory, fast in big repos;
        # --ignored=matching: an ignored folder (node_modules) is one entry, git does not walk into it
        run = subprocess.run([exe, "--no-optional-locks", "-C", cwd, *where, "status", "--porcelain=v1", "-z",
                              "--ignored=matching", "--", "."], capture_output=True, stdin=subprocess.DEVNULL,
                             timeout=TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        error = run.returncode and (run.stderr.decode(errors="replace").strip() or f"exit {run.returncode}")
    except (OSError, subprocess.TimeoutExpired) as e:
        error = e
    if error:
        if top not in _warned:  # once per repo: it is retried after every file job
            _warned.add(top)
            log.warning("git status in %s: %s", cwd, error)
        return None
    entries, dirty, base = {}, set(), key(cwd)
    fields = os.fsdecode(run.stdout).split("\0")
    i = 0
    while i < len(fields) and fields[i]:
        xy, paths = fields[i][:2], [fields[i][3:]]  # paths relative to the work tree top, `/` on every OS
        if "R" in xy or "C" in xy:  # rename/copy, in the index or the work tree (" R"): the old path follows
            i += 1
            paths.append(fields[i])
        i += 1
        for n, rel in enumerate(paths):
            p = key(os.path.join(top, rel))
            if n == 0:
                entries[p] = "?" if xy == "??" else "!" if xy == "!!" else "M"
            if xy != "!!":
                d = os.path.dirname(p)
                while len(d) > len(base):  # folders between the entry and cwd
                    dirty.add(d)
                    d = os.path.dirname(d)
    entries.pop(key(repo), None)  # a .sync* git dir is no .git: git lists it as untracked unless excluded
    return key(top), entries, dirty


def code(st, path, is_dir):
    """'M' | '?' | '!' | None for path; folders: 'M' when anything below changed or they are new."""
    top, entries, dirty = st
    p = start = key(path)
    if is_dir and p in dirty:
        return "M"
    while len(p) >= len(top):
        c = entries.get(p)
        if c and (p == start or c in "?!"):  # from a folder only untracked/ignored is inherited
            return "M" if is_dir and c == "?" else c
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent
    return None
