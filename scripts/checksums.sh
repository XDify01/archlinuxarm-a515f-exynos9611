#!/usr/bin/env bash
source "$(dirname "$0")/a51-common.sh"
cd "$OUT"
find . -type f ! -name SHA256SUMS ! -name '*.tmp' -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum > SHA256SUMS.tmp
mv SHA256SUMS.tmp SHA256SUMS
