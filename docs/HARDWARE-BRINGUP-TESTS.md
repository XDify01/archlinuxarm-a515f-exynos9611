# Galaxy A51 experimental hardware validation

Target: SM-A515F EUR OPEN REV01, Exynos 9611. This branch is for attended
hardware testing, not a replacement for the working V11 build. The builder
keeps the same upstream pins and loopback root filesystem. No device results
are implied by successful host builds.

## If the screen stays on uniLoader's “Booting kernel…”

Restore the known-good BOOT in Odin AP first. Leave existing modules, the
rootfs and partition layout in place. That uniLoader message is printed
before copying and jumping to the kernel, so it does not identify the cause
of a stall. Check USB ECM and, after rollback, look for a new ramoops record
under `/sys/fs/pstore`; a missing record does not prove Linux never ran.

For a controlled follow-up with the *same* already-built kernel and modules,
the loopback BOOT packager can turn off CPU idle management and the GPU DVFS
probe in its private DTB copy. It requires `fdtget` and `fdtput`:

```sh
A51_BOOT_SAFE=1 bash scripts/build-boot.sh loopback
tar -tf output/a51-v1/boot-arch-loopback-safe.tar
```

The archive must contain only `boot.img`. It has a distinct filename, uses the
same kernel release and modules, and does not overwrite the normal BOOT or
DTB. Try it only after the earlier BOOT has been restored and a rollback is
available. A successful safe boot narrows the suspects but does not distinguish
CPU idle from GPU DVFS. Never change both switches back at the same time when
trying to establish causality.

## Before testing

1. Save the known-good BOOT archive and leave its matching modules installed.
   Keep USB Ethernet/SSH working and have Download Mode available. Do not
   repartition, rebuild the rootfs, or enable system suspend for these tests.
2. Build and test the ordinary loopback image first. Use a separate local
   builder checkout and a distinct kernel release if your working BOOT uses
   the normal `-a51-arch` suffix. That keeps the old module directory intact:

   ```sh
   sed -i 's/^CONFIG_LOCALVERSION=.*/CONFIG_LOCALVERSION="-a51-arch-hwtest"/' configs/kernel-a51.config
   ./tests/test-builders.sh
   ./scripts/prepare-kernel.sh
   ./scripts/build-kernel.sh loopback
   ./scripts/build-boot.sh loopback
   cat output/a51-v1/kernel-loopback/kernelrelease
   tar -tf output/a51-v1/boot-arch-loopback.tar
   ```

   The suffix edit is local testing configuration, not a repository change to
   commit. The archive should contain only `boot.img`. Install the matching
   module directory into the existing rootfs without overwriting the rollback
   directory, then flash that BOOT archive using Odin's AP slot only.
3. On boot record `uname -r`, `findmnt /`, and `systemctl --failed`. Check
   USB ECM SSH, touch and display, battery readings and USB charging, and a
   known working WPA2 network. Keep existing system-suspend masks.
4. Leave GPU DVFS and local Cortex-A53 C2 off during the baseline boot.
   Run any later opt-in experiment one at a time. Save the kernel
   log and preserve pstore after a crash if available. Do not include Wi-Fi
   passwords, firmware binaries, or other private data in GitHub logs.

## Test matrix

| Workstream | Included | First hardware check |
| --- | --- | --- |
| [Wi-Fi WPA3-SAE](WIFI-SAE.md) | Explicit SAE and WPA2-only passed earlier. The patched interface retirement and supplicant retry were confirmed, but retries on the mixed profile still got status 53. A same-target retry now uses the vendor IE layout without changing authentication or cached keys. | Retest the original mixed profile on the same AP. If it fails, report status 53 and the sanitized retry metadata. Use the explicit SAE profile as the workaround. |
| [CPU idle](CPU-IDLE-TEST.md) | Local C2 is supported on four Cortex-A53 cores but disabled at boot. Cortex-A73, cluster idle and system suspend are unchanged. | Use `python3 scripts/a51-c2-sample.py --check-defaults` on the phone. Opt in via sysfs only after a successful boot. Only CPU1 has passed a matched entry test so far. |
| [GPU DVFS](GPU-DVFS-A51.md) | The channel-0 backend is compiled but disabled by default. | Confirm working fixed-clock graphics before opting in. No GPU devfreq is expected with DVFS off. |
| [Sensors](SENSORS-A51.md) | Hall stayed open without a cover. CHUB gained host-tested firmware geometry and IPC payload bounds helpers, not a live driver. | No new device test. CHUB has not reached ALIVE and no sensor streams are exposed. |
| [Audio](../experiments/audio12/README.md) | The earlier Audio12 boot refused before sending on notification channel 5. The optional experiment now uses the vendor CAL command endpoint. No DSP execution, playback or capture. | No separate audio build or flash required. A future opted-in GPU preflight can check the shared command route; it does not prove the AUD-domain reply. |

Report whether each preflight passed or stopped, the matching kernel
release, and the first error or regression (if any). A passed audio or CHUB
preflight is not a passed functional audio or sensor test.
