#!/usr/bin/env bash
# Runs inside the AArch64 target chroot, NOT on the WSL host.
set -Eeuo pipefail
[[ -f /run/a51-build-sentinel || -f /root/.a51-build-sentinel ]] || { echo 'Not in builder chroot' >&2; exit 1; }
[[ $(uname -m) == aarch64 ]] || { echo 'Wrong target architecture' >&2; exit 1; }
source /root/.a51-build-vars
trap 'rm -f /root/.a51-build-vars /root/.a51-build-sentinel /root/.a51-build-key' EXIT
export LC_ALL=C
pac=(pacman --noconfirm)
# QEMU user-mode may not implement Landlock; only disable for this build if opted in.
if [[ $BUILD_DISABLE_PACMAN_SANDBOX == yes ]]; then pac+=(--disable-sandbox); fi
read_packages() { sed 's/#.*//' "$1" | tr '[:space:]' '\n' | sed '/^$/d'; }
mapfile -t base < <(read_packages /root/.a51-packages/base)
mapfile -t desktop < <(read_packages /root/.a51-packages/plasma)
pkgs=("${base[@]}" "${desktop[@]}")
[[ $ENABLE_XWAYLAND == no ]] || pkgs+=(xorg-xwayland)
[[ $ENABLE_GRAPHICS_DIAGNOSTICS == no ]] || pkgs+=(weston seatd)
[[ $ENABLE_ZRAM == no ]] || pkgs+=(zram-generator)
[[ $ENABLE_PIPEWIRE == no ]] || pkgs+=(pipewire pipewire-pulse wireplumber)
[[ $BUILD_RECOVERY_IMAGE == no ]] || pkgs+=(dropbear)
# Keep distro package verification intact. Only the separately scoped Droidloom repo is unsigned.
if [[ $ANDROID_RUNTIME == droidloom ]]; then
  grep -q '^Include = /etc/pacman.d/droidloom.conf$' /etc/pacman.conf || printf '\nInclude = /etc/pacman.d/droidloom.conf\n' >> /etc/pacman.conf
  pkgs+=(droidloom-runtime droidloom-image)
  [[ $ANDROID_GAPPS == no ]] || pkgs+=(droidloom-gapps)
fi
# Do not run generic kernel mkinitcpio hooks for a kernel that is never booted.
generic=()
for p in linux-aarch64 linux-aarch64-headers; do
  if pacman -Q "$p" >/dev/null 2>&1; then generic+=("$p"); fi
done
if ((${#generic[@]})); then "${pac[@]}" -R "${generic[@]}"; fi
pacman-key --init
pacman-key --populate archlinuxarm
# Use a temporary pacman configuration during cross-architecture
# builds because mount-point detection can fail under QEMU/WSL.
mkdir -p /run
sed -E '/^[[:space:]]*CheckSpace([[:space:]]|$)/d' \
    /etc/pacman.conf > /run/a51-pacman-build.conf

pac+=(--config /run/a51-pacman-build.conf)
# Full update, not partial upgrades.
"${pac[@]}" -Syu --needed "${pkgs[@]}"
optional=()
while read -r p; do
  if pacman -Si "$p" >/dev/null 2>&1; then optional+=("$p"); else printf 'Optional package not available: %s\n' "$p" >&2; fi
done < <(read_packages /root/.a51-packages/optional)
if ((${#optional[@]})); then "${pac[@]}" -S --needed "${optional[@]}"; fi
python3 /usr/lib/a51/fix-mobiletaskswitcher.py
# Generic image includes alarm:1000, which conflicts with user-chosen UID.
if id alarm >/dev/null 2>&1; then userdel -f -r alarm; fi
if getent group alarm >/dev/null; then groupdel alarm; fi
! getent passwd "$USERNAME" >/dev/null || { echo 'Username already exists' >&2; exit 1; }
! getent passwd "$USER_UID" >/dev/null || { echo 'UID already allocated' >&2; exit 1; }
! getent group "$USER_GID" >/dev/null || { echo 'GID already allocated' >&2; exit 1; }
groupadd -g "$USER_GID" "$USERNAME"
useradd -m -u "$USER_UID" -g "$USERNAME" -s "$USER_SHELL" -c "$USER_FULLNAME" "$USERNAME"
printf '%s:%s\n' "$USERNAME" "$USER_PASSWORD_HASH" | chpasswd -e
if [[ -n $ROOT_PASSWORD_HASH ]]; then printf 'root:%s\n' "$ROOT_PASSWORD_HASH" | chpasswd -e; else passwd -l root; fi
if [[ $ENABLE_SUDO == yes ]]; then
  usermod -aG wheel "$USERNAME"
  install -d -m755 /etc/sudoers.d
  if [[ $SUDO_PASSWORDLESS == yes ]]; then echo '%wheel ALL=(ALL:ALL) NOPASSWD: ALL' > /etc/sudoers.d/90-a51; else echo '%wheel ALL=(ALL:ALL) ALL' > /etc/sudoers.d/90-a51; fi
  chmod 0440 /etc/sudoers.d/90-a51
  visudo -cf /etc/sudoers
fi
# logind grants DRM/input for active sessions; render and seat groups for manual Weston testing.
for g in render; do if getent group "$g" >/dev/null; then usermod -aG "$g" "$USERNAME"; fi; done
if [[ $ENABLE_GRAPHICS_DIAGNOSTICS == yes ]]; then
  groupadd -f seat
  usermod -aG seat "$USERNAME"
  install -d /etc/systemd/system/seatd.service.d
  printf '[Service]\nExecStart=\nExecStart=/usr/bin/seatd -g seat\n' > /etc/systemd/system/seatd.service.d/a51.conf
fi
if [[ $ENABLE_SSH == yes ]]; then
  install -d -m700 -o "$USER_UID" -g "$USER_GID" "/home/$USERNAME/.ssh"
  install -m600 -o "$USER_UID" -g "$USER_GID" /root/.a51-build-key "/home/$USERNAME/.ssh/authorized_keys"
  install -d /etc/ssh/sshd_config.d
  printf 'PermitRootLogin no\nPubkeyAuthentication yes\nPasswordAuthentication %s\nKbdInteractiveAuthentication no\n' "$ENABLE_SSH_PASSWORD_AUTH" > /etc/ssh/sshd_config.d/00-a51.conf
  # Ensure drop-ins are parsed before any generic image settings.
  if ! grep -qE '^Include /etc/ssh/sshd_config.d/\*\.conf' /etc/ssh/sshd_config; then sed -i '1iInclude /etc/ssh/sshd_config.d/*.conf' /etc/ssh/sshd_config; fi
  # Force a unique key at first boot, never distribute generic keys.
  rm -f /etc/ssh/ssh_host_*
  systemctl enable a51-ssh-keys.service sshd.service
fi
printf '%s\n' "$HOSTNAME" > /etc/hostname
printf 'LANG=%s\n' "$LOCALE" > /etc/locale.conf
printf 'KEYMAP=%s\n' "$KEYMAP" > /etc/vconsole.conf
# Select locale without interpolating it into a regexp.
awk -v loc="$LOCALE" '{if ($1=="#"loc || ($1=="#" && $2==loc)) sub(/^#[[:space:]]*/, ""); print}' /etc/locale.gen > /etc/locale.gen.new
mv /etc/locale.gen.new /etc/locale.gen
awk -v loc="$LOCALE" '$1==loc {found=1} END {exit !found}' /etc/locale.gen || { echo 'Locale unavailable' >&2; exit 1; }
locale-gen
[[ -f /usr/share/zoneinfo/$TIMEZONE ]] || { echo 'Unknown timezone' >&2; exit 1; }
ln -sfn "/usr/share/zoneinfo/$TIMEZONE" /etc/localtime
printf '127.0.0.1 localhost\n::1 localhost\n127.0.1.1 %s.localdomain %s\n' "$HOSTNAME" "$HOSTNAME" > /etc/hosts
printf '# Root is mounted by A51 initramfs; no generic boot partition.\n' > /etc/fstab
# Offline services only; no --now. arch-chroot prevents service starts on host.
systemctl enable systemd-networkd.service systemd-resolved.service systemd-timesyncd.service NetworkManager.service
systemctl disable systemd-networkd-wait-online.service || true
if [[ $ENABLE_WIFI == yes ]]; then systemctl enable a51-wifi.service; fi
if [[ $ENABLE_GRAPHICS_DIAGNOSTICS == yes ]]; then systemctl enable seatd.service; fi
if [[ $ENABLE_PIPEWIRE == yes ]]; then systemctl --global enable pipewire.socket pipewire-pulse.socket wireplumber.service; fi
# SDDM uses the actual packaged Plasma Mobile Wayland session, not a guessed command.
session=''
for file in /usr/share/wayland-sessions/*.desktop; do
  [[ -f $file ]] || continue
  if grep -Eq '^Exec=.*startplasmamobile([[:space:]]|$)' "$file"; then session=${file##*/}; break; fi
done
[[ -n $session ]] || { echo 'No packaged Plasma Mobile session found' >&2; exit 1; }
install -d /etc/sddm.conf.d
cat > /etc/sddm.conf.d/50-a51.conf <<END
[General]
DisplayServer=wayland
InputMethod=qtvirtualkeyboard
[Wayland]
CompositorCommand=kwin_wayland --no-lockscreen --no-global-shortcuts --locale1
[Users]
MinimumUid=1000
MaximumUid=59999
END
if [[ $AUTOLOGIN == yes ]]; then
  printf '\n[Autologin]\nUser=%s\nSession=%s\nRelogin=false\n' "$USERNAME" "$session" >> /etc/sddm.conf.d/50-a51.conf
fi
systemctl enable sddm.service
systemctl set-default graphical.target
# Set scale once at first real KWin session (do not reset user's subsequent choices).
install -d -o "$USER_UID" -g "$USER_GID" "/home/$USERNAME/.config/autostart" "/home/$USERNAME/.config/plasma-mobile"
cat > "/home/$USERNAME/.config/autostart/a51-display.desktop" <<END
[Desktop Entry]
Type=Application
Name=A51 first-session display setup
Exec=/usr/lib/a51/first-display $DISPLAY_SCALE
OnlyShowIn=KDE;
END
cat > "/home/$USERNAME/.config/plasma-mobile/kwinrc" <<'END'
[Wayland]
InputMethod=/usr/share/applications/org.kde.plasma.keyboard.desktop
END
chown -R "$USER_UID:$USER_GID" "/home/$USERNAME/.config"
# Keep Droidloom installed but stopped until user starts it in a real Wayland session.
if [[ $ANDROID_RUNTIME == droidloom ]]; then
  command -v droidloomctl >/dev/null
  for unit in droidloom.service; do systemctl --global disable "$unit" 2>/dev/null || true; done
fi
# No stale credentials or host machine identity; resolver link is installed outside arch-chroot.
install -d -m2755 -g systemd-journal /var/log/journal
rm -f /var/lib/systemd/random-seed /var/lib/dbus/machine-id
: > /etc/machine-id
ln -s /etc/machine-id /var/lib/dbus/machine-id
rm -rf /var/cache/pacman/pkg/*
rm -rf /root/.a51-packages
# A build-only sandbox flag must never become a persistent target setting.
if grep -Eq '^[[:space:]]*DisableSandbox(Filesystem|Syscalls)?([[:space:]]|$)' /etc/pacman.conf; then
  echo 'Target pacman.conf disables sandbox; review and remove setting' >&2; exit 1
fi
pacman -Q > /usr/share/a51-package-manifest.txt
