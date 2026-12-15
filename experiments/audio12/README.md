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

## What the optional query does

- The Audio12 test kernel leaves local CPU clock control enabled; it
  disables the normal ACPM CPU/GPU DVFS clients and reserves channel 5 for
  this experiment on the A51. A deliberate read of the root-only
  `a51_audio12_aud_gear` file can attempt only one request per boot. Probing
  creates the files but never issues the command.
- It checks the A51 board, AP channel ownership and exact bounded shared
  memory, known CPU-off PMU guard, attached vendor DVFS plugin, the AUD OPP
  map and the advertised boot point. Under the existing TX lock it requires
  an idle single-slot channel, empty sequence bitmap and no pending
  doorbell. It sends the pinned vendor payload `{8, 0, 1, 0}` with the
  normal sequence tag and waits up to the existing 100 ms response poll.
- A result requires physical channel 5's raw pending bit or a new IRQ
  epoch recorded before the hard IRQ clears that bit. It also requires
  two matching RX reads that differ from the pre-TX slot, the matching
  sequence and echoed domain/opcode, unchanged PMU and AUD map, and a returned rate
  present in that map. A timeout/rejected reply stays a blocker even if the
  TX slot contains the desired request. This intentionally does not retry,
  treat cached RX as a reply, or acknowledge an unrelated message. It may
  reject a response that fails to echo the required evidence; report its
  status, IRQ epoch delta, and raw words rather than weakening the check.
  The IRQ capture is specific to this overlay; it does not rely on a
  virtual mailbox client's completion or change how the IRQ is acknowledged.
- Even a verified `live-gear-observed` result is only a gear, not a measured
  voltage, a rail ownership proof, or a qualified transition. The printed
  voltage is explicitly from the table. PMIC BUCK4 in the separate readout
  is VDD_INT, not a proven DSP supply.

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

Report both files. If the gear read says `transport-unverified` with
`error=-62`, the plugin still did not deliver a qualified reply on this
channel; do not repeat or request a clock change. Subsequent reads return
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
