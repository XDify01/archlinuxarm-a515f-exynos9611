# Galaxy A51 audio: opt-in ABOX stage 09r4

**This is a hardware preflight, not functioning audio.** The normal builder
does not apply these patches. This is an isolated continuation of the supplied
Audio08 codec-ID and Audio09 r3-fix work for the SM-A515F EUR OPEN REV01.
It leaves the installed rootfs, upstream pins, and existing BOOT/modules
unchanged. It does not touch the amplifier, program an audio route, execute
the DSP, or expose an ALSA card.

R3's reservation alignment fix is retained. R4 also verifies the real
non-reusable 26 MiB no-map reservation and hashes both known stock staging
images before accessing audio hardware. The consumer checks them again before
mapping. Diagnostics require explicit arming, report probe state atomically,
and block system sleep while the armed module is loaded. If a run reaches the
power/clock stage, the module remains pinned even on failure; reboot before
further testing. These guards cannot prevent a stalled MMIO transaction.

## Compile and inspect

From your existing builder checkout containing this directory:

```sh
AUDIO=$PWD/experiments/audio09
bash "$AUDIO/build-audio09-r4.sh" "$PWD" --prepare-only
bash "$AUDIO/build-audio09-r4.sh" "$PWD"
```

The build checks the pinned upstream source, replays the tracked kernel patch
then the opt-in diagnostics in a fresh worktree, verifies the resulting tree,
and requires the compiled DTB to contain the exact reservation. It does not
build or install a rootfs. Preserve the existing BOOT archive and matching
modules. Record the new `SUCCESS:` output directory and the build manifest.

### Validation so far

On the exact pinned kernel after replaying V11 and the opt-in patches,
ARM64 GCC 14.2 built the codec and ABOX objects, Exynos SysMMU object,
S2MPU09 regulator object, and board DTB. The decompiled DTB passed the
reservation and both consumer phandle checks. Six offline tests passed.
This is not a full Image/BOOT build or a hardware run.

## On-device test (operator only)

1. Confirm you have a known-good BOOT archive and matching modules. Set
   `OUT` to the successful experiment output and `PHONE` to the normal SSH
   target. Stage only the new release:

   ```sh
   bash "$AUDIO/install-modules.sh" "$OUT" "$PHONE"
   ```

2. Flash only the new `boot-arch-loopback.tar` in Odin AP, following the
   existing builder runbook. Do not repartition, erase userdata, or flash
   another slot. Verify `uname -r` contains `-a51-arch-audio09-r4-` and
   matching modules, display, and USB/Wi-Fi connectivity still work.
3. Optionally repeat the codec-only identification test before ABOX. Confirm
   the two readings are 1.8 V and 3.3 V and the ID is 0x6451, then unload the
   module. Use sysfs discovery rather than assuming a stable I²C number:

   ```sh
   sudo modprobe a51_rt5665_id arm=1
   sudo grep . /sys/bus/i2c/drivers/a51-rt5665-id/*/device_id
   sudo dmesg | grep -Ei 'RT5665 family|LDO(40|42)'
   sudo modprobe -r a51_rt5665_id
   ```

4. Charge above 20%, leave the display awake, disconnect headphones, and use
   the matching, locally extracted stock firmware from r2. Do not substitute
   arbitrary firmware or turn off the checks. The script checks hashes,
   temporarily stages the validated images, captures the result and cleans up
   on normal exit.

   ```sh
   bash "$AUDIO/run-audio09-r4.sh" "$PHONE" /path/to/extracted/stock/vendor
   ```

5. A pass requires `iommu-sram-staging-pass-boot-blocked`, a hardware SysMMU
   enable readback, and clean SRAM restoration and IOMMU cleanup. It confirms
   CPU-off SRAM staging and software IOVA mappings, not device DMA, DSP
   execution or sound. Inspect report files for private network information
   before sharing. Reboot after any armed attempt. On failure, timeout, display
   trouble or loss of SSH, collect pstore if available and restore known-good
   BOOT; do not retry against a still-armed system.

## Required before actual audio

The pinned vendor implementation requires a verified AUD DVFS/clock and
clock-domain sequence, DRAM request/pad-retention handling, interrupt/IPC
ownership, bounded DSP DMA, and PCM/machine topology. Inherited PLL lock does
not verify a safe rail voltage or an ACPM operating point. The candidate uses
neither direct PMIC overrides nor a broad identity map. After preflight is
confirmed on the phone, the next gate is DSP boot/IPC without attached codec
routes. RT5665, RT5510 protection/calibration, actual jack/routing and UCM
playback/capture must be qualified separately.
