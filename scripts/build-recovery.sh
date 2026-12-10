#!/usr/bin/env bash
source "$(dirname "$0")/a51-common.sh"
[[ $BUILD_RECOVERY_IMAGE == yes ]] || die 'Recovery build disabled in configuration'
for cmd in sudo python3 readelf cpio gzip ssh-keygen arch-chroot flock; do need "$cmd"; done
check_key
[[ -f $WORK/rootfs.path ]] || die 'Build rootfs first'
ROOT=$(cat "$WORK/rootfs.path")
[[ $ROOT == "$WORK/rootfs."* && -d $ROOT && ! -L $ROOT ]] || die 'Invalid staging root path'
exec 9>"$WORK/recovery.lock"; flock -n 9 || die 'Another recovery build is running'
STAGE=$(mktemp -d "$WORK/recovery.XXXXXX")
log "Recovery staging: $STAGE"
sudo python3 scripts/recovery-tree.py "$ROOT" "$STAGE" "$BUSYBOX_BINARY" "$SSH_PUBLIC_KEY_FILE" "$PROJECT/initramfs/recovery.init"
# Generate a per-build Dropbear host key under the target ABI, with no password login.
keypath=/root/.a51-recovery-key-$$
cleanup() { sudo rm -f "$ROOT$keypath"; }
trap cleanup EXIT
sudo arch-chroot "$ROOT" /usr/bin/dropbearkey -t ed25519 -f "$keypath"
sudo install -m600 "$ROOT$keypath" "$STAGE/etc/dropbear/dropbear_ed25519_host_key"
sudo arch-chroot "$ROOT" /usr/bin/dropbearkey -y -f "$keypath" > "$OUT/recovery-hostkey.txt"
cleanup
# Run a small actual AArch64 smoke test before packing; no block devices touched.
sudo chroot "$STAGE" /bin/busybox true
sudo chroot "$STAGE" /usr/bin/sgdisk --version
sudo chroot "$STAGE" /usr/bin/mke2fs -V
sudo chroot "$STAGE" /usr/bin/dropbear -V
sudo bash -c 'cd "$1"; find . -print0 | LC_ALL=C sort -z | cpio --null -o --format=newc --owner=0:0' sh "$STAGE" | gzip -9 > "$WORK/recovery.cpio.gz.tmp"
mv "$WORK/recovery.cpio.gz.tmp" "$WORK/recovery.cpio.gz"
gzip -t "$WORK/recovery.cpio.gz"
"$PROJECT/scripts/build-kernel.sh" recovery
"$PROJECT/scripts/build-boot.sh" recovery
log 'Recovery built; it never modifies GPT or mounts userdata automatically.'
