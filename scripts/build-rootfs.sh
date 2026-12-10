#!/usr/bin/env bash
source "$(dirname "$0")/a51-common.sh"
for cmd in sudo arch-chroot bsdtar tar zstd openssl ssh-keygen mkfs.ext4 depmod rsync curl flock; do need "$cmd"; done
exec 9>"$WORK/rootfs.lock"; flock -n 9 || die 'Another rootfs build is running'
verify_revisions
require_kernel_inputs loopback
[[ -s $OUT/kernel-loopback/modules.tar && -s $OUT/kernel-loopback/kernelrelease ]] || die 'Run build-kernel.sh loopback first'
[[ $BUILD_ROOTFS_TARBALL == yes || $BUILD_LOOPBACK_IMAGE == yes ]] || die 'Enable at least one output'
if [[ $ENABLE_SSH == yes || $BUILD_RECOVERY_IMAGE == yes ]]; then check_key; fi
if [[ $ENABLE_WIFI == yes ]]; then [[ -d $WIFI_FIRMWARE && -n $(find "$WIFI_FIRMWARE" -type f -name mx140.bin -print -quit) ]] || die "Extract mx140 firmware to $WIFI_FIRMWARE before building"; fi
if [[ -z $USER_PASSWORD_HASH ]]; then
  [[ -t 0 ]] || die 'Set USER_PASSWORD_HASH or run interactively'
  log "Choose password for $USERNAME"; USER_PASSWORD_HASH=$(openssl passwd -6)
fi
for hash in "$USER_PASSWORD_HASH" "$ROOT_PASSWORD_HASH"; do
  [[ -z $hash || ( $hash == \$* && $hash != *:* && $hash != *$'\n'* ) ]] || die 'Expected crypt password hash (not plaintext)'
done
if [[ ! -f $ROOTFS_TARBALL ]]; then
  mkdir -p "$(dirname "$ROOTFS_TARBALL")"
  curl --fail --location --retry 3 https://os.archlinuxarm.org/os/ArchLinuxARM-aarch64-latest.tar.gz -o "$ROOTFS_TARBALL.partial"
  mv "$ROOTFS_TARBALL.partial" "$ROOTFS_TARBALL"
fi
if [[ -n $ROOTFS_SHA256 ]]; then printf '%s  %s\n' "$ROOTFS_SHA256" "$ROOTFS_TARBALL" | sha256sum -c -; fi
ROOT=$(mktemp -d "$WORK/rootfs.XXXXXX")
log "Staging at $ROOT (retained for recovery builder)"
# No existing staging tree is removed or overwritten; remove old staging manually after review.
sudo -v
cleanup() {
  sudo rm -f "$ROOT/root/.a51-build-vars" "$ROOT/root/.a51-build-key" "$ROOT/root/.a51-build-sentinel" "$ROOT/root/.a51-provision" || true
}
trap cleanup EXIT
sudo bsdtar -xpf "$ROOTFS_TARBALL" -C "$ROOT"
sudo chmod 755 "$ROOT"
[[ $(sudo chroot "$ROOT" /usr/bin/uname -m) == aarch64 ]] || die 'binfmt AArch64 execution failed'
sudo rsync -a --chown=0:0 rootfs-overlay/ "$ROOT/"
[[ $ENABLE_ZRAM == yes ]] || sudo rm -f "$ROOT/etc/systemd/zram-generator.conf"
[[ $ANDROID_RUNTIME == droidloom ]] || sudo rm -f "$ROOT/etc/pacman.d/droidloom.conf"
# Reuse the exact upstream touch workaround already tested on this hardware.
sudo install -Dm755 "$REF/rootfs/etc/local.d/a51-touch.start" "$ROOT/usr/lib/a51/touch-init"
sudo install -d "$ROOT/root/.a51-packages"
for pair in 'base packages-base' 'plasma packages-plasma' 'optional packages-optional'; do
  read -r a b <<< "$pair"; sudo install -m644 "configs/$b.txt" "$ROOT/root/.a51-packages/$a"
done
sudo install -m700 scripts/provision-rootfs.sh "$ROOT/root/.a51-provision"
sudo touch "$ROOT/root/.a51-build-sentinel"
# Use a root-only temporary file; shell quoting protects whitespace and $ in hashes.
{
 for var in USERNAME USER_FULLNAME USER_UID USER_GID USER_SHELL USER_PASSWORD_HASH ROOT_PASSWORD_HASH HOSTNAME LOCALE TIMEZONE KEYMAP AUTOLOGIN ENABLE_SUDO SUDO_PASSWORDLESS ENABLE_SSH ENABLE_SSH_PASSWORD_AUTH ENABLE_WIFI ENABLE_ZRAM ENABLE_PIPEWIRE ENABLE_XWAYLAND ENABLE_GRAPHICS_DIAGNOSTICS ANDROID_RUNTIME ANDROID_GAPPS DISPLAY_SCALE BUILD_RECOVERY_IMAGE BUILD_DISABLE_PACMAN_SANDBOX; do
   printf '%s=%q\n' "$var" "${!var}"
 done
} | sudo sh -c 'umask 077; cat > "$1"' sh "$ROOT/root/.a51-build-vars"
if [[ $ENABLE_SSH == yes ]]; then sudo install -m600 "$SSH_PUBLIC_KEY_FILE" "$ROOT/root/.a51-build-key"; fi
# arch-chroot mounts API filesystems and supplies host DNS for the build.
# Avoid using WSL's resolver symlink in the final image.
sudo arch-chroot "$ROOT" /bin/bash /root/.a51-provision
cleanup
sudo rm -f "$ROOT/etc/resolv.conf"
sudo ln -s /run/systemd/resolve/stub-resolv.conf "$ROOT/etc/resolv.conf"
KREL=$(cat "$OUT/kernel-loopback/kernelrelease")
sudo install -d "$ROOT/usr/lib/modules"
sudo tar -xf "$OUT/kernel-loopback/modules.tar" -C "$ROOT/usr/lib/modules"
sudo depmod -b "$ROOT" "$KREL"
if [[ $ENABLE_WIFI == yes ]]; then
  sudo install -d "$ROOT/usr/lib/firmware/mx140"
  sudo cp -a "$WIFI_FIRMWARE/." "$ROOT/usr/lib/firmware/mx140/"
  sudo chown -R root:root "$ROOT/usr/lib/firmware/mx140"
fi
sudo install -d "$ROOT/boot/a51"
sudo install -m644 "$OUT/kernel-loopback/Image" "$OUT/kernel-loopback/exynos9611-a51.dtb" "$OUT/kernel-loopback/config" "$ROOT/boot/a51/"
sudo install -d -m755 "$ROOT/data"
# Ensure package scripts did not leave anything mounted below staging root.
if findmnt -rn -o TARGET | grep -F "$ROOT/" >/dev/null; then die "Staging still has mounts; inspect findmnt before proceeding"; fi
sudo cat "$ROOT/usr/share/a51-package-manifest.txt" > "$OUT/packages.txt"
{ sha256sum "$ROOTFS_TARBALL"; cat configs/upstream-revisions.txt; cat "$OUT/kernel-loopback/source-inputs.sha256"; printf 'kernelrelease %s\n' "$KREL"; } > "$OUT/sources.txt"
if [[ $BUILD_ROOTFS_TARBALL == yes ]]; then
  sudo tar --numeric-owner --acls --xattrs --xattrs-include='*' --sparse -C "$ROOT" -cf - . | zstd -T0 -10 -o "$OUT/arch-a51-rootfs.tar.zst.tmp" -f
  zstd -t "$OUT/arch-a51-rootfs.tar.zst.tmp"
  mv "$OUT/arch-a51-rootfs.tar.zst.tmp" "$OUT/arch-a51-rootfs.tar.zst"
fi
if [[ $BUILD_LOOPBACK_IMAGE == yes ]]; then
  IMG="$OUT/arch-a51-rootfs.img.tmp"
  rm -f -- "$IMG"; truncate -s "$LOOPBACK_SIZE" "$IMG"
  # -d populates ext4 directly from staging without needing a host loop mount.
  sudo mkfs.ext4 -F -m 0 -b 4096 -L ARCH_A51 -d "$ROOT" "$IMG"
  sudo e2fsck -fn "$IMG"
  mv "$IMG" "$OUT/arch-a51-rootfs.img"
fi
printf '%s\n' "$ROOT" > "$WORK/rootfs.path"
log 'Graphical rootfs built. No phone partitions touched.'
