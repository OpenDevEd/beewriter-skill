#!/bin/sh
set -eu

repo=${1:-.}
commit=${2:-}
timeout_seconds=${3:-60}
remote=${4:-origin}

if [ -z "$commit" ]; then
  commit=$(git -C "$repo" rev-parse HEAD)
fi

case "$timeout_seconds" in
  ''|*[!0-9]*)
    echo "timeout must be an integer number of seconds" >&2
    exit 2
    ;;
esac

git -C "$repo" cat-file -e "$commit^{commit}"
started=$(date +%s)

while :; do
  if git -C "$repo" fetch --quiet "$remote" main; then
    if git -C "$repo" merge-base --is-ancestor "$commit" "$remote/main"; then
      echo "BeeWriter import confirmed: $commit is present in $remote/main"
      exit 0
    fi
  fi

  now=$(date +%s)
  elapsed=$((now - started))
  if [ "$elapsed" -ge "$timeout_seconds" ]; then
    break
  fi
  sleep 2
done

echo "BeeWriter import was not confirmed within ${timeout_seconds}s." >&2
echo "Remote candidate refs still pointing at the pushed commit:" >&2
git -C "$repo" ls-remote --heads "$remote" | awk -v oid="$commit" '$1 == oid { print "  " $0 }' >&2 || true
exit 1
