#!/usr/bin/env bash
# Host: assemble exact known firmware, transfer, run and retrieve the report.
set -Eeuo pipefail
umask 077
[[ $# == 2 ]] || { echo 'Usage: run-audio09-r4.sh PHONE EXTRACTED_STOCK_VENDOR' >&2; exit 1; }
P=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
PHONE=$1; ROOT=$2
[[ $PHONE != -* ]]
(cd "$P"; sha256sum -c SHA256SUMS >&2)
REL=$(ssh "$PHONE" uname -r)
[[ $REL == 6.18.58-a51-arch-audio09-r4-* && $REL != */* ]]
mkdir -p "$P/output"
OUT=$(mktemp -d "$P/output/$REL.XXXXXX")
[[ ! -d $ROOT/firmware ]] || ROOT=$ROOT/firmware
python3 "$P/firmware09.py" "$ROOT" --stage "$OUT/staged" > "$OUT/firmware-inventory.json"
# This revision is restricted to the exact seven files from the r2 report.
(cd "$OUT/staged"; sha256sum -c "$P/FIRMWARE-IMAGES.sha256")
cp "$P/diagnose-audio09-r4.sh" "$OUT/"
(cd "$OUT"; sha256sum diagnose-audio09-r4.sh; cd staged; sha256sum sram-offline.bin dram-offline.bin) > "$OUT/transfer.sha256"
R=$(ssh "$PHONE" 'mktemp -d /tmp/a51-audio09-r4.XXXXXX')
[[ $R =~ ^/tmp/a51-audio09-r4\.[A-Za-z0-9]+$ ]]
scp "$OUT/staged/sram-offline.bin" "$OUT/staged/dram-offline.bin" "$OUT/diagnose-audio09-r4.sh" "$OUT/transfer.sha256" "$PHONE:$R/"
printf 'Host output: %s\nRemote output: %s\n' "$OUT" "$R"
set +e
ssh -t "$PHONE" "sudo bash '$R/diagnose-audio09-r4.sh'"
rc=$?
scp -r "$PHONE:$R/report" "$OUT/" || echo 'Report retrieval failed; preserve remote directory' >&2
set -e
printf 'Host output: %s\nPhone exit: %s\n' "$OUT" "$rc"
exit "$rc"
