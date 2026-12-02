#!/usr/bin/env bash
# Prepare the release commit locally: branch release/vX.Y.Z from origin/main,
# write X.Y.Z to the root VERSION file and to the robotiq-grippers pin of
# grippers/mcp/pyproject.toml, and commit. Pushes nothing.
# Usage: [TRAILER="Co-Authored-By: ..."] bump.sh X.Y.Z
set -euo pipefail
v=${1:?usage: bump.sh X.Y.Z}
[[ $v =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "not X.Y.Z: $v" >&2; exit 1; }
cd "$(git rev-parse --show-toplevel)"
F=VERSION
PIN_FILE=grippers/mcp/pyproject.toml
[ -z "$(git status --porcelain)" ] || { echo "working tree not clean: use a fresh worktree" >&2; exit 1; }
git fetch --quiet origin
cur=$(git show origin/main:$F | tr -d '\r' | sed -n '/^[0-9]*\.[0-9]*\.[0-9]*$/p')
[ -n "$cur" ] || { echo "no X.Y.Z line in $F on main" >&2; exit 1; }
[ "$(printf '%s\n%s\n' "$cur" "$v" | sort -V | tail -1)" = "$v" ] && [ "$cur" != "$v" ] \
  || { echo "$v is not above $cur on main" >&2; exit 1; }
git rev-parse -q --verify "refs/heads/release/v$v" >/dev/null && { echo "branch release/v$v exists" >&2; exit 1; }
start=$(git symbolic-ref -q --short HEAD || git rev-parse HEAD)
made=0
undo() {
  [ "$made" = 1 ] || return 0
  git checkout -q -- . && git switch -q "$start" && git branch -q -D "release/v$v" \
    && echo "release/v$v removed: nothing is left behind, fix the cause and run again" >&2
}
trap undo EXIT
git switch -q -c "release/v$v" --no-track origin/main
made=1
printf '%s\n' "$v" > $F
sed -i.bak -E "s/\"robotiq-grippers==[0-9]+\.[0-9]+\.[0-9]+\"/\"robotiq-grippers==$v\"/" $PIN_FILE && rm -f $PIN_FILE.bak
[ "$(git diff --numstat)" = "$(printf '1\t1\t%s\n1\t1\t%s' $F $PIN_FILE)" ] || { echo "unexpected diff:" >&2; git diff --stat >&2; exit 1; }
if [ -n "${TRAILER:-}" ]; then git commit -q -am "chore(release): $v" -m "$TRAILER"
else git commit -q -am "chore(release): $v"; fi
made=0
git log --oneline -1 && git show --stat --format= HEAD
