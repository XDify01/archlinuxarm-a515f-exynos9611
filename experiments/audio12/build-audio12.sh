#!/usr/bin/env bash
# Prepare a separate audio-readout BOOT. No ABOX activation or DT changes.
set -Eeuo pipefail
umask 077
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
[[ $EUID != 0 && $# -le 2 ]] || fail 'Usage: build-audio12.sh [builder-directory] [--prepare-only] (non-root)'
root=$(realpath "${1:-.}")
mode=${2:-build}
[[ $mode == build || $mode == --prepare-only ]] || fail 'Invalid mode'
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
patch="$here/01-a51-audio12-query.patch"
[[ -s $patch ]] || fail 'Missing experiment patch'
base=1596c048709041133a33b06499ea42a7cce462d8
builder=$(git -C "$root" rev-parse HEAD)
git -C "$root" diff --quiet && git -C "$root" diff --cached --quiet ||
    fail 'Use a clean builder checkout'
[[ $(git -C "$root" hash-object "$root/configs/upstream-revisions.txt") == 77d9f51139a8cff9d6cdca3e4011982671e2df88 ]] ||
    fail 'Unexpected upstream pins'

# Inherit only build inputs, not credentials or the normal output directory.
source "$root/scripts/a51-common.sh"
[[ $PROJECT == "$root" ]] || fail 'Unexpected builder path'
verify_revisions
[[ $LOOPBACK_PATH == /arch-next/rootfs.img ]] || fail 'Unexpected loopback path'
[[ -z ${GIT_INDEX_FILE:-} ]] || fail 'Unset GIT_INDEX_FILE first'
if [[ $mode == build ]]; then
    [[ -s $BUSYBOX_BINARY && -s $BOOT_TEMPLATE ]] || fail 'Missing BusyBox or BOOT template'
fi

# Compose in a private index. Verify only the intended kernel file changes.
index=$(mktemp "$WORK/audio12-index.XXXXXX")
rm "$index"
trap 'rm -f -- "$index"' EXIT
export GIT_INDEX_FILE=$index
git -C "$KERNEL" read-tree "$base"
git -C "$KERNEL" apply --cached "$PROJECT/patches/0001-a51-tested-baseline.patch"
before=$(git -C "$KERNEL" write-tree)
git -C "$KERNEL" apply --cached --check --whitespace=error-all "$patch"
git -C "$KERNEL" apply --cached --whitespace=error-all "$patch"
expected=$(printf '%s\n' drivers/firmware/samsung/exynos-acpm.c \
                  drivers/mailbox/exynos-mailbox.c include/linux/mailbox/exynos-message.h)
[[ $(git -C "$KERNEL" diff --cached --name-only "$before") == "$expected" ]] ||
    fail 'Unexpected kernel file changes in AUD observation overlay'
git -C "$KERNEL" diff --cached --check "$before"
test_tree=$(git -C "$KERNEL" write-tree)

# Do not change the normal builder, worktree, output, or r4 diagnostic.
stamp=$(date -u +%Y%m%dT%H%M%SZ)-$$
suffix=-a51-arch-aud12-$stamp
exp="$root/work/audio12-$stamp"
env -u GIT_INDEX_FILE git -C "$root" worktree add --detach "$exp" "$builder" >&2
for name in linux-a51 uniloader-a51 galaxy-a51-mainline; do
    ln -s -- "$(realpath "$root/$name")" "$exp/$name"
done
git -C "$KERNEL" diff --cached --binary --no-ext-diff --no-color "$base" -- > "$exp/patches/0001-a51-tested-baseline.patch"
unset GIT_INDEX_FILE
conf="$exp/configs/audio12-build.conf"
for var in BUSYBOX_BINARY BOOT_TEMPLATE ROOTFS_TARBALL WIFI_FIRMWARE SSH_PUBLIC_KEY_FILE            CROSS_COMPILE JOBS LOOPBACK_PATH USERDATA_PARTUUID NATIVE_PARTUUID; do
    printf '%s=%q\n' "$var" "${!var}"
done > "$conf"
printf 'BUILD_ODIN_ARCHIVE=yes\n' >> "$conf"
export A51_CONFIG=$conf
sed -i "s/^CONFIG_LOCALVERSION=.*/CONFIG_LOCALVERSION=\"$suffix\"/" "$exp/configs/kernel-a51.config"
grep -Fxq "CONFIG_LOCALVERSION=\"$suffix\"" "$exp/configs/kernel-a51.config"
# Preserve the local CPU clock driver. Disable the normal ACPM cpufreq
# client and experimental GPU ACPM DVFS in this experiment only.
for symbol in ARM_EXYNOS_ACPM_DVFS EXYNOS9610_G3D_ACPM_DVFS; do
    sed -i -E "/^(CONFIG_$symbol=|# CONFIG_$symbol is not set$)/d" "$exp/configs/kernel-a51.config"
    printf '# CONFIG_%s is not set\n' "$symbol" >> "$exp/configs/kernel-a51.config"
done

K=$(bash "$exp/scripts/prepare-kernel.sh")
[[ $(git -C "$K" write-tree) == "$test_tree" ]] || fail 'Unexpected prepared tree'
printf 'Prepared experiment: %s\nPrepared kernel: %s\n' "$exp" "$K"
[[ $mode != --prepare-only ]] || exit 0
bash "$exp/scripts/build-kernel.sh" loopback
OUT="$exp/output/a51-v1"
D=$OUT/kernel-loopback
grep -Fxq CONFIG_DEBUG_FS=y "$D/config" || fail 'Debugfs missing from kernel'
grep -Fxq CONFIG_EXYNOS_ACPM_PROTOCOL=y "$D/config" || fail 'ACPM protocol missing from kernel'
grep -Fxq CONFIG_EXYNOS9610_CPUCLK=y "$D/config" || fail 'Local CPU clock driver missing'
if grep -Eq '^CONFIG_(ARM_EXYNOS_ACPM_DVFS|EXYNOS9610_G3D_ACPM_DVFS)=[ym]$' "$D/config"; then
    fail 'Unexpected ACPM DVFS client in the experiment'
fi
release=$(cat "$D/kernelrelease")
[[ $release == *"$suffix"* ]] || fail 'Kernel release was not isolated'
bash "$exp/scripts/build-boot.sh" loopback
[[ $(tar -tf "$OUT/boot-arch-loopback.tar") == boot.img ]] || fail 'Unexpected Odin archive'
(( $(stat -c %s "$OUT/boot-arch-loopback.img") <= 15104*4096 )) || fail 'BOOT too large'
{
    printf 'builder=%s\nbase=%s\nbefore=%s\nselected=%s\nkernelrelease=%s\n'         "$builder" "$base" "$before" "$test_tree" "$release"
    sha256sum "$patch"
} > "$OUT/AUDIO12-BUILD-SUCCESS"
bash "$exp/scripts/checksums.sh"
(cd "$OUT"; sha256sum -c SHA256SUMS)
printf '\nSUCCESS: %s\n' "$OUT"
