#!/usr/bin/env bash
source "$(dirname "$0")/a51-common.sh"
verify_revisions
base=$(awk '$1 == "linux-a51" {print $2}' configs/upstream-revisions.txt)
patch="$PROJECT/patches/0001-a51-tested-baseline.patch"
[[ -s $patch ]] || die 'Missing kernel patch'
key=$(sha256sum "$patch" | cut -d' ' -f1)
target="$WORK/kernel-source-$base-$key"
# Calculate the exact expected tree in a temporary index, without touching the
# development checkout or its index. The source worktree is reusable across modes.
idx=$(mktemp "$WORK/kernel-index.XXXXXX")
rm -f "$idx"
trap 'rm -f "$idx"' EXIT
export GIT_INDEX_FILE="$idx"
git -C "$KERNEL" read-tree "$base"
git -C "$KERNEL" apply --cached --check "$patch"
git -C "$KERNEL" apply --cached "$patch"
expected=$(git -C "$KERNEL" write-tree)
unset GIT_INDEX_FILE
if [[ ! -e $target ]]; then
  git -C "$KERNEL" worktree add --detach "$target" "$base" >&2
  git -C "$target" apply --index "$patch"
fi
[[ $(git -C "$target" rev-parse HEAD) == "$base" ]] || die "Unexpected kernel worktree HEAD: $target"
[[ $(git -C "$target" write-tree) == "$expected" ]] || die "Kernel worktree index differs from patch: $target"
git -C "$target" diff --quiet || die "Kernel worktree has tracked edits: $target"
printf '%s\n' "$target"
