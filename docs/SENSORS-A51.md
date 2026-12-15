# Galaxy A51 REV01 sensors: Hall and CHUB bring-up

The direct flip-cover Hall sensor has a Linux GPIO switch definition. It is
**enabled by default** on the A51 REV01. It reports `EV_SW/SW_LID`,
which desktop power managers may act on. It does not enable wake or suspend. The CHUB (Context Hub) is **not activated** by this work. The
firmware checker runs entirely on the host and never talks to the phone.
Accelerometer, gyroscope, magnetometer and ambient light are not yet exposed.

## Test the direct Hall switch

1. Build the kernel and BOOT using the existing builder and install the
   matching modules. No DTS edit or config change is needed. Keep the
   known-good BOOT and modules handy.
2. Keep the existing suspend masks. Before testing a lid switch with a desktop
   active, disable any lid-triggered suspend or display action or test from a
   text console with desktop power management stopped. Do not change other
   GPIO nodes or enable wake on the new switch.
3. On the test kernel, identify the new input device:
   ```sh
   uname -r
   grep -A6 'Name="a51-hall"' /proc/bus/input/devices
   sudo evtest /dev/input/eventN
   ```
   Replace `eventN` with the handler from the first output. The switch is
   active low. With no cover magnet, expect `SW_LID=0`; closing a compatible
   flip cover should report `SW_LID=1`, and reopening it `SW_LID=0`. Repeat
   ten cycles; expected one transition each way, no IRQ storm or phantom lid
   changes. Verify power/volume buttons, touch IRQs, and display behavior.
   Without a compatible cover, registration and a stable open state are not a
   functional test. Do not treat an unchanging or reversed level as proof.
4. Without a cover, check that the input device registers and stays open
   without spurious events. Roll back if input or display behavior worsens.

Vendor EUR OPEN REV01 selects the common Hall definition `gpa0-3`. The
ordinary vendor Hall driver reports `SW_LID` on the inverse of the raw level
and requests both IRQ edges. The A51 defconfig does not enable certified
cover Hall on `gpa0-2`; that line is intentionally not claimed. No new
kernel configuration is needed: the builder already enables `KEYBOARD_GPIO`.

## Check the staged CHUB firmware off-device

Use the original files from the pinned vendor revision, in a local directory.
The checker expects the bootloader `shub_bl.fw` and the REV01 OS image
`shub_exynos9611_a51.fw`, both under the vendor `firmware/sensorhub/` path.
No firmware blobs are added to this builder or rootfs.

```sh
python3 scripts/check-a51-chub-firmware.py /path/to/firmware/sensorhub
python3 tests/test-a51-chub-firmware.py
```

Expected: both SHA-256 checks pass; `Nanohub OS` map IPC version 181024;
boot `0x00000–0x01000`, OS `0x01000–0x29400`, IPC
`0x29400–0x30000`, RAM `0x30000–0x40000`, shared
`0x3f000–0x40000`. Offsets are relative to the 256 KiB CHUB SRAM; end
values are exclusive. The shared window is nested in RAM and the dump map
spans all SRAM. The tool checks actual input bytes, not filename alone. A
preflight pass does not prove bootloader support, secure access, or an alive
handshake on the target.

### Check resources on the running target

Copy `scripts/check-a51-chub-target.py` to the phone and run
`sudo python3 ./check-a51-chub-target.py` under the existing A51 REV01 build.
No new kernel or firmware files are needed. Root makes `/proc/iomem` addresses
visible where the kernel permits them. Save the report with the exact kernel
release. It lists Linux resource overlaps, matching DT and interrupt entries,
cached CMGP clock counts if debugfs is already available, and available
battery/charger telemetry. Vendor address and interrupt references are the
`contexthub_0` node in the pinned Exynos9610 DTS below (lines 3568–3579).

No CHUB DT node or matching IRQ registration is expected on the baseline.
An empty overlap or IRQ list is not proof of secure access, power state, or
safe ownership. The script does not mount debugfs, request clocks, access
MMIO directly, or load firmware. It does not attempt the mailbox handshake.
The device report confirmed that the CHUB reset slice belongs inside the
existing `system-controller@11860000` syscon, which also supplies reboot and
poweroff. Do not request or map it as a separate resource.

### Validate a synthetic IPC fixture off-device

```sh
python3 tests/test-a51-chub-ipc.py
```

The checker `python3 scripts/check-a51-chub-ipc.py <fixture>` validates queue
metadata only. It takes a regular 27,648-byte synthetic fixture or a previously
exported, quiescent IPC 181024 area (SRAM offsets `0x29400..0x30000`, exclusive
end), not an entire SRAM dump. It checks ring indices, wraparound, active data
lengths and event counts against `chub_ipc.h` and `chub_ipc.c` in the pinned
vendor tree. It does not interpret sensor payloads or prove liveness. There is
no capture step to run on the phone.

The kernel patch now also carries a reusable C parser for the pinned REV01
firmware geometry and the first pending payload in an immutable IPC snapshot.
It is not connected to a device driver and does not implement live ring
synchronization, acknowledgements, or sensor decoding. To test the exact
kernel-side code with synthetic inputs:

```sh
KERNEL_STAGE=$(bash scripts/prepare-kernel.sh)
TMP=$(mktemp -d)
cc -std=c11 -Wall -Wextra -Werror -I "$KERNEL_STAGE/drivers/iio/common" \
   tests/test-a51-chub-ipc-core.c -o "$TMP/a51-chub-ipc-core"
"$TMP/a51-chub-ipc-core"
rm -rf "$TMP"
```

## Required CHUB milestones before exposing IIO

Reference: Samsung vendor mirror at `23f87fb36310eee5e8ec5e27a3a0cd089209cbb4`,
`arch/arm64/boot/dts/samsung/exynos9611-a51_eur_open_01.dts` and
`exynos9611-a51_sensorhub_01.dtsi` in the same directory;
`arch/arm64/boot/dts/exynos/exynos9610.dts`;
`arch/arm64/configs/exynos9611-a51_defconfig`;
`drivers/staging/nanohub/chub{,_ipc}.{c,h}`;
`drivers/sensorhub/ssp_{comm,data,type_define,cmd_define}.*`.

1. Bring up CHUB as an explicitly isolated opt-in driver, not as a SPI/I²C
   SSP device or an AP claim on the sensor buses. The vendor mailbox uses
   SPI interrupt 39 from CHUB to AP; SPI 111 is the CHUB watchdog. The
   vendor probe enables `chub_bus` and `cmgp_i2c` and controls the REV01
   sensor LDO on `gpm24-0`. The vendor block-reset recovery sequence uses
   PMUCAL, a secure-monitor TZPC operation and a defined APM-to-CHUB
   address window. Validate the selected clock gates, PMU ownership and
   secure-monitor behavior under the current Linux boot chain before
   attempting AP SRAM access or loading images. Do not infer accessibility
   from the fact that a vendor DTS has MMIO ranges.
2. With bounded resource ownership, validate one firmware load, one
   mailbox ALIVE round trip and a bounded shutdown/rollback path. Capture
   the actual boot mode, firmware identity and IRQ counts. The bootloader
   map is not a grant to write the entire SRAM dump region. Preserve the
   existing shared ADC arbitration and check battery and charger
   thermistor readings before and after every CHUB transition. On timeout,
   stop and return to known-good BOOT; do not force clocks or loop resets.
3. Query SSP firmware identity and sensor scan/specification before
   enabling streams. The proprietary Samsung SSP packet path uses a
   13-byte header over CHUB IPC, not the mainline SPI SSP transport.
   REV01 vendor config selects LSM6DSL accelerometer/gyro, AK09918C
   magnetometer and TCS3701 light support. The defconfig disables generic
   proximity and barometer; don't advertise either until the matching
   firmware actually reports and supplies data for it. Vendor options are
   source evidence, not an on-device inventory.
4. Capture bounded raw frames for each advertised sensor before registering
   IIO channels. Confirm exact per-sensor payload lengths, signedness,
   range/scale, timestamp epoch, axis orientation, and whether calibration
   is applied by firmware. A stable gravity vector under rotation, response
   in the expected gyro axis, magnetometer variation and repeatable light
   response are minimum hardware checks; actual lux requires the applicable
   calibrated conversion. Validate start/stop and repeated probe/remove,
   malformed frames and lost ACKs, and ensure no malformed CHUB data can
   address outside ring buffers. IIO presence alone is not acceptance.

No unqualified CHUB resource write, firmware activation, power-management
change, or sensor stream is part of this patch.

The vendor cold-start and block-reset recovery paths are not interchangeable.
`drivers/staging/nanohub/chub.c` (event handling and reset orchestration) and
`drivers/soc/samsung/cal-if/exynos9610/pmucal_shub_exynos9610.h` document the
dependencies: clock/QCH control, existing PMU regmap ownership, secure-monitor
permission, and address-window setup. Several vendor PMU waits use distinct
status and condition addresses. Do not copy the reset tables as independent
writes or assume the current boot chain provides equivalent secure access.

A minimal cold-start transport is still the next hardware milestone. The
vendor Exynos9610 probe enables the ACPM DLL and obtains the CHUB bus and
CMGP clocks before powering the hub. Those clock provider and rail
dependencies must be mapped to owned Linux resources. The vendor's private
TZPC operation is shown in block-reset recovery, not evidence that cold
startup is currently denied by TrustZone. Use the existing PMU regmap for
reset control and qualify failure cleanup before exposing an activation
path. No new CHUB device test is needed for the parser.
