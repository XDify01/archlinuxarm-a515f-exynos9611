#!/usr/bin/env python3
"""Test the WLBT association request/response IE extractor from staged source."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / "drivers/soc/samsung/wlbt-hip4.c").read_text()
start = source.index("static size_t wlbt_assoc_ie_offset(")
extract = source[start : source.index("\n}\n", start) + 3]
prelude = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
#define WLBT_ASSOC_IE_MAX 1024
struct ieee80211_mgmt {
	uint16_t frame_control;
	uint16_t duration;
	u8 da[6], sa[6], bssid[6];
	uint16_t seq;
	union {
		struct { u8 fixed[4], variable[0]; } assoc_req;
		struct { u8 fixed[10], variable[0]; } reassoc_req;
		struct { u8 fixed[6], variable[0]; } assoc_resp;
		struct { u8 fixed[6], variable[0]; } reassoc_resp;
	} u;
} __attribute__((packed));

static bool ether_addr_equal(const u8 *a, const u8 *b)
{
	return memcmp(a, b, 6) == 0;
}
static bool ieee80211_is_assoc_req(uint16_t fc)
{
	return (fc & 0xfc) == 0x00;
}
static bool ieee80211_is_assoc_resp(uint16_t fc)
{
	return (fc & 0xfc) == 0x10;
}
static bool ieee80211_is_reassoc_req(uint16_t fc)
{
	return (fc & 0xfc) == 0x20;
}
static bool ieee80211_is_reassoc_resp(uint16_t fc)
{
	return (fc & 0xfc) == 0x30;
}
"""
test = r"""
int main(void)
{
	const u8 ap[6] = {0x02, 1, 2, 3, 4, 5};
	const u8 sta[6] = {0x02, 6, 7, 8, 9, 0};
	const u8 assoc_ies[] = { 0, 3, 'l', 'a', 'b', 1, 1, 0x82 };
	const u8 timeout_ie[] = { 56, 5, 3, 10, 0, 0, 0 };
	u8 frame[64] = {0};
	struct ieee80211_mgmt *mgmt = (void *)frame;
	size_t off = offsetof(struct ieee80211_mgmt, u.assoc_req.variable);

	memcpy(mgmt->da, ap, sizeof(ap));
	memcpy(mgmt->sa, sta, sizeof(sta));
	memcpy(mgmt->bssid, ap, sizeof(ap));
	memcpy(frame + off, assoc_ies, sizeof(assoc_ies));
	assert(wlbt_assoc_ie_offset(frame, off + sizeof(assoc_ies), false, ap, sta) == off);
	assert(wlbt_assoc_ie_offset(frame, off + sizeof(assoc_ies), true, ap, sta) == 0);
	assert(wlbt_assoc_ie_offset(frame, off + sizeof(assoc_ies) - 1, false, ap, sta) == 0);
	mgmt->frame_control = 0x20;
	off = offsetof(struct ieee80211_mgmt, u.reassoc_req.variable);
	memcpy(frame + off, assoc_ies, sizeof(assoc_ies));
	assert(wlbt_assoc_ie_offset(frame, off + sizeof(assoc_ies), false, ap, sta) == off);

	memcpy(mgmt->da, sta, sizeof(sta));
	memcpy(mgmt->sa, ap, sizeof(ap));
	mgmt->frame_control = 0x10;
	off = offsetof(struct ieee80211_mgmt, u.assoc_resp.variable);
	memcpy(frame + off, timeout_ie, sizeof(timeout_ie));
	assert(wlbt_assoc_ie_offset(frame, off + sizeof(timeout_ie), true, ap, sta) == off);
	mgmt->frame_control = 0x30;
	assert(wlbt_assoc_ie_offset(frame, off + sizeof(timeout_ie), true, ap, sta) == off);
	mgmt->bssid[5]++;
	assert(wlbt_assoc_ie_offset(frame, off + sizeof(timeout_ie), true, ap, sta) == 0);
	puts("WLBT SAE association IE extraction: all assertions passed");
}
"""
with tempfile.TemporaryDirectory() as directory:
    cfile = Path(directory) / "test.c"
    binary = Path(directory) / "test"
    cfile.write_text(prelude + extract + test)
    subprocess.run(
        [os.environ.get("HOSTCC", "cc"), "-Wall", "-Wextra", "-Werror",
         "-o", str(binary), str(cfile)], check=True
    )
    subprocess.run([str(binary)], check=True)
