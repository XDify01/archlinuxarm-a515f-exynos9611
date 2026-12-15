#!/usr/bin/env bash
# Host-only smoke tests. No sudo, real kernel builds, mounts, or block devices.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
BASE=$PWD
for s in scripts/*.sh rootfs-overlay/usr/lib/a51/first-display; do bash -n "$s"; done
for s in initramfs/*.init; do sh -n "$s"; done
python3 - <<'PY'
import ast
from pathlib import Path
ast.parse(Path('scripts/recovery-tree.py').read_text())
# Validate the actual handoff baseline and overlay values.
cfg=Path('configs/kernel-a51.config').read_text()
for option in ['CONFIG_ANDROID_BINDER_IPC=y','CONFIG_ANDROID_BINDERFS=y','CONFIG_SECURITY_LANDLOCK=y','CONFIG_COMPAT=y','CONFIG_DMABUF_HEAPS_SYSTEM=y','CONFIG_USB_CONFIGFS_ECM=y']:
    assert option in cfg, option
assert 'SigLevel = Never' in Path('rootfs-overlay/etc/pacman.d/droidloom.conf').read_text()
assert 'compression-algorithm = zstd' in Path('rootfs-overlay/etc/systemd/zram-generator.conf').read_text()
print('Syntax and baseline assertions passed')
PY
[[ $EUID != 0 ]] || { echo 'Run fixture checks as a non-root user'; exit 1; }
F=$(mktemp -d); trap 'rm -rf "$F"' EXIT
mkdir -p "$F"/{scripts,configs,initramfs,firmware,output/a51-v1,work}
cp scripts/{a51-common,build-boot,checksums,build-kernel,prepare-kernel}.sh "$F/scripts/"
mkdir -p "$F/patches"
cp patches/0001-a51-tested-baseline.patch "$F/patches/"
cp configs/kernel-a51.config "$F/configs/"
cp configs/build.conf.example "$F/configs/"
cp initramfs/normal.{init,list} "$F/initramfs/"
cd "$F"
mkdir -p "$F/home"
export HOME="$F/home" XDG_CONFIG_HOME="$F/home/.config"
export A51_CONFIG="$F/configs/build.local.conf"
printf 'USERNAME=testuser\nUSER_UID=1234\nUSER_GID=1234\n' > "$A51_CONFIG"
# Pin synthetic Git trees. These fixtures exercise the actual host-side archive code,
# NOT the actual upstream kernel, uniLoader, or Android repacker.
for repo in linux-a51 galaxy-a51-mainline uniloader-a51; do
  mkdir -p "$repo"; git -C "$repo" init -q
  git -C "$repo" -c user.name=test -c user.email=test@example.invalid commit -q --allow-empty -m init
done
cat > uniloader-a51/Makefile <<'MAKE'
.PHONY: all a51_defconfig
all:
	cat blob/Image blob/dtb > uniLoader
a51_defconfig:
	@true
MAKE
mkdir -p galaxy-a51-mainline/tools
cat > galaxy-a51-mainline/tools/repack_bootimg.py <<'PY'
import pathlib, sys
# Stub only, NOT a valid Android boot image.
pathlib.Path(sys.argv[3]).write_bytes(pathlib.Path(sys.argv[1]).read_bytes()+pathlib.Path(sys.argv[2]).read_bytes())
PY
for repo in galaxy-a51-mainline uniloader-a51; do
  git -C "$repo" add .; git -C "$repo" -c user.name=test -c user.email=test@example.invalid commit -qm fixture
done
# Exercise isolated kernel preparation with an intentionally dirty source checkout.
printf 'base\n' > linux-a51/source.c
git -C linux-a51 add source.c
git -C linux-a51 -c user.name=test -c user.email=test@example.invalid commit -qm source
printf 'patched\n' > linux-a51/source.c
git -C linux-a51 diff --binary > patches/0001-a51-tested-baseline.patch
for repo in linux-a51 galaxy-a51-mainline uniloader-a51; do printf '%s %s\n' "$repo" "$(git -C "$repo" rev-parse HEAD)"; done > configs/upstream-revisions.txt
prepared=$(scripts/prepare-kernel.sh)
[[ $(cat "$prepared/source.c") == patched ]]
[[ $(cat linux-a51/source.c) == patched ]]
[[ $(git -C linux-a51 status --short) == ' M source.c' ]]
[[ $(scripts/prepare-kernel.sh) == "$prepared" ]]
printf 'template' > firmware/boot-clean.img
for mode in loopback native recovery; do
  mkdir -p "output/a51-v1/kernel-$mode"
  printf 'kernel-%s' "$mode" > "output/a51-v1/kernel-$mode/Image"
  printf 'dtb' > "output/a51-v1/kernel-$mode/exynos9611-a51.dtb"
  (source scripts/a51-common.sh; kernel_inputs) > "output/a51-v1/kernel-$mode/source-inputs.sha256"
  scripts/build-boot.sh "$mode"
done
cd output/a51-v1
for a in boot-arch-loopback.tar boot-arch-native.tar boot-recovery-test.tar; do
  [[ $(tar -tf "$a") == boot.img ]]
done
[[ $(tar -tf recovery-arch.tar) == recovery.img ]]
cmp <(tar -xOf boot-arch-loopback.tar boot.img) boot-arch-loopback.img
cmp <(tar -xOf boot-recovery-test.tar boot.img) recovery-arch.img
cd "$F"
if command -v dtc >/dev/null && command -v fdtget >/dev/null && command -v fdtput >/dev/null; then
  out=output/a51-v1
  staged="$out/kernel-loopback/exynos9611-a51.dtb"
  printf '/dts-v1/; / { chosen { bootargs = "console=tty0 rootfstype=ramfs"; }; };\n' |
      dtc -I dts -O dtb -o "$staged"
  cp "$staged" original.dtb
  cp "$out/boot-arch-loopback.tar" original.tar
  A51_BOOT_SAFE=1 scripts/build-boot.sh loopback
  cmp "$staged" original.dtb
  cmp "$out/boot-arch-loopback.tar" original.tar
  [[ $(tar -tf "$out/boot-arch-loopback-safe.tar") == boot.img ]]
  tar -xOf "$out/boot-arch-loopback-safe.tar" boot.img > safe.img
  cmp safe.img "$out/boot-arch-loopback-safe.img"
  # Fixture repacker concatenates template, Image and the real DTB.
  prefix=$(( $(wc -c < firmware/boot-clean.img) + $(wc -c < "$out/kernel-loopback/Image") ))
  tail -c "+$((prefix + 1))" safe.img > safe.dtb
  [[ $(fdtget -t s safe.dtb /chosen bootargs) == \
    'console=tty0 rootfstype=ramfs cpuidle.off=1 exynos9610_g3d_pd.acpm_dvfs=0' ]]
  fdtput -t s "$staged" /chosen bootargs 'cpuidle.off=0'
  if A51_BOOT_SAFE=1 scripts/build-boot.sh loopback >/dev/null 2>&1; then echo 'FAIL conflicting bootargs accepted'; exit 1; fi
  cp original.dtb "$staged"
  cp "$A51_CONFIG" config.saved
  printf '\nBUILD_ODIN_ARCHIVE=no\n' >> "$A51_CONFIG"
  if A51_BOOT_SAFE=1 scripts/build-boot.sh loopback >/dev/null 2>&1; then echo 'FAIL disabled safe Odin archive accepted'; exit 1; fi
  mv config.saved "$A51_CONFIG"
  if A51_BOOT_SAFE=1 scripts/build-boot.sh recovery >/dev/null 2>&1; then echo 'FAIL non-loopback safe BOOT accepted'; exit 1; fi
  echo 'PASS: safe BOOT archive and DTB args; original BOOT and DTB preserved.'
else
  echo 'SKIP: safe BOOT fixture needs dtc, fdtget, and fdtput.'
fi
scripts/checksums.sh
(cd output/a51-v1; sha256sum -c SHA256SUMS >/dev/null)
# Negative: original rootfs path is rejected; invalid username is rejected;
# revision mismatch is rejected before building; oversized image is rejected.
printf 'USERNAME=root\n' > "$A51_CONFIG"
if scripts/build-boot.sh loopback >/dev/null 2>&1; then echo 'FAIL root accepted'; exit 1; fi
printf 'USERNAME=testuser\nLOOPBACK_PATH=/arch/rootfs.img\n' > "$A51_CONFIG"
if scripts/build-boot.sh loopback >/dev/null 2>&1; then echo 'FAIL old image path accepted'; exit 1; fi
printf 'USERNAME=testuser\n' > "$A51_CONFIG"
cp configs/upstream-revisions.txt pins.saved
sed -i 's/^linux-a51 .*/linux-a51 0000000000000000000000000000000000000000/' configs/upstream-revisions.txt
if scripts/build-boot.sh loopback >/dev/null 2>&1; then echo 'FAIL pin mismatch accepted'; exit 1; fi
mv pins.saved configs/upstream-revisions.txt
printf '\n# changed\n' >> configs/kernel-a51.config
if scripts/build-boot.sh loopback >/dev/null 2>&1; then echo 'FAIL stale kernel accepted'; exit 1; fi
sed -i '$d' configs/kernel-a51.config
sed -i '$d' configs/kernel-a51.config
truncate -s 62M output/a51-v1/kernel-loopback/Image
if scripts/build-boot.sh loopback >/dev/null 2>&1; then echo 'FAIL oversized image accepted'; exit 1; fi
# render the exact normal templates in both modes using actual handoff UUIDs
for mode in loopback native; do
  sed -e "s|@MODE@|$mode|g" -e 's|@USERDATA_UUID@|52444e41-494f-2044-7573-657264617461|g' -e 's|@NATIVE_UUID@|52444e41-494f-2044-7573-657264617461|g' -e 's|@LOOPBACK_PATH@|/arch-next/rootfs.img|g' "$F/initramfs/normal.init" > "$F/rendered-$mode"
  sh -n "$F/rendered-$mode"
  ! grep -Eq '@[A-Z_]+@' "$F/rendered-$mode"
  ! grep -q 'nc -' "$F/rendered-$mode"
done
printf 'PASS: four Odin tar members/payloads, checksums, username/path/revision/size guardrails, both rendered initramfs variants.\n'
