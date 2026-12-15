#!/usr/bin/env python3
"""Host-test the real WLBT RSN association-info PMKID updater.

Invocation: python3 tests/wlbt-sae-pmkid-selftest.py /path/to/patched-kernel
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

path = Path(sys.argv[1]) / "drivers/soc/samsung/wlbt-mlme.c"
source = path.read_text()
def extract(name):
    prefix = "static bool " if name == "wlbt_crypto_allows_akm" else "static int "
    start = source.index(prefix + name + "(")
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
#define WLAN_EID_RSN 48
#define WLAN_PMKID_LEN 16
#define WLAN_AKM_SUITE_SAE 0x000fac08
#define WLAN_AKM_SUITE_PSK 0x000fac02
#define BIT(n) (1u << (n))
struct cfg80211_crypto_settings {
	unsigned int n_akm_suites;
	u32 akm_suites[8];
};
struct exynos_wlbt {
	u8 sae_assoc_ies[512];
	size_t sae_assoc_ies_len;
};
static int called;
static u8 result[560];
static size_t result_len;
static unsigned int get_unaligned_le16(const u8 *p)
{
	return p[0] | (p[1] << 8);
}
static uint32_t get_unaligned_be32(const u8 *p)
{
	return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
	       ((uint32_t)p[2] << 8) | p[3];
}
static void put_unaligned_le16(unsigned int v, u8 *p)
{
	p[0] = v;
	p[1] = v >> 8;
}
static const u8 *cfg80211_find_ie(u8 id, const u8 *p, size_t len)
{
	while (len >= 2 && p[1] + 2u <= len) {
		size_t step = p[1] + 2;
		if (*p == id)
			return p;
		p += step;
		len -= step;
	}
	return NULL;
}
static int wlbt_mlme_add_info_elements(struct exynos_wlbt *w,
				       const u8 *ies, size_t len)
{
	(void)w;
	assert(len <= sizeof(result));
	memcpy(result, ies, len);
	result_len = len;
	called++;
	return 0;
}
"""
test = r"""
int main(void)
{
	const u8 suite[] = {
		1, 0,             /* version */
		0, 15, 172, 4,   /* group CCMP */
		1, 0, 0, 15, 172, 4,
		1, 0, 0, 15, 172, 8,
		192, 0,           /* PMF capable and required */
	};
	const u8 prefix[] = { 127, 1, 0 };
	const u8 suffix[] = { 244, 1, 32 };
	const u8 group_mgmt[] = { 0, 15, 172, 6 };
	u8 pmkid[16];
	size_t at = sizeof(prefix), caps_end = at + 2 + sizeof(suite);
	size_t pmkid_offset, tail_offset, pmkid_count;
	u32 selected;
	struct cfg80211_crypto_settings crypto = {
		.n_akm_suites = 2,
		.akm_suites = { WLAN_AKM_SUITE_PSK, WLAN_AKM_SUITE_SAE },
	};
	struct exynos_wlbt w = { 0 };
	memset(pmkid, 0x28, sizeof(pmkid));

	/* Variant 1: RSNE omits both PMKID count and group-management cipher. */
	memcpy(w.sae_assoc_ies, prefix, sizeof(prefix));
	w.sae_assoc_ies[at] = WLAN_EID_RSN;
	w.sae_assoc_ies[at + 1] = sizeof(suite);
	memcpy(w.sae_assoc_ies + at + 2, suite, sizeof(suite));
	memcpy(w.sae_assoc_ies + caps_end, suffix, sizeof(suffix));
	w.sae_assoc_ies_len = caps_end + sizeof(suffix);
	assert(wlbt_rsn_layout(w.sae_assoc_ies + at, 2 + sizeof(suite),
			       &pmkid_offset, &tail_offset, &pmkid_count) == 0);
	assert(!pmkid_count && pmkid_offset == tail_offset);
	assert(wlbt_rsn_layout_selected(w.sae_assoc_ies + at, 2 + sizeof(suite),
					&selected, &pmkid_offset, &tail_offset,
					&pmkid_count) == 0);
	assert(selected == WLAN_AKM_SUITE_SAE && wlbt_crypto_allows_akm(&crypto, selected));
	crypto.n_akm_suites = 1;
	assert(!wlbt_crypto_allows_akm(&crypto, selected));
	assert(!wlbt_crypto_allows_akm(&crypto, 0));
	w.sae_assoc_ies[at + sizeof(suite) - 1] = 2; /* PSK, not SAE */
	assert(wlbt_rsn_layout(w.sae_assoc_ies + at, 2 + sizeof(suite),
			       &pmkid_offset, &tail_offset, &pmkid_count) == -EINVAL);
	assert(wlbt_rsn_layout_akm(w.sae_assoc_ies + at, sizeof(suite),
				   WLAN_AKM_SUITE_PSK, &pmkid_offset,
				   &tail_offset, &pmkid_count) == 0);
	assert(!pmkid_count);
	w.sae_assoc_ies[at + sizeof(suite) - 1] = 8;
	w.sae_assoc_ies[at + sizeof(suite)] = 0; /* MFPC not set */
	assert(wlbt_rsn_layout(w.sae_assoc_ies + at, 2 + sizeof(suite),
			       &pmkid_offset, &tail_offset, &pmkid_count) == -EINVAL);
	w.sae_assoc_ies[at + sizeof(suite)] = 192;
	assert(wlbt_sae_set_pmkid(&w, pmkid) == 0);
	assert(result_len == w.sae_assoc_ies_len + 18);
	assert(!memcmp(result, prefix, sizeof(prefix)));
	assert(result[at + 1] == sizeof(suite) + 18);
	assert(get_unaligned_le16(result + caps_end) == 1);
	assert(!memcmp(result + caps_end + 2, pmkid, sizeof(pmkid)));
	assert(!memcmp(result + caps_end + 18, suffix, sizeof(suffix)));

	/* Variant 2: replace cached PMKID without losing the PMF suite. */
	w.sae_assoc_ies[at + 1] = sizeof(suite) + 18 + sizeof(group_mgmt);
	put_unaligned_le16(1, w.sae_assoc_ies + caps_end);
	memset(w.sae_assoc_ies + caps_end + 2, 0x55, sizeof(pmkid));
	memcpy(w.sae_assoc_ies + caps_end + 18, group_mgmt, sizeof(group_mgmt));
	memcpy(w.sae_assoc_ies + caps_end + 18 + sizeof(group_mgmt),
	       suffix, sizeof(suffix));
	w.sae_assoc_ies_len = caps_end + 18 + sizeof(group_mgmt) + sizeof(suffix);
	assert(wlbt_rsn_layout(w.sae_assoc_ies + at, w.sae_assoc_ies[at + 1] + 2,
			       &pmkid_offset, &tail_offset, &pmkid_count) == 0);
	assert(pmkid_count == 1 && tail_offset == pmkid_offset + 18);
	assert(wlbt_sae_set_pmkid(&w, pmkid) == 0);
	assert(result_len == w.sae_assoc_ies_len);
	assert(!memcmp(result + caps_end + 2, pmkid, sizeof(pmkid)));
	assert(!memcmp(result + caps_end + 18, group_mgmt, sizeof(group_mgmt)));
	assert(!memcmp(result + caps_end + 18 + sizeof(group_mgmt),
		       suffix, sizeof(suffix)));

	/* Variant 3: zero PMKID count alongside a group-management cipher. */
	w.sae_assoc_ies[at + 1] = sizeof(suite) + 2 + sizeof(group_mgmt);
	put_unaligned_le16(0, w.sae_assoc_ies + caps_end);
	memcpy(w.sae_assoc_ies + caps_end + 2, group_mgmt, sizeof(group_mgmt));
	memcpy(w.sae_assoc_ies + caps_end + 2 + sizeof(group_mgmt),
	       suffix, sizeof(suffix));
	w.sae_assoc_ies_len = caps_end + 2 + sizeof(group_mgmt) + sizeof(suffix);
	assert(wlbt_sae_set_pmkid(&w, pmkid) == 0);
	assert(result_len == w.sae_assoc_ies_len + 16);
	assert(!memcmp(result + caps_end + 18, group_mgmt, sizeof(group_mgmt)));

	/* No update if the supplied IE is incomplete. */
	w.sae_assoc_ies_len = at + 2;
	assert(wlbt_sae_set_pmkid(&w, pmkid) == -EINVAL);
	assert(called == 3);
	puts("WLBT SAE PMKID: all assertions passed");
}
"""
with tempfile.TemporaryDirectory() as path:
    cfile = Path(path) / "test.c"
    binary = Path(path) / "test"
    cfile.write_text(
        prelude + extract("wlbt_rsn_layout_selected")
        + extract("wlbt_rsn_layout_akm") + extract("wlbt_crypto_allows_akm")
        + extract("wlbt_rsn_layout") + extract("wlbt_sae_set_pmkid") + test
    )
    subprocess.run(
        [os.environ.get("HOSTCC", "cc"), "-Wall", "-Wextra", "-Werror", "-o",
         str(binary), str(cfile)], check=True
    )
    subprocess.run([str(binary)], check=True)
