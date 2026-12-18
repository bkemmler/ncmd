#!/usr/bin/env bash
# Push ncmd's current branch to origin (GitHub) after safety checks.
#
#   packaging/gitpush.sh          push the current branch
#   packaging/gitpush.sh --tags   also push tags (e.g. v1.0.0)
#
# Refuses to push when: tracked files have uncommitted changes, origin has commits you do not
# have (pull first), or the files to be pushed contain customer data or secrets
# (*.xlsx, *.zip, *.bak, output/, sessions/, .env, *.pem, *.key, private keys of any name).
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
g() { git -C "$repo" "$@"; }
fail() { echo "ERROR: $*" >&2; exit 1; }

tags=""
case "${1:-}" in
    "") ;;
    --tags) tags=1 ;;
    *) fail "unknown option '$1' (usage: packaging/gitpush.sh [--tags])" ;;
esac

branch="$(g symbolic-ref --short -q HEAD)" || fail "no branch checked out (detached HEAD)"
g remote get-url origin >/dev/null 2>&1 || fail "no remote 'origin' (git remote add origin https://github.com/USER/ncmd.git)"

if ! g diff --quiet HEAD --; then
    g status --short --untracked-files=no >&2
    fail "uncommitted changes (above): commit or discard them first"
fi

echo "Fetching origin …"
g fetch -q origin || fail "git fetch failed (network or login; HTTPS remote: gh auth login --scopes workflow && gh auth setup-git)"

if g rev-parse -q --verify "refs/remotes/origin/$branch" >/dev/null; then
    behind="$(g rev-list --count "HEAD..origin/$branch")"
    [ "$behind" = 0 ] || fail "origin/$branch has $behind commit(s) you do not have: git -C $repo pull --no-rebase origin $branch"
    range="origin/$branch..HEAD"
    files="$(g diff --name-only "origin/$branch" HEAD)"
else
    range="HEAD"  # first push of this branch: everything
    files="$(g ls-tree -r --name-only HEAD)"
fi

bad="$(grep -E '(^|/)(output|sessions)/|\.(xlsx|zip|bak|pem|key)$|(^|/)\.env(\.|$)|(^|/)id_(rsa|ecdsa|ed25519)' <<<"$files" || true)"
keys="$(g grep -l -I -e '-----BEGIN [A-Z ]*PRIVATE KEY-----' HEAD -- || true)"
if [ -n "$bad$keys" ]; then
    printf '%s\n' $bad ${keys//HEAD:/} >&2
    fail "these files must not go to GitHub (customer data or secrets): remove them from the commits first"
fi

commits="$(g log --oneline "$range")"
if [ -z "$commits" ] && [ -z "$tags" ]; then
    echo "Nothing to push: origin/$branch is up to date."
    exit 0
fi
[ -z "$commits" ] || { echo "Pushing to $(g remote get-url origin) ($branch):"; echo "$commits"; }

g push -u origin "$branch" || fail "git push failed (see above)"
if [ -n "$tags" ]; then
    g push origin --tags || fail "git push --tags failed (see above)"
fi
echo "Done."
