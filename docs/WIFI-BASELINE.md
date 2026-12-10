# Wi-Fi baseline integration

The tracked kernel patch is the byte-preserved cumulative export from upstream `1596c048709041133a33b06499ea42a7cce462d8`. It includes the earlier platform patches, SM5713 MUIC USB type correction, station statistics, scan lifecycle, and 15-second scan watchdog. The overlay enables chained RX extraction, station MIB/counters, and full associated scans. The builder checks kernel input checksums before boot/rootfs packaging.

Hardware validation of the original module: WPA2 with PMF, 2.4/5 GHz discovery, scan completion and cancellation, RSSI/PHY rates, TX retries/failures, full 38-channel associated scan (6.444 seconds; 100/100 ICMP replies). The integrated image still requires a real build and hardware boot test.

Country synchronization remains incomplete: setting ID eliminated 5 GHz discovery despite firmware success. No automatic country initialization or regulatory database initramfs integration is added. WPA3-SAE and explicit cfg80211 BSS reference handling remain deferred. This is a development baseline, not a general distribution release.
