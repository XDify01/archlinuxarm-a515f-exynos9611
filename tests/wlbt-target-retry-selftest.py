#!/usr/bin/env python3
"""Test target identity and vendor association-only element selection."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / "drivers/soc/samsung/wlbt-mlme.c").read_text()


def extract(signature):
    start = source.index(signature)
    return source[start : source.index("\n}\n", start) + 3]


prelude = r"""
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint32_t u32;

#define WLAN_EID_INTERWORKING 107
#define WLAN_EID_EXTENSION 255
#define WLAN_EID_VENDOR_SPECIFIC 221
#define ARRAY_SIZE(arr) (sizeof(arr) / sizeof(*(arr)))
#define lockdep_assert_held(lock) ((void)(lock))
struct element {
	u8 id, datalen, data[];
};
#define for_each_element(_elem, _start, _datalen)			\
	for (_elem = (const struct element *)(_start);			\
	     (const u8 *)(_start) + (_datalen) - (const u8 *)_elem >= 2 &&\
	     (const u8 *)(_start) + (_datalen) - (const u8 *)_elem >=	\
	     2 + _elem->datalen;					\
	     _elem = (const struct element *)(_elem->data + _elem->datalen))
#define for_each_element_completed(_elem, _start, _datalen)		\
	((const u8 *)_elem == (const u8 *)(_start) + (_datalen))
struct exynos_wlbt {
	int sae_mutex;
	u32 connect_akm, rejected_akm;
	u8 connect_bssid[6], rejected_bssid[6];
	size_t connect_ssid_len, rejected_ssid_len;
	u8 connect_ssid[32], rejected_ssid[32];
};
static bool ether_addr_equal(const u8 *a, const u8 *b)
{
	return memcmp(a, b, 6) == 0;
}
static void ether_addr_copy(u8 *dst, const u8 *src)
{
	memcpy(dst, src, 6);
}
typedef uint16_t u16;
#define IEEE80211_MAX_SSID_LEN 32
#define ETH_ALEN 6
#define WLAN_EID_SSID 0
#define WLAN_EID_RSN 48
#define WLAN_EID_RSNX 244
#define NL80211_AUTHTYPE_OPEN_SYSTEM 0
#define NL80211_AUTHTYPE_NETWORK_EAP 3
#define NL80211_AUTHTYPE_SAE 4
#define FAPI_MLME_CONNECT_REQ 0x200b
#define FAPI_SENDER_PID 0xc001
#define cpu_to_le16(v) (v)
struct wlbt_fapi_hdr {
	u16 id, receiver_pid, sender_pid;
	uint32_t fw_reference;
} __attribute__((packed));
struct cfg80211_connect_params {
	const u8 *ssid, *ie;
	size_t ssid_len, ie_len;
	unsigned int auth_type;
};
static bool sec_ie_only;
static void put_unaligned_le16(u16 val, u8 *p)
{
	p[0] = val;
	p[1] = val >> 8;
}
static const u8 *cfg80211_find_ie(u8 id, const u8 *p, size_t n)
{
	const struct element *elem;

	for_each_element(elem, p, n)
		if (elem->id == id)
			return (const u8 *)elem;
	return NULL;
}
static u8 wire[512], wire_auth;
static size_t wire_len;
static int wlbt_hip4_send(struct exynos_wlbt *w, bool control,
			  const void *sig, size_t sig_len,
			  const void *data, size_t data_len)
{
	const u8 *bytes = sig;

	(void)w;
	assert(control && sig_len >= sizeof(struct wlbt_fapi_hdr) + 10);
	assert(data_len <= sizeof(wire));
	wire_auth = bytes[sizeof(struct wlbt_fapi_hdr) + 8];
	wire_len = data_len;
	memcpy(wire, data, data_len);
	return 0;
}
static u8 sent[512];
static size_t sent_len;
static int wlbt_mlme_add_info_elements(struct exynos_wlbt *w, const u8 *p, size_t n)
{
	(void)w;
	assert(n <= sizeof(sent));
	memcpy(sent, p, n);
	sent_len = n;
	return 0;
}
"""
test = r"""
int main(void)
{
	struct exynos_wlbt w = {
		.connect_akm = 0x000fac08, .connect_ssid_len = 3,
		.connect_ssid = {'l', 'a', 'b'},
		.connect_bssid = {2, 1, 2, 3, 4, 5},
	};
	const u8 other_ap[] = {2, 1, 2, 3, 4, 6};
	const u8 ies[] = {
		221, 4, 0, 1, 2, 3, /* vendor */
		48, 2, 1, 0,        /* RSNE belongs in CONNECT_REQ */
		244, 1, 32,         /* RSNXE belongs in CONNECT_REQ */
		255, 1, 4,          /* extension */
		107, 1, 5,          /* interworking */
		127, 1, 6,          /* not among the vendor add-info elements */
		221, 4, 7, 8, 9, 10,
	};
	const u8 extra[] = {
		107, 1, 5, 255, 1, 4, 221, 4, 0, 1, 2, 3, 221, 4, 7, 8, 9, 10,
	};

	const u8 expected[] = {0, 3, 'l', 'a', 'b', 48, 2, 1, 0, 244, 1, 32};
	const struct cfg80211_connect_params params = {
		.ssid = w.connect_ssid, .ssid_len = 3,
		.ie = ies, .ie_len = sizeof(ies),
		.auth_type = NL80211_AUTHTYPE_OPEN_SYSTEM,
	};

	assert(!wlbt_pmkid_retry_matches(&w, w.connect_bssid, w.connect_ssid, 3, w.connect_akm));
	wlbt_note_rejected_pmkid(&w);
	assert(wlbt_pmkid_retry_matches(&w, w.connect_bssid, w.connect_ssid, 3, w.connect_akm));
	assert(!wlbt_pmkid_retry_matches(&w, other_ap, w.connect_ssid, 3, w.connect_akm));
	assert(!wlbt_pmkid_retry_matches(&w, w.connect_bssid, w.connect_ssid, 2, w.connect_akm));
	assert(!wlbt_pmkid_retry_matches(&w, w.connect_bssid, (const u8 *)"new", 3, w.connect_akm));
	assert(!wlbt_pmkid_retry_matches(&w, w.connect_bssid, w.connect_ssid, 3, 0x000fac02));
	wlbt_note_rejected_pmkid(&w);
	assert(wlbt_pmkid_retry_matches(&w, w.connect_bssid, w.connect_ssid, 3, w.connect_akm));
	assert(wlbt_mlme_add_retry_info(&w, ies, sizeof(ies)) == 0);
	assert(sent_len == sizeof(extra) && !memcmp(sent, extra, sizeof(extra)));
	assert(wlbt_mlme_add_retry_info(&w, ies, sizeof(ies) - 1) == -EINVAL);
	assert(wlbt_mlme_connect(&w, &params, w.connect_bssid, 5200, true) == 0);
	assert(wire_len == sizeof(expected) && !memcmp(wire, expected, sizeof(expected)));
	assert(wire_auth == NL80211_AUTHTYPE_OPEN_SYSTEM);
	assert(wlbt_mlme_connect(&w, &params, w.connect_bssid, 5200, false) == 0);
	assert(wire_len == 5 + sizeof(ies) && !memcmp(wire + 5, ies, sizeof(ies)));
	puts("WLBT targeted retry: all assertions passed");
}
"""
with tempfile.TemporaryDirectory() as directory:
    cfile = Path(directory) / "test.c"
    binary = Path(directory) / "test"
    cfile.write_text(
        prelude
        + extract("static int wlbt_mlme_add_retry_info(")
        + extract("static bool wlbt_pmkid_retry_matches(")
        + extract("static void wlbt_note_rejected_pmkid(")
        + extract("static int wlbt_mlme_connect(")
        + test
    )
    subprocess.run(
        [os.environ.get("HOSTCC", "cc"), "-Wall", "-Wextra", "-Werror", "-Wno-sign-compare",
         "-o", str(binary), str(cfile)], check=True
    )
    subprocess.run([str(binary)], check=True)
