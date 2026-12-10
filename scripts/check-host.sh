#!/usr/bin/env bash
source "$(dirname "$0")/a51-common.sh"
for c in sudo git make bc bison flex openssl "${CROSS_COMPILE}gcc" "${CROSS_COMPILE}ld" python3 readelf file cpio gzip zstd bsdtar arch-chroot depmod mkfs.ext4 rsync curl ssh-keygen flock; do need "$c"; done
verify_revisions
check_key
[[ -s $BOOT_TEMPLATE ]] || die 'Missing boot-clean.img (see README)'
[[ -s $BUSYBOX_BINARY ]] || die 'Missing static BusyBox from prior build'
[[ -r /proc/sys/fs/binfmt_misc/qemu-aarch64 ]] || log 'No qemu-aarch64 entry at standard location; verify target execution'
if [[ $ENABLE_WIFI == yes ]]; then [[ -d $WIFI_FIRMWARE ]] || die 'Missing extracted firmware directory'; fi
printf 'Build output: %s\nUser: %s\nRootfs: %s\nTest path: /data%s\nNative PARTUUID: %s\n' "$OUT" "$USERNAME" "$ROOTFS_TARBALL" "$LOOPBACK_PATH" "$NATIVE_PARTUUID"
df -h "$PROJECT"
