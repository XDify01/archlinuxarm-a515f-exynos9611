# Galaxy A51: experimental WPA3-Personal (SAE)

This path implements the vendor firmware's station-side external authentication
protocol. It is off by default pending device qualification. No rootfs,
regulatory domain, kernel revision, or firmware changes are required. SAE is
not routed through an unsynchronized VIF. The kernel does not ask for the
passphrase or claim SAE/four-way offload; wpa_supplicant processes authentication
and the four-way handshake. Do not enable legacy `prekey` or four-way offload
options for these tests. The historical `sae_defer_join`, `sae_join_retry` and
`mgmt_tx_*` overrides have been removed; remove any custom settings for them
before booting this kernel.

The pinned reference is the Samsung vendor kernel at
`23f87fb36310eee5e8ec5e27a3a0cd089209cbb4`,
`drivers/net/wireless/scsc/{fapi.h,cfg80211_ops.c,mlme.c,rx.c}`.
It starts an external SAE session on SYNCHRONISED_IND (selected AP's beacon or
probe response), sends Authentication frames on the existing station VIF,
then sends SYNCHRONISED_RES after the supplicant's verdict. The association
info RSNE includes the supplicant's PMKID when supplied. The observed earlier
failure happened in a path which could replace the active VIF; code comparison
identifies that mismatch but does not prove the firmware reset's root cause.

## Device validation

Use the built kernel and its matching modules, and keep the known-good BOOT
and corresponding modules available. Work from the phone's local console or
USB Ethernet SSH, not the Wi-Fi link under test. Use an AP you control. Put
WPA2-Personal (CCMP) and WPA3-SAE-only (PMF required) on separate SSIDs,
initially on the same known-working 2.4 GHz channel. Turn autoconnect off for
the test profiles before enabling this experimental path.

1. **Baseline, SAE off.** Boot the new kernel with no test override. Verify
   `uname -r`, `modinfo -n exynos9610_wlbt`, and
   `cat /sys/module/exynos9610_wlbt/parameters/sae_support` (`N`).
   Confirm current WPA2 works: connect, check DHCP, ping your gateway,
   disconnect/reconnect, and scan in the background. Repeat on an already
   working 5 GHz channel if available. A new loss of WPA2/5 GHz is a failure,
   independent of SAE.
2. **Enable for one test boot.** Create the following separate file, leaving
   the existing WLBT configuration alone, then reboot rather than unloading
   the active firmware:

   ```sh
   printf '%s\n' 'options exynos9610_wlbt sae_support=1' |
       sudo tee /etc/modprobe.d/90-a51-sae-test.conf
   sudo reboot
   ```

   Verify the same matching module is active and the parameter now reads
   `Y`. Keep `sudo journalctl -kf` open in a separate console.
3. **First SAE join, 2.4 GHz.** Use a fresh profile with WPA3 selected
   explicitly. Replace the placeholders with your actual interface and lab
   SSID; `nmcli --ask` prompts for the password. Do not send passwords or
   raw firmware traces in bug reports.

   ```sh
   iw dev
   nmcli con add type wifi ifname <wlan> con-name a51-sae-test ssid <lab-ssid> \
     connection.autoconnect no wifi-sec.key-mgmt sae wifi-sec.pmf 3
   nmcli --ask con up a51-sae-test
   iw dev <wlan> link
   nmcli -f GENERAL.STATE,IP4.ADDRESS,IP4.GATEWAY device show <wlan>
   ping -c 20 <gateway>
   ```

   Pass: AP confirms negotiated SAE and PMF (not WPA2 fallback), client
   obtains an address and exchanges traffic, and there is no WLBT watchdog,
   firmware reset, or stall. A successful `iw ... link` alone is insufficient.
4. **Failure and recovery.** With a separate non-autoconnect SAE profile,
   try one deliberate wrong password, then disconnect/disable that profile.
   It must fail without an address or authorized traffic, and a correct SAE
   profile must be able to connect afterward without reboot. Repeat a few
   intentional disconnect/connect cycles with the good profile and then a
   WPA2 join. Record timeout/refusal versus watchdog/reset separately.
5. **Variants only after the basic pass.** Repeat on a known-working
   5 GHz channel, on an H2E-only AP if available, and on a transition-mode
   AP with the client explicitly set to SAE. Check cached/uncached reassociation
   and sustained traffic. A transition-mode attachment counts only if the AP
   confirms SAE and PMF. Running these variants is not required for basic
   qualification.

If firmware resets or Wi-Fi stalls, stop testing. On a local console remove
the one test override with
`sudo rm /etc/modprobe.d/90-a51-sae-test.conf` and reboot. If the kernel
itself cannot boot, use the existing recovery/BOOT rollback. Do not unload
and reload the failed WLBT peer or change regulatory settings to make SAE
pass.

Record the kernel release, matching module path, AP band/channel and
security mode, whether PMF and SAE were confirmed by the AP, the result of
each attempt, and relevant redacted kernel journal lines. Host checks do not
demonstrate real firmware frame delivery, SAE success, H2E interoperability,
or PMF behavior on this handset. FT-SAE, MLO, roaming, AP operation, and
the deferred regulatory-domain work are outside this change.
