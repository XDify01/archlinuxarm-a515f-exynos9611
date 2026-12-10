#!/usr/bin/env bash
source "$(dirname "$0")/a51-common.sh"
mode=${1:-loopback}; [[ $mode == loopback || $mode == native || $mode == recovery ]] || die 'Usage: build-boot.sh loopback|native|recovery'
verify_revisions
require_kernel_inputs "$mode"
need flock
exec 9>"$WORK/uniloader.lock"; flock -n 9 || die 'uniLoader already building'
[[ -f $BOOT_TEMPLATE ]] || die "Missing cleaned boot template: $BOOT_TEMPLATE"
[[ -s $OUT/kernel-$mode/Image && -s $OUT/kernel-$mode/exynos9611-a51.dtb ]] || die 'Build corresponding kernel first'
# Build from a clean snapshot so previous blobs/configuration remain untouched.
UNIBUILD=$(mktemp -d "$WORK/uniloader-$mode.XXXXXX")
git -C "$UNI" archive HEAD | tar -xf - -C "$UNIBUILD"
mkdir -p "$UNIBUILD/blob"
cp "$OUT/kernel-$mode/Image" "$UNIBUILD/blob/Image"
cp "$OUT/kernel-$mode/exynos9611-a51.dtb" "$UNIBUILD/blob/dtb"
# uniLoader requires an external ramdisk blob even when
# the kernel contains its own built-in initramfs.
if [[ -f "$UNI/blob/ramdisk" ]]; then
    cp "$UNI/blob/ramdisk" "$UNIBUILD/blob/ramdisk"
else
    printf '' | cpio --quiet -o -H newc \
        > "$UNIBUILD/blob/ramdisk"
fi
make -C "$UNIBUILD" ARCH=aarch64 CROSS_COMPILE="$CROSS_COMPILE" a51_defconfig
make -C "$UNIBUILD" ARCH=aarch64 CROSS_COMPILE="$CROSS_COMPILE" -j"$JOBS"
name=boot-arch-$mode; member=boot.img; max=$((15104*4096))
if [[ $mode == recovery ]]; then name=recovery-arch; member=recovery.img; max=$((17360*4096)); fi
python3 "$REF/tools/repack_bootimg.py" "$BOOT_TEMPLATE" "$UNIBUILD/uniLoader" "$OUT/$name.img.tmp"
size=$(stat -c %s "$OUT/$name.img.tmp")
(( size <= max )) || die "$name exceeds partition capacity ($size > $max)"
mv "$OUT/$name.img.tmp" "$OUT/$name.img"
if [[ $BUILD_ODIN_ARCHIVE == yes ]]; then
  tmp=$(mktemp -d "$WORK/odin.XXXXXX")
  cp "$OUT/$name.img" "$tmp/$member"
  tar --format=ustar -C "$tmp" -cf "$OUT/$name.tar.tmp" "$member"
  mv "$OUT/$name.tar.tmp" "$OUT/$name.tar"
  # Test RAM recovery through the already-proven BOOT slot first if it fits.
  if [[ $mode == recovery ]] && (( size <= 15104*4096 )); then
    cp "$OUT/$name.img" "$tmp/boot.img"
    tar --format=ustar -C "$tmp" -cf "$OUT/boot-recovery-test.tar.tmp" boot.img
    mv "$OUT/boot-recovery-test.tar.tmp" "$OUT/boot-recovery-test.tar"
  fi
  rm -rf "$tmp"
fi
log "$name: $size bytes (limit $max)"

rm -rf -- "$UNIBUILD"
