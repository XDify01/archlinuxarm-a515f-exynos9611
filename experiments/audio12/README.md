# Audio12: one-shot live AUD gear observation

**No DSP launch yet. You do not need to flash this to confirm that startup is
blocked.** The optional value of this BOOT is one new device result: see
whether firmware actually answers the vendor AUD-domain `FREQ_GET` request.
It also includes the Audio11 clock and VDD_INT readouts in the **same** BOOT.
There is no reason to flash Audio11 separately first. The usual builder,
Audio09 r4, Audio10, and Audio11 are untouched.

Audio09 r4 demonstrated CPU-off firmware staging and cleanup. Audio10
showed an advertised boot row of 1,180,000 kHz / 825,000 µV, not a live gear.
The observed inherited 1,179,648,040 Hz PLL and 49,152,001 Hz AUDIF
configuration do not prove that the vendor launch state is in effect: the
vendor cold path explicitly requests 24,576,000 Hz AUDIF.

## What changed after the phone run

The first Audio12 boot correctly refused to send a packet. The reported
`ch5 owner=4` was not proof that a DVFS command should be sent there.
Pinned Samsung source makes the routing distinction:

- The `samsung,exynos-acpm-dvfs` DT node with channel 5 is attached to
  `acpm_noti_mif_callback()` in `acpm_dvfs_probe()`. That callback accepts
  firmware-to-AP memory-throughput QoS notifications.
- `exynos_acpm_get_rate()` instead uses the command channel initialized from
  the clock controller's DT node. The vendor `clk-exynos9610.c` passes that
  node into CAL, `cal-if.c` forwards it to `exynos_acpm_set_device()`, and
  the pinned Exynos9610 DTS gives that clock controller channel **0**.
  The separate `dvfs-command` endpoint in this builder records that route.

The corrected Audio12 uses that command endpoint only. It does not relabel
channel 5, guess the meaning of owner 4, or use the old physical ch5 IRQ
or single-slot logic to read from the new channel.

## What the optional query does

- No command runs on normal boot, or when the Audio12 files are opened only
  for passive clock reports. The separate Audio12 test kernel keeps local
  CPU clock control, disables the ordinary CPU/GPU ACPM DVFS clients, and
  reserves the channel-0 command ring **only in that experimental BOOT**.
  One explicit read of `a51_audio12_aud_gear` can attempt one request per boot.
- Before transmitting, it validates the exact command endpoint, AP channel
  count, bounded and distinct ring addresses, expected owner/plugin 1,
  polled queue geometry (15 × 16-byte entries), known CPU-off guard, and
  attached, stable AUD OPP table. Channel-0 ownership is still a device
  precondition, not inferred merely from channel number or the earlier ch5
  log. Under the TX mutex it requires both rings idle, no pending response,
  and an empty sequence bitmap.
- Sends only the pinned vendor `{8, 0, 1, 0}` request with an allocated
  sequence; the existing 100 ms poll is the wait limit. A reply requires
  TX consumption, one fresh RX producer-index advance, unchanged RX
  consumer index, two identical reads of a slot changed from pre-send,
  and the expected sequence/domain, opcode and a nonzero rate. A raw
  interrupt without ring progress is not a reply. No cleanup drains an
  unexpected message; a failure or disagreement is final for that boot.
- The returned rate must also match an unchanged AUD table row and unchanged
  PMU guard before showing `live-gear-observed`. Even then the reported
  voltage is from the table, not a measured or verified active DSP rail.
  The separate BUCK4/VDD_INT readout is contextual only.

## If you want the live query result

From the clean builder with pinned sources:

```sh
D=$PWD/experiments/audio12
bash "$D/build-audio12.sh" "$PWD" --prepare-only
bash "$D/build-audio12.sh" "$PWD"
```

Prepare-only checks the isolated tree; the normal build uses existing
BusyBox and BOOT template inputs. Keep the previous BOOT and its matching
modules. Set `OUT` to the printed successful build output and `PHONE` to
your SSH target; stage only the new release with
`bash "$D/install-modules.sh" "$OUT" "$PHONE"`. Flash only
`boot-arch-loopback.tar` in Odin AP as usual; do not alter partitions or
the rootfs.

On-device, verify `uname -r` includes `-a51-arch-aud12-`. Keep the display
awake, do not load Audio09, and optionally collect the passive clock
snapshot first (it sends no ACPM request). The second command is the sole
explicit gear query, not a playback or DSP test:

```sh
sudo cat /sys/kernel/debug/acpm/a51_audio_clock_state > /tmp/audio12-clock.txt
sudo cat /sys/kernel/debug/acpm/a51_audio12_aud_gear > /tmp/audio12-gear.txt
```

Report both files if you choose to run it. Confirm `command_channel=0`.
`unsupported-dvfs-channel` or `unsupported-dvfs-dt` means no command
was sent. `transport-unverified` with `error=-62` means the command
ring did not produce a qualified reply; do not repeat or request a
clock change. Subsequent reads return
the cached result. If the power guard refuses or the file is missing,
check the release/debugfs and stop. The same BOOT supports the separately
invoked `a51_audio_vdd_int` readout from Audio11 if you want shared-rail
context; it is not required. Reboot/restore the known-good BOOT if there
is an unexpected condition. No firmware, mapping, or live CPU state is
created by Audio12.

## Why a live DSP start remains blocked

Pinned Samsung reference
`23f87fb36310eee5e8ec5e27a3a0cd089209cbb4`:
`drivers/soc/samsung/cal-if/acpm_dvfs.c:exynos_acpm_get_rate()` and
`exynos9610/acpm_dvfs_exynos9610.h` define synchronous AUD GET and domain 8.
`sound/soc/samsung/abox/abox.c:abox_enable()` requests max gear, configures
PLL/AUDIF/CPU clock, prepares the GIC and firmware, requests DRAM before
CPU power/execution, then releases pad retention. These are separate
conditions; CPU-off SRAM staging by itself does not qualify them.
`abox_util.c:is_secure_gic()` selects the vendor secure path only for
product 0xE8895000 and a zero second CHIPID register. The observed A51
second CHIPID register was nonzero, so it does not select that path;
safe ABOX GIC mapping, interrupt ownership and rollback remain unverified.

The vendor normal suspend path sends IPC_SYSTEM/ABOX_SUSPEND, waits for
WFI and drops the DRAM request/clocks/GIC. **WFI is not verified CPU power
or execution off, nor proof DMA has drained.** That path is not a safe
teardown contract for a first launch that may be partially successful. A
future bounded test needs a qualified stop/reset and DMA/IRQ drain. If
quiescence cannot be positively established, it must retain firmware and
IOMMU mappings and require a cold reboot, never restore/free them while
the DSP may still execute. No partially implemented launch switch or
command is exposed in this experiment.

The vendor ABOX RX SRAM window is at 0x22300 with ACK word at 0x225fc;
`abox_irq_handler()` copies the frame before clearing the ACK. A future
cold success requires a fresh incoming internal IPC_SYSTEM IRQ after
arming and a new IPC_SYSTEM / ABOX_BOOT_DONE frame (message type 3;
version at byte 20). Stale SRAM, ACK alone, or the vendor warm path's
local `abox_boot_done()` call do not count.

## Host checks

```sh
python3 "$D/tests/test-query-reply.py"
python3 "$D/tests/test-cold-contract.py"
```

The first runs the exact kernel GET reply predicate on synthetic messages.
The second models cold receive/stop evidence offline, without writing
registers or claiming that hardware has met those conditions.
