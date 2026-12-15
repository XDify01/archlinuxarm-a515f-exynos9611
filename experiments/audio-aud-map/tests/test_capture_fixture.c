// SPDX-License-Identifier: GPL-2.0-only
/* Mock aligned MMIO for the code in the kernel patch. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>

typedef uint32_t u32;
#define __iomem
#define IS_ALIGNED(n, a) (((n) & ((a) - 1)) == 0)
#define min(a, b) ((a) < (b) ? (a) : (b))

#define SRAM_BYTES 0x15000
static unsigned char memory[SRAM_BYTES];
static size_t reads;

struct acpm_info {
	unsigned char *sram_base;
	size_t sram_size;
	long initdata_base;
};

static u32 readl(const unsigned char *ptr)
{
	assert(ptr >= memory && ptr <= memory + sizeof(memory) - 4);
	assert(((ptr - memory) & 3) == 0);
	reads++;
	return (u32)ptr[0] | ((u32)ptr[1] << 8) | ((u32)ptr[2] << 16) |
	       ((u32)ptr[3] << 24);
}

#include "capture-under-test.h"

static void word(u32 offset, u32 val)
{
	for (unsigned int i = 0; i < 4; i++)
		memory[offset + i] = (val >> (i * 8)) & 0xff;
}

enum { TABLE = 0x6f10, PLUGIN = 0x1000, NAME = 0x5d01,
       FV = PLUGIN + A51_AUD_FVMAP_OFFSET, HDR = FV + (8 * 24), ROW = 0x340 };

static void valid_fixture(void)
{
	memset(memory, 0, sizeof(memory));
	word(A51_AUD_INITDATA, TABLE);
	word(A51_AUD_INITDATA + 4, 2);
	word(TABLE, A51_AUD_PLUGIN_ID);
	word(TABLE + 4, PLUGIN | 1);
	word(TABLE + 32, 1);
	word(TABLE + 36, 0x8000);
	word(TABLE + 40, 1);
	word(TABLE + 44, NAME);
	memcpy(memory + NAME, "acpm_DVFS.bin", sizeof("acpm_DVFS.bin"));
	word(HDR, (2 << 8) | 7);
	word(HDR + 8, 1);
	word(HDR + 20, ROW | (0x420 << 16));
	word(FV + ROW, 1180000);
	word(FV + ROW + 4, 937500);
	word(FV + ROW + 8, 394000);
	word(FV + ROW + 12, 650000);
}

static void expect(struct acpm_info *acpm, int expected)
{
	struct a51_aud_opps out = {};
	unsigned char before[SRAM_BYTES];

	memcpy(before, memory, sizeof(before));
	reads = 0;
	assert(a51_aud_capture(acpm, &out) == expected);
	assert(reads <= 135);
	assert(!memcmp(before, memory, sizeof(before)));
	if (expected == 0) {
		assert(out.level_count == 2);
		assert(out.raw_type == 7 && out.raw_init_level == 1);
		assert(out.rows[0][0] == 1180000 && out.rows[0][1] == 937500);
		assert(out.rows[1][0] == 394000 && out.rows[1][1] == 650000);
	}
}

int main(void)
{
	struct acpm_info acpm = { memory, SRAM_BYTES, A51_AUD_INITDATA };

	valid_fixture();
	expect(&acpm, 0);
	acpm.sram_size--;
	expect(&acpm, -EOPNOTSUPP);
	acpm.sram_size++;
	valid_fixture();
	word(TABLE + 32, 0);
	expect(&acpm, -ENODATA);
	valid_fixture();
	word(TABLE + 40, 0);
	expect(&acpm, -ENODATA);
	valid_fixture();
	word(A51_AUD_INITDATA, 0xfffffffc);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(A51_AUD_INITDATA, TABLE + 2);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(A51_AUD_INITDATA + 4, 0xffffffff);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(TABLE + A51_AUD_PLUGIN_STRIDE, A51_AUD_PLUGIN_ID);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(TABLE + 4, 0xfffffffd);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(TABLE + 36, 0xffffffff);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(TABLE + 44, SRAM_BYTES - 1);
	memory[SRAM_BYTES - 1] = 'X';
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(HDR, 7);
	expect(&acpm, -ENOENT);
	valid_fixture();
	word(HDR, (33 << 8) | 7);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(HDR + 20, 0xffe0);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(HDR + 20, 0x80);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(HDR + 20, 0x1ffc);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(FV + ROW + 8, 1180000);
	expect(&acpm, -EBADMSG);
	valid_fixture();
	word(FV + ROW + 12, 0);
	expect(&acpm, -EBADMSG);
	puts("AUD fixture: 17 scenarios passed");
	return 0;
}
