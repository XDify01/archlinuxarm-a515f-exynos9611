#!/usr/bin/env python3
"""Compile the exact Audio12 synchronous FREQ_GET reply predicate."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

here = Path(__file__).resolve().parent
source = (here.parent / "01-a51-audio12-query.patch").read_text()
added = "\n".join(x[1:] for x in source.splitlines()
                  if x.startswith("+") and not x.startswith("+++"))
a = added.index("static int a51_audio12_check_reply")
b = added.index("static void a51_audio12_query", a)
c = added.index("static bool a51_audio12_fresh_queue_reply")
d = added.index("\n}\n", c) + 3
fixture = r"""
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
#define ACPM_PROTOCOL_SEQNUM (0x3fU << 16)
#define A51_AUDIO12_FREQ_GET 1U
#define FIELD_GET(mask, word) (((word) & (mask)) >> __builtin_ctz(mask))
#include "checked.h"
int main(void)
{
    u32 tx[4] = {0x00090008, 0, 1, 0};
    u32 rx[4] = {0x00090008, 1180000, 1, 0};
    assert(!a51_audio12_check_reply(tx, rx));
    rx[0] = 0x00090004;
    assert(a51_audio12_check_reply(tx, rx) == -EPROTO);
    rx[0] = 0x00080008;
    assert(a51_audio12_check_reply(tx, rx) == -EPROTO);
    rx[0] = tx[0];
    rx[2] = 0;
    assert(a51_audio12_check_reply(tx, rx) == -EPROTO);
    rx[2] = 1;
    rx[1] = 0;
    assert(a51_audio12_check_reply(tx, rx) == -ENODATA);
    tx[0] = rx[0] = 8;
    assert(a51_audio12_check_reply(tx, rx) == -EPROTO);
    const u32 previous[4] = {0x00090008, 394000, 1, 0};
    const u32 fresh[4] = {0x00090008, 1180000, 1, 0};
    const u32 other[4] = {0x00080008, 1180000, 1, 0};
    const u32 request = 0x00090008;
    assert(a51_audio12_fresh_queue_reply(request, 0, 1, 0, 15, previous, fresh, fresh));
    assert(a51_audio12_fresh_queue_reply(request, 14, 0, 14, 15, previous, fresh, fresh));
    assert(!a51_audio12_fresh_queue_reply(request, 0, 0, 0, 15, previous, fresh, fresh));
    assert(!a51_audio12_fresh_queue_reply(request, 0, 2, 0, 15, previous, fresh, fresh));
    assert(!a51_audio12_fresh_queue_reply(request, 0, 1, 1, 15, previous, fresh, fresh));
    assert(!a51_audio12_fresh_queue_reply(request, 0, 1, 0, 15, previous, previous, previous));
    assert(!a51_audio12_fresh_queue_reply(request, 0, 1, 0, 15, previous, fresh, previous));
    assert(!a51_audio12_fresh_queue_reply(request, 0, 1, 0, 15, previous, other, other));
    assert(!a51_audio12_fresh_queue_reply(request, 0, 0, 0, 1, previous, fresh, fresh));
    return 0;
}
"""
with tempfile.TemporaryDirectory() as temp:
    p = Path(temp)
    (p / "checked.h").write_text(added[a:b] + added[c:d])
    (p / "fixture.c").write_text(fixture)
    subprocess.run([*shlex.split(os.environ.get("HOSTCC", "cc")),
                    "-std=c11", "-Werror", "-Wall", "-Wextra",
                    p / "fixture.c", "-o", p / "fixture"], check=True)
    subprocess.run([p / "fixture"], check=True)
print("Audio12 exact kernel reply fixtures passed")
