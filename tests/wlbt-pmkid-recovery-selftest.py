#!/usr/bin/env python3
"""Host-test WLBT's DEL_VIF correlation and cfg80211 rejection mapping.

Usage: python3 tests/wlbt-pmkid-recovery-selftest.py /path/to/staged-kernel
"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

src = Path(sys.argv[1]) / "drivers/soc/samsung"


def extract(file, signature):
    source = (src / file).read_text()
    start = source.index(signature)
    return source[start : source.index("\n}\n", start) + 3]

constants = "\n".join(
    line for line in (src / "exynos9610-wlbt.h").read_text().splitlines()
    if line.startswith("#define FAPI_CONNECT_")
) + "\n"


prelude = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

typedef uint8_t u8;
typedef uint16_t u16;
struct wlbt_fapi_hdr {
	u16 receiver_pid;
};
struct exynos_wlbt {
	bool vif_del_pending;
	u16 vif_del_pid;
	int vif_del_result, vif_del_done, hip4_lock;
	void *netdev;
	u8 connect_bssid[6];
};
static u16 get_unaligned_le16(const u8 *p)
{
	return p[0] | (p[1] << 8);
}
#define le16_to_cpu(v) (v)
#define lockdep_assert_held(lock) ((void)(lock))
static void complete(int *c)
{
	++*c;
}

#define WLAN_STATUS_UNSPECIFIED_FAILURE 1
#define GFP_KERNEL 0
#define NL80211_TIMEOUT_AUTH 2
static int outcome;
static void cfg80211_connect_timeout(void *dev, const u8 *bssid,
				     const u8 *req, size_t req_len,
				     int gfp, int timeout)
{
	(void)dev; (void)bssid; (void)req; (void)req_len; (void)gfp;
	outcome = -timeout;
}
static void cfg80211_connect_result(void *dev, const u8 *bssid,
				    const u8 *req, size_t req_len,
				    const u8 *resp, size_t resp_len,
				    u16 status, int gfp)
{
	(void)dev; (void)bssid; (void)req; (void)req_len; (void)resp;
	(void)resp_len; (void)gfp;
	outcome = status;
}
"""

test = r"""
int main(void)
{
	struct exynos_wlbt w = {
		.vif_del_pending = true, .vif_del_pid = 0xc002,
		.vif_del_result = -EINPROGRESS
	};
	struct wlbt_fapi_hdr hdr = {.receiver_pid = 0xc001};
	const u8 deleted[] = {1, 0, 0, 0};
	const u8 other_vif[] = {2, 0, 0, 0};
	const u8 refused[] = {1, 0, 4, 0x80};

	/* Ordinary disconnect's delayed CFM can't complete the new delete. */
	wlbt_vif_del_complete(&w, &hdr, deleted, sizeof(deleted));
	assert(!w.vif_del_done && w.vif_del_result == -EINPROGRESS);
	hdr.receiver_pid = w.vif_del_pid;
	wlbt_vif_del_complete(&w, &hdr, other_vif, sizeof(other_vif));
	assert(!w.vif_del_done && w.vif_del_result == -EINPROGRESS);
	wlbt_vif_del_complete(&w, &hdr, deleted, sizeof(deleted));
	assert(w.vif_del_done == 1 && w.vif_del_result == 0);
	wlbt_vif_del_complete(&w, &hdr, refused, sizeof(refused));
	assert(w.vif_del_done == 1 && w.vif_del_result == 0);

	/* A valid wrong-state confirmation is an error, not deletion. */
	w.vif_del_result = -EINPROGRESS;
	w.vif_del_pid++;
	hdr.receiver_pid++;
	wlbt_vif_del_complete(&w, &hdr, refused, sizeof(refused));
	assert(w.vif_del_done == 2 && w.vif_del_result == 0x8004);

	/* A confirmation arriving after the caller closed the waiter is ignored. */
	w.vif_del_pending = false;
	w.vif_del_result = -EINPROGRESS;
	wlbt_vif_del_complete(&w, &hdr, deleted, sizeof(deleted));
	assert(w.vif_del_done == 2 && w.vif_del_result == -EINPROGRESS);

	wlbt_connect_failure(&w, FAPI_CONNECT_INVALID_PMKID, NULL, 0, NULL, 0);
	assert(outcome == 53);
	wlbt_connect_failure(&w, 0x821e, NULL, 0, NULL, 0);
	assert(outcome == 30);
	wlbt_connect_failure(&w, FAPI_CONNECT_AUTH_NO_ACK, NULL, 0, NULL, 0);
	assert(outcome == -NL80211_TIMEOUT_AUTH);
	wlbt_connect_failure(&w, 0x8001, NULL, 0, NULL, 0);
	assert(outcome == WLAN_STATUS_UNSPECIFIED_FAILURE);
	puts("WLBT PMKID recovery: all assertions passed");
}
"""

with tempfile.TemporaryDirectory() as directory:
    cfile = Path(directory) / "test.c"
    binary = Path(directory) / "test"
    cfile.write_text(
        prelude
        + constants
        + extract("wlbt-hip4.c", "static bool wlbt_vif_del_cfm_matches(")
        + extract("wlbt-hip4.c", "static void wlbt_vif_del_complete(")
        + extract("wlbt-mlme.c", "static void wlbt_connect_failure(")
        + test
    )
    subprocess.run(
        [os.environ.get("HOSTCC", "cc"), "-Wall", "-Wextra", "-Werror",
         "-o", str(binary), str(cfile)], check=True
    )
    subprocess.run([str(binary)], check=True)
