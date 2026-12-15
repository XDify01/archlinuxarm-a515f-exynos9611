#!/usr/bin/env bash
# Phone-side one-shot run. Do not rerun after any armed attempt; reboot first.
set -Eeuo pipefail
umask 077
[[ $EUID == 0 ]]
P=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd "$P"
mkdir report
exec > >(tee report/report.txt) 2>&1
rc=1; installed=0; fw=/usr/lib/firmware/a51-abox09-r3
finish() {
    local status=$?
    trap - EXIT
    if (( status != 0 )); then rc=$status; fi
    dmesg > report/dmesg-final.txt || true
    printf '%s\n' "$rc" > report/exit-status
    if ((installed)); then rm -f -- "$fw/sram-offline.bin" "$fw/dram-offline.bin"; rmdir "$fw" || true; fi
    if [[ -n ${SUDO_UID:-} && -n ${SUDO_GID:-} ]]; then chown -R "$SUDO_UID:$SUDO_GID" report; fi
    exit "$rc"
}
trap finish EXIT
[[ $(uname -r) == *-a51-arch-audio09-r4-* ]]
[[ $(modinfo -F version a51_abox09) == 09.4 ]]
[[ ! -d /sys/module/a51_abox09 && ! -e $fw ]]
[[ ! -d /sys/module/a51_rt5665_id ]]
cap=$(cat /sys/class/power_supply/battery/capacity)
[[ $cap =~ ^[0-9]+$ && $cap -ge 20 ]]
sha256sum -c transfer.sha256
state() {
    uname -a; findmnt /; free -h; grep '^Cma' /proc/meminfo; systemctl --failed --no-pager
    for f in /proc/iomem /proc/interrupts /sys/kernel/debug/clk/clk_summary /sys/kernel/debug/regulator/regulator_summary /sys/kernel/debug/pm_genpd/pm_genpd_summary /sys/class/drm/card*-DSI-*/enabled; do
        if [[ -r $f ]]; then printf '\n--- %s ---\n' "$f"; cat "$f"; fi
    done
    ls -l /sys/class/iommu /sys/kernel/iommu_groups /sys/bus/platform/devices/*14920000* /sys/bus/platform/devices/*abox09* || true
    find /sys/kernel/iommu_groups -maxdepth 3 -type l -ls || true
    ip -brief link
    if command -v iw >/dev/null; then iw dev; fi
}
state > report/before.txt 2>&1
dmesg > report/dmesg-before.txt
# Do not arm hardware if the kernel failed to reserve the firmware memory.
if ! grep -Eq '\(26624 KiB\) nomap non-reusable abox09-firmware([[:space:]]|$)' report/dmesg-before.txt; then
    echo 'Missing confirmed 26 MiB ABOX reservation; stopping before modprobe'
    exit 1
fi
mkdir -m 0700 "$fw"; installed=1
install -m 0600 sram-offline.bin dram-offline.bin "$fw/"
# Keep the inhibitor active during asynchronous supplier/consumer probing.
# The kernel module remains pinned even after the one-shot test completes.
set +e
systemd-inhibit --what=sleep:idle --mode=block --who=audio09-r4 --why='ABOX staging preflight' bash -c '
    modprobe a51_abox09 arm=1 || exit 1
    for i in $(seq 1 90); do
        r=$(cat /sys/module/a51_abox09/parameters/result 2>/dev/null || true)
        case "$r" in
            iommu-sram-staging-pass-boot-blocked) echo "result=$r"; exit 0;;
            *failed*) echo "result=$r"; exit 1;;
        esac
        sleep 1
    done
    echo "Timed out waiting for probe: $r"; exit 1
'
rc=$?
set -e
cat /sys/module/a51_abox09/parameters/result > report/module-result 2>/dev/null || true
state > report/after.txt 2>&1
dmesg > report/dmesg-after.txt
awk '/abox09: revision=4/{buf=""; seen=1} seen && /abox09:/{buf=buf $0 "\n"} END{printf "%s",buf}' report/dmesg-after.txt > report/abox09-run.txt
cat report/abox09-run.txt
# Verify the mainline driver actually observed an enabled SysMMU. Software
# page-table translation alone is not evidence that hardware was programmed.
if [[ $rc == 0 ]]; then
    if ! grep -q 'abox09: enabled ctrl=00000005' report/abox09-run.txt; then
        echo 'No enabled hardware register readback; partial result'; rc=1
    fi
fi
if [[ $rc == 0 ]]; then
    echo 'PREFLIGHT PASS: mappings and SRAM staging; DSP NOT STARTED; reboot before other tests'
else
    echo 'FAILED: reboot into Audio08 or reboot the R4 kernel before further tests; do not rerun blindly'
fi
exit "$rc"
