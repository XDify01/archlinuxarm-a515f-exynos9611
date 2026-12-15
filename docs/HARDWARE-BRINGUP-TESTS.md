# Galaxy A51 experimental hardware validation

Target: SM-A515F EUR OPEN REV01, Exynos 9611. This branch is for attended
hardware testing, not a replacement for the working V11 build. The builder
keeps the same upstream pins and loopback root filesystem. No device results
are implied by successful host builds.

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
4. GPU DVFS preflight and local Cortex-A53 C2 are included in this normal
   build. Run any additional opt-in experiment separately. Save the kernel
   log and preserve pstore after a crash if available. Do not include Wi-Fi
   passwords, firmware binaries, or other private data in GitHub logs.

## Test matrix

| Workstream | Included | First hardware check |
| --- | --- | --- |
| [Wi-Fi WPA3-SAE](WIFI-SAE.md) | SAE and WPA2-only paths passed on tested networks. The mixed-mode invalid-PMKID case now retires a rejected station context before retry. | Retry the original mixed profile after SAE. Check that any invalid-PMKID rejection is reported and scanning/retry recovers. Verify traffic and the negotiated mode. |
| [CPU idle](CPU-IDLE-TEST.md) | Local C2 defaults on for the four Cortex-A53 cores. Cortex-A73, cluster idle and system suspend are unchanged. | Verify state registration on CPUs 0–3 and check residency and rejections per core. Only CPU1 has passed a matched hardware entry test so far. |
| [GPU DVFS](GPU-DVFS-A51.md) | The ordinary A51 build runs G3D channel and firmware-map preflight by default. Panfrost keeps its fixed boot clock if checks fail. | Save the preflight log and check whether devfreq appeared. Only a verified reply and devfreq device qualify transition tests. |
| [Sensors](SENSORS-A51.md) | Hall stayed open without a cover. CHUB reset ownership was documented and IPC queue bounds can now be checked with offline fixtures. | No new CHUB device test in this round. Run the offline fixture test; neither it nor the resource snapshot establishes hub liveness. |
| [Audio](../experiments/audio12/README.md) | Audio10's advertised boot point was confirmed. Audio12 consolidates passive clock evidence and an optional one-shot read of the live AUD gear. No DSP execution, playback or capture. | No mandatory flash. If collecting the new gear result, use the isolated Audio12 BOOT (skip Audio11), once with the display awake. Stop on a guard refusal or timeout. |

Report whether each preflight passed or stopped, the matching kernel
release, and the first error or regression (if any). A passed audio or CHUB
preflight is not a passed functional audio or sensor test.
