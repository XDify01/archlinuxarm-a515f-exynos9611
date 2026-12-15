/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <string.h>

#include "a51_chub_ipc.h"

static unsigned char ipc[A51_CHUB_IPC_SIZE];

static void put32(unsigned char *p, unsigned int value)
{
	unsigned int i;

	for (i = 0; i < 4; i++)
		p[i] = value >> (8 * i);
}

static void check_layout(void)
{
	static const unsigned int windows[] = {
		0, 0x1000, 0x1000, 0x29400, 0x29400, 0x30000,
		0x30000, 0x40000, 0x3f000, 0x40000, 0, 0x40000,
	};
	unsigned char boot[1008] = {0}, *map = boot + A51_CHUB_BOOTARGS_OFFSET;
	unsigned int i;

	memcpy(map, "Nanohub OS", sizeof("Nanohub OS"));
	put32(map + 16, A51_CHUB_IPC_VERSION);
	for (i = 0; i < sizeof(windows) / sizeof(windows[0]); i++)
		put32(map + 20 + i * 4, windows[i]);
	assert(a51_chub_validate_layout(boot, sizeof(boot), 163476) == A51_CHUB_OK);
	assert(a51_chub_validate_layout(boot, 0x100 + 75, 163476) == A51_CHUB_BAD_SIZE);
	assert(a51_chub_validate_layout(boot, sizeof(boot), 0x28401) == A51_CHUB_BAD_SIZE);
	assert(a51_chub_validate_layout(boot, sizeof(boot), 0) == A51_CHUB_BAD_SIZE);
	assert(a51_chub_validate_layout(boot, 4097, 163476) == A51_CHUB_BAD_SIZE);
	map[0] = 'x';
	assert(a51_chub_validate_layout(boot, sizeof(boot), 163476) == A51_CHUB_BAD_FORMAT);
	map[0] = 'N';
	map[15] = 1;
	assert(a51_chub_validate_layout(boot, sizeof(boot), 163476) == A51_CHUB_BAD_FORMAT);
	map[15] = 0;
	put32(map + 16, 181025);
	assert(a51_chub_validate_layout(boot, sizeof(boot), 163476) == A51_CHUB_BAD_FORMAT);
	put32(map + 16, A51_CHUB_IPC_VERSION);
	for (i = 0; i < sizeof(windows) / sizeof(windows[0]); i++) {
		put32(map + 20 + i * 4, windows[i] ^ 1);
		assert(a51_chub_validate_layout(boot, sizeof(boot), 163476) == A51_CHUB_BAD_FORMAT);
		put32(map + 20 + i * 4, windows[i]);
	}
}

static void check_packets(void)
{
	unsigned int off = 1, len = 1, slot;
	unsigned char *a2c = ipc + A51_CHUB_DATA_RING_SIZE;

	assert(a51_chub_peek_packet(ipc, sizeof(ipc), A51_CHUB_C2A, &off, &len) == A51_CHUB_EMPTY);
	assert(!off && !len);
	assert(a51_chub_peek_packet(ipc, sizeof(ipc) - 1, A51_CHUB_C2A, &off, &len) == A51_CHUB_BAD_SIZE);
	assert(a51_chub_peek_packet(ipc, sizeof(ipc), 2, &off, &len) == A51_CHUB_BAD_FORMAT);
	put32(ipc, 1);
	put32(ipc + 4, 15);
	slot = A51_CHUB_DATA_CTRL_SIZE + 15 * A51_CHUB_SLOT_SIZE;
	put32(ipc + slot, 769);
	assert(a51_chub_peek_packet(ipc, sizeof(ipc), A51_CHUB_C2A, &off, &len) == A51_CHUB_OK);
	assert(off == slot + 4 && len == 769);
	put32(ipc + slot, 770);
	assert(a51_chub_peek_packet(ipc, sizeof(ipc), A51_CHUB_C2A, &off, &len) == A51_CHUB_BAD_SIZE);
	assert(!off && !len);
	put32(ipc + 4, 16);
	assert(a51_chub_peek_packet(ipc, sizeof(ipc), A51_CHUB_C2A, &off, &len) == A51_CHUB_BAD_FORMAT);
	put32(a2c, 1);
	assert(a51_chub_peek_packet(ipc, sizeof(ipc), A51_CHUB_A2C, &off, &len) == A51_CHUB_OK);
	assert(off == A51_CHUB_DATA_RING_SIZE + A51_CHUB_DATA_CTRL_SIZE + 4 && !len);
	put32(a2c + A51_CHUB_DATA_CTRL_SIZE, 64);
	assert(a51_chub_peek_packet(ipc, sizeof(ipc), A51_CHUB_A2C, &off, &len) == A51_CHUB_OK);
	assert(off == A51_CHUB_DATA_RING_SIZE + A51_CHUB_DATA_CTRL_SIZE + 4 && len == 64);
}

int main(void)
{
	check_layout();
	check_packets();
	return 0;
}
