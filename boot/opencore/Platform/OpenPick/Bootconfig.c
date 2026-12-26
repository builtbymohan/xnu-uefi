/*
 * OpenPick's second look (OpenPick.S calls it, the MMU off, on a small stack in its own 2 MiB): the arguments a bootloader
 * of a phone with boot image header 4 keeps out of the device tree. It puts them behind the RAM disk, where Linux finds
 * them (lib/bootconfig.c, init/main.c):
 *
 *   the RAM disk, the arguments as text, up to 3 zeros, their size, their sum (32 bits each), "#BOOTCONFIG\n"
 */
#include <stdint.h>

static const char magic[] = "#BOOTCONFIG\n";

static uint32_t be32(const uint8_t *p)
{
	return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static uint32_t le32(const uint8_t *p)
{
	return (uint32_t)p[3] << 24 | (uint32_t)p[2] << 16 | (uint32_t)p[1] << 8 | p[0];
}

/* WORD at P, before END: where it stops, or 0 */
static const uint8_t *after(const uint8_t *p, const uint8_t *end, const char *word)
{
	for (; *word; word++, p++) {
		if (p >= end || *p != (uint8_t)*word) {
			return 0;
		}
	}
	return p;
}

/* the value of property NAME of a tree (one or two cells); 0: not there, or the tree is not sound */
static uint64_t number_of(const uint8_t *tree, const uint8_t *end, const char *name)
{
	uint32_t size = (uint32_t)(end - tree), at = be32(tree + 8), strings = be32(tree + 12);

	if (size < 40 || strings >= size) {
		return 0;
	}
	while (at < size - 12) {
		uint32_t token = be32(tree + at);

		at += 4;
		if (token == 1) {                       /* a node: its name */
			while (at < size && tree[at]) {
				at++;
			}
			at = (at + 4) & ~3u;
		} else if (token == 3) {                /* a property: its length, its name, its value */
			uint32_t length = be32(tree + at), of = be32(tree + at + 4);
			const uint8_t *value = tree + at + 8, *stop;

			if (length > size - at - 8 || of >= size - strings) {
				return 0;
			}
			stop = after(tree + strings + of, end, name);
			if (stop && stop < end && *stop == 0 && (length == 4 || length == 8)) {
				return length == 4 ? be32(value) : (uint64_t)be32(value) << 32 | be32(value + 4);
			}
			at += 8 + ((length + 3) & ~3u);
		} else if (token != 2 && token != 4) {
			return 0;
		}
	}
	return 0;
}

/* whether " = VALUE" follows, with or without the spaces and a quote */
static int is(const uint8_t *p, const uint8_t *end, const char *value)
{
	while (p < end && *p == ' ') {
		p++;
	}
	if (p >= end || *p++ != '=') {
		return 0;
	}
	while (p < end && (*p == ' ' || *p == '"')) {
		p++;
	}
	return after(p, end, value) != 0;
}

/* 1: recovery was asked for. IN_TREE: what the tree's own arguments said, which counts where there are no others. */
int recovery_asked(const uint8_t *tree, const uint8_t *tree_end, int in_tree)
{
	uint64_t from = number_of(tree, tree_end, "linux,initrd-start"), to = number_of(tree, tree_end, "linux,initrd-end");
	const uint8_t *start = (const uint8_t *)(uintptr_t)from, *foot = 0, *text, *stop;
	uint32_t size, sum = 0;
	int seen = 0;

	if (from == 0 || to < from + 20 || to - from > 0x20000000) {
		return in_tree;
	}
	for (unsigned i = 0; i < 4 && !foot; i++) {
		const uint8_t *p = (const uint8_t *)(uintptr_t)(to - 12 - i);

		if (after(p, p + 12, magic)) {
			foot = p - 8;
		}
	}
	if (!foot) {
		return in_tree;
	}
	size = le32(foot);
	if (size > (uint64_t)(foot - start)) {
		return 0;
	}
	text = foot - size;
	for (const uint8_t *p = text; p < foot; p++) {
		sum += *p;
	}
	if (sum != le32(foot + 4)) {
		return 0;                               /* (not to be read: Android) */
	}
	for (const uint8_t *p = text; p < foot; p++) {
		if (*p != 'a' || !(stop = after(p, foot, "androidboot."))) {
			continue;
		}
		seen = 1;
		const uint8_t *normal = after(stop, foot, "force_normal_boot"), *mode = after(stop, foot, "mode");
		if ((normal && is(normal, foot, "1")) || (mode && is(mode, foot, "charger"))) {
			return 0;
		}
	}
	return seen || in_tree;
}

/*
 * The key signal for a phone whose recovery has a partition of its own (chenfeng): ABL never marks a normal
 * start and volume up + power goes to that recovery, never to boot, so force_normal_boot tells OpenPick
 * nothing. Instead OpenPick itself reads the keys -- the same SPMI arbiter and PMIC peripherals, read-only,
 * as the loader's picker (arch/arm64/boot/src/picker.c) -- for a short window after ABL starts it: volume up
 * held in that window (pressed once the logo is up, so ABL has already chosen a normal start) means Darwin;
 * volume down means Android at once; neither means Android when the window ends. KEYS is pickerkeys=
 * (core, cnfg, observer, ee, pon, volume-up), composed into the config (OcDualLib, config version 2).
 * The MMU is off: device memory is read and written as it is, with a barrier each way.
 */
static uint32_t key_rd(uint64_t at)
{
	uint32_t value = *(volatile uint32_t *)(uintptr_t)at;

	__asm__ volatile ("dsb sy" ::: "memory");
	return value;
}

static void key_wr(uint64_t at, uint32_t value)
{
	__asm__ volatile ("dsb sy" ::: "memory");
	*(volatile uint32_t *)(uintptr_t)at = value;
}

static uint64_t ticks(void)
{
	uint64_t value;

	__asm__ volatile ("mrs %0, cntvct_el0" : "=r" (value));
	return value;
}

static uint64_t tick_rate(void)
{
	uint64_t value;

	__asm__ volatile ("mrs %0, cntfrq_el0" : "=r" (value));
	return value;
}

/* COUNT (1 to 8) registers from REG on, through CHANNEL: 1 when the arbiter says the transfer was made */
static int key_read(uint64_t channel, uint8_t reg, uint8_t *bytes, unsigned count)
{
	uint64_t from = ticks(), rate = tick_rate();
	uint32_t status, data[2];

	key_wr(channel, 1u << 27 | (uint32_t)reg << 4 | (count - 1));
	do {
		status = key_rd(channel + 0x08);
	} while ((status & 1) == 0 && ticks() - from < rate / 500);
	if ((status & 1) == 0 || (status & 0xe) != 0) {
		return 0;
	}
	data[0] = key_rd(channel + 0x18);
	data[1] = count > 4 ? key_rd(channel + 0x1c) : 0;
	for (unsigned i = 0; i < count; i++) {
		bytes[i] = (uint8_t)(data[i / 4] >> (8 * (i % 4)));
	}
	return 1;
}

struct key_bus {
	uint64_t core, cnfg, observer, ee;
	int v7;
};

/* the channel of the peripheral ID (slave << 8 | peripheral) to read it through; 0 when none is */
static uint64_t key_channel(const struct key_bus *bus, uint64_t id, unsigned channels)
{
	uint64_t found = 0;

	for (unsigned n = 0; n < channels; n++) {
		uint32_t map = key_rd(bus->core + (bus->v7 ? 0x2000 : 0x900) + 4 * n);

		if (map == 0 || ((map >> 8) & 0xfff) != id) {
			continue;
		}
		if (found == 0 || (key_rd(bus->cnfg + (bus->v7 ? 0 : 0x700) + 4 * n) & 7) == bus->ee) {
			found = bus->v7 ? bus->observer + 0x8000 * bus->ee + 0x20 * n
			    : bus->observer + 0x10000 * bus->ee + 0x80 * n;
		}
	}
	return found;
}

/*
 * One-shot Android boot marker in PMK8550 sdam@7100 (slave 0, peripheral 0x71), unused byte 0x7e.
 * Survives cold and warm resets across XBL/ABL. If 0xA5, clears it to 0x00 and returns 1.
 */
#define SDAM_BOOT_ID     0x071u
#define SDAM_BOOT_REG    0x7eu
#define SDAM_BOOT_MAGIC  0xa5u
#define SPMI_V7_CHNLS    0x0c500000ULL

static int sdam_write1(uint64_t ch_wr, uint8_t reg, uint8_t value)
{
	uint64_t from = ticks(), rate = tick_rate();
	uint32_t status;

	key_wr(ch_wr + 0x10, value);
	key_wr(ch_wr + 0x00, (uint32_t)reg << 4);
	do {
		status = key_rd(ch_wr + 0x08);
	} while ((status & 1) == 0 && ticks() - from < rate / 500);
	return (status & 1) != 0 && (status & 0xe) == 0;
}

int android_boot_requested(const uint64_t *keys)
{
	struct key_bus bus = { keys[0], keys[1], keys[2], keys[3], 0 };
	uint32_t version, channels;
	uint8_t val = 0;

	if (bus.core == 0 || bus.cnfg == 0 || bus.observer == 0 || bus.ee >= 8) {
		return 0;
	}
	version = key_rd(bus.core);
	bus.v7 = version >= 0x70000000u && version < 0x80000000u;
	if (!bus.v7) {
		return 0;
	}
	channels = key_rd(bus.core + 4) & 0x7ff;
	if (channels == 0 || channels > 1024) {
		return 0;
	}
	for (unsigned n = 0; n < channels; n++) {
		uint32_t map = key_rd(bus.core + 0x2000 + 4 * n);
		if (map == 0 || ((map >> 8) & 0xfff) != SDAM_BOOT_ID) {
			continue;
		}
		uint64_t ch_rd = bus.observer + 0x8000 * bus.ee + 0x20 * n;
		if (!key_read(ch_rd, SDAM_BOOT_REG, &val, 1)) {
			return 0;
		}
		if (val == SDAM_BOOT_MAGIC) {
			uint64_t ch_wr = SPMI_V7_CHNLS + 0x1000 * n;
			(void)sdam_write1(ch_wr, SDAM_BOOT_REG, 0x00);
			return 1;
		}
		return 0;
	}
	return 0;
}

/* 1: volume up held in the window; 0: volume down or timeout; -1: the keys could not be read. */
int darwin_key_held(const uint64_t *keys)
{
	struct key_bus bus = { keys[0], keys[1], keys[2], keys[3], 0 };
	uint32_t version, channels;
	uint64_t pon, up, rate, until;
	uint8_t is[2] = { 0, 0 }, setup[8], status, down_bit;
	int has_up, held = 0;

	if (bus.core == 0 || bus.cnfg == 0 || bus.observer == 0 || bus.ee >= 8 || keys[4] == 0 || keys[5] == 0) {
		return -1;
	}
	version = key_rd(bus.core);
	channels = key_rd(bus.core + 4) & 0x7ff;
	bus.v7 = version >= 0x70000000u && version < 0x80000000u;
	if (version < 0x50000000u || version >= 0x80000000u || channels == 0 ||
	    channels > (bus.v7 ? 1024u : 512u)) {
		return -1;
	}
	pon = key_channel(&bus, keys[4], channels);
	if (pon == 0 || !key_read(pon, 0x04, is, 2) || is[0] != 0x01) {
		return -1;
	}
	if (is[1] == 0x09) {
		down_bit = 0x40;
	} else if (is[1] == 0x01 || is[1] == 0x04) {
		down_bit = 0x02;
	} else {
		return -1;
	}
	/* volume up is believed only if its pin is an enabled input with a pull-up (picker.c) */
	up = key_channel(&bus, keys[5], channels);
	has_up = up != 0 && key_read(up, 0x04, is, 2) && is[0] == 0x10 && is[1] >= 0x10 && is[1] <= 0x13 &&
	    key_read(up, 0x40, setup, 8) && (setup[0] & 3) == 0 && (setup[2] & 7) < 4 && (setup[6] & 0x80) != 0;
	if (!has_up) {
		return -1;
	}
	rate = tick_rate();
	until = ticks() + rate * 5 / 2;                 /* two and a half seconds to press volume up */
	while (ticks() < until) {
		if (key_read(pon, 0x10, &status, 1) && (status & down_bit)) {
			return 0;                       /* volume down: Android, no waiting */
		}
		if (key_read(up, 0x10, &status, 1) && (status & 1) == 0) {
			if (++held >= 3) {              /* three looks in a row, not a glitch */
				return 1;
			}
		} else {
			held = 0;
		}
		uint64_t wait = ticks() + rate / 50;    /* a look every 20 ms */

		while (ticks() < wait) {
		}
	}
	return 0;
}
