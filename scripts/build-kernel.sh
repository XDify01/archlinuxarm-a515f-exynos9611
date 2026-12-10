#!/usr/bin/env bash
source "$(dirname "$0")/a51-common.sh"
mode=${1:-loopback}
[[ $mode == loopback || $mode == native || $mode == recovery ]] || die 'Usage: build-kernel.sh loopback|native|recovery'
for cmd in git make "${CROSS_COMPILE}gcc" python3 file readelf flock; do need "$cmd"; done
verify_revisions
exec 9>"$WORK/kernel.lock"; flock -n 9 || die 'Another kernel build is running'
[[ -s $BUSYBOX_BINARY ]] || die 'Missing previously compiled static BusyBox'
file "$BUSYBOX_BINARY" | grep -Eq 'ARM aarch64|ARM64' || die 'BusyBox is not AArch64'
if readelf -l "$BUSYBOX_BINARY" | grep -q INTERP; then die 'BusyBox must be static'; fi
# Save supplied BusyBox before building, never overwrite the old a51-phosh initramfs.
# Preserve the original checkout (including its existing build artifacts).
KERNEL=$(bash "$PROJECT/scripts/prepare-kernel.sh")
DEST="$OUT/kernel-$mode"; mkdir -p "$DEST"
rm -f "$DEST/source-inputs.sha256"
STAGE="$KERNEL/a51-builder-$mode"
mkdir -p "$STAGE"
install -m755 "$BUSYBOX_BINARY" "$STAGE/busybox"
cp configs/kernel-a51.config "$KERNEL/.config"
cd "$KERNEL"
scripts/config --enable ZRAM_BACKEND_ZSTD --enable ZSTD_COMPRESS --enable ZSTD_DECOMPRESS --enable EXT4_FS_POSIX_ACL --enable EXT4_FS_SECURITY --enable FUSE_FS --enable TMPFS_POSIX_ACL --enable TMPFS_XATTR
scripts/config --set-str INITRAMFS_SOURCE "a51-builder-$mode/list"
# Avoid using an unsigned external initramfs; keep early userspace built in.
if [[ $mode == recovery ]]; then
  [[ -s $WORK/recovery.cpio.gz ]] || die 'Run build-recovery.sh (after rootfs) instead.'
  scripts/config --set-str INITRAMFS_SOURCE "$WORK/recovery.cpio.gz"
else
  sed -e "s|@MODE@|$mode|g" -e "s|@USERDATA_UUID@|$USERDATA_PARTUUID|g" -e "s|@NATIVE_UUID@|$NATIVE_PARTUUID|g" -e "s|@LOOPBACK_PATH@|$LOOPBACK_PATH|g" "$PROJECT/initramfs/normal.init" > "$STAGE/init"
  sed "s|@STAGE@|a51-builder-$mode|g" "$PROJECT/initramfs/normal.list" > "$STAGE/list"
fi
make ARCH=arm64 CROSS_COMPILE="$CROSS_COMPILE" olddefconfig
for symbol in SECURITY_LANDLOCK SECURITYFS ANDROID_BINDER_IPC ANDROID_BINDERFS DMABUF_HEAPS_SYSTEM ZRAM_BACKEND_ZSTD EXT4_FS EXT4_FS_POSIX_ACL EXT4_FS_SECURITY FUSE_FS USB_CONFIGFS_ECM DEVTMPFS F2FS_FS BLK_DEV_LOOP SCSI_UFSHCD SCSI_UFS_EXYNOS; do
  grep -qx "CONFIG_$symbol=y" .config || die "Resolved kernel lacks CONFIG_$symbol=y"
done
grep -E '^CONFIG_LSM="([^" ]*,)?landlock(,[^" ]*)?"$' .config >/dev/null || die 'Landlock missing from active LSM default list'
make ARCH=arm64 CROSS_COMPILE="$CROSS_COMPILE" -j"$JOBS" Image dtbs modules
KREL=$(make -s ARCH=arm64 CROSS_COMPILE="$CROSS_COMPILE" kernelrelease)
install -m644 arch/arm64/boot/Image "$DEST/Image"
install -m644 arch/arm64/boot/dts/exynos/exynos9611-a51.dtb "$DEST/exynos9611-a51.dtb"
install -m644 .config "$DEST/config"
printf '%s\n' "$KREL" > "$DEST/kernelrelease"
# Build modules only for the normal baseline. Native/recovery share the same release
# and symbol versions; compare native modversions against loopback before deployment.
if [[ $mode != recovery ]]; then
  MODSTAGE=$(mktemp -d "$WORK/modules-$mode.XXXXXX")
  make ARCH=arm64 CROSS_COMPILE="$CROSS_COMPILE" INSTALL_MOD_PATH="$MODSTAGE" DEPMOD=true modules_install
  # Do not ship symlinks pointing into host source tree.
  rm -f "$MODSTAGE/lib/modules/$KREL/build" "$MODSTAGE/lib/modules/$KREL/source"
  [[ -n $(find "$MODSTAGE/lib/modules/$KREL" -name 'exynos9610-wlbt.ko*' -print -quit) ]] || die 'Wi-Fi module not built'
  tar -C "$MODSTAGE/lib/modules" -cf "$DEST/modules.tar.tmp" "$KREL"
  mv "$DEST/modules.tar.tmp" "$DEST/modules.tar"
  rm -rf -- "$MODSTAGE"
  cp Module.symvers "$DEST/Module.symvers"
  if [[ $mode == native && -f $OUT/kernel-loopback/Module.symvers ]]; then
    require_kernel_inputs loopback
    [[ $KREL == "$(cat "$OUT/kernel-loopback/kernelrelease")" ]] || die 'Kernel releases differ; do not use same rootfs'
    cmp -s <(LC_ALL=C sort "$DEST/Module.symvers") <(LC_ALL=C sort "$OUT/kernel-loopback/Module.symvers") || die 'Native and loopback module symbol versions differ'
  fi
fi
kernel_inputs > "$DEST/source-inputs.sha256.tmp"
mv "$DEST/source-inputs.sha256.tmp" "$DEST/source-inputs.sha256"
log "Built $mode kernel: $KREL"
