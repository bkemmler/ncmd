#!/usr/bin/env bash
# Release ncmd: tag vX.Y.Z, push it (with packaging/gitpush.sh) and create the GitHub release.
#
#   packaging/release.sh [--force]
#
# Before: set the new version in pyproject.toml, add a line "- **X.Y.Z**: what changed" to
# the "Versions" section of README.md, commit both, push (packaging/gitpush.sh) and wait for
# the GitHub "tests" run of that commit. The script then checks (on main, nothing uncommitted,
# tag not yet there, version above the last tag, README line present), and refuses (WP77) unless
#   - the newest "tests" run of HEAD on GitHub succeeded on Linux, macOS and Windows, and
#   - WORKPACKAGES.md has no 🔧 row (code not tested yet), or the README line says "untested".
# --force releases anyway and says what it overrides. Then it runs the tests, creates the annotated
# tag, pushes branch + tag and creates the release with gh (GitHub CLI, `gh auth login` once).
# GitHub attaches the source code as zip/tar.gz to the release by itself.
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
g() { git -C "$repo" "$@"; }
fail() { echo "ERROR: $*" >&2; exit 1; }

force=0
case "${1:-}" in
    "") ;;
    --force) force=1 ;;
    *) fail "usage: packaging/release.sh [--force]" ;;
esac

ci_problem() {  # prints why the tests run of HEAD does not allow a release; nothing if green
    command -v gh >/dev/null || { echo "gh (GitHub CLI) is not installed: sudo apt install gh / brew install gh"; return; }
    (cd "$repo" && gh auth status) >/dev/null 2>&1 || { echo "gh is not logged in: gh auth login"; return; }
    local run id status conclusion
    # one run with the Linux, macOS and Windows jobs (fail-fast off): success = all three green
    run="$(cd "$repo" && gh run list --workflow tests.yml --commit "$(g rev-parse HEAD)" --limit 1 \
        --json databaseId,status,conclusion --jq '.[] | "\(.databaseId) \(.status) \(.conclusion)"')" ||
        { echo "gh run list failed (see above)"; return; }
    read -r id status conclusion <<<"$run" || true
    if [ -z "${id:-}" ]; then
        echo "no GitHub tests run for HEAD yet: push first (packaging/gitpush.sh), then wait for it"
    elif [ "$status" != completed ]; then
        echo "tests run $id is still $status: wait for it (gh run watch $id)"
    elif [ "$conclusion" != success ]; then
        echo "tests run $id ended with '$conclusion': fix it, or for a flaky/cancelled job: gh run rerun $id --failed"
    fi
}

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

problems=()
ci="$(ci_problem)"
[ -z "$ci" ] || problems+=("$ci")
if grep -q '| 🔧 |' "$repo/WORKPACKAGES.md" 2>/dev/null && ! grep -qi untested <<<"$notes"; then
    problems+=("WORKPACKAGES.md has 🔧 rows (code you have not tested yet): test them, or say \"untested\" in the README line '- **$version**: …'")
fi
if [ ${#problems[@]} -gt 0 ]; then
    for p in "${problems[@]}"; do
        if [ "$force" = 1 ]; then echo "WARNING: --force releases despite: $p" >&2; else echo "ERROR: $p" >&2; fi
    done
    [ "$force" = 1 ] || fail "nothing released (packaging/release.sh --force overrides these checks)"
fi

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
