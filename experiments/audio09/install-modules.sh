#!/usr/bin/env bash
# Run on host before flashing. Stage only the new release; preserve Audio08.
set -Eeuo pipefail
[[ $# == 2 ]] || { echo 'Usage: install-modules.sh BUILD_OUTPUT PHONE' >&2; exit 1; }
OUT=$(realpath "$1"); PHONE=$2
[[ $PHONE != -* ]]
(cd "$OUT"; sha256sum -c SHA256SUMS)
[[ -s $OUT/AUDIO09-R4-BUILD-SUCCESS ]]
D=$OUT/kernel-loopback
REL=$(cat "$D/kernelrelease")
[[ $REL =~ ^6\.18\.58-a51-arch-audio09-r4-[A-Za-z0-9+._-]+$ ]]
# Reject unexpected top-level paths and traversal in the builder archive.
tar -tf "$D/modules.tar" | awk -v r="$REL" '$0 != r && $0 != r"/" && index($0,r"/")!=1 {bad=1} /(^|\/)\.\.(\/|$)/ {bad=1} END {exit bad}'
R=$(ssh "$PHONE" 'mktemp -d /tmp/a51-r4-install.XXXXXX')
[[ $R =~ ^/tmp/a51-r4-install\.[A-Za-z0-9]+$ ]]
scp "$D/modules.tar" "$D/kernelrelease" "$PHONE:$R/"
(cd "$D"; sha256sum modules.tar kernelrelease) | ssh "$PHONE" "cat > '$R/transfer.sha256'"
ssh -t "$PHONE" "sudo bash -c 'set -e; cd $R; sha256sum -c transfer.sha256; rel=\$(cat kernelrelease); test ! -e /usr/lib/modules/\$rel; tar -xf modules.tar -C /usr/lib/modules; depmod \$rel; modinfo -k \$rel -F vermagic a51_abox09; modinfo -k \$rel -F version a51_abox09; test \"\$(modinfo -k \$rel -F version a51_abox09)\" = 09.4'"
printf 'New modules staged for %s. Flash only %s/boot-arch-loopback.tar\n' "$REL" "$OUT"
