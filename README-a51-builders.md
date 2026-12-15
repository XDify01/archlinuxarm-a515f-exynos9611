# Galaxy A51 Arch Linux ARM — image builders (development v1)

For the experimental hardware branch, see the [on-device bring-up checklist](docs/HARDWARE-BRINGUP-TESTS.md).

This is an **overlay for the existing `~/archlinux-a51` build directory**, not a standalone clone of Linux. It uses the exact revisions and full kernel configuration from your handoff. It does not replace the current `output/boot-arch.img`, `output/boot-arch.tar`, `output/rootfs.img`, stock images, backups, or `linux-a51/a51-phosh/init`. New output goes to `output/a51-v1/`. Nothing here flashes a device, formats a real block device or writes a GPT.

## 1. Install / configure on WSL

Extract into the existing project after checking the archive contents. Keep files on the WSL Linux filesystem, not `/mnt/c` (ownership, links, xattrs, executable modes).

```bash
cd ~/archlinux-a51
tar -tzf /mnt/c/a51/arch-a51-builders-v1.tar.gz
tar -xzf /mnt/c/a51/arch-a51-builders-v1.tar.gz --strip-components=1
cp configs/build.conf.example configs/build.local.conf
chmod 600 configs/build.local.conf
nano configs/build.local.conf
```

Set `USERNAME`, `USER_FULLNAME`, `SSH_PUBLIC_KEY_FILE`, and optionally UID/GID, timezone and password hash. `USERNAME=alarm` and `root` are rejected. If the user hash is blank, the rootfs builder prompts using `openssl passwd -6` once. If entering a hash yourself, use single quotes to prevent shell expansion. Root's password defaults to locked; use sudo. Autologin is enabled by default for touch-only bring-up. Disable it if desired, but the greeter's on-screen keyboard is not yet device-tested. No default alarm/root passwords remain. **Keep build.local.conf and all outputs private**; they include credentials or device firmware. Do not commit them. The repository already excludes local configuration and generated outputs.

The new configuration takes precedence over the existing `configs/build.conf`; defaults come from `configs/build.conf.example`. `A51_CONFIG=/absolute/path/to/conf` is also supported. Use the provided example rather than assuming all previous proposed variables are implemented. This release is Plasma Mobile only; optional Android runtime is `droidloom` or `none`. Droidloom + GAPPS are the defaults. No auto-start until native graphical validation. You can use `ANDROID_RUNTIME=none` for a small isolated test, but the requested full default includes Droidloom.

Dependencies (skip already installed):

```bash
sudo pacman -S --needed base-devel git bc bison flex openssl libelf pahole \
  aarch64-linux-gnu-gcc aarch64-linux-gnu-binutils python file cpio gzip zstd \
  libarchive arch-install-scripts rsync curl openssh kmod e2fsprogs util-linux
```

Binfmt and AArch64 chroot must already work, as confirmed in your previous step. You need substantial free space on the host for the unpacked rootfs, package downloads, kernel outputs, archives and image. The 32 GiB test image is sparse on a filesystem that supports holes; its actual usage depends on installed files. The full native root will use the available UFS capacity later. Check `df -h` before running. Keep the original kernel source, patched tree and uniLoader source in their original locations. The kernel builder uses upstream commit `1596c048709041133a33b06499ea42a7cce462d8` and the tracked `patches/0001-a51-tested-baseline.patch`. The local `linux-a51` repository must contain that commit; its current HEAD and working files are left untouched. A separate detached worktree under `work/a51-v1/` receives the patch and is checked against the expected Git tree before each build. The reference and uniLoader repositories retain their existing exact pins. Rebuild kernel and rootfs together whenever the source inputs change.

Required local inputs:

| Input | Default path |
|---|---|
| Existing generic ARM tarball (downloaded if missing) | `downloads/ArchLinuxARM-aarch64-latest.tar.gz` |
| Previously built static AArch64 BusyBox | `linux-a51/a51-phosh/busybox` |
| Clean boot header v2 template from your prior successful build | `firmware/boot-clean.img` |
| Extracted stock Wi-Fi firmware directory | `firmware/mx140/` (must contain `mx140.bin`, retain all vendor configs) |
| Your public SSH key | `~/.ssh/id_ed25519.pub` |

For this exact stock image (A515FXXU8HWI1), you already established that the Android boot payload ends at byte 32856064. If `boot-clean.img` is missing and the original is exactly the same verified image, recreate it with `head -c 32856064 firmware/boot.img > firmware/boot-clean.img`. Do not apply that constant to a different image. The upstream repacker verifies the unsigned template. Do not disable its signature/trailing-byte checks. Keep the original image intact.

```bash
./scripts/check-host.sh
```

Unsigned Droidloom packages are deliberately enabled only for `[droidloom]`, per your preference. Standard ALARM package signing is not disabled. A chroot is **not** an isolation boundary: package installation scripts run as host root. Only run this on a machine where you accept that trust, preferably a disposable WSL distro. The default `BUILD_DISABLE_PACMAN_SANDBOX=yes` uses a CLI-only bypass during QEMU package installation because guest Landlock/seccomp translation may not work. It does not write DisableSandbox into the target configuration. Set it to `no` if your binfmt environment supports both restrictions. Runtime Landlock remains enabled on the A51. If the official keyring is stale, resolve that using ALARM's keyring procedure, not `SigLevel=Never` for official repos.

## 2. Build in stages (recommended first run)

From WSL as your normal user, not sudo:

```bash
./scripts/build-kernel.sh loopback
./scripts/build-boot.sh loopback
./scripts/build-rootfs.sh
./scripts/checksums.sh
```

This is the first milestone: a complete graphical test image with matched kernel modules, preinstalled Plasma Mobile and Droidloom, and a boot image for it. The new initramfs mounts the test file at `/data/arch-next/rootfs.img` rather than the old `/data/arch/rootfs.img`. It uses the supplied userdata PARTUUID rather than a fixed block number. USB ECM is initialized with the already-proven MAC/IP pair; the old unauthenticated TCP 23 shell is removed. On a failed root mount, the initramfs stays in RAM, logs the failure and expects recovery through Download Mode. The tracked baseline patch includes the tested platform and Wi-Fi driver changes. Kconfig adds the ZRAM Zstd backend, ext4 ACL/security xattrs and FUSE (in addition to your existing Landlock/Binder/etc config). All normal modes use the same kernel source and modules; only early mount logic differs.

Rootfs builder does a full pacman upgrade in an AArch64 chroot. The official generic kernel package is removed (without bypassing dependencies) because the real kernel is embedded in BOOT, not loaded by mkinitcpio. User account, SSH, DNS, NetworkManager, touch initialization, Wi-Fi modprobe parameters, ZRAM, PipeWire, persistent logs, and graphical login are configured offline. SDDM starts the actual installed Plasma Mobile session; it was selected instead of the earlier tentative greetd plan to use a packaged Wayland session with logind. The first-session helper sets `DSI-1` to 3× (configurable) using kscreen-doctor and does not reapply after success. Suspend is disabled at the systemd level pending kernel PM validation. Optional apps unavailable in the current ALARM repositories are logged and skipped; required package failures stop the build. The rootfs staging tree is kept for recovery creation. The tarball retains numeric ownership, ACLs, xattrs and sparse data; the ext4 image is populated using mke2fs `-d` and checked with read-only e2fsck. No native rootfs package repository or automatic kernel pacman upgrade is implemented yet.

If the first three stages fail, fix that stage and rerun. `work/a51-v1/rootfs.*` are independent staging directories; old ones can take space. Only remove a staging directory after confirming it is not mounted (`findmnt`) and not needed for recovery. Do not use recursive deletion on the existing project. Rolling ALARM and Droidloom repo packages change over time: `packages.txt` records exact installed versions; `sources.txt` records the input tarball hash and pinned Git revisions. This is repeatable automation, not a bit-for-bit reproducible package snapshot. For deterministic dependency versions, cache the exact package set/mirrors separately.

After the loopback build succeeds, the remaining build stages are:

```bash
./scripts/build-kernel.sh native
./scripts/build-boot.sh native
./scripts/build-recovery.sh
./scripts/checksums.sh
```

Or use `./scripts/build-all.sh` to build everything in one run (from scratch; it rebuilds rootfs). Recovery is separate, so a recovery size or runtime build issue need not block testing Plasma Mobile. Normal, native and recovery builds reuse the same source tree; uniLoader is built from a fresh Git archive for each image. Do not run concurrent kernel builds or manually modify the kernel during a build.

### Artifacts in `output/a51-v1/`

| File | Purpose |
|---|---|
| `arch-a51-rootfs.tar.zst` | Root archive, for direct UFS installation |
| `arch-a51-rootfs.img` | Sparse ext4 test image |
| `boot-arch-loopback.img/.tar` | Boot test image (`boot.img` member) |
| `boot-arch-native.img/.tar` | Mount native ext4 root by configured PARTUUID |
| `recovery-arch.img/.tar` | RAM recovery (RECOVERY member); experimental |
| `boot-recovery-test.tar` | Optional recovery payload for BOOT-slot testing, only if it fits |
| `kernel-{loopback,native,recovery}/` | Image, DTB, kernel config, release, modules where applicable |
| `recovery-hostkey.txt` | Public key/fingerprint for recovery SSH verification |
| `packages.txt`, `sources.txt`, `SHA256SUMS` | Package manifest, source revisions and integrity |

The boot image size check uses your actual partition geometry: BOOT 59 MiB (61,865,984 bytes), RECOVERY 67.8125 MiB (71,106,560 bytes). Recovery uses the same known boot wrapper; compatibility with the actual RECOVERY boot path is **unverified**. It includes a generated private Dropbear host key; do not publicly distribute personal images. Boot and native images share kernel release and module symbol list; the builder fails if those differ. Verify `sha256sum -c SHA256SUMS` from the output directory before copying/flash.

## 3. Test the new rootfs without repartitioning

1. Keep the currently working `boot-arch.tar` and TWRP/recovery backups on your Windows host. Check the A51's `/data` free space. The new file's logical size is 32 GiB, sparse usage should be lower but copying can allocate the full size; do not fill userdata.
2. Boot the old Arch installation and attach USB using usbipd. On WSL run `./scripts/connect-a51.sh` (your existing proven `cdc_ether` rebind workaround is automated). Connect as the **old** account to create an independent staging directory:

```bash
# ON THE OLD PHONE via SSH (root via su or sudo):
mkdir -p /data/arch-next
chown alarm:alarm /data/arch-next
df -h /data
```

From WSL, only if `rsync` exists on the old phone (or transfer via TWRP adb):

```bash
rsync -S --info=progress2 output/a51-v1/arch-a51-rootfs.img \
  alarm@172.16.42.1:/data/arch-next/rootfs.img
sha256sum output/a51-v1/arch-a51-rootfs.img
ssh alarm@172.16.42.1 'sha256sum /data/arch-next/rootfs.img; sync'
```

Compare both hashes. If you changed `LOOPBACK_PATH`, substitute it on the phone. Do not overwrite `/data/arch/rootfs.img`.

3. Copy **only** `output/a51-v1/boot-arch-loopback.tar` to Windows, detach usbipd, enter Download Mode, and flash via Odin AP (no PIT, repartition, erase, BL/CP/CSC or USERDATA). Keep the old image for rollback. Reboot, attach the ECM gadget and run `connect-a51.sh` again. Use the new username, not alarm. The new SSH host keys are expected to differ: preserve your existing known_hosts entry by choosing a separate host alias.

```bash
# WSL:
ssh -o HostKeyAlias=arch-a51-v1 YOUR_USERNAME@172.16.42.1
```

4. The expected outcome is automatic login to Plasma Mobile, keyboard and touch working. Even if the graphical session fails, SSH should be available. Check `sudo systemctl status sddm`, `journalctl -b -u sddm`, `journalctl --user -b`, `kscreen-doctor -o` from a graphical terminal. To temporarily return to console without reflashing: `sudo systemctl set-default multi-user.target; sudo systemctl stop sddm`; restore with `sudo systemctl set-default graphical.target; sudo systemctl start sddm`. If KWin fails, Weston remains available; stop SDDM before launching it. See `docs/VALIDATION.md`.

5. First test native Linux, Wi-Fi and graphical rendering. Droidloom is already installed, but requires its one-time runtime setup and may ask for admin authentication. Run as your ordinary desktop user inside Plasma Mobile:

```bash
droidloomctl start
droidloomctl applications
droidloomctl launch com.android.settings
```

Use the package's diagnostic commands and logs if it fails. Do not start the Android runtime as root. Droidloom is preview software, not tested on this device, and requires significant storage/RAM. Its upstream recommends 20 GiB free; if the test filesystem has less, postpone runtime tests until direct UFS installation. No Waydroid or HAL packages are required.

## 4. Recovery and native root: deliberately gated

`docs/RECOVERY-NATIVE.md` has the full non-destructive recovery test and the conversion plan. No destructive partition conversion command is included in this release. The `native` boot variant is configured by `NATIVE_PARTUUID` (defaults to existing userdata). **Do not flash native BOOT expecting your current F2FS userdata to mount as ext4.** Recovery should be proven first. The GPT conversion remains a separate milestone and will use one large root partition. Do not delete Samsung firmware, identities or PIT entries merely because Android is no longer used. Only the verified GPT and partition backups can be used for rollback; arbitrary GPT edits can affect S-Boot/Odin.

## References

- https://github.com/YvesKindelD3v/galaxy-a51-mainline — known-good patches, boot wrapper, hardware initialization, USB configuration.
- https://github.com/baoanh1123/uniloader-a51 — bootloader shim.
- https://archlinuxarm.org/platforms/armv8/generic — AArch64 rootfs.
- https://archlinuxarm.org/packages/aarch64/plasma-mobile — package and dependencies.
- https://github.com/denialwm/droidloom/blob/main/docs/INSTALL.md — package repository and first-time initialization.
- https://man.archlinux.org/man/pacman.8 — build-only sandbox switch.

The supplied handoff contains configuration and initramfs scripts only; this bundle was not compiled against your local source tree or executed under a live ARM pacman chroot here. See `docs/TESTS.md` for exact local test scope and remaining blockers.
