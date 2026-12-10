# On-device acceptance criteria (not yet completed)

On A51 via SSH after the new test image boots:

```bash
uname -a
cat /etc/os-release
id
getent passwd alarm || true
systemctl is-system-running
systemctl --failed
findmnt /
findmnt /data
lsblk
ip -br addr
sudo journalctl -b -p err --no-pager
sudo cat /sys/kernel/security/lsm
zcat /proc/config.gz | grep -E 'CONFIG_(ANDROID_BINDER|SECURITY_LANDLOCK|ZRAM_BACKEND_ZSTD|DMABUF_HEAPS|FUSE_FS)'
cat /sys/block/zram0/comp_algorithm
swapon --show
ls -l /dev/binder /dev/hwbinder /dev/vndbinder /dev/dma_heap/ 2>/dev/null
systemctl status a51-touch a51-wifi sddm --no-pager
nmcli device
```

- Expect the custom username, no alarm account, systemd PID 1, correct root mount, `landlock` in active LSM list, `/dev/dma_heap/system`, Binder and approximately half-RAM ZRAM swap using zstd. BinderFS can be mounted privately by Droidloom; it need not be mounted globally. Confirm pacman can update with normal signing/sandbox settings and a correct clock. `uname` alone does not validate the enabled features.
- If no Wi-Fi connection exists, the USB subnet has no default gateway by design. Use your existing host NAT method (WSL forwarding/NAT via eth0; on phone default route via 172.16.42.2 on the actual USB gadget interface, DNS via resolvectl). Never set WSL's default route to 172.16.42.2. Host interface may change; `connect-a51.sh` locates it by MAC.
- Confirm KWin session is Wayland and non-root, screen orientation and scale 3×, touch, on-screen keyboard, terminal, file manager, notifications, app launcher, and XWayland with a known X11 app. In the graphical terminal run `eglinfo -B` and `kscreen-doctor -o`. Inspect `journalctl --user -b` for KWin/Plasma errors. Device #1 llvmpipe is not necessarily active rendering; GBM and Wayland should use Mali-G72 Panfrost.
- Test Wi-Fi with a saved network and a reboot. Check disconnect/reconnect, station statistics and associated scans with the updated driver; see WIFI-BASELINE.md for the known regulatory limitation. Keep USB SSH available.
- Test screen blanking, wake through power key, battery percentage, charging temperature and idle stability. Suspend is intentionally off; do not force deep sleep yet. GPU regulator/DVFS and USB OTG remain unresolved.
- Test Droidloom only after a healthy graphical session: ordinary user `droidloomctl start`, then `droidloomctl applications` and `droidloomctl launch com.android.settings`. Allow its one-time authenticated setup. Verify rendering and app keyboard, inspect runtime logs and free RAM/storage. Stop with `droidloomctl stop`. Do not claim it works until this test passes.
- Validate rollback using the old boot image; test RAM recovery in BOOT separately. Do not touch GPT until the new installation and RAM recovery are both reproducible.
