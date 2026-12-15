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
4. Run only one opt-in experiment at a time. Save the kernel log from each
   test and preserve pstore after a crash if available. Do not include Wi-Fi
   passwords, firmware binaries, or other private data in GitHub logs.

## Test matrix

| Workstream | Included | First hardware check |
| --- | --- | --- |
| [Wi-Fi WPA3-SAE](WIFI-SAE.md) | Opt-in station authentication with association IE reporting and optional EAPOL metadata. Existing WPA2 remains the default. | Retry the same SSID with the temporary SAE-only client profile. Look for a completed four-way handshake and verify traffic. Capture the documented diagnostics if it stalls. |
| [CPU idle](CPU-IDLE-TEST.md) | Opt-in local Cortex-A53 C2. Cortex-A73, cluster idle and system suspend are unchanged. | Compare read-only counter deltas with C2 disabled, enabled for one little core, then disabled again. Use matched conditions before comparing discharge. |
| [GPU DVFS](GPU-DVFS-A51.md) | Opt-in G3D ACPM path now retries if ACPM probes later; fixed-clock Panfrost remains the default. | After the provider binds, look for the GPU devfreq node and verified boot rate. Only then test physical frequency readback and render stability. |
| [Sensors](SENSORS-A51.md) | Default-enabled Hall switch, offline CHUB firmware verification, and a read-only CHUB target snapshot. No CHUB-backed IIO streams. | Without a cover, verify `a51-hall` registers and stays open. Capture the CHUB target snapshot separately; no new BOOT is required for it. |
| [Audio](../experiments/audio-aud-map/README.md) | Isolated Audio10 AUD table readout after the Audio09 r4 staging pass. No DSP execution, ALSA card, playback or capture. | Boot the isolated diagnostic and compare two AUD table snapshots for the exact vendor boot operating point. Do not load the Audio09 modules for this check. |

Report whether each opt-in preflight passed or stopped, the matching kernel
release, and the first error or regression (if any). A passed audio or CHUB
preflight is not a passed functional audio or sensor test.
