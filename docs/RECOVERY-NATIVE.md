# Recovery and direct UFS root — staged validation

The recovery builder packages the static AArch64 BusyBox plus selected ARM64 tools from the built rootfs, resolving ELF dependencies against the target's `/usr/lib`. It includes Dropbear, sgdisk, fdisk, lsblk, blkid, blockdev, wipefs, mke2fs/mkfs.ext4, e2fsck, resize2fs, tune2fs, GNU tar, zstd, rsync and scp. It builds its own initramfs and embeds it into the kernel. It runs entirely from RAM, mounts only virtual filesystems, and does not automatically mount or modify UFS. It listens at 172.16.42.1:2222 with your public key; password login is disabled. The private recovery host key is generated at build time. Don't share the personal recovery image.

## Test recovery before touching disk

1. Keep TWRP and the working Arch BOOT archive. Check checksums. If `boot-recovery-test.tar` exists, flash that archive in Odin AP first: it contains **boot.img**, using the known BOOT loading path. The original RECOVERY partition is not touched. If it does not exist the recovery payload is too large for BOOT; don't force it into that partition. Review recovery size or use a separately validated RECOVERY boot path.
2. Reboot into the RAM recovery. Attach the gadget and run `scripts/connect-a51.sh` from WSL.
3. Connect using your configured SSH key: `ssh -p 2222 -o HostKeyAlias=arch-a51-recovery root@172.16.42.1`. Verify the ED25519 public key/fingerprint in `recovery-hostkey.txt` (it contains the output of dropbearkey -y). Do not ignore a mismatched key.
4. Run these read-only checks:

```sh
uname -a
cat /proc/mounts
lsblk -o NAME,SIZE,PARTLABEL,PARTUUID,FSTYPE
sgdisk --print /dev/sda
sgdisk --verify /dev/sda
blockdev --getss /dev/sda
blkid
```

`/data` and all UFS partitions must be unmounted. `/dev/sda` should have 4096-byte logical sectors and 31,236,096 sectors. Do not modify the smaller UFS LUNs `/dev/sdb` through `/dev/sde`. Test basic commands, SSH transfers with a small file under `/tmp`, and repeated reboot/Download Mode recovery. Restore the normal Arch boot image and verify it boots. Only then consider flashing `recovery-arch.tar` to the RECOVERY partition via Odin AP (contains `recovery.img`, not boot.img). Bootloader compatibility with this recovery wrapper is unknown; don't sacrifice the known-good TWRP recovery until the BOOT-slot test succeeds and you have a restore image.

## Native single-root installation plan

The native initramfs reads `NATIVE_PARTUUID` at build time and finds the exact GPT entry via sysfs. It mounts that block device as ext4 and switches to systemd. It does not format anything. The root archive is identical to the loopback rootfs. The root directory includes `/home`, `/boot`, `/var`, and all applications; no separate home/swap partitions are needed. ZRAM is used for swap. The Samsung BOOT and RECOVERY firmware slots remain separate raw targets, not mounted Linux filesystems.

The current partition map (from your audit) is:

- `/dev/sda1`–`/dev/sda31`: Samsung stock GPT entries including EFS, PARAM, BOOT, RECOVERY, radio, VBMETA, Android dynamic system container, and other small firmware/diagnostic partitions.
- `/dev/sda32`: `userdata`, F2FS, LBA 2061568–25992703, 91.3 GiB, contains the working Arch loopback installation.
- `/dev/sda33`: `darwin`, APFS, LBA 25992704–31236090, 20 GiB, contains the previous HakiOS installation.

First validate a native ext4 installation using an explicitly selected partition. Reformatting existing userdata (without altering GPT) is sufficient to get a native root and removes the current loopback installation; do this only if you accept destruction of everything on userdata and have verified backups. Reusing the separate darwin partition would destroy HakiOS, and is not large enough for a comfortable Plasma+Droidloom runtime; it is an optional test target only if you expressly choose it. If testing a different PARTUUID, change `NATIVE_PARTUUID`, rebuild native kernel/boot and check the selected UUID. Don't use a stale native image.

A subsequent storage consolidation could merge userdata+darwin into ~111.29 GiB, keeping the original start offset and the original userdata PARTUUID/name/type where possible to minimize PIT/bootloader compatibility changes. The more aggressive ~118.8 GiB layout that removes partitions 24–33 is **not approved** yet. In particular omr, spu, nad_fw and Samsung verification/PIT dependencies have not been characterized. Retaining those tiny partitions is preferable to moving them without evidence. All device identity, calibration, security, radio, firmware and smaller LUNs should be preserved. The current non-stock darwin GPT entry proves only that some GPT modifications boot, not that arbitrary deletion is safe. There is no confirmed method here to restore the PIT/GPT if the bootloader itself ceases to start.

When recovery and the selected target have been approved and the target ext4 filesystem has been explicitly prepared, the installation mechanism is to mount that filesystem at `/mnt`, stream `arch-a51-rootfs.tar.zst` over USB SSH, decompress and extract with numeric ownership, ACLs and xattrs. No files from the Android userspace are needed. Verify the archive checksum before extraction, sync and unmount, and then flash the matching native BOOT archive. A future installer should enforce exact disk geometry, target PARTUUID, filesystem type, backup confirmation and mounted-state guards. It must not run automatically on boot. We will implement the destructive conversion as a distinct step after seeing the recovery test and the PIT comparison. The full installer is intentionally not included here.
