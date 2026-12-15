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
| [Wi-Fi WPA3-SAE](WIFI-SAE.md) | Explicit SAE and WPA2-only passed earlier. The patched interface retirement and supplicant retry were confirmed, but retries on the mixed profile still got status 53. A same-target retry now uses the vendor IE layout without changing authentication or cached keys. | Retest the original mixed profile on the same AP. If it fails, report status 53 and the sanitized retry metadata. Use the explicit SAE profile as the workaround. |
| [CPU idle](CPU-IDLE-TEST.md) | Local C2 defaults on for the four Cortex-A53 cores. Cortex-A73, cluster idle and system suspend are unchanged. | Use `python3 scripts/a51-c2-sample.py --check-defaults` on the phone. Only CPU1 has passed a matched hardware entry test so far. |
| [GPU DVFS](GPU-DVFS-A51.md) | The ordinary A51 build tries the vendor CAL command endpoint (channel 0), not the notification channel (5). Panfrost keeps the fixed boot clock if preflight fails. | Save the G3D preflight lines and check for devfreq. Only a verified reply and a devfreq device qualify transition tests. |
| [Sensors](SENSORS-A51.md) | Hall stayed open without a cover. CHUB gained host-tested firmware geometry and IPC payload bounds helpers, not a live driver. | No new device test. CHUB has not reached ALIVE and no sensor streams are exposed. |
| [Audio](../experiments/audio12/README.md) | The earlier Audio12 boot refused before sending on notification channel 5. The optional experiment now uses the vendor CAL command endpoint. No DSP execution, playback or capture. | No separate audio build or flash required. The ordinary GPU preflight is the first check of the shared command route; it does not prove the AUD-domain reply. |

Report whether each preflight passed or stopped, the matching kernel
release, and the first error or regression (if any). A passed audio or CHUB
preflight is not a passed functional audio or sensor test.
