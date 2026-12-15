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

## Follow-up: collect a clean four-way handshake result

The first device run on a 5200 MHz transition AP demonstrated successful
association on some SAE attempts, followed by a four-way handshake timeout.
Receipt of one EAPOL frame by the driver is not evidence that the supplicant
accepted it or that the peer heard a reply. A secrets prompt after that
timeout does not establish a wrong passphrase.

This follow-up delivers the actual association Request and Response IEs from
firmware to cfg80211 when available, so wpa_supplicant sees the RSNE and PMKID
the peer used. A cached SAE attempt can still legitimately use an open-system
authentication frame, but must select the SAE AKM, require PMF, and supply a
valid PMKID list. It is not a WPA2 downgrade. A fresh SAE attempt remains
external authentication. The firmware's 4-way EAPOL transport and key-install
dialect are unchanged; the host-built code does not prove a completed WPA3
handshake on the handset. FT-SAE is not implemented, even when a UI lists it
alongside SAE.

1. Keep an existing WPA2 profile, use the previous working AP and local
   console or USB Ethernet, and check baseline WPA2 before opting in. Enable
   SAE only for the intended test boot and keep test profiles from
   autoconnecting. Reboot for a fresh supplicant cache; don't unload WLBT.
2. Enable only the redacted metadata trace after the boot:

   ~~~sh
   echo Y | sudo tee /sys/module/exynos9610_wlbt/parameters/eapol_trace
   sudo journalctl -kf | grep --line-buffered 'EAPOL '
   ~~~

   Try one explicit SAE/PMF-required profile. On the existing mixed-mode AP,
   verify SAE with the AP if possible; association alone is not a pass.
3. A pass includes a completed four-way handshake (not just association),
   DHCP, gateway ping, and no firmware reset or subsequent scan timeout.
   If it stalls, the trace shows whether the driver saw EAPOL RX
   (length/type/descriptor/key-info and matched address flags), whether
   the supplicant sent a reply (TX handoff), and the firmware's acceptance
   or final transmission status for that tag. It also reports the lengths
   of association IEs and the SETKEYS status without disclosing key data.
   These are distinct observations; a queued TX is not an air ACK.
4. Turn tracing off after one comparison run:

   ~~~sh
   echo N | sudo tee /sys/module/exynos9610_wlbt/parameters/eapol_trace
   ~~~

Share just the new 'EAPOL ' metadata lines and any host status/timeout, not
credentials, MACs, RSNE/PMKID bytes or general firmware hex dumps. If the
first test works, repeat an immediate same-profile disconnect and reconnect
to check PMKSA caching; also recheck the baseline WPA2 profile and scanning.

### Recovery after a rejected cached association

A successful fresh SAE handshake and a reconnect with the explicit SAE
profile were observed on the same 5 GHz transition AP. An independent WPA2
hotspot also connected. Keep both as regression checks. The original mixed
profile could select either AKM and later hit firmware result 0x8235 (IEEE
association status 53, Invalid PMKID). An Open System authentication request
by itself does not establish which AKM was selected.

On status 53 the driver now retires the failed station VIF and waits for the
matching firmware confirmation before it allows another attempt. It still
reports the original status 53 to userspace. The supplicant owns the PMKSA
cache and the decision to retry fresh authentication using the profile's
security policy. The driver neither flushes every cache entry nor forces
WPA2. If firmware does not confirm VIF deletion, the driver reports that
failure and blocks further Wi-Fi operations rather than using unknown
firmware state. Keep local console or USB Ethernet access for recovery.

For the next comparison, boot with the matching build, leave the original
mixed profile unchanged, and try it on the same transition AP. If it gets
status 53 again, check that the kernel reports that the VIF was retired,
that ordinary scanning responds, and that the next connection attempt
completes a four-way handshake and passes DHCP/ping without restarting the
supplicant or rebooting. Then verify explicit SAE with required PMF on the
same AP and WPA2-only on the separate hotspot. A missing deletion
confirmation or a second association refusal is not a pass. No need to
manipulate the AP's cache or reproduce a failure if all normal attempts work.

### If status 53 repeats after confirmed VIF retirement

The mixed profile can advertise both PSK and SAE choices. The status 53
journal and the later password prompt do not identify the chosen AKM or
show that a PMKID was in the request. They also do not prove a bad
passphrase. Confirmed VIF retirement rules out reuse of the same live
firmware VIF but does not by itself explain the AP's rejection.

If the supplicant retries the exact rejected BSSID, SSID, and supported
single selected AKM, the driver now follows the vendor's split: CONNECT
gets the unmodified RSNE and RSNXE; ADD_INFO_ELEMENTS gets only the
association interworking, extension, and vendor elements. It does not
rewrite the PMKID list, choose another AKM, lower PMF, or flush a cache.
The selected AKM must come from the supplied association RSNE and be
allowed by the request's nl80211 AKM list, which can include other
allowed suites. The driver does not initiate retries. A successful same-target association
clears this retry state; unconfirmed retirement still blocks Wi-Fi reuse.

Use the existing mixed profile on the same transition AP, with the optional
EAPOL metadata trace above enabled for one comparison. If the first
attempt rejects, look for both a VIF retirement and a subsequent
'EAPOL join' line with 'normalized=1'. Record the 'EAPOL assoc' line on
failure and retry: 'input_pmkids' is counted from the supplied RSNE,
'assoc_pmkids' from the actual firmware association request when available,
and '-1' means unknown, not zero. Neither line contains PMKID bytes. A pass
requires a completed four-way handshake, DHCP, and gateway traffic. Also
recheck the known-good explicit SAE/PMF and WPA2-only profiles. If the
mixed attempt still fails, send only those redacted metadata lines and
the rejection status. No AP cache manipulation is needed.
