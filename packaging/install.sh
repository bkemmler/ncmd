#!/usr/bin/env bash
# Install ncmd for the current user (Linux): `uv tool install` + menu entry.
#
#   packaging/install.sh              install or update (run again after `git pull`)
#   packaging/install.sh --uninstall  remove program and menu entry (settings, favorites, log stay)
#
# Needs uv (https://docs.astral.sh/uv/). No root rights; writes only below $HOME.
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
desktop="$apps/ncmd.desktop"

if ! command -v uv >/dev/null; then
    echo "ERROR: uv not found. Install it first: https://docs.astral.sh/uv/getting-started/installation/" >&2
    exit 1
fi

if [ "${1:-}" = "--uninstall" ]; then
    uv tool uninstall ncmd || echo "WARNING: uv tool uninstall failed (not installed?)" >&2
    rm -f "$desktop"
    update-desktop-database "$apps" 2>/dev/null || true
    echo "ncmd removed. Settings, favorites and log are kept in ~/.config/ncmd and ~/.local/share/ncmd."
    exit 0
fi

# --reinstall: uv would otherwise reuse a cached build of the same version and miss code changes;
# --constraints: the versions the CI tested, not whatever is newest today
uv tool install --force --reinstall --constraints "$repo/constraints.txt" "$repo"
bin="$(uv tool dir --bin)/ncmd"
if [ ! -x "$bin" ]; then
    echo "ERROR: $bin missing after uv tool install" >&2
    exit 1
fi

mkdir -p "$apps"
# absolute path: the menu works even before ~/.local/bin is on the session's PATH (next login)
sed "s|^Exec=ncmd$|Exec=$bin|" "$repo/packaging/ncmd.desktop" > "$desktop"
update-desktop-database "$apps" 2>/dev/null || true

if ! PATH="$PATH:/sbin:/usr/sbin" ldconfig -p 2>/dev/null | grep -q 'libxcb-cursor\.so\.0'; then
    echo "WARNING: libxcb-cursor0 seems missing, Qt will not start: sudo apt install libxcb-cursor0" >&2
fi
echo "ncmd installed: $bin"
echo "Menu entry: $desktop (Cinnamon menu: System Tools, or search 'ncmd')"
