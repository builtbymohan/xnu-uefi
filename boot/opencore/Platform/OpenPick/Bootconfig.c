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
