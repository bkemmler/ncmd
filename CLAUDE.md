# ncmd — notes for Claude sessions

Two-panel file manager (PySide6). Design: `CONCEPT.md`, open work packages and status: `WORKPACKAGES.md`
(done ones: `WORKPACKAGES.done.md`), user docs: `README.md` (English). Talk to the user in German.
`WORKPACKAGES.md` takes the place of a `REQUIREMENTS.md` here (user decision 2026-12-22): do not ask for one.

## Test

```bash
timeout 200 /home/bernd/ai/ncmd/.venv/bin/python -m pytest -q /home/bernd/ai/ncmd/tests
```

The `.venv` must have the CI's versions (`constraints.txt`, PySide6 below 6.12), else a test can pass
here and fail in CI. After a version change in `constraints.txt` (or when in doubt):

```bash
/home/bernd/ai/ncmd/.venv/bin/python -m pip install -q -e "/home/bernd/ai/ncmd[dev]" -c /home/bernd/ai/ncmd/constraints.txt
```

Runs offscreen (`conftest.py`), each test with its own temporary settings file. Screenshots for a
visual check: `widget.grab().save()` into `build/` (gitignored; `$TMPDIR` is not readable by the
Read tool), look, delete. Offscreen script: `QApplication(['x', '-platform', 'offscreen'])`.
CI: `.github/workflows/tests.yml` runs the same suite on Linux, macOS and Windows on every push / pull
request; code that only works on one OS needs a `skipif` in its test (`conftest.posix_only` for Linux/macOS only).
Tests: compare paths with `os.path.basename`/`normpath`, never by splitting on `/` (Windows uses `\`).

## Per work package

1. Code + pytest; keys in the README Keys table must match `ncmd/keyhelp.py` (a test checks it).
   Ground rule: every dialog ncmd opens works fully by keyboard **and** by mouse (default button on
   `Enter`, `Esc` cancels, lists reachable with arrow keys, nothing that needs only one of them).
2. `WORKPACKAGES.md`: 🔧 when code is done, ✅ only after the user says it is tested; a ✅ row then
   moves to `WORKPACKAGES.done.md` under the same stage heading (create it there if missing).
3. README: behaviour, settings, tests paragraph, manual checklist item.
4. Commit locally on `main`; stage files **by name** (the sandbox leaves placeholder files such as
   `.bashrc`, `.mcp.json`, `.vscode`, `.claude/` in this folder — never stage them).
5. Never push or tag: the user runs `packaging/gitpush.sh` / `packaging/release.sh`.

## Versions and releases

- Version lives only in `pyproject.toml`; after changing it run
  `.venv/bin/python -m pip install -q -e . --no-deps` so `applog.version()` shows it.
- Before raising it, look at `git tag -l`: a released version is never changed, new features
  after the last tag get the next minor version.
- A release needs the README line `- **X.Y.Z**: notes` (Versions section; it is the release
  text), README status and checklist header on the same version.
- Release rule (WP77): CI green on all three systems + the README *Smoke check* on each system
  before `release.sh`. The script enforces CI and 🔧 rows (the user writes "untested" into the
  version line if needed); never suggest `--force` as the normal way.
