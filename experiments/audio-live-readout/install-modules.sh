#!/usr/bin/env bash
# Run on host before flashing. Stage only the new release; preserve all existing releases.
set -Eeuo pipefail
[[ $# == 2 ]] || { echo 'Usage: install-modules.sh BUILD_OUTPUT PHONE' >&2; exit 1; }
OUT=$(realpath "$1"); PHONE=$2
[[ $PHONE != -* ]]
(cd "$OUT"; sha256sum -c SHA256SUMS)
[[ -s $OUT/AUDIO-LIVE-BUILD-SUCCESS ]]
D=$OUT/kernel-loopback
REL=$(cat "$D/kernelrelease")
[[ $REL =~ ^6\.18\.58-a51-arch-audlive-[A-Za-z0-9+._-]+$ ]]
# Reject unexpected top-level paths and traversal in the builder archive.
tar -tvf "$D/modules.tar" | awk '$0 !~ /^[-d]/ {bad=1} END {exit bad}'
tar -tf "$D/modules.tar" | awk -v r="$REL" '$0 != r && $0 != r"/" && index($0,r"/")!=1 {bad=1} /(^|\/)\.\.(\/|$)/ {bad=1} END {exit bad}'
R=$(ssh "$PHONE" 'mktemp -d /tmp/a51-audlive-install.XXXXXX')
[[ $R =~ ^/tmp/a51-audlive-install\.[A-Za-z0-9]+$ ]]
scp "$D/modules.tar" "$D/kernelrelease" "$PHONE:$R/"
(cd "$D"; sha256sum modules.tar kernelrelease) | ssh "$PHONE" "cat > '$R/transfer.sha256'"
read -r -d '' remote <<'REMOTE' || :
    cd -- "$1"
    sha256sum -c transfer.sha256
    rel=$(cat kernelrelease)
    [[ "$rel" == "$2" && "$rel" =~ ^6[.]18[.]58-a51-arch-audlive-[A-Za-z0-9+._-]+$ ]]
    [[ ! -e /usr/lib/modules/$rel && ! -L /usr/lib/modules/$rel ]]
    stage=$(mktemp -d /usr/lib/modules/.audlive.XXXXXX)
    trap "rm -rf -- \"$stage\"" EXIT
    tar --no-same-owner --no-same-permissions -xf modules.tar -C "$stage"
    [[ -d "$stage/$rel" ]]
    mv -nT -- "$stage/$rel" "/usr/lib/modules/$rel"
    [[ ! -e "$stage/$rel" ]]
    depmod "$rel"
REMOTE
ssh -t "$PHONE" "sudo bash -ceu '$remote' _ '$R' '$REL'"
printf 'New modules staged for %s. Flash only %s/boot-arch-loopback.tar\n' "$REL" "$OUT"
