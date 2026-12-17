#!/usr/bin/env bash
# Install or update the ncmd app on macOS (Apple Silicon) from the GitHub release.
#
#   bash update-macos.sh                       newest release from GitHub
#   bash update-macos.sh ncmd-macos-v1.9.0.zip  a zip you already have (e.g. a workflow artifact)
#
# Does the steps from README "Install (macOS)": unzip, copy to ~/Applications/ncmd.app,
# remove the quarantine flag, set the execute right, sign locally (ad hoc), start it.
# The old app is kept until the new one is signed; on an error it is put back.
# Settings, favorites and log are not touched. No sudo needed.
set -euo pipefail

repo="bkemmler/ncmd"
app="$HOME/Applications/ncmd.app"
plist="Contents/Info.plist"

fail() { echo "ERROR: $*" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || fail "this script is for macOS (Linux: packaging/install.sh)"
[ "$(uname -m)" = "arm64" ] || fail "the app is built for Apple Silicon (arm64), this Mac is $(uname -m)"
if pgrep -f "ncmd.app/Contents/MacOS/ncmd" >/dev/null; then
    fail "ncmd is running: quit it first (Cmd+Q), then run this script again"
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ $# -ge 1 ]; then
    [ -f "$1" ] || fail "zip not found: $1"
    zip="$1"
else
    echo "Looking up the newest release of $repo ..."
    json="$(curl -fsSL "https://api.github.com/repos/$repo/releases/latest")" \
        || fail "could not read the newest release from GitHub (network? rate limit?)"
    # no jq on a stock Mac: pick the asset URL out of the JSON with grep
    url="$(echo "$json" | grep -o '"browser_download_url": *"[^"]*ncmd-macos-v[^"]*\.zip"' \
        | grep -o 'https://[^"]*' | head -n 1 || true)"
    [ -n "$url" ] || fail "the newest release has no ncmd-macos zip (yet): the build takes about 10 minutes after a release"
    zip="$work/$(basename "$url")"
    echo "Downloading $url"
    curl -fL --progress-bar -o "$zip" "$url" || fail "download failed: $url"
fi

ditto -x -k "$zip" "$work/unpacked" || fail "could not unzip $zip"
new="$work/unpacked/ncmd.app"
[ -d "$new" ] || fail "no ncmd.app inside $zip"

newver="$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$new/$plist" 2>/dev/null || echo '?')"
oldver="-"
[ -d "$app" ] && oldver="$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$app/$plist" 2>/dev/null || echo '?')"
echo "Installed: $oldver   new: $newver"

mkdir -p "$HOME/Applications"
backup=""
if [ -d "$app" ]; then
    backup="$work/ncmd.app.old"
    mv "$app" "$backup" || fail "could not move the old app out of the way: $app"
fi
restore() {
    rm -rf "$app"
    if [ -n "$backup" ]; then mv "$backup" "$app" && echo "The old app ($oldver) is back in place." >&2; fi
    fail "$1"
}

ditto "$new" "$app" || restore "could not copy the new app to $app"
xattr -dr com.apple.quarantine "$app" 2>/dev/null || true  # not set when the zip came by curl
chmod +x "$app/Contents/MacOS/ncmd" || restore "could not set the execute right (README: Install (macOS), sudo chmod)"
codesign --force --deep -s - "$app" || restore "codesign failed"

echo "ncmd $newver installed: $app"
if [ -d "/Applications/ncmd.app" ]; then
    echo "WARNING: there is another copy in /Applications; Spotlight may start that one. Remove it or replace it with this one." >&2
fi
open "$app"
