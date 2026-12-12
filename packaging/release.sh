#!/usr/bin/env bash
# Release ncmd: tag vX.Y.Z, push it (with packaging/gitpush.sh) and create the GitHub release.
#
#   packaging/release.sh
#
# Before: set the new version in pyproject.toml, add a line "- **X.Y.Z**: what changed" to
# the "Versions" section of README.md, commit both. The script then checks (on main, nothing
# uncommitted, tag not yet there, version above the last tag, README line present), runs the tests, creates the annotated
# tag, pushes branch + tag and creates the release with gh (GitHub CLI, `gh auth login` once).
# GitHub attaches the source code as zip/tar.gz to the release by itself.
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
g() { git -C "$repo" "$@"; }
fail() { echo "ERROR: $*" >&2; exit 1; }

version="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$repo/pyproject.toml")"
[ -n "$version" ] || fail "no version = \"X.Y.Z\" line in pyproject.toml"
tag="v$version"

[ "$(g symbolic-ref --short -q HEAD || true)" = main ] || fail "releases are made from main (git -C $repo switch main)"
g diff --quiet HEAD -- || fail "uncommitted changes: commit them first"
if g rev-parse -q --verify "refs/tags/$tag" >/dev/null; then
    fail "tag $tag exists already: raise the version in pyproject.toml first"
fi
last="$(g tag -l 'v[0-9]*' --sort=-v:refname | head -1)"
if [ -n "$last" ] && [ "$(printf '%s\n%s\n' "${last#v}" "$version" | sort -V | tail -1)" != "$version" ]; then
    fail "version $version is below the last release $last: raise it in pyproject.toml"
fi
notes="$(sed -n "s/^- \*\*${version//./\\.}\*\*: //p" "$repo/README.md" | head -1)"
[ -n "$notes" ] || fail "README.md has no line '- **$version**: …' in the Versions section"

if [ -x "$repo/.venv/bin/python" ] && [ -d "$repo/tests" ]; then
    echo "Running tests …"
    "$repo/.venv/bin/python" -m pytest -q "$repo/tests" || fail "tests failed, nothing released"
else
    echo "WARNING: tests not run (no .venv/bin/python or tests/)" >&2
fi

echo "Tagging $tag: $notes"
g tag -a "$tag" -m "ncmd $version: $notes"
if ! "$repo/packaging/gitpush.sh" --tags; then
    g tag -d "$tag" >/dev/null
    fail "push failed (see above), local tag $tag removed again; fix it and run release.sh again"
fi

web="$(g remote get-url origin | sed -e 's#^git@github.com:#https://github.com/#' -e 's#\.git$##')"
if command -v gh >/dev/null && (cd "$repo" && gh release create "$tag" --verify-tag --title "ncmd $version" --notes "$notes"); then
    echo "Done: $web/releases/tag/$tag"
else
    echo "WARNING: tag $tag is on GitHub, but the release page could not be created with gh" >&2
    echo "  (install: sudo apt install gh; log in: gh auth login), or create it in the browser:" >&2
    echo "  $web/releases/new?tag=$tag" >&2
    exit 1
fi
