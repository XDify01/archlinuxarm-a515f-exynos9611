#!/usr/bin/env bash
# Sourced by host scripts. Never source an untrusted configuration.
set -Eeuo pipefail
umask 077
PROJECT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$PROJECT"
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '\n==> %s\n' "$*" >&2; }
need() { command -v "$1" >/dev/null || die "Missing host command: $1"; }
[[ $EUID != 0 ]] || die 'Run host builders as your normal WSL user; they use sudo where required.'
source configs/build.conf.example
if [[ -n ${A51_CONFIG:-} ]]; then source "$A51_CONFIG";
elif [[ -f configs/build.local.conf ]]; then source configs/build.local.conf;
elif [[ -f configs/build.conf ]]; then source configs/build.conf; fi
# Do not use a supplied config to change project paths or artifact architecture.
KERNEL="$PROJECT/linux-a51"
UNI="$PROJECT/uniloader-a51"
REF="$PROJECT/galaxy-a51-mainline"
OUT="$PROJECT/output/a51-v1"
WORK="$PROJECT/work/a51-v1"
abs() { case "$1" in /*) printf '%s\n' "$1";; *) printf '%s/%s\n' "$PROJECT" "$1";; esac; }
ROOTFS_TARBALL=$(abs "$ROOTFS_TARBALL")
BUSYBOX_BINARY=$(abs "$BUSYBOX_BINARY")
BOOT_TEMPLATE=$(abs "$BOOT_TEMPLATE")
WIFI_FIRMWARE=$(abs "$WIFI_FIRMWARE")
SSH_PUBLIC_KEY_FILE=$(abs "$SSH_PUBLIC_KEY_FILE")
[[ $USERNAME =~ ^[a-z_][a-z0-9_-]{0,30}$ && $USERNAME != root && $USERNAME != alarm ]] || die 'Choose a non-root, non-alarm Linux username.'
[[ $USER_UID =~ ^[1-9][0-9]{3,4}$ && $USER_GID =~ ^[1-9][0-9]{3,4}$ ]] && (( USER_UID>=1000 && USER_UID<60000 && USER_GID>=1000 && USER_GID<60000 )) || die 'UID/GID must be 1000–59999.'
[[ $HOSTNAME =~ ^[a-zA-Z0-9][a-zA-Z0-9-]{0,62}$ ]] || die 'Invalid hostname.'
[[ $LOCALE =~ ^[a-zA-Z0-9_.@-]+$ && $TIMEZONE =~ ^[a-zA-Z0-9_+/-]+$ && $TIMEZONE != *..* && $KEYMAP =~ ^[a-zA-Z0-9_-]+$ ]] || die 'Invalid regional configuration.'
[[ $DISPLAY_SCALE =~ ^[1-4](\.[0-9]+)?$ && $LOOPBACK_SIZE =~ ^[0-9]+G$ && $LOOPBACK_PATH =~ ^/[a-zA-Z0-9_/-]+/rootfs\.img$ && $LOOPBACK_PATH != *..* && $LOOPBACK_PATH != /arch/rootfs.img ]] || die 'Invalid scale or test image path (cannot overwrite old /arch/rootfs.img).'
for uuid in "$USERDATA_PARTUUID" "$NATIVE_PARTUUID"; do [[ $uuid =~ ^[a-fA-F0-9]{8}(-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}$ ]] || die 'Invalid PARTUUID'; done
for flag in AUTOLOGIN ENABLE_SUDO SUDO_PASSWORDLESS ENABLE_ROOT_SSH ENABLE_SSH_PASSWORD_AUTH ENABLE_XWAYLAND ENABLE_GRAPHICS_DIAGNOSTICS ENABLE_SSH ENABLE_USB_NETWORKING ENABLE_WIFI ENABLE_ZRAM ENABLE_PIPEWIRE ANDROID_GAPPS ANDROID_AUTOSTART BUILD_ROOTFS_TARBALL BUILD_LOOPBACK_IMAGE BUILD_ODIN_ARCHIVE BUILD_RECOVERY_IMAGE BUILD_DISABLE_PACMAN_SANDBOX; do
    [[ ${!flag} == yes || ${!flag} == no ]] || die "$flag must be yes/no"
done
[[ $DESKTOP == plasma-mobile && ( $ANDROID_RUNTIME == droidloom || $ANDROID_RUNTIME == none ) ]] || die 'This release supports Plasma Mobile and Droidloom or none.'
[[ $ENABLE_ROOT_SSH == no ]] || die 'Root SSH is intentionally unsupported in normal boot. Use sudo.'
[[ $ENABLE_SUDO == yes || -n $ROOT_PASSWORD_HASH ]] || die 'Need sudo or a root password for administration.'
[[ $ENABLE_USB_NETWORKING == yes ]] || die 'USB Ethernet is required for this development release.'
[[ $ANDROID_AUTOSTART == no ]] || die 'Droidloom autostart intentionally deferred until tested.'
[[ $JOBS =~ ^[1-9][0-9]*$ ]] || die 'JOBS must be positive.'
mkdir -p "$OUT" "$WORK"
verify_revisions() {
  local name rev actual
  while read -r name rev; do
    [[ -n $name ]] || continue
    if [[ $name == linux-a51 ]]; then
      git -C "$KERNEL" cat-file -e "$rev^{commit}" || die "Missing upstream kernel commit $rev"
      continue
    fi
    actual=$(git -C "$PROJECT/$name" rev-parse HEAD)
    [[ $actual == "$rev" ]] || die "$name is $actual; expected handoff revision $rev"
    git -C "$PROJECT/$name" diff --quiet && git -C "$PROJECT/$name" diff --cached --quiet || die "$name has tracked edits; preserve/commit them and review pin before building"
  done < configs/upstream-revisions.txt
}
check_key() {
  [[ -s $SSH_PUBLIC_KEY_FILE ]] || die "Missing SSH public key: $SSH_PUBLIC_KEY_FILE"
  ssh-keygen -l -f "$SSH_PUBLIC_KEY_FILE" >/dev/null || die 'Invalid SSH public key'
  [[ $(wc -l < "$SSH_PUBLIC_KEY_FILE") -le 1 ]] || die 'Provide one public key'
  grep -Eq '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)) [A-Za-z0-9+/=]+( |$)' "$SSH_PUBLIC_KEY_FILE" || die 'Expected a plain OpenSSH public key'
}

# Source identity shared by all normal and recovery kernel artifacts.
kernel_inputs() {
  (cd "$PROJECT"; sha256sum configs/upstream-revisions.txt configs/kernel-a51.config patches/0001-a51-tested-baseline.patch initramfs/normal.init initramfs/normal.list scripts/build-kernel.sh scripts/prepare-kernel.sh)
}
require_kernel_inputs() {
  local mode=$1
  [[ -s $OUT/kernel-$mode/source-inputs.sha256 ]] || die "Build $mode kernel with the current builder first"
  cmp -s <(kernel_inputs) "$OUT/kernel-$mode/source-inputs.sha256" || die "Stale $mode kernel: rebuild before packaging"
}
