#!/usr/bin/env bash
# Isolated builder worktree, current clean V11-descendant index replay, no rootfs build or flash.
set -Eeuo pipefail
umask 077
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
[[ $EUID != 0 ]] || fail 'Run as your normal WSL user.'
[[ $# -le 2 ]] || fail 'Usage: build-audio09-r4.sh [builder-directory] [--prepare-only]'
root=$(realpath "${1:-.}")
mode=${2:-build}
[[ $mode == build || $mode == --prepare-only ]] || fail 'Invalid mode'
package=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
V11=1af5a8f040ec5f49c6e4499fe5f58ed4aa240cd6
BASE=1596c048709041133a33b06499ea42a7cce462d8
B=$(git -C "$root" rev-parse HEAD)
git -C "$root" merge-base --is-ancestor "$V11" "$B" ||
    fail 'Expected a builder checkout based on V11'
git -C "$root" diff --quiet && git -C "$root" diff --cached --quiet ||
    fail 'Builder has tracked changes.'
[[ $(git -C "$root" hash-object "$root/configs/upstream-revisions.txt") == 77d9f51139a8cff9d6cdca3e4011982671e2df88 ]] ||
    fail 'Unexpected upstream pins'
(cd "$package"; sha256sum -c SHA256SUMS)
# Resolve the original user settings with the original builder's own validator.
# Only kernel/BOOT settings (not login credentials) are carried into the isolated worktree.
source "$root/scripts/a51-common.sh"
[[ $PROJECT == "$root" ]] || fail 'Builder root mismatch'
verify_revisions
[[ $LOOPBACK_PATH == /arch-next/rootfs.img ]] || fail 'Unexpected rootfs path'
if [[ $mode == build ]]; then
    [[ -s $BUSYBOX_BINARY && -f $BOOT_TEMPLATE ]] || fail 'Missing BusyBox or boot template'
fi
[[ -z ${GIT_INDEX_FILE:-} ]] || fail 'Unset GIT_INDEX_FILE first'
# Use a new isolated builder worktree under the original work directory.
stamp=$(date -u +%Y%m%dT%H%M%SZ)
exp="$root/work/audio09-r4-$stamp-$$"
suffix="-a51-arch-audio09-r4-$stamp-$$"
[[ ! -e $exp ]] || fail 'Experiment path exists'
git -C "$root" worktree add --detach "$exp" "$B" >&2
for name in linux-a51 uniloader-a51 galaxy-a51-mainline; do
    ln -s "$(realpath "$root/$name")" "$exp/$name"
done
# Use the isolated defaults for non-build settings. These absolute input paths
# are the effective ones from the original builder, including custom locations.
conf="$exp/configs/audio09-r4-build.conf"
for var in BUSYBOX_BINARY BOOT_TEMPLATE ROOTFS_TARBALL WIFI_FIRMWARE SSH_PUBLIC_KEY_FILE \
           CROSS_COMPILE JOBS LOOPBACK_PATH USERDATA_PARTUUID NATIVE_PARTUUID; do
    printf '%s=%q\n' "$var" "${!var}"
done > "$conf"
printf 'BUILD_ODIN_ARCHIVE=yes\n' >> "$conf"
chmod 600 "$conf"
export A51_CONFIG="$conf"
# Replay both patches into a private temporary index. No changes to the original
# kernel checkout, its index, or any preexisting builder-managed worktree.
idx=$(mktemp "$exp/audio09-r4-index.XXXXXX")
rm -f "$idx"
trap 'rm -f -- "$idx"' EXIT
export GIT_INDEX_FILE="$idx"
git -C "$KERNEL" read-tree "$BASE"
git -C "$KERNEL" apply --cached --check "$root/patches/0001-a51-tested-baseline.patch"
git -C "$KERNEL" apply --cached "$root/patches/0001-a51-tested-baseline.patch"
baseline_tree=$(git -C "$KERNEL" write-tree)
for path in drivers/misc/a51-rt5665-id.c Documentation/devicetree/bindings/misc/samsung,a51-rt5665-id.txt; do
    if git -C "$KERNEL" cat-file -e ":$path" 2>/dev/null; then fail "Already present: $path"; fi
done
git -C "$KERNEL" apply --cached --check --whitespace=error-all "$package/08-a51-rt5665-id.patch"
git -C "$KERNEL" apply --cached --whitespace=error-all "$package/08-a51-rt5665-id.patch"
[[ $(git -C "$KERNEL" rev-parse :drivers/iommu/exynos-iommu.c) == 38c435d0de395d2ca7516796036866cf0c7b54b7 ]] || fail 'SysMMU preimage mismatch'
# Compose the diagnostic board fragment against the exact Audio08 index, not a guessed DTS hunk.
git -C "$KERNEL" apply --cached --check --whitespace=error-all "$package/09-a51-abox-preflight.patch"
git -C "$KERNEL" apply --cached --whitespace=error-all "$package/09-a51-abox-preflight.patch"
board=arch/arm64/boot/dts/exynos/exynos9611-a51.dts
blob=$({ git -C "$KERNEL" show ":$board"; printf '\n#include "abox09.dtsi"\n'; } | git -C "$KERNEL" hash-object -w --stdin)
git -C "$KERNEL" update-index --cacheinfo "100644,$blob,$board"
git -C "$KERNEL" diff --cached --check "$baseline_tree" --
selected_tree=$(git -C "$KERNEL" write-tree)
git -C "$KERNEL" diff --cached --name-only "$baseline_tree" -- > "$exp/audio09-r4-changed-files.txt"
cat > "$exp/audio09-r4-expected-files.txt" <<'FILES'
Documentation/devicetree/bindings/misc/samsung,a51-rt5665-id.txt
arch/arm64/boot/dts/exynos/abox09.dtsi
arch/arm64/boot/dts/exynos/exynos9611-a51.dts
drivers/iommu/exynos-iommu.c
drivers/misc/Kconfig
drivers/misc/Makefile
drivers/misc/a51-abox09.c
drivers/misc/a51-rt5665-id.c
drivers/regulator/s2mpu09-regulator.c
FILES
cmp "$exp/audio09-r4-changed-files.txt" "$exp/audio09-r4-expected-files.txt" || fail 'Unexpected changed files'
git -C "$KERNEL" diff --cached --binary --no-ext-diff --no-color "$BASE" -- > "$exp/patches/0001-a51-tested-baseline.patch"
unset GIT_INDEX_FILE
# Use the builder's pinned tracked config, never copy an old test config.
config="$exp/configs/kernel-a51.config"
sed -i "s/^CONFIG_LOCALVERSION=.*/CONFIG_LOCALVERSION=\"$suffix\"/" "$config"
if grep -Eq '^(# )?CONFIG_A51_RT5665_ID[= ]' "$config"; then fail 'Diagnostic config already present'; fi
printf '\n' >> "$config"
cat "$package/audio09-r4.config" >> "$config"
grep -Fxq "CONFIG_LOCALVERSION=\"$suffix\"" "$config" || fail 'Suffix not set'
# Independently ask the unchanged builder to prepare its expected full tree.
cd "$exp"
K=$(bash scripts/prepare-kernel.sh)
[[ $(git -C "$K" rev-parse HEAD) == "$BASE" ]] || fail 'Prepared kernel revision mismatch'
[[ $(git -C "$K" write-tree) == "$selected_tree" ]] || fail 'Prepared kernel tree mismatch'
git -C "$K" diff --quiet || fail 'Prepared source has tracked edits'
output="$exp/output/a51-v1"
mkdir -p "$output"
manifest="$output/audio09-r4-manifest.txt"
{
    printf 'builder=%s\nbase=%s\nbaseline_tree=%s\nselected_tree=%s\nsuffix=%s\n' "$B" "$BASE" "$baseline_tree" "$selected_tree" "$suffix"
    printf 'builder_worktree=%s\nprepared_kernel=%s\n' "$exp" "$K"
    sha256sum "$package/08-a51-rt5665-id.patch" "$package/09-a51-abox-preflight.patch" configs/kernel-a51.config patches/0001-a51-tested-baseline.patch
    while read -r _ path; do printf '%s %s\n' "$(git -C "$K" rev-parse ":$path")" "$path"; done < "$package/BASE-BLOBS.txt"
} > "$manifest"
printf 'Prepared experiment: %s\nOutput: %s\n' "$exp" "$output" >&2
if [[ $mode == --prepare-only ]]; then
    printf 'prepare-only: no build, no success marker.\n' >&2
    exit 0
fi
bash scripts/build-kernel.sh loopback
D="$output/kernel-loopback"
# Validate actual compiled DTB before packaging the BOOT image.
"$K/scripts/dtc/dtc" -I dtb -O dts "$D/exynos9611-a51.dtb" > "$exp/audio09-r4-dtb-check.dts"
python3 "$package/tests/check-reservation.py" "$exp/audio09-r4-dtb-check.dts"
grep -Fxq 'CONFIG_A51_RT5665_ID=m' "$D/config" || fail 'Diagnostic module not enabled by Kconfig'
grep -Fxq CONFIG_A51_ABOX09=m "$D/config" || fail 'ABOX diagnostic module not enabled'
grep -Fxq CONFIG_EXYNOS_IOMMU=y "$D/config" || fail 'Mainline IOMMU missing'
grep -Fxq '# CONFIG_SOUND is not set' "$D/config" || fail 'Unexpected ALSA enablement'
release=$(cat "$D/kernelrelease")
[[ $release == *"$suffix"* ]] || fail 'Release does not contain unique suffix'
tar -tf "$D/modules.tar" > "$exp/audio09-r4-module-list.txt"
awk -v prefix="$release/" 'index($0,prefix)==1 && $0 ~ /\/a51-rt5665-id\.ko(\.(zst|xz|gz))?$/ {found=1} END {exit !found}' "$exp/audio09-r4-module-list.txt" || fail 'Diagnostic module missing'
grep -Eq '/a51-abox09\.ko(\.(zst|xz|gz))?$' "$exp/audio09-r4-module-list.txt" || fail 'ABOX diagnostic module missing'
bash scripts/build-boot.sh loopback
[[ $(tar -tf "$output/boot-arch-loopback.tar") == boot.img ]] || fail 'Unexpected Odin archive'
(( $(stat -c %s "$output/boot-arch-loopback.img") <= 15104*4096 )) || fail 'BOOT too large'
printf 'kernelrelease=%s\n' "$release" >> "$manifest"
# Hash the resulting files with the existing builder; marker is included.
printf '%s\n' "$selected_tree" > "$output/AUDIO09-R4-BUILD-SUCCESS"
bash scripts/checksums.sh || { rm -f "$output/AUDIO09-R4-BUILD-SUCCESS"; fail 'Checksum generation failed'; }
(cd "$output"; sha256sum -c SHA256SUMS) || { rm -f "$output/AUDIO09-R4-BUILD-SUCCESS"; fail 'Checksum verification failed'; }
printf '\nSUCCESS: %s\n' "$output"
