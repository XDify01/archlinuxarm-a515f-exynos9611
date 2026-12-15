#!/usr/bin/env python3
"""Compile and run the exact clock/guard/selector decoder from the kernel patch."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

here = Path(__file__).resolve().parent
patch = (here.parent / "01-a51-audio-live-readout.patch").read_text()
added = "\n".join(line[1:] for line in patch.splitlines()
                  if line.startswith("+") and not line.startswith("+++"))
start = added.index("#define A51_AUDIO_CMU")
stop = added.index("static int a51_read_audio_guard", start)
fixture = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <errno.h>

typedef uint8_t u8;
typedef uint32_t u32;
typedef int32_t s32;
typedef uint64_t u64;
typedef int64_t s64;
#define BIT(n) (1U << (n))
#define GENMASK(h, l) (((~0U) >> (31 - (h))) & (~0U << (l)))
#define FIELD_GET(mask, word) (((word) & (mask)) >> __builtin_ctz(mask))
#define U32_MAX UINT32_MAX
#define div64_u64(n, d) ((n) / (d))
#include "decoder.h"

int main(void)
{
    struct a51_audio_guard guard = {0x0003000f, 1, 0x10010000, 0};
    struct a51_audio_clock clock = {0xa02d0110, 0x5eff, 0x17, 2, 0, 0x10};
    struct a51_audio_rates rate = {};

    assert(a51_guard_ok(&guard));
    guard.request = 0;
    assert(a51_guard_ok(&guard));
    guard.request = 2;
    assert(!a51_guard_ok(&guard));
    guard.request = 0;
    guard.domain = 0x0003000e;
    assert(!a51_guard_ok(&guard));
    guard.domain = 0x0003000f;
    guard.status = 0x10010001;
    assert(!a51_guard_ok(&guard));
    guard.status = 0x10010000;
    guard.option = 0x8000;
    assert(!a51_guard_ok(&guard));

    assert(a51_clock_decode(&clock, &rate) == 0);
    assert(rate.pll_out_hz == 1179648040 && rate.audif_config_hz == 49152001);
    assert(rate.bus_config_hz == 393216013);
    assert(!strcmp(rate.bus_parent, "aud-pll-divider"));
    clock.bus_mux = 1;
    assert(a51_clock_decode(&clock, &rate) == 0 && rate.bus_config_hz == 0);
    assert(!strcmp(rate.bus_parent, "top-aud-reference-not-read"));
    clock.ref_user = 0;
    assert(a51_clock_decode(&clock, &rate) == 0 && rate.bus_config_hz == 26000000);
    clock.pll_k = 0x8000;
    assert(a51_clock_decode(&clock, &rate) == 0 && rate.pll_out_hz == 1157000000);
    clock.pll = 0;
    assert(a51_clock_decode(&clock, &rate) == 0 && rate.pll_out_hz == 26000000);
    clock.pll = 0x802d0110;
    assert(a51_clock_decode(&clock, &rate) == -ENODATA);
    clock.pll = 0xa02d0010;
    assert(a51_clock_decode(&clock, &rate) == -ENODATA);
    clock.pll = 0xa02d0110;
    clock.bus_div |= BIT(16);
    assert(a51_clock_decode(&clock, &rate) == -EAGAIN);
    clock.bus_div = 0;
    clock.ref_user = BIT(7);
    assert(a51_clock_decode(&clock, &rate) == -EAGAIN);
    clock.ref_user = U32_MAX;
    assert(a51_clock_decode(&clock, &rate) == -ENODATA);
    memset(&clock, 0, sizeof(clock));
    assert(a51_clock_decode(&clock, &rate) == -ENODATA);

    assert(a51_buck4_selector_uv(0) == 300000);
    assert(a51_buck4_selector_uv(0x54) == 825000);
    assert(a51_buck4_selector_uv(0xff) == 1893750);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as directory:
    temp = Path(directory)
    (temp / "decoder.h").write_text(added[start:stop])
    (temp / "test.c").write_text(fixture)
    binary = temp / "test"
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    subprocess.run([*cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    temp / "test.c", "-o", binary], check=True)
    subprocess.run([binary], check=True)
print("Audio11 decoder fixtures passed")
