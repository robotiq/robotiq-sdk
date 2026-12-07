#!/usr/bin/env bash
# Read-only checks around the tag of release PR <n>.
# Usage: tag-check.sh <pr> X.Y.Z            before tagging: checks, then prints the commands
#        tag-check.sh <pr> X.Y.Z --verify   after publishing: tag, release, VERSION, tag CI, the publish run and PyPI
#   --verify exits 2 while the publish run is waiting for the approval of the pypi environment or still running.
#   PYPI_URL (default https://pypi.org) names the index whose JSON API lists the files of the version.
set -euo pipefail
n=${1:?usage: tag-check.sh <pr> X.Y.Z [--verify]}; v=${2:?}; t=v$v
cd "$(git rev-parse --show-toplevel)"
git fetch --quiet --tags origin
fail() { echo "FAIL: $*" >&2; exit 1; }

M=$(gh pr view "$n" --json mergeCommit,state -q 'select(.state=="MERGED")|.mergeCommit.oid')
[ -n "$M" ] || fail "PR #$n is not merged"
git merge-base --is-ancestor "$M" origin/main || fail "$M is not on origin/main"
[ "$(git show "$M:VERSION" | tr -d '\r')" = "$v" ] || fail "VERSION at $M is not $v"
echo "merge commit: $(git log --oneline -1 "$M")"

if [ "${3:-}" = --verify ]; then
  [ "$(git rev-parse "$t^{commit}")" = "$M" ] || fail "$t does not point at $M"
  [ "$(git cat-file -t "$t")" = tag ] || fail "$t is not annotated"
  gh release view "$t" --json isDraft,isPrerelease,name -q '"release: \(.name) draft=\(.isDraft) prerelease=\(.isPrerelease)"'
  [ "$(gh release view "$t" --json isDraft -q .isDraft)" = false ] || fail "release is a draft"
  # The tag push runs CI too (the workflows listed under "CI on tags" in SKILL.md). A cancelled or failed run needs a look.
  echo "CI runs on the tag:"
  gh run list --branch "$t" -L 10 --json name,status,conclusion,url \
    -q '.[]|"  \(.conclusion // .status)\t\(.name)\t\(.url)"'
  gh run list --branch "$t" -L 10 --json conclusion,status -q '[.[]|select(.status!="completed" or .conclusion!="success")]|length' \
    | grep -qx 0 || echo "WARNING: tag CI is not all green: re-run a cancelled job (gh run rerun), report a real failure to the user"
  publish=$(gh run list --workflow publish.yml --branch "$t" --event push -L 1 --json status,conclusion,url \
    -q '.[0]|select(.)|"\(.status)|\(.conclusion)|\(.url)"')
  [ -n "$publish" ] || fail "no run of publish.yml on $t"
  IFS='|' read -r status conclusion url <<< "$publish"
  echo "publish run: $status $conclusion $url"
  if [ "$status" != completed ]; then
    echo "PENDING: the publish run has not finished (a reviewer of the pypi environment must approve the upload); run this again when it has" >&2; exit 2
  fi
  [ "$conclusion" = success ] || fail "the publish run did not succeed: $url"
  files=$(curl -fsS "${PYPI_URL:-https://pypi.org}/pypi/robotiq-mcp/$v/json" | jq -r '.urls[].filename') || fail "robotiq-mcp $v is not on PyPI"
  grep -qx "robotiq_mcp-$v.tar.gz" <<< "$files" || fail "PyPI holds no sdist of robotiq-mcp $v"
  platform_list=$(git show "$t:.github/workflows/publish.yml" | sed -n "/<<'JSON'/,/^ *JSON\$/p" | sed '1d;$d' | jq -r 'map(.wheel_platforms) | join(" ")')
  [ -n "$platform_list" ] || fail "publish.yml at $t names no wheel platforms"
  read -ra platforms <<< "$platform_list"
  for platform in "${platforms[@]}"; do
    found=0
    while read -r file; do
      case $file in *-abi3-$platform*.whl) found=1 ;; esac
    done <<< "$files"
    [ "$found" = 1 ] || fail "PyPI holds no wheel for $platform of robotiq-mcp $v"
  done
  echo "PyPI holds robotiq-mcp $v:"
  while read -r file; do echo "  $file"; done <<< "$files"
  echo "OK: $t -> $M, annotated, VERSION $v, release published, robotiq-mcp $v on PyPI"; exit 0
fi

git rev-parse -q --verify "refs/tags/$t" >/dev/null && fail "tag $t already exists"
prev=$(git describe --tags --abbrev=0 --match 'v[0-9]*' "$M^1")
echo "previous tag: $prev ($(git cat-file -t "$prev"))"
[ "$(git rev-list --count "$M..origin/main")" = 0 ] || echo "note: main moved past $M; still tag $M"
echo; echo "Commands to run after an explicit OK:"
echo "  git tag -a $t $M -m \"robotiq-sdk $v\""
echo "  git push origin $t"
echo "  gh release create $t --verify-tag --latest --title \"robotiq-sdk $v\" --notes-file <notes>"
