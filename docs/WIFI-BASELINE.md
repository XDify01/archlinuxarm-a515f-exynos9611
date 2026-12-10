# Wi-Fi baseline integration

The overlay on this branch requires the updated Exynos9610 WLBT module. Do not merge or build this branch against the original pinned kernel until the matching kernel source patch series and revision handling are integrated.

Validated on SM-A515F: WPA2 with PMF, chained RX/EAPOL delivery, 2.4/5 GHz discovery, firmware scan completion and cancellation, RSSI and PHY rates, indexed TX retries/failures, and full 38-channel associated scanning (6.444 seconds; 100/100 ICMP replies in the concurrent-traffic test). The associated scan watchdog must be 15 seconds; cancellation confirmation timeout remains unchanged.

The SM5713 MUIC USB type correction and all earlier local kernel changes must be retained. Export the actual hardware-tested kernel delta before updating the builder's source pin or adding a patch application stage. Do not substitute a partial patch series for the tested tree.

Country synchronization is deferred: setting ID returned firmware success but eliminated 5 GHz discovery. Do not add automatic country initialization or regulatory database initramfs integration in this baseline. Country-specific firmware regulatory enforcement is incomplete. WPA3-SAE and explicit cfg80211 BSS reference handling are also deferred.

Keep stock firmware and credentials outside Git. Validate the completed integration with a clean kernel build, rootfs build, and hardware boot/reconnect/scan test before merging.
