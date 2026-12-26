/*
 * OpenDuet: a UEFI of OpenCore's own for Snapdragon and MediaTek phones, in place of a per-phone Mu-Silicium.
 *
 * A phone's ABL, or its LK (MediaTek's, and Snapdragons' from before ABL), starts it as it starts Linux (`fastboot boot`), with the device tree it gives every Linux kernel: the
 * phone's memory and its reserved regions are in that tree, on every one, so nothing here is per phone. What it
 * does, in order:
 *
 *   1. reads the tree: the RAM, the reserved regions, the UART (QEMU), how PSCI is called;
 *   2. maps the RAM that is free 1:1, cached, and nothing that is reserved (a cached mapping of a protected region
 *      faults on a Qualcomm phone the moment the CPU reads ahead into it); the screen uncached; the turns the MMU on;
 *   3. copies the payload OpenCore put behind it (the XNUP container: loader, kernel, RAM disk, boot arguments), or
 *      gave LK as the RAM disk, to where the loader looks for it;
 *   4. builds the UEFI the loader needs -- the memory map, page and pool allocation, the screen (GOP, the framebuffer
 *      the phone's own bootloader left lit), a timer, text out, reset through PSCI -- and nothing else;
 *   5. loads the loader (a PE32+ program: Darwin's loader.efi) and starts it, as any UEFI would.
 *
 * The screen has two words in the middle and a thin line at the bottom (Splash.h), which fills in eight steps and goes once the
 * loader runs: so a phone with no serial port shows how far it came. Nothing else is there unless it stops: then the line is
 * red, as far as it came, and the step and the reason are written above it.
 */
#include "Efi.h"

/* --- what OpenCore writes into the image (OpenDuet.S, 0x40) --------------------------------------------------- */
struct duet_config {
	char magic[4];                  /* "ODCF" */
	uint32_t version;
	uint64_t payload_offset;        /* where the payload starts in the image as ABL put it; 0: none */
	uint64_t payload_base;          /* where the loader looks for it (Darwin: PAYLOAD_BASE) */
	uint64_t payload_max;           /* the room kept for it there */
	uint64_t fb_base;               /* the framebuffer the phone's bootloader left lit; 0: no screen */
	uint32_t fb_width, fb_height, fb_stride, fb_bpp;        /* pixels, pixels, pixels a line, bits a pixel */
	uint64_t uart_base;             /* a PL011's registers; 0: the tree's, if it has one */
	uint32_t flags, pad;            /* DUET_IN_RAMDISK */
	uint64_t epoch;                 /* seconds since 1970 when OpenCore packed the image; 0: no clock */
	uint64_t layers[4];             /* MediaTek's display units that know which picture is on the screen (OVL); 0: none */
};
#define DUET_IN_RAMDISK 1               /* the payload is the boot image's RAM disk (an LK phone): the tree says where it is */
extern struct duet_config duet_config;

extern uint8_t _head[], _image_end[];
void duet_mmu_on(uint64_t table, uint64_t tcr, uint64_t mair);
uint64_t duet_smc(uint64_t fn, uint64_t a, uint64_t b, uint64_t c);
uint64_t duet_hvc(uint64_t fn, uint64_t a, uint64_t b, uint64_t c);
efi_status duet_call_image(efi_handle image, efi_system_table *st, uint64_t entry);
int duet_probe(uint64_t address, uint32_t *value);
void duet_call(uint64_t fn, uint64_t a, uint64_t b, uint64_t c, uint64_t out[4], int hvc);
void duet_main(const uint8_t *dtb, uint8_t *base);
void duet_fault(uint64_t vector, uint64_t esr, uint64_t elr, uint64_t far);

#define PAGE            4096ULL
#define MiB             (1ULL << 20)
#define CACHE_LINE      (4ULL << ((READ_SYSREG(CTR_EL0) >> 16) & 15))   /* the smallest data cache line there is */
#define GiB             (1ULL << 30)
#define READ_SYSREG(r)  ({ uint64_t v; __asm__ volatile ("mrs %0, " #r : "=r"(v)); v; })

/* --- memory, strings: no libc here, and until the MMU is on every access must be aligned --------------------- */
void *memset(void *to, int value, size_t n)
{
	uint8_t *t = to;

	if (((uintptr_t)t & 7) == 0 && value == 0) {
		for (; n >= 8; n -= 8, t += 8) {
			*(volatile uint64_t *)t = 0;
		}
	}
	while (n--) {
		*(volatile uint8_t *)t++ = (uint8_t)value;
	}
	return to;
}

void *memmove(void *to, const void *from, size_t n)
{
	uint8_t *t = to;
	const uint8_t *f = from;

	if (t == f || n == 0) {
		return to;
	}
	if (t < f || t >= f + n) {
		if ((((uintptr_t)t | (uintptr_t)f) & 7) == 0) {
			for (; n >= 8; n -= 8, t += 8, f += 8) {
				*(volatile uint64_t *)t = *(const volatile uint64_t *)f;
			}
		}
		while (n--) {
			*(volatile uint8_t *)t++ = *f++;
		}
	} else {
		t += n;
		f += n;
		while (n--) {
			*(volatile uint8_t *)--t = *--f;
		}
	}
	return to;
}

void *memcpy(void *to, const void *from, size_t n)
{
	return memmove(to, from, n);
}

static int bytes_same(const void *a, const void *b, size_t n)
{
	const uint8_t *x = a, *y = b;

	while (n--) {
		if (*x++ != *y++) {
			return 0;
		}
	}
	return 1;
}

static size_t cstrlen(const char *s)
{
	size_t n = 0;

	while (s[n]) {
		n++;
	}
	return n;
}

static int starts(const char *s, const char *prefix)
{
	return bytes_same(s, prefix, cstrlen(prefix));
}

/* --- what the bootloader left on, from its device tree (Swift/Board.swift) --------------------------------------- */
enum {
	BOARD_SCREEN, BOARD_WIDTH, BOARD_HEIGHT, BOARD_STRIDE, BOARD_SCREEN_SIZE, BOARD_MTK_WATCHDOG, BOARD_PS_HOLD,
	BOARD_SERIAL_8250, BOARD_SERIAL_PL011, BOARD_COUNT
};
#define BOARD_LEVELS    (16 * 8)
#define TREE_MOST       (16u << 20)
void duet_board(const uint8_t *tree, uint64_t size, uint64_t *found, uint64_t *memory);
static uint64_t board[BOARD_COUNT];

/* --- the serial port: a PL011 (QEMU's), or a 16550 that earlycon= named (MediaTek's) ------------------------------ */
static volatile uint32_t *uart;
static int uart_8250;

/* All that is said here is kept as well: the loader gives it to the computer (adb shell log). A phone has no serial port. */
static struct {
	char magic[8];                  /* "DUETLOG" */
	uint32_t version, length;
	int (*probe)(uint64_t address, uint32_t *value);        /* a register read that may go unanswered: 0 then */
	char text[16384];
} duet_log = { "DUETLOG", 1, 0, duet_probe, "" };

static void putc_(char c)
{
	if (c != '\r' && duet_log.length < sizeof(duet_log.text) - 1) {
		duet_log.text[duet_log.length++] = c;
	}

	const uint32_t status = uart_8250 ? 0x14 / 4 : 0x18 / 4, ready = 1 << 5;       /* (8250: empty; PL011: full) */

	if (uart == NULL) {
		return;
	}
	if (c == '\n') {
		putc_('\r');
	}
	for (uint32_t n = 0; ((uart[status] & ready) != 0) != uart_8250; n++) {
		if (n == 1000000) {
			uart = NULL;            /* (it takes nothing: no more is sent, rather than waiting for ever) */
			return;
		}
	}
	uart[0] = (uint32_t)(uint8_t)c;
}

static void puts_(const char *s)
{
	while (*s) {
		putc_(*s++);
	}
}

static void puthex(uint64_t v)
{
	puts_("0x");
	for (int i = 60; i >= 0; i -= 4) {
		putc_("0123456789abcdef"[(v >> i) & 15]);
	}
}

static void say(const char *what, uint64_t value)
{
	puts_("OpenDuet: ");
	puts_(what);
	puts_(" ");
	puthex(value);
	puts_("\n");
}

/* --- the screen: the words, and the line for where it stands -------------------------------------------------- */
#include "Splash.h"
static int screen_ready;
static uint64_t screen_told;             /* the tree's address for it, where the display's own is another */
static uint32_t layer_address, layer_size, layer_pitch;
static struct splash screen;
static unsigned steps_done;
#define STEPS   8

static int screen_there(void)
{
	return screen_ready && screen.base != 0;
}

static uint32_t word_width(void)
{
	return splash_short(&screen) / 2;
}

static uint32_t word_top(void)
{
	return screen.height * 2 / 5 - splash_word_height(word_width()) / 2;
}

/* "UEFI" under it, in the middle */
static uint32_t kind_width(void)
{
	return splash_short(&screen) / 9;
}

static uint32_t kind_top(void)
{
	return word_top() + splash_word_height(word_width()) + splash_short(&screen) / 18;
}

/* what is between the words and the line: the reason's, where it stops */
static uint32_t middle_top(void)
{
	return kind_top() + splash_kind_height(kind_width()) + splash_short(&screen) / 12;
}

static uint32_t middle_bottom(void)
{
	return splash_line_top(&screen) - splash_short(&screen) / 20;
}

static uint32_t text_left(void)
{
	return (screen.width - word_width()) / 2;
}

/* The screen as the tree describes it, where it does: whole (simple-framebuffer), or where MediaTek's LK put it this time,
 * its size being what OpenCore wrote and its lines a multiple of 32 pixels (MTK_FB_ALIGNMENT). */
static void screen_from_tree(void)
{
	struct duet_config *c = &duet_config;
	uint64_t at = board[BOARD_SCREEN], width = board[BOARD_WIDTH], height = board[BOARD_HEIGHT], stride = board[BOARD_STRIDE];

	if (width == 0) {
		width = c->fb_width;
		height = c->fb_height;
		stride = (width + 31) & ~31ULL;
	}
	if (at == 0 || (at & 3) || width == 0 || width > 16384 || height > 16384 || stride > 32768 ||
	    (board[BOARD_SCREEN_SIZE] && stride * height * 4 > board[BOARD_SCREEN_SIZE])) {
		return;
	}
	c->fb_base = at;
	c->fb_width = (uint32_t)width;
	c->fb_height = (uint32_t)height;
	c->fb_stride = (uint32_t)stride;
	c->fb_bpp = 32;
}

/* The tree says where LK put its picture when it told the kernel, not where the display reads it from. Where the two are not
 * the same (seen on an MT6762 phone), all that is drawn comes out to the side and lower. The display itself knows: each of its layers that
 * is on has the address, the line and the size of a picture. The layer the tree's address is in is the one, else one as big
 * as the screen. Read only. */
#define OVL_SRC_CON     0x2c            /* bit N: layer N on */
#define OVL_SIZE(n)     (0x38u + 0x20u * (n))   /* height << 16 | width */
#define OVL_OFFSET(n)   (0x3cu + 0x20u * (n))   /* where on the screen: y << 16 | x */
#define OVL_PITCH(n)    (0x44u + 0x20u * (n))   /* bytes a line */
#define OVL_ADDRESS(n)  (0xf40u + 0x20u * (n))  /* (and OVL_ADDRESS_OLD in the first 64-bit chips) */
#define OVL_ADDRESS_OLD(n)      (0x40u + 0x20u * (n))
#define MTK_RAM         0x40000000u     /* a MediaTek's RAM starts here */

static void screen_from_layers(void)
{
	struct duet_config *c = &duet_config;
	uint32_t best = 0, on, size, offset, pitch, address;

	/* (only where LK said it lit the screen: a display that is off has no power, and a read of it may never come back) */
	if (board[BOARD_SCREEN] == 0) {
		return;
	}

	for (unsigned unit = 0; unit < 4 && c->layers[unit] && best < 3; unit++) {
		const uint64_t base = c->layers[unit];

		if (!duet_probe(base + OVL_SRC_CON, &on)) {
			say("display: no answer from the unit at", base);
			continue;
		}
		say("display: unit at", base);
		say("  layers on", on);
		for (unsigned n = 0; n < 4; n++) {
			uint32_t rank = 1, w, h;

			if (!(on >> n & 1) || !duet_probe(base + OVL_SIZE(n), &size) || !duet_probe(base + OVL_PITCH(n), &pitch) ||
			    !duet_probe(base + OVL_OFFSET(n), &offset) || !duet_probe(base + OVL_ADDRESS(n), &address)) {
				continue;
			}
			if (address < MTK_RAM && !duet_probe(base + OVL_ADDRESS_OLD(n), &address)) {
				continue;
			}
			pitch &= 0xffff;
			w = size & 0x1fff;
			h = size >> 16 & 0x1fff;
			say("  layer", n);
			say("    its picture at", address);
			say("    bytes a line", pitch);
			say("    height, width", size);
			if (address < MTK_RAM || (address & 3) || (pitch & 3) || offset != 0 || w < 320 || h < 320 || pitch < w * 4) {
				continue;       /* (not 32 bits a pixel, or not the whole screen's) */
			}
			if (c->fb_width && (w != c->fb_width || h != c->fb_height)) {
				rank = 0;       /* (a part of the screen: not what the words are laid out for) */
			} else if (c->fb_base >= address && c->fb_base < address + (uint64_t)pitch * h) {
				rank = 3;
			}
			if (rank > best) {
				best = rank;
				screen_told = c->fb_base;
				layer_address = address;
				layer_size = size;
				layer_pitch = pitch;
			}
		}
	}
	if (best) {
		c->fb_base = layer_address;
		c->fb_width = layer_size & 0x1fff;
		c->fb_height = layer_size >> 16 & 0x1fff;
		c->fb_stride = layer_pitch / 4;
		c->fb_bpp = 32;
		say("display: the tree's address for the picture", screen_told);
		say("  the display's own, taken", c->fb_base);
	}
}

static void screen_start(void)
{
	struct duet_config *c = &duet_config;

	/* (the MMU off: the framebuffer is plain memory to write) */
	if (c->fb_base == 0 || c->fb_bpp != 32 || c->fb_width < 320 || c->fb_height < 320) {
		return;
	}
	screen = (struct splash){ c->fb_base, c->fb_width, c->fb_height, c->fb_stride };
	screen_ready = 1;
	splash_fill(&screen, 0, 0, screen.width, screen.height, 0);
	splash_word(&screen, text_left(), word_top(), word_width());
	splash_kind(&screen, (screen.width - kind_width()) / 2, kind_top(), kind_width());
	splash_line(&screen, 0, STEPS, SPLASH_WHITE);
}

/* one more step done; the last is the loader's start, and the line goes */
static void step(void)
{
	if (!screen_there() || steps_done >= STEPS) {
		return;
	}
	if (++steps_done == STEPS) {
		splash_line_off(&screen);
	} else {
		splash_line(&screen, steps_done, STEPS, SPLASH_WHITE);
	}
}

/* --- the screen: text, for what stopped OpenDuet on a phone with no serial port -------------------------------- */
static uint32_t text_y;                 /* where the next line of it goes; 0: none yet */

/* the letters' size, in pixels an em, and a line's height */
static uint32_t text_size(void)
{
	uint32_t size = splash_short(&screen) / 36;

	return size > 20 ? size : 20;
}

static uint32_t text_right(void)
{
	return screen.width - splash_short(&screen) / 16;
}

/* What the loader writes (ConOut) is not on the screen: its last lines are kept, and shown if it asks for a restart. A
 * phone has no serial port: without them the reason for it is seen nowhere. */
#define KEPT_LINES      12
#define KEPT_COLUMNS    120
static char kept[KEPT_LINES][KEPT_COLUMNS + 1];
static unsigned kept_line, kept_column;

static void keep_char(char ch)
{
	if (ch == '\r') {
		return;
	}
	if (ch == '\n') {
		if (kept_column != 0) {                 /* (empty lines are not worth one) */
			kept_line = (kept_line + 1) % KEPT_LINES;
			kept_column = 0;
			kept[kept_line][0] = '\0';
		}
		return;
	}
	if (kept_column < KEPT_COLUMNS) {
		kept[kept_line][kept_column++] = ch;
		kept[kept_line][kept_column] = '\0';
	}
}

/* TEXT between the words and the line, a line at a time, wrapped between words */
static void show_text(const char *text, uint32_t rgb)
{
	if (!screen_there()) {
		return;
	}
	const uint32_t size = text_size();
	const int64_t left = (int64_t)text_left() * 256;
	int64_t x = left;

	if (text_y == 0) {
		text_y = middle_top();
	}
	for (; *text; text++) {
		if (text[0] != ' ') {
			int64_t end = x;

			if (x == left || text[-1] == ' ') {
				for (const char *c = text; *c && *c != ' '; c++) {
					end += splash_advance(size, *c);
				}
			}
			if (x != left && (end > (int64_t)text_right() * 256 || x + splash_advance(size, *text) > (int64_t)text_right() * 256)) {
				x = left;
				text_y += size * 3 / 2;
			}
		}
		if (text_y + size >= middle_bottom()) {
			return;
		}
		x = splash_letter(&screen, x, text_y, size, *text, rgb);
	}
	text_y += size * 3 / 2;
}

static void show_value(const char *what, uint64_t value)
{
	char line[96];
	size_t n = 0;

	while (*what && n < sizeof(line) - 20) {
		line[n++] = *what++;
	}
	line[n++] = ' ';
	line[n++] = '0';
	line[n++] = 'x';
	for (int i = 60; i >= 0; i -= 4) {
		line[n++] = "0123456789abcdef"[(value >> i) & 15];
	}
	line[n] = '\0';
	show_text(line, SPLASH_GREY);
}

/* the line red, as far as it came, and the step it stopped in written; FAULT: a fault, not a check that failed */
static void show_stopped(int fault)
{
	char line[] = "Stopped at step 0 of 8";

	if (!screen_there()) {
		return;
	}
	line[16] = (char)('0' + (steps_done < STEPS ? steps_done + 1 : STEPS));
	splash_line(&screen, steps_done < STEPS ? steps_done + 1 : STEPS, STEPS, SPLASH_FAULT);
	show_text(steps_done < STEPS ? line : "Stopped in the loader", SPLASH_WHITE);
	if (fault) {
		show_text("a fault", SPLASH_GREY);
	}
}

static void fail(const char *why, uint64_t value)
{
	say(why, value);
	if (text_y == 0) {
		show_stopped(0);
	}
	show_text(why, SPLASH_GREY);
	show_value("value", value);
	for (;;) {
		__asm__ volatile ("wfe");
	}
}

void duet_fault(uint64_t vector, uint64_t esr, uint64_t elr, uint64_t far)
{
	say("fault, vector", vector);
	say("  ESR", esr);
	say("  ELR", elr);
	show_stopped(1);
	show_value("vector", vector);
	show_value("ESR", esr);
	show_value("ELR", elr);
	fail("FAR", far);
}

/* --- the device tree ------------------------------------------------------------------------------------------ */
#define FDT_BEGIN_NODE  1
#define FDT_END_NODE    2
#define FDT_PROP        3
#define FDT_NOP         4
#define FDT_END         9

static uint32_t be32(const uint8_t *p)
{
	return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static uint64_t cells(const uint8_t *p, uint32_t n)
{
	uint64_t v = 0;

	for (uint32_t i = 0; i < n; i++) {
		v = v << 32 | be32(p + 4 * i);
	}
	return v;
}

struct range {
	uint64_t base, end;
};

#define MAX_RANGES      256     /* (a Snapdragon 8 Gen 2's tree has some 90 reserved regions) */
static struct range ram[MAX_RANGES], reserved[MAX_RANGES];
static unsigned ram_count, reserved_count;
static int psci_hvc, psci_there;
static int hyp_watchdog;                /* the tree has Qualcomm's hypervisor watchdog (qcom,hh-watchdog, qcom,gh-watchdog) */
static uint64_t initrd_base, initrd_end;        /* /chosen's linux,initrd-start and -end: where the bootloader put the RAM disk */
static uint64_t usb_dwc3;               /* the first USB controller (snps,dwc3) the tree has on: its registers */
static uint64_t ufs_hc;                 /* the UFS host controller (qcom,ufshc, its first reg), not disabled */

static void add_range(struct range *list, unsigned *count, uint64_t base, uint64_t size)
{
	if (size == 0 || *count >= MAX_RANGES) {
		return;
	}
	list[*count].base = base;
	list[*count].end = base + size;
	(*count)++;
}

/* Qualcomm's trees from before /reserved-memory (Linux 3.10: the phones with LK) take memory from Linux with pairs of
 * cells, base and size, in a node of any name (arch/arm/mach-msm's dt_scan_for_memory_hole, qcom,msm-mem-hole) */
static void add_holes(const uint8_t *value, uint32_t len)
{
	for (uint32_t at = 0; at + 8 <= len; at += 8) {
		add_range(reserved, &reserved_count, be32(value + at), be32(value + at + 4));
	}
}

static void read_tree(const uint8_t *dtb)
{
	uint32_t off_struct = be32(dtb + 8), off_strings = be32(dtb + 12), off_rsv = be32(dtb + 16);
	const uint8_t *p = dtb + off_struct, *strings = dtb + off_strings;
	const char *names[16];
	uint32_t addr_cells[16], size_cells[16];
	uint64_t node_reg[16];
	uint8_t node_pl011[16];
	uint8_t node_dwc3[16], node_ufs[16], node_off[16];    /* (a dwc3 node; a node with status "disabled", which its children are too) */
	int depth = -1;

	const uint8_t *end = dtb + be32(dtb + 4);       /* (totalsize: nothing is read past it) */

	if (off_struct >= be32(dtb + 4) || off_strings >= be32(dtb + 4) || off_rsv >= be32(dtb + 4)) {
		fail("the device tree's header points outside it", be32(dtb + 4));
	}
	/* the header's own reservations */
	for (const uint8_t *r = dtb + off_rsv; r + 16 <= end; r += 16) {
		uint64_t base = cells(r, 2), size = cells(r + 8, 2);
		if (base == 0 && size == 0) {
			break;
		}
		add_range(reserved, &reserved_count, base, size);
	}
	addr_cells[0] = 2;
	size_cells[0] = 1;
	for (;;) {
		if (p + 4 > end) {
			fail("the device tree runs past its end", (uint64_t)(p - dtb));
		}
		uint32_t token = be32(p);
		p += 4;
		if (token == FDT_BEGIN_NODE) {
			const char *name = (const char *)p;
			p += (cstrlen(name) + 4) & ~3UL;
			if (++depth >= 15) {
				fail("the tree is too deep", (uint64_t)depth);
			}
			names[depth] = name;
			node_reg[depth] = 0;
			node_pl011[depth] = 0;
			node_dwc3[depth] = 0;
			node_ufs[depth] = 0;
			node_off[depth] = depth > 0 && node_off[depth - 1];
			/* a node's children are read with its own #cells; until it says, the defaults */
			addr_cells[depth + 1] = 2;
			size_cells[depth + 1] = 1;
		} else if (token == FDT_END_NODE) {
			if (depth >= 0 && node_pl011[depth] && duet_config.uart_base == 0) {
				duet_config.uart_base = node_reg[depth];
			}
			if (depth >= 0 && node_dwc3[depth] && !node_off[depth] && node_reg[depth] && usb_dwc3 == 0) {
				usb_dwc3 = node_reg[depth];
			}
			if (depth >= 0 && node_ufs[depth] && !node_off[depth] && node_reg[depth] && ufs_hc == 0) {
				ufs_hc = node_reg[depth];
			}
			depth--;
		} else if (token == FDT_PROP) {
			uint32_t len = be32(p), nameoff = be32(p + 4);
			const uint8_t *value = p + 8;
			const char *prop = (const char *)strings + nameoff;
			if (value + len > end || strings + nameoff >= end) {
				fail("a device tree property runs past its end", (uint64_t)(p - dtb));
			}
			p += 8 + (((uint64_t)len + 3) & ~3ULL);
			if (depth < 0) {
				continue;
			}
			if (bytes_same(prop, "#address-cells", 15)) {
				addr_cells[depth + 1] = be32(value);
			} else if (bytes_same(prop, "#size-cells", 12)) {
				size_cells[depth + 1] = be32(value);
			} else if (bytes_same(prop, "reg", 4) && depth >= 1) {
				uint32_t ac = addr_cells[depth], sc = size_cells[depth], step = 4 * (ac + sc);
				if (len >= 4 * ac) {
					node_reg[depth] = cells(value, ac);
				}
				int is_memory = depth == 1 && starts(names[1], "memory");
				int is_reserved = depth == 2 && starts(names[1], "reserved-memory");
				/* (those trees also keep the regions as the memory node's children; one with no base is put
				 * wherever there is room by Linux, and reserves nothing here) */
				int is_region = depth == 2 && starts(names[1], "memory");
				for (uint32_t at = 0; step && at + step <= len; at += step) {
					uint64_t base = cells(value + at, ac), size = cells(value + at + 4 * ac, sc);
					if (is_memory) {
						add_range(ram, &ram_count, base, size);
					} else if (is_reserved || (is_region && base)) {
						add_range(reserved, &reserved_count, base, size);
					}
				}
			} else if (bytes_same(prop, "compatible", 11) && depth >= 1) {
				for (uint32_t at = 0; at < len; at += (uint32_t)cstrlen((const char *)value + at) + 1) {
					if (bytes_same(value + at, "arm,pl011", 10)) {
						node_pl011[depth] = 1;  /* (its reg is taken when the node ends) */
					}
					if (bytes_same(value + at, "qcom,ufshc", 11)) {
						node_ufs[depth] = 1;
					}
					if (bytes_same(value + at, "snps,dwc3", 10)) {
						node_dwc3[depth] = 1;
					}
					if (bytes_same(value + at, "qcom,hh-watchdog", 17) ||
					    bytes_same(value + at, "qcom,gh-watchdog", 17)) {
						hyp_watchdog = 1;
					}
				}
			} else if (bytes_same(prop, "qcom,memblock-remove", 21) || bytes_same(prop, "qcom,memblock-reserve", 22)) {
				add_holes(value, len);
			} else if (depth == 1 && bytes_same(names[1], "chosen", 7) && (len == 4 || len == 8) &&
			    starts(prop, "linux,initrd-")) {
				if (bytes_same(prop + 13, "start", 6)) {
					initrd_base = cells(value, len / 4);
				} else if (bytes_same(prop + 13, "end", 4)) {
					initrd_end = cells(value, len / 4);
				}
			} else if (bytes_same(prop, "status", 7) && depth >= 0) {
				node_off[depth] |= bytes_same(value, "disabled", 9);
			} else if (bytes_same(prop, "method", 7) && depth == 1 && starts(names[1], "psci")) {
				psci_hvc = bytes_same(value, "hvc", 4);
				psci_there = psci_hvc || bytes_same(value, "smc", 4);
			}
		} else if (token == FDT_NOP) {
			continue;
		} else {
			break;                  /* FDT_END, or a tree that is not whole */
		}
	}
}

/* --- free memory: the RAM less every reserved region, by pages ------------------------------------------------- */
static struct range usable[MAX_RANGES * 2];
static unsigned usable_count;

static void subtract(uint64_t base, uint64_t end)
{
	base &= ~(PAGE - 1);
	end = (end + PAGE - 1) & ~(PAGE - 1);
	for (unsigned i = 0; i < usable_count; i++) {
		struct range *u = &usable[i];
		if (end <= u->base || base >= u->end) {
			continue;
		}
		if (base <= u->base && end >= u->end) {             /* all of it */
			usable[i--] = usable[--usable_count];
		} else if (base <= u->base) {
			u->base = end;
		} else if (end >= u->end) {
			u->end = base;
		} else if (usable_count < MAX_RANGES * 2) {         /* a hole in the middle */
			usable[usable_count].base = end;
			usable[usable_count++].end = u->end;
			u->end = base;
		}
	}
}

static int is_usable(uint64_t base, uint64_t end)
{
	for (unsigned i = 0; i < usable_count; i++) {
		if (base >= usable[i].base && end <= usable[i].end) {
			return 1;
		}
	}
	return 0;
}

static int touches_ram(uint64_t base, uint64_t end)
{
	for (unsigned i = 0; i < ram_count; i++) {
		if (base < ram[i].end && end > ram[i].base) {
			return 1;
		}
	}
	return 0;
}

static int in_fb(uint64_t base, uint64_t end)
{
	struct duet_config *c = &duet_config;
	uint64_t lo = c->fb_base & ~(PAGE - 1);
	uint64_t hi = c->fb_base + (uint64_t)c->fb_stride * c->fb_height * (c->fb_bpp / 8);

	return c->fb_base && base < hi && end > lo;
}

/* --- the page tables: 39 bits, 4K pages, 1:1 ----------------------------------------------------------------- */
#define ATTR_DEVICE     (3ULL << 2)     /* MAIR index 3: Device-nGnRE */
#define ATTR_WB         (1ULL << 2)     /* index 1: normal, write-back */
#define ATTR_NC         (2ULL << 2)     /* index 2: normal, not cached */
#define PTE_AF          (1ULL << 10)
#define PTE_ISH         (3ULL << 8)
#define PTE_XN          (3ULL << 53)
#define MAX_TABLES      320

static uint64_t tables[MAX_TABLES][512] __attribute__((aligned(4096)));
static unsigned tables_used;

static uint64_t *new_table(void)
{
	if (tables_used >= MAX_TABLES) {
		fail("out of page tables", tables_used);
	}
	return tables[tables_used++];   /* (in the bss: zeros) */
}

static uint64_t page_attrs(uint64_t base, uint64_t end)
{
	if (is_usable(base, end)) {
		return ATTR_WB | PTE_ISH | PTE_AF;
	}
	if (in_fb(base, end)) {
		return ATTR_NC | PTE_ISH | PTE_AF | PTE_XN;
	}
	if (!touches_ram(base, end)) {
		return ATTR_DEVICE | PTE_AF | PTE_XN;
	}
	return 0;                       /* reserved RAM: not mapped at all */
}

static void map_all(void)
{
	uint64_t *l1 = new_table();

	for (uint64_t g = 0; g < 512; g++) {
		uint64_t gb = g * GiB;
		if (!touches_ram(gb, gb + GiB) && !in_fb(gb, gb + GiB)) {
			if (gb < 4 * GiB) {     /* the peripherals' registers: below the RAM on every phone */
				l1[g] = gb | ATTR_DEVICE | PTE_AF | PTE_XN | 1;
			}
			continue;
		}
		uint64_t *l2 = new_table();
		l1[g] = (uint64_t)(uintptr_t)l2 | 3;
		for (uint64_t b = 0; b < 512; b++) {
			uint64_t block = gb + b * 2 * MiB, end = block + 2 * MiB;
			if (is_usable(block, end)) {
				l2[b] = block | ATTR_WB | PTE_ISH | PTE_AF | 1;
			} else if (!touches_ram(block, end) && !in_fb(block, end)) {
				l2[b] = block | ATTR_DEVICE | PTE_AF | PTE_XN | 1;
			} else {
				/* a block partly free, partly reserved, or the screen's: page by page */
				uint64_t *l3 = new_table();
				int any = 0;
				for (uint64_t p = 0; p < 512; p++) {
					uint64_t page = block + p * PAGE, a = page_attrs(page, page + PAGE);
					if (a) {
						l3[p] = page | a | 3;
						any = 1;
					}
				}
				if (any) {
					l2[b] = (uint64_t)(uintptr_t)l3 | 3;
				} else {
					tables_used--;  /* (all reserved: nothing mapped, the table given back) */
				}
			}
		}
	}
	uint64_t pa_range = READ_SYSREG(ID_AA64MMFR0_EL1) & 7;
	if (pa_range > 5) {
		pa_range = 5;
	}
	uint64_t tcr = 25 | (1ULL << 8) | (1ULL << 10) | (3ULL << 12) | (0ULL << 14) | (1ULL << 23) | (pa_range << 32);
	uint64_t mair = 0x00ULL | 0xffULL << 8 | 0x44ULL << 16 | 0x04ULL << 24;
	/* what was written with the cache off is in memory; lines left from before ABL handed over are not to be
	 * read in its place once the cache is on */
	const uint64_t line = CACHE_LINE;
	for (uint8_t *p = _head; p < _image_end; p += line) {
		__asm__ volatile ("dc ivac, %0" : : "r"(p) : "memory");
	}
	__asm__ volatile ("dsb sy" : : : "memory");
	duet_mmu_on((uint64_t)(uintptr_t)l1, tcr, mair);
}

/* --- the memory map the loader is given ---------------------------------------------------------------------- */
#define MAX_DESCRIPTORS 256
static efi_memory_descriptor map[MAX_DESCRIPTORS];
static unsigned map_count;
static uint64_t map_key = 1;

static void map_insert(uint64_t base, uint64_t pages, uint32_t type)
{
	unsigned i = map_count;

	if (pages == 0 || map_count >= MAX_DESCRIPTORS) {
		return;
	}
	while (i > 0 && map[i - 1].physical_start > base) {
		map[i] = map[i - 1];
		i--;
	}
	memset(&map[i], 0, sizeof(map[i]));
	map[i].type = type;
	map[i].physical_start = base;
	map[i].virtual_start = base;
	map[i].pages = pages;
	map[i].attribute = EFI_MEMORY_WB;
	map_count++;
	map_key++;
}

/* neighbours of one type and one attribute, end to end, made one descriptor: the map stays short */
static void map_merge(void)
{
	unsigned out = 0;

	for (unsigned i = 0; i < map_count; i++) {
		efi_memory_descriptor *last = out ? &map[out - 1] : NULL;
		if (map[i].pages == 0) {
			continue;
		}
		if (last && last->type == map[i].type && last->attribute == map[i].attribute &&
		    last->physical_start + last->pages * PAGE == map[i].physical_start) {
			last->pages += map[i].pages;
			continue;
		}
		map[out++] = map[i];
	}
	map_count = out;
}

/* [base, base + pages), all inside one descriptor of one of FROM_TYPES (a bit each), given TYPE; 0 if it is not */
static int map_retype(uint64_t base, uint64_t pages, uint32_t from_types, uint32_t type)
{
	uint64_t end = base + pages * PAGE;

	if ((base & (PAGE - 1)) || pages == 0 || end < base) {
		return 0;
	}
	/* (room for the two descriptors a split can add: none is lost when the map is full) */
	if (map_count + 2 > MAX_DESCRIPTORS) {
		return 0;
	}
	for (unsigned i = 0; i < map_count; i++) {
		efi_memory_descriptor *d = &map[i];
		uint64_t d_end = d->physical_start + d->pages * PAGE;
		uint32_t was = d->type;
		if (d->type >= 32 || !(from_types & (1u << d->type)) || base < d->physical_start || end > d_end) {
			continue;
		}
		uint64_t before = (base - d->physical_start) / PAGE, after = (d_end - end) / PAGE;
		d->pages = before;
		if (before == 0) {
			d->type = type;
			d->physical_start = base;
			d->virtual_start = base;
			d->pages = pages;
		} else {
			map_insert(base, pages, type);
		}
		map_insert(end, after, was);
		map_merge();
		map_key++;
		return 1;
	}
	return 0;
}

/* [base, base + pages) out of the free memory it lies in, given TYPE; 0 if it is not all free */
static int map_take(uint64_t base, uint64_t pages, uint32_t type)
{
	return map_retype(base, pages, 1u << EfiConventionalMemory, type);
}

/* the free memory there is, as the map's conventional memory, and what is in use carved from it */
static void map_build(const uint8_t *dtb, uint8_t *base, uint64_t image_bytes)
{
	for (unsigned i = 0; i < usable_count; i++) {
		map_insert(usable[i].base, (usable[i].end - usable[i].base) / PAGE, EfiConventionalMemory);
	}
	uint64_t at = (uint64_t)(uintptr_t)base & ~(PAGE - 1);
	map_take(at, ((uint64_t)(uintptr_t)base + image_bytes - at + PAGE - 1) / PAGE, EfiBootServicesCode);
	at = (uint64_t)(uintptr_t)dtb & ~(PAGE - 1);
	map_take(at, ((uint64_t)(uintptr_t)dtb + be32(dtb + 4) - at + PAGE - 1) / PAGE, EfiBootServicesData);
}

/* --- the boot services ---------------------------------------------------------------------------------------- */
static efi_status bs_allocate_pages(int how, int type, uint64_t pages, uint64_t *memory)
{
	if (memory == NULL || pages == 0) {
		return EFI_INVALID_PARAMETER;
	}
	if (how == AllocateAddress) {
		return map_take(*memory, pages, (uint32_t)type) ? EFI_SUCCESS : EFI_NOT_FOUND;
	}
	uint64_t limit = how == AllocateMaxAddress ? *memory : ~0ULL;
	/* from the top of the highest free range that has room, as EDK2 does */
	for (int i = (int)map_count - 1; i >= 0; i--) {
		efi_memory_descriptor *d = &map[i];
		uint64_t top = d->physical_start + d->pages * PAGE;
		if (d->type != EfiConventionalMemory) {
			continue;
		}
		if (top - 1 > limit) {
			top = (limit + 1) & ~(PAGE - 1);
		}
		if (top < d->physical_start + pages * PAGE) {
			continue;
		}
		uint64_t at = (top - pages * PAGE) & ~(64 * 1024 - 1);  /* (64K: a PE image's sections line up) */
		if (at < d->physical_start) {
			at = top - pages * PAGE;
		}
		if (map_take(at, pages, (uint32_t)type)) {
			*memory = at;
			return EFI_SUCCESS;
		}
	}
	return EFI_OUT_OF_RESOURCES;
}

/* what AllocatePages and AllocatePool hand out: given back, it is free memory again */
#define FREEABLE ((1u << EfiLoaderCode) | (1u << EfiLoaderData) | (1u << EfiBootServicesCode) | \
		  (1u << EfiBootServicesData) | (1u << EfiRuntimeServicesCode) | (1u << EfiRuntimeServicesData))

static efi_status bs_free_pages(uint64_t memory, uint64_t pages)
{
	struct duet_config *c = &duet_config;

	/* (the payload's place is never given back: the loader reads the kernel from it) */
	if (memory < c->payload_base + c->payload_max && memory + pages * PAGE > c->payload_base) {
		return EFI_INVALID_PARAMETER;
	}
	return map_retype(memory, pages, FREEABLE, EfiConventionalMemory) ? EFI_SUCCESS : EFI_NOT_FOUND;
}

static efi_status bs_get_memory_map(uint64_t *size, efi_memory_descriptor *out, uint64_t *key, uint64_t *desc_size,
    uint32_t *version)
{
	uint64_t need = map_count * sizeof(efi_memory_descriptor);

	if (size == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	if (desc_size) {
		*desc_size = sizeof(efi_memory_descriptor);
	}
	if (version) {
		*version = 1;
	}
	if (*size < need) {
		*size = need + 4 * sizeof(efi_memory_descriptor);
		return EFI_BUFFER_TOO_SMALL;
	}
	if (out == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	memcpy(out, map, need);
	*size = need;
	if (key) {
		*key = map_key;
	}
	return EFI_SUCCESS;
}

/* the pool: small allocations carved from 64 KiB chunks, one chunk at a time for each memory type, so that a
 * loader's many small allocations cost neither a page nor a memory map descriptor each; large ones are pages */
#define POOL_CHUNK_PAGES 16
#define POOL_SMALL (4 * PAGE)
static struct {
	uint32_t type;
	uint64_t at, end;
} pools[4];

static efi_status bs_allocate_pool(int type, uint64_t size, void **buffer)
{
	uint64_t need = (size + 16 + 15) & ~15ULL, at;

	if (buffer == NULL || size > (1ULL << 40)) {
		return EFI_INVALID_PARAMETER;
	}
	if (need <= POOL_SMALL) {
		unsigned i, free_slot = 4;
		for (i = 0; i < 4; i++) {
			if (pools[i].end && pools[i].type == (uint32_t)type) {
				break;
			}
			if (!pools[i].end && free_slot == 4) {
				free_slot = i;
			}
		}
		if (i == 4 || pools[i].end - pools[i].at < need) {
			i = i == 4 ? (free_slot == 4 ? 0 : free_slot) : i;
			if (bs_allocate_pages(AllocateAnyPages, type, POOL_CHUNK_PAGES, &at) != EFI_SUCCESS) {
				return EFI_OUT_OF_RESOURCES;
			}
			pools[i].type = (uint32_t)type;
			pools[i].at = at;
			pools[i].end = at + POOL_CHUNK_PAGES * PAGE;
		}
		at = pools[i].at;
		pools[i].at += need;
	} else if (bs_allocate_pages(AllocateAnyPages, type, (need + PAGE - 1) / PAGE, &at) != EFI_SUCCESS) {
		return EFI_OUT_OF_RESOURCES;
	}
	*(uint64_t *)(uintptr_t)at = size;
	*buffer = (void *)(uintptr_t)(at + 16);
	return EFI_SUCCESS;
}

/* a large allocation (its own pages) is given back; a small one stays in its chunk, which is reused only whole */
static efi_status bs_free_pool(void *buffer)
{
	if (buffer == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	uint64_t at = (uint64_t)(uintptr_t)buffer - 16;
	uint64_t need = (*(uint64_t *)(uintptr_t)at + 16 + 15) & ~15ULL;
	if (need > POOL_SMALL && !(at & (PAGE - 1))) {
		bs_free_pages(at, (need + PAGE - 1) / PAGE);
	}
	return EFI_SUCCESS;
}

/* events: signalled by the program itself, or by their timer (SetTimer: relative or periodic, in 100 ns, read from
 * the generic timer when they are checked or waited on; no notify functions are called) */
static struct {
	uint8_t used, signalled;
	uint64_t due, period;                   /* counter ticks; due 0: no timer */
} events[64];
static unsigned events_used;

static efi_status bs_create_event_ex(uint32_t type, uint64_t tpl, void *fn, const void *ctx, const efi_guid *group,
    efi_event *event)
{
	(void)type;
	(void)tpl;
	(void)fn;
	(void)ctx;
	(void)group;
	if (event == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	unsigned i = 0;
	while (i < events_used && events[i].used) {     /* (a closed one's place is taken again) */
		i++;
	}
	if (i >= sizeof(events) / sizeof(events[0])) {
		return EFI_OUT_OF_RESOURCES;
	}
	memset(&events[i], 0, sizeof(events[i]));
	events[i].used = 1;
	if (i == events_used) {
		events_used++;
	}
	*event = &events[i];
	return EFI_SUCCESS;
}

static efi_status bs_create_event(uint32_t type, uint64_t tpl, void *fn, void *ctx, efi_event *event)
{
	return bs_create_event_ex(type, tpl, fn, ctx, NULL, event);
}

static int event_index(efi_event event)
{
	for (unsigned i = 0; i < events_used; i++) {
		if (event == (efi_event)&events[i] && events[i].used) {
			return (int)i;
		}
	}
	return -1;
}

/* whether the event is signalled now: its timer, if it has one and is due, signals it (and a periodic one is set
 * again) */
static int event_ready(unsigned i)
{
	if (events[i].due && READ_SYSREG(CNTVCT_EL0) >= events[i].due) {
		events[i].signalled = 1;
		events[i].due = events[i].period ? READ_SYSREG(CNTVCT_EL0) + events[i].period : 0;
	}
	return events[i].signalled;
}

static efi_status bs_signal_event(efi_event event)
{
	int i = event_index(event);

	if (i < 0) {
		return EFI_INVALID_PARAMETER;
	}
	events[i].signalled = 1;
	return EFI_SUCCESS;
}

static efi_status bs_check_event(efi_event event)
{
	int i = event_index(event);

	if (i < 0) {
		return EFI_INVALID_PARAMETER;
	}
	if (event_ready((unsigned)i)) {
		events[i].signalled = 0;
		return EFI_SUCCESS;
	}
	return EFI_NOT_READY;
}

static efi_status bs_close_event(efi_event event)
{
	int i = event_index(event);

	if (i < 0) {
		return EFI_INVALID_PARAMETER;
	}
	events[i].used = 0;
	return EFI_SUCCESS;
}

enum { TimerCancel, TimerPeriodic, TimerRelative };

static efi_status bs_set_timer(efi_event event, int type, uint64_t time)
{
	int i = event_index(event);
	uint64_t freq = READ_SYSREG(CNTFRQ_EL0);
	/* 100 ns units to counter ticks, at least one */
	uint64_t ticks = freq / 10000000 * time + (freq % 10000000) * time / 10000000;

	if (i < 0 || type < TimerCancel || type > TimerRelative) {
		return EFI_INVALID_PARAMETER;
	}
	if (ticks == 0) {
		ticks = 1;
	}
	events[i].due = type == TimerCancel ? 0 : READ_SYSREG(CNTVCT_EL0) + ticks;
	events[i].period = type == TimerPeriodic ? ticks : 0;
	return EFI_SUCCESS;
}

/* the first of the events that is signalled, waited for; its signal is taken */
static efi_status bs_wait_for_event(uint64_t n, efi_event *list, uint64_t *index)
{
	if (n == 0 || list == NULL || index == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	for (uint64_t k = 0; k < n; k++) {
		if (event_index(list[k]) < 0) {
			*index = k;
			return EFI_INVALID_PARAMETER;
		}
	}
	for (;;) {
		for (uint64_t k = 0; k < n; k++) {
			unsigned i = (unsigned)event_index(list[k]);
			if (event_ready(i)) {
				events[i].signalled = 0;
				*index = k;
				return EFI_SUCCESS;
			}
		}
	}
}

static efi_status bs_stall(uint64_t us)
{
	uint64_t freq = READ_SYSREG(CNTFRQ_EL0), start = READ_SYSREG(CNTVCT_EL0);
	uint64_t ticks = freq / 1000000 * us + (freq % 1000000) * us / 1000000;

	while (READ_SYSREG(CNTVCT_EL0) - start < ticks) {
	}
	return EFI_SUCCESS;
}

static efi_status bs_set_watchdog_timer(uint64_t timeout, uint64_t code, uint64_t size, char16 *data)
{
	(void)timeout;
	(void)code;
	(void)size;
	(void)data;
	return EFI_SUCCESS;             /* (there is no watchdog of UEFI's here to stop) */
}

static efi_status bs_get_next_monotonic_count(uint64_t *count)
{
	static uint64_t n;

	if (count == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	*count = n++;
	return EFI_SUCCESS;
}

static efi_status bs_calculate_crc32(const void *data, uint64_t size, uint32_t *crc)
{
	const uint8_t *p = data;
	uint32_t c = 0xffffffffu;

	if (data == NULL || crc == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	while (size--) {
		c ^= *p++;
		for (int k = 0; k < 8; k++) {
			c = (c >> 1) ^ (0xedb88320u & -(c & 1));
		}
	}
	*crc = ~c;
	return EFI_SUCCESS;
}

static void bs_copy_mem(void *to, const void *from, uint64_t n)
{
	memmove(to, from, n);
}

static void bs_set_mem(void *to, uint64_t n, uint8_t value)
{
	memset(to, value, n);
}

static uint64_t bs_raise_tpl(uint64_t tpl)
{
	(void)tpl;
	return 4;
}

static void bs_restore_tpl(uint64_t tpl)
{
	(void)tpl;
}

/* every service not given above answers that it is not there */
#define NOT_HERE(name, ...) static efi_status name(__VA_ARGS__) { return EFI_UNSUPPORTED; }
NOT_HERE(bs_install_protocol_interface, efi_handle *h, const efi_guid *g, int t, void *i)
NOT_HERE(bs_reinstall_protocol_interface, efi_handle h, const efi_guid *g, void *o, void *n)
NOT_HERE(bs_uninstall_protocol_interface, efi_handle h, const efi_guid *g, void *i)
NOT_HERE(bs_register_protocol_notify, const efi_guid *g, efi_event e, void **r)
/* (nothing is found by a path: said as "not found", which Linux's stub takes for "no RAM disk offered") */
static efi_status bs_locate_device_path(const efi_guid *guid, void **path, efi_handle *handle)
{
	(void)guid;
	(void)path;
	(void)handle;
	return EFI_NOT_FOUND;
}
NOT_HERE(bs_load_image, int b, efi_handle p, void *d, void *s, uint64_t n, efi_handle *h)
NOT_HERE(bs_start_image, efi_handle h, uint64_t *n, char16 **d)
NOT_HERE(bs_exit, efi_handle h, efi_status s, uint64_t n, char16 *d)
NOT_HERE(bs_unload_image, efi_handle h)
NOT_HERE(bs_connect_controller, efi_handle c, efi_handle *d, void *r, int x)
NOT_HERE(bs_disconnect_controller, efi_handle c, efi_handle d, efi_handle x)
NOT_HERE(bs_close_protocol, efi_handle h, const efi_guid *g, efi_handle a, efi_handle c)
NOT_HERE(bs_open_protocol_information, efi_handle h, const efi_guid *g, void **e, uint64_t *n)

/* the tables a program finds through the system table: the device tree, the runtime services' properties, and its own */
#define CONFIG_TABLES   16
static efi_system_table st;
static efi_configuration_table config_tables[CONFIG_TABLES];

static int guid_is(const efi_guid *a, const efi_guid *b);

static efi_status bs_install_configuration_table(const efi_guid *guid, void *table)
{
	uint64_t i = 0;

	if (guid == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	while (i < st.nr_tables && !guid_is(&config_tables[i].guid, guid)) {
		i++;
	}
	if (table == NULL) {                    /* (taken out, those behind it moved up) */
		if (i == st.nr_tables) {
			return EFI_NOT_FOUND;
		}
		st.nr_tables--;
		memmove(&config_tables[i], &config_tables[i + 1], (st.nr_tables - i) * sizeof(config_tables[0]));
	} else if (i == CONFIG_TABLES) {
		return EFI_OUT_OF_RESOURCES;
	} else {
		config_tables[i].guid = *guid;
		config_tables[i].table = table;
		st.nr_tables += i == st.nr_tables;
	}
	st.hdr.crc32 = 0;
	bs_calculate_crc32(&st, sizeof(st), &st.hdr.crc32);
	return EFI_SUCCESS;
}

/* as the spec has it: a key from a memory map older than the last change is refused, and the caller reads the map
 * again (Darwin's loader never calls it; another UEFI program, Linux's stub, GRUB, does) */
static efi_status usb_off(void);
static efi_status bs_exit_boot_services(efi_handle image, uint64_t key)
{
	(void)image;
	if (key != map_key) {
		return EFI_INVALID_PARAMETER;
	}
	usb_off();                              /* (whoever is started has the memory now: no controller writes into it) */
	return EFI_SUCCESS;
}

/* --- the storage: the UFS controller ABL leaves running, its logical units as Block I/O --------------------------- */
/*
 * ABL leaves the UFS host controller on, its link up and its transfer request list running and idle (on redwood: HCE
 * 1, HCS 0x10f, UTRLRSR 1, the doorbell 0, interrupts off): it has just read the boot partition through it. The
 * device itself may be asleep or powered down all the same (chenfeng: READ CAPACITY answered CHECK CONDITION,
 * NOT READY, through a list DMA reached fine), so it is woken before the units are asked: START STOP UNIT, POWER
 * CONDITION Active, to the device well-known unit, as Linux's resume does; a device already active answers GOOD.
 * OpenDuet puts a list of its own in (one slot, command by command, polled), asks each logical unit 0-7 its size, and gives
 * those that answer as Block I/O, a whole unit each, with a device path that says its LUN; the loader reads their GPTs
 * itself. Reads are READ(10), writes WRITE(10), a flush SYNCHRONIZE CACHE(10). The controller is not coherent with
 * the caches (no dma-coherent in the tree): what it reads is cleaned to memory, what it wrote invalidated. Its DMA
 * goes below 4 GB, through a bounce buffer when the caller's is above or not aligned to 4 bytes.
 */
#define UFS_IS          0x20
#define UFS_HCS         0x30
#define UFS_HCE         0x34
#define UFS_UTRLBA      0x50
#define UFS_UTRLBAU     0x54
#define UFS_UTRLDBR     0x58
#define UFS_UTRLRSR     0x60
#define UFS_UTRLCNR     0x64
#define UFS_UCD_RESP    512             /* the response UPIU's place in the command descriptor */
#define UFS_UCD_PRDT    1024            /* the PRD table's */
#define UFS_UCD_BYTES   (4 * PAGE)
#define UFS_PRD_MAX     (256u << 10)
#define UFS_BOUNCE      (4u << 20)
#define UFS_UNITS       8
#define UFS_WRITES      1

enum { UFS_NONE, UFS_IN, UFS_OUT };

struct ufs_unit {
	efi_block_io bio;
	efi_block_io_media media;
	uint8_t path[10];               /* Messaging/UFS (PUN 0, the LUN), then the end */
	uint8_t lun;
};
static struct ufs_unit ufs_units[UFS_UNITS];
static unsigned ufs_unit_count;

/* a GPT partition of a unit: Block I/O inside it, Partition Info (the GPT entry), a device path (the unit's, then a hard
 * drive node) */
#define UFS_PARTS       160
struct ufs_part {
	efi_block_io bio;
	efi_block_io_media media;
	struct ufs_unit *unit;
	uint64_t start;
	uint8_t info[16 + 128];         /* revision, type 2 (GPT), system, reserved; the GPT entry as it is */
	uint8_t path[6 + 42 + 4];
};
static struct ufs_part ufs_parts[UFS_PARTS];
static unsigned ufs_part_count;
static volatile uint32_t *ufs;
static volatile uint32_t *ufs_list;
static uint8_t *ufs_ucd, *ufs_bounce;
static int ufs_dead;
static int ufs_quiet;                   /* (asking units 0-7 which there are: one that is not answers no, not said) */                    /* a command never came back: nothing more is sent */

static uint32_t ufs_rd(uint32_t reg)
{
	return ufs[reg / 4];
}

static void ufs_wr(uint32_t reg, uint32_t value)
{
	__asm__ volatile ("dsb sy" ::: "memory");
	ufs[reg / 4] = value;
}

static void cache_flush(const void *at, uint64_t bytes)
{
	const uint64_t line = CACHE_LINE;
	uint64_t a = (uint64_t)(uintptr_t)at & ~(line - 1), end = (uint64_t)(uintptr_t)at + bytes;

	for (; a < end; a += line) {
		__asm__ volatile ("dc civac, %0" :: "r"(a) : "memory");
	}
	__asm__ volatile ("dsb sy" ::: "memory");
}

static uint64_t ufs_seconds_ticks(uint64_t s)
{
	return s * READ_SYSREG(CNTFRQ_EL0);
}

/* one command in slot 0, waited for: CDB, its direction, BYTES of DATA (DMA-able, below 4 GB) */
static efi_status ufs_command(uint8_t lun, const uint8_t *cdb, unsigned cdb_len, int dir, void *data, uint32_t bytes)
{
	uint8_t *u = ufs_ucd;
	uint32_t n = 0;

	if (ufs_list == NULL || ufs_dead || (ufs_rd(UFS_UTRLRSR) & 1) == 0 || (ufs_rd(UFS_UTRLDBR) & 1)) {
		return EFI_DEVICE_ERROR;
	}
	memset(u, 0, UFS_UCD_PRDT);
	u[0] = 0x01;                                                    /* COMMAND UPIU */
	u[1] = dir == UFS_IN ? 0x40 : dir == UFS_OUT ? 0x20 : 0;        /* read, write; simple task */
	u[2] = lun;
	u[3] = 0;                                                       /* the task tag: slot 0 */
	u[12] = (uint8_t)(bytes >> 24);
	u[13] = (uint8_t)(bytes >> 16);
	u[14] = (uint8_t)(bytes >> 8);
	u[15] = (uint8_t)bytes;
	memcpy(u + 16, cdb, cdb_len);
	for (uint32_t at = 0; at < bytes; at += UFS_PRD_MAX, n++) {
		volatile uint32_t *prd = (volatile uint32_t *)(u + UFS_UCD_PRDT + 16 * n);
		uint64_t pa = (uint64_t)(uintptr_t)data + at;
		uint32_t len = bytes - at < UFS_PRD_MAX ? bytes - at : UFS_PRD_MAX;
		prd[0] = (uint32_t)pa;
		prd[1] = (uint32_t)(pa >> 32);
		prd[2] = 0;
		prd[3] = len - 1;
	}
	uint64_t ucd = (uint64_t)(uintptr_t)u;
	ufs_list[0] = (1u << 28) | (dir == UFS_IN ? 2u << 25 : dir == UFS_OUT ? 1u << 25 : 0);   /* UFS storage, no interrupt */
	ufs_list[1] = 0;
	ufs_list[2] = 0x0f;                                             /* OCS: invalid until it is done */
	ufs_list[3] = 0;
	ufs_list[4] = (uint32_t)ucd;
	ufs_list[5] = (uint32_t)(ucd >> 32);
	ufs_list[6] = (UFS_UCD_RESP / 4) << 16 | (UFS_UCD_RESP / 4);     /* the response: its offset, length in dwords */
	ufs_list[7] = (UFS_UCD_PRDT / 4) << 16 | n;                     /* the PRD table: its offset, entries */
	cache_flush((const void *)ufs_list, 32);
	cache_flush(u, UFS_UCD_PRDT + 16 * n);
	if (bytes) {
		cache_flush(data, bytes);
	}
	ufs_wr(UFS_UTRLDBR, 1);
	uint64_t from = READ_SYSREG(CNTVCT_EL0);
	while (ufs_rd(UFS_UTRLDBR) & 1) {
		if (READ_SYSREG(CNTVCT_EL0) - from > ufs_seconds_ticks(10)) {
			say("UFS: a command not done in 10 s, LUN", lun);
			ufs_dead = 1;
			return EFI_DEVICE_ERROR;
		}
	}
	if (ufs_rd(UFS_UTRLCNR) & 1) {
		ufs_wr(UFS_UTRLCNR, 1);
	}
	cache_flush((const void *)ufs_list, 32);
	cache_flush(u + UFS_UCD_RESP, UFS_UCD_PRDT - UFS_UCD_RESP);
	if (bytes) {
		cache_flush(data, bytes);
	}
	const uint8_t *r = u + UFS_UCD_RESP;
	if ((ufs_list[2] & 0xff) != 0 || (r[0] & 0x3f) != 0x21 || r[6] != 0 || r[7] != 0) {
		if (ufs_quiet) {
			return EFI_DEVICE_ERROR;
		}
		say("UFS: a command failed, LUN", lun);
		say("  opcode", cdb[0]);
		say("  OCS response status", (uint64_t)(ufs_list[2] & 0xff) << 32 | (uint64_t)r[6] << 8 | r[7]);
		say("  sense key asc ascq", (uint64_t)(r[34 + 2] & 0x0f) << 16 | (uint64_t)r[34 + 12] << 8 | r[34 + 13]);
		return EFI_DEVICE_ERROR;
	}
	return EFI_SUCCESS;
}

static void ufs_cdb10(uint8_t *cdb, uint8_t opcode, uint32_t lba, uint16_t blocks)
{
	memset(cdb, 0, 10);
	cdb[0] = opcode;
	cdb[2] = (uint8_t)(lba >> 24);
	cdb[3] = (uint8_t)(lba >> 16);
	cdb[4] = (uint8_t)(lba >> 8);
	cdb[5] = (uint8_t)lba;
	cdb[7] = (uint8_t)(blocks >> 8);
	cdb[8] = (uint8_t)blocks;
}

static efi_status ufs_io(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buffer, int write)
{
	struct ufs_unit *unit = (struct ufs_unit *)self;
	uint32_t bs = unit->media.block_size;

	if (media_id != unit->media.media_id) {
		return EFI_MEDIA_CHANGED;
	}
	if (buffer == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	if (size % bs) {
		return EFI_BAD_BUFFER_SIZE;
	}
	if (lba > unit->media.last_block || size / bs > unit->media.last_block + 1 - lba ||
	    lba + size / bs > 0x100000000ULL) {
		return EFI_INVALID_PARAMETER;
	}
	uint8_t *at = buffer;
	while (size) {
		uint32_t chunk = size < UFS_BOUNCE ? (uint32_t)size : UFS_BOUNCE;
		uint64_t pa = (uint64_t)(uintptr_t)at;
		int bounce = pa + chunk > 0x100000000ULL || (pa & 3);
		uint8_t *dma = bounce ? ufs_bounce : at, cdb[10];
		if (bounce && write) {
			memcpy(dma, at, chunk);
		}
		ufs_cdb10(cdb, write ? 0x2a : 0x28, (uint32_t)lba, (uint16_t)(chunk / bs));
		efi_status st = ufs_command(unit->lun, cdb, 10, write ? UFS_OUT : UFS_IN, dma, chunk);
		if (st != EFI_SUCCESS) {
			return st;
		}
		if (bounce && !write) {
			memcpy(at, dma, chunk);
		}
		at += chunk;
		lba += chunk / bs;
		size -= chunk;
	}
	return EFI_SUCCESS;
}

static efi_status ufs_read_blocks(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buffer)
{
	return ufs_io(self, media_id, lba, size, buffer, 0);
}

static efi_status ufs_write_blocks(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buffer)
{
	if (!UFS_WRITES) {
		return EFI_WRITE_PROTECTED;
	}
	return ufs_io(self, media_id, lba, size, buffer, 1);
}

static efi_status ufs_flush_blocks(efi_block_io *self)
{
	uint8_t cdb[10];

	ufs_cdb10(cdb, 0x35, 0, 0);
	return ufs_command(((struct ufs_unit *)self)->lun, cdb, 10, UFS_NONE, NULL, 0);
}

static efi_status ufs_reset(efi_block_io *self, int extended)
{
	(void)self;
	(void)extended;
	return EFI_SUCCESS;
}

static efi_status ufs_part_io(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buffer, int write)
{
	struct ufs_part *part = (struct ufs_part *)self;
	uint32_t bs = part->media.block_size;

	if (media_id != part->media.media_id) {
		return EFI_MEDIA_CHANGED;
	}
	if (size % bs) {
		return EFI_BAD_BUFFER_SIZE;
	}
	/* (inside the partition, the sums made so that none wraps) */
	if (lba > part->media.last_block || size / bs > part->media.last_block + 1 - lba) {
		return EFI_INVALID_PARAMETER;
	}
	return write ? ufs_write_blocks(&part->unit->bio, part->unit->media.media_id, part->start + lba, size, buffer)
	    : ufs_read_blocks(&part->unit->bio, part->unit->media.media_id, part->start + lba, size, buffer);
}

static efi_status ufs_part_read(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buffer)
{
	return ufs_part_io(self, media_id, lba, size, buffer, 0);
}

static efi_status ufs_part_write(efi_block_io *self, uint32_t media_id, uint64_t lba, uint64_t size, void *buffer)
{
	return ufs_part_io(self, media_id, lba, size, buffer, 1);
}

static efi_status ufs_part_flush(efi_block_io *self)
{
	return ufs_flush_blocks(&((struct ufs_part *)self)->unit->bio);
}

static uint32_t crc32_of(const uint8_t *p, uint64_t n)
{
	uint32_t crc = ~0u;

	while (n--) {
		crc ^= *p++;
		for (int k = 0; k < 8; k++) {
			crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1)));
		}
	}
	return ~crc;
}

static uint32_t le32(const uint8_t *p);
static uint64_t le64(const uint8_t *p);

/* the unit's GPT (the primary one, its header's and its entries' CRCs right) into partitions */
static void ufs_partitions(struct ufs_unit *unit)
{
	uint32_t bs = unit->media.block_size;
	uint8_t *b = ufs_bounce + UFS_BOUNCE / 2;           /* (the half of the bounce buffer reads of it never use) */
	uint8_t header[92];

	if (bs > UFS_BOUNCE / 4 || ufs_read_blocks(&unit->bio, 1, 1, bs, b) != EFI_SUCCESS || !bytes_same(b, "EFI PART", 8)) {
		return;
	}
	uint32_t header_size = le32(b + 12), crc = le32(b + 16);
	if (header_size < 92 || header_size > bs) {
		return;
	}
	memcpy(header, b, sizeof(header));
	b[16] = b[17] = b[18] = b[19] = 0;
	if (crc32_of(b, header_size) != crc) {
		say("  a GPT header's CRC is wrong: its partitions not given, LUN", unit->lun);
		return;
	}
	uint64_t entries = le64(header + 72);
	uint32_t count = le32(header + 80), size = le32(header + 84), entries_crc = le32(header + 88);
	uint64_t bytes = (uint64_t)count * size, read = (bytes + bs - 1) / bs * bs;
	if (size < 128 || size > 4096 || count == 0 || count > 1024 || read > UFS_BOUNCE / 4 ||
	    entries > unit->media.last_block || read / bs > unit->media.last_block + 1 - entries ||
	    ufs_read_blocks(&unit->bio, 1, entries, read, b) != EFI_SUCCESS || crc32_of(b, bytes) != entries_crc) {
		say("  a GPT's entries not read right: its partitions not given, LUN", unit->lun);
		return;
	}
	for (uint32_t i = 0; i < count && ufs_part_count < UFS_PARTS; i++) {
		const uint8_t *e = b + (uint64_t)i * size;
		uint8_t any = 0;
		for (int k = 0; k < 16; k++) {
			any |= e[k];
		}
		uint64_t first = le64(e + 32), last = le64(e + 40);
		if (!any || first > last || last > unit->media.last_block) {
			continue;
		}
		struct ufs_part *part = &ufs_parts[ufs_part_count++];
		part->unit = unit;
		part->start = first;
		part->media = unit->media;
		part->media.logical = 1;
		part->media.last_block = last - first;
		part->bio.revision = 0x00010000;
		part->bio.media = &part->media;
		part->bio.reset = ufs_reset;
		part->bio.read_blocks = ufs_part_read;
		part->bio.write_blocks = ufs_part_write;
		part->bio.flush_blocks = ufs_part_flush;
		memset(part->info, 0, 16);
		part->info[2] = 1;                              /* revision 0x00010000 */
		part->info[4] = 2;                              /* GPT */
		memcpy(part->info + 16, e, 128);
		/* the unit's UFS node, a hard drive node (partition number, start, size, its GUID, GPT, GUID signature), the end */
		uint8_t *d = part->path;
		memcpy(d, unit->path, 6);
		d += 6;
		memset(d, 0, 42);
		d[0] = 4, d[1] = 1, d[2] = 42;
		uint32_t number = i + 1;
		uint64_t blocks = last - first + 1;
		memcpy(d + 4, &number, 4);
		memcpy(d + 8, &first, 8);
		memcpy(d + 16, &blocks, 8);
		memcpy(d + 24, e + 16, 16);
		d[40] = 2, d[41] = 2;
		d += 42;
		d[0] = 0x7f, d[1] = 0xff, d[2] = 4, d[3] = 0;
	}
}

static void ufs_start(void)
{
	uint64_t at;

	if (ufs_hc == 0) {
		return;
	}
	ufs = (volatile uint32_t *)(uintptr_t)ufs_hc;
	uint32_t answered;
	if (!duet_probe(ufs_hc + UFS_HCE, &answered)) {
		say("UFS controller does not answer: no storage", ufs_hc);
		return;
	}
	uint32_t hce = ufs_rd(UFS_HCE), hcs = ufs_rd(UFS_HCS), rsr = ufs_rd(UFS_UTRLRSR), db = ufs_rd(UFS_UTRLDBR);
	say("UFS controller", ufs_hc);
	/* ABL's own list and the controller's state as it left them (chenfeng: no unit answered, and why was not said) */
	say("  ABL's list at", (uint64_t)ufs_rd(UFS_UTRLBAU) << 32 | ufs_rd(UFS_UTRLBA));
	say("  HCS, IS, list running", (uint64_t)hcs << 32 | (uint64_t)ufs_rd(UFS_IS) << 8 | (rsr & 1));
	if (hce != 1 || (hcs & 0xb) != 0xb || db != 0) {
		say("  not left ready by ABL (HCE, HCS, doorbell): no storage", (uint64_t)hce << 40 | (uint64_t)hcs << 8 | db);
		return;
	}
	/* (below 4 GB: the list, the command descriptor, the bounce buffer) */
	at = 0xffffffffULL;
	if (bs_allocate_pages(AllocateMaxAddress, EfiBootServicesData, 1, &at) != EFI_SUCCESS) {
		return;
	}
	uint64_t list = at;
	at = 0xffffffffULL;
	if (bs_allocate_pages(AllocateMaxAddress, EfiBootServicesData, UFS_UCD_BYTES / PAGE, &at) != EFI_SUCCESS) {
		return;
	}
	ufs_ucd = (uint8_t *)(uintptr_t)at;
	at = 0xffffffffULL;
	if (bs_allocate_pages(AllocateMaxAddress, EfiBootServicesData, UFS_BOUNCE / PAGE, &at) != EFI_SUCCESS) {
		return;
	}
	ufs_bounce = (uint8_t *)(uintptr_t)at;
	memset((void *)(uintptr_t)list, 0, PAGE);
	cache_flush((const void *)(uintptr_t)list, PAGE);
	/* ABL's list out, OpenDuet's in: the list stopped, its address written, started again */
	if (rsr & 1) {
		ufs_wr(UFS_UTRLRSR, 0);
		uint64_t from = READ_SYSREG(CNTVCT_EL0);
		while ((ufs_rd(UFS_UTRLRSR) & 1) && READ_SYSREG(CNTVCT_EL0) - from < ufs_seconds_ticks(1)) {
		}
	}
	ufs_wr(UFS_UTRLBA, (uint32_t)list);
	ufs_wr(UFS_UTRLBAU, (uint32_t)(list >> 32));
	ufs_wr(UFS_UTRLRSR, 1);
	if (ufs_rd(UFS_UTRLBA) != (uint32_t)list || (ufs_rd(UFS_UTRLRSR) & 1) == 0) {
		say("  the controller did not take OpenDuet's list: no storage", ufs_rd(UFS_UTRLBA));
		return;
	}
	ufs_list = (volatile uint32_t *)(uintptr_t)list;
	say("  OpenDuet's list at", list);
	say("  its descriptor at", (uint64_t)(uintptr_t)ufs_ucd);
	say("  its bounce buffer at", (uint64_t)(uintptr_t)ufs_bounce);
	/* ABL may leave the device itself asleep or powered down, its link and this list still running (chenfeng: every
	 * READ CAPACITY came back CHECK CONDITION, sense NOT READY 00/00, OCS 0 -- the command and its answer crossed
	 * DMA fine, the units were simply not ready; redwood's ABL leaves it active). Wake it as Linux's resume does
	 * (ufshcd_set_dev_pwr_mode): TEST UNIT READY to the device well-known unit first, to clear a unit attention
	 * that would fail the next command, then START STOP UNIT with POWER CONDITION Active (1 << 4). On a device
	 * already active that is GOOD and changes nothing. IMMED is 0, so it answers when it is active. */
	uint8_t tur[6] = { 0x00 };                                      /* TEST UNIT READY */
	ufs_quiet = 1;
	ufs_command(0xd0, tur, sizeof(tur), UFS_NONE, NULL, 0);         /* 0xd0: the device well-known logical unit */
	uint8_t ssu[6] = { 0x1b, 0, 0, 0, 0x10, 0 };                    /* START STOP UNIT, POWER CONDITION Active */
	ufs_quiet = 0;
	if (ufs_command(0xd0, ssu, sizeof(ssu), UFS_NONE, NULL, 0) == EFI_SUCCESS) {
		say("  the device is active: START STOP UNIT answered, well-known unit", 0xd0);
	} else {
		say("  START STOP UNIT (Active) not answered: the units are asked anyway", 0xd0);
	}
	uint64_t scan_from = READ_SYSREG(CNTVCT_EL0);
	for (uint8_t lun = 0; lun < UFS_UNITS; lun++) {
		/* the loader (and its adb) waits behind this scan: a controller that
		 * answers nothing must not hold it up (chenfeng: rebuilt UEFI sat on
		 * the logo with no USB). One timeout, or 15 s of scan, is enough. */
		if (ufs_dead || READ_SYSREG(CNTVCT_EL0) - scan_from > ufs_seconds_ticks(15)) {
			say("  scan stopped, LUN", lun);
			break;
		}
		uint8_t cdb[10] = { 0x25 }, *cap = ufs_bounce;          /* READ CAPACITY(10) */
		efi_status st = EFI_DEVICE_ERROR;
		for (int tries = 0; tries < 3 && st != EFI_SUCCESS; tries++) {  /* (a unit attention first, once) */
			/* the first unit's last try is said out loud: a phone where none answer (chenfeng) says why */
			ufs_quiet = !(lun == 0 && tries == 2);
			memset(cap, 0, 8);
			st = ufs_command(lun, cdb, 10, UFS_IN, cap, 8);
		}
		ufs_quiet = 1;
		if (st != EFI_SUCCESS) {
			continue;
		}
		uint32_t last = be32(cap), bs = be32(cap + 4);
		if (bs < 512 || bs > 65536 || last == 0) {
			continue;
		}
		struct ufs_unit *u = &ufs_units[ufs_unit_count++];
		u->lun = lun;
		u->media.media_id = 1;
		u->media.present = 1;
		u->media.read_only = !UFS_WRITES;
		u->media.block_size = bs;
		u->media.io_align = 1;
		u->media.last_block = last;
		u->bio.revision = 0x00010000;
		u->bio.media = &u->media;
		u->bio.reset = ufs_reset;
		u->bio.read_blocks = ufs_read_blocks;
		u->bio.write_blocks = ufs_write_blocks;
		u->bio.flush_blocks = ufs_flush_blocks;
		const uint8_t path[10] = { 3, 0x19, 6, 0, 0, lun, 0x7f, 0xff, 4, 0 };
		memcpy(u->path, path, sizeof(path));
		say("  LUN, blocks", (uint64_t)lun << 48 | ((uint64_t)last + 1));
	}
	ufs_quiet = 0;
	for (unsigned i = 0; i < ufs_unit_count; i++) {
		ufs_partitions(&ufs_units[i]);
	}
	say("  partitions", ufs_part_count);
	if (ufs_unit_count == 0) {
		say("  no unit answered: HCS, IS", (uint64_t)ufs_rd(UFS_HCS) << 32 | ufs_rd(UFS_IS));
	}
}

static const efi_guid block_io_guid = EFI_BLOCK_IO_GUID, device_path_guid = EFI_DEVICE_PATH_GUID;
static const efi_guid partition_info_guid = EFI_PARTITION_INFO_GUID;
static const efi_guid gop_guid = EFI_GOP_GUID, loaded_image_guid = EFI_LOADED_IMAGE_GUID, rng_guid = EFI_RNG_GUID;
static const efi_guid usb_device_guid = DARWIN_USB_DEVICE_GUID;
static efi_status bs_handle_protocol(efi_handle handle, const efi_guid *guid, void **iface);

/* the protocols there are: the screen, and the loaded program's own */
static efi_gop gop;
static efi_gop_mode gop_mode;
static efi_gop_mode_info gop_info;
static efi_loaded_image loaded_image;
static uint8_t image_handle;            /* the loader's handle: its address */

static int guid_is(const efi_guid *a, const efi_guid *b)
{
	return a && bytes_same(a, b, sizeof(*a));
}

/* --- random numbers: the processor's (ARMv8.5's RNDR), or the firmware's (SMCCC TRNG), as Linux looks for them ------- */
#define PSCI_FEATURES   0x8400000a
#define SMCCC_VERSION   0x80000000
#define TRNG_VERSION    0x84000050
#define TRNG_RND64      0xc4000053

static enum { RANDOM_NONE, RANDOM_CPU, RANDOM_FIRMWARE } random_from;

static void random_find(void)
{
	uint64_t r[4];

	if (READ_SYSREG(ID_AA64ISAR0_EL1) >> 60) {
		random_from = RANDOM_CPU;
		return;
	}
	/* (asked of a firmware that says it knows such calls, only) */
	if (!psci_there) {
		return;
	}
	duet_call(PSCI_FEATURES, SMCCC_VERSION, 0, 0, r, psci_hvc);
	if ((int32_t)r[0] < 0) {
		return;
	}
	duet_call(SMCCC_VERSION, 0, 0, 0, r, psci_hvc);
	if ((int32_t)r[0] < 0x10001) {
		return;
	}
	duet_call(TRNG_VERSION, 0, 0, 0, r, psci_hvc);
	if ((int32_t)r[0] >= 0x10000) {
		random_from = RANDOM_FIRMWARE;
	}
}

static int random_64(uint64_t *value)
{
	for (int tries = 0; tries < 100; tries++) {
		uint64_t r[4], failed;

		if (random_from == RANDOM_CPU) {
			__asm__ volatile ("mrs %0, s3_3_c2_c4_0\n cset %1, eq" : "=r"(r[3]), "=r"(failed) : : "cc");
		} else {
			duet_call(TRNG_RND64, 64, 0, 0, r, psci_hvc);
			failed = (int32_t)r[0] < 0;
		}
		if (!failed) {
			*value = r[3];
			return 1;
		}
	}
	return 0;
}

static const efi_guid rng_raw_guid = EFI_RNG_RAW_GUID;

static efi_status rng_get_info(efi_rng *self, uint64_t *size, efi_guid *list)
{
	(void)self;
	if (size == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	if (*size < sizeof(efi_guid)) {
		*size = sizeof(efi_guid);
		return EFI_BUFFER_TOO_SMALL;
	}
	if (list == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	*size = sizeof(efi_guid);
	*list = rng_raw_guid;
	return EFI_SUCCESS;
}

static efi_status rng_get(efi_rng *self, const efi_guid *algorithm, uint64_t size, uint8_t *out)
{
	(void)self;
	if (size == 0 || out == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	if (algorithm && !guid_is(algorithm, &rng_raw_guid)) {
		return EFI_UNSUPPORTED;
	}
	while (size) {
		uint64_t value, n = size < 8 ? size : 8;

		if (!random_64(&value)) {
			return EFI_DEVICE_ERROR;
		}
		memcpy(out, &value, n);
		out += n;
		size -= n;
	}
	return EFI_SUCCESS;
}

static efi_rng rng = { rng_get_info, rng_get };

/* --- handles: the loaded program, the screen, the random numbers, each unit of the storage and each partition ------- */
/* --- a phone's USB port as a device, for the loader's adb ----------------------------------------------------------- */
#define DWC3_GSNPSID    0xc120
#define DWC3_GEVNTADRLO 0xc400
#define DWC3_GEVNTADRHI 0xc404
#define DWC3_GEVNTSIZ   0xc408
#define DWC3_GCTL       0xc110
#define DWC3_DCTL       0xc704
#define DWC3_DSTS       0xc70c
#include "Usb.h"

static unsigned handles_all(void)
{
	return 4 + ufs_unit_count + ufs_part_count;
}

static efi_handle handle_at(unsigned i)
{
	if (i < 4) {
		return i == 0 ? (efi_handle)&image_handle : i == 1 ? (efi_handle)&gop : i == 2 ? (efi_handle)&rng : (efi_handle)&usb_device;
	}
	i -= 4;
	return i < ufs_unit_count ? (efi_handle)&ufs_units[i] : (efi_handle)&ufs_parts[i - ufs_unit_count];
}

/* those that have GUID (TYPE ByProtocol), or every one (AllHandles), into LIST where there is one; how many */
static uint64_t handles_with(int type, const efi_guid *guid, efi_handle *list)
{
	uint64_t n = 0;
	void *iface;

	for (unsigned i = 0; i < handles_all(); i++) {
		efi_handle h = handle_at(i);
		if (type == 0 ? (h == &gop && gop.mode == NULL) || (h == &rng && random_from == RANDOM_NONE) || (h == &usb_device && usb_port == NULL) :
		    type != 2 || bs_handle_protocol(h, guid, &iface) != EFI_SUCCESS) {
			continue;
		}
		if (list) {
			list[n] = h;
		}
		n++;
	}
	return n;
}

static efi_status bs_locate_handle(int type, const efi_guid *guid, void *key, uint64_t *size, efi_handle *buffer)
{
	(void)key;
	uint64_t need = handles_with(type, guid, NULL) * sizeof(efi_handle);

	if (size == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	if (need == 0) {
		return EFI_NOT_FOUND;
	}
	if (*size < need) {
		*size = need;
		return EFI_BUFFER_TOO_SMALL;
	}
	if (buffer == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	*size = need;
	handles_with(type, guid, buffer);
	return EFI_SUCCESS;
}

static efi_status bs_locate_handle_buffer(int type, const efi_guid *guid, void *key, uint64_t *count,
    efi_handle **buffer)
{
	(void)key;
	if (count == NULL || buffer == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	*count = 0;
	*buffer = NULL;
	uint64_t n = handles_with(type, guid, NULL);
	if (n == 0) {
		return EFI_NOT_FOUND;
	}
	if (bs_allocate_pool(EfiBootServicesData, n * sizeof(efi_handle), (void **)buffer) != EFI_SUCCESS) {
		return EFI_OUT_OF_RESOURCES;
	}
	*count = handles_with(type, guid, *buffer);
	return EFI_SUCCESS;
}

static efi_status bs_protocols_per_handle(efi_handle handle, efi_guid ***list, uint64_t *count)
{
	static const efi_guid *const every[] = { &loaded_image_guid, &gop_guid, &rng_guid, &block_io_guid, &device_path_guid,
		&partition_info_guid, &usb_device_guid };
	void *iface;

	if (list == NULL || count == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	*count = 0;
	if (bs_allocate_pool(EfiBootServicesData, sizeof(every), (void **)list) != EFI_SUCCESS) {
		return EFI_OUT_OF_RESOURCES;
	}
	for (unsigned i = 0; i < sizeof(every) / sizeof(every[0]); i++) {
		if (bs_handle_protocol(handle, every[i], &iface) == EFI_SUCCESS) {
			(*list)[(*count)++] = (efi_guid *)every[i];
		}
	}
	return *count ? EFI_SUCCESS : EFI_INVALID_PARAMETER;
}

static efi_status bs_locate_protocol(const efi_guid *guid, void *registration, void **iface)
{
	(void)registration;
	if (guid == NULL || iface == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	for (unsigned i = 0; i < handles_all(); i++) {
		if (bs_handle_protocol(handle_at(i), guid, iface) == EFI_SUCCESS) {
			return EFI_SUCCESS;
		}
	}
	*iface = NULL;
	return EFI_NOT_FOUND;
}

static efi_status bs_handle_protocol(efi_handle handle, const efi_guid *guid, void **iface)
{
	if (iface == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	if (handle == &image_handle && guid_is(guid, &loaded_image_guid)) {
		*iface = &loaded_image;
		return EFI_SUCCESS;
	}
	if (handle == &gop && gop.mode != NULL && guid_is(guid, &gop_guid)) {
		*iface = &gop;
		return EFI_SUCCESS;
	}
	if (handle == &rng && random_from != RANDOM_NONE && guid_is(guid, &rng_guid)) {
		*iface = &rng;
		return EFI_SUCCESS;
	}
	if (handle == &usb_device && usb_port != NULL && guid_is(guid, &usb_device_guid)) {
		*iface = &usb_device;
		return EFI_SUCCESS;
	}
	for (unsigned i = 0; i < ufs_unit_count; i++) {
		if (handle == &ufs_units[i] && guid_is(guid, &block_io_guid)) {
			*iface = &ufs_units[i].bio;
			return EFI_SUCCESS;
		}
		if (handle == &ufs_units[i] && guid_is(guid, &device_path_guid)) {
			*iface = ufs_units[i].path;
			return EFI_SUCCESS;
		}
	}
	for (unsigned i = 0; i < ufs_part_count; i++) {
		if (handle != &ufs_parts[i]) {
			continue;
		}
		if (guid_is(guid, &block_io_guid)) {
			*iface = &ufs_parts[i].bio;
		} else if (guid_is(guid, &partition_info_guid)) {
			*iface = ufs_parts[i].info;
		} else if (guid_is(guid, &device_path_guid)) {
			*iface = ufs_parts[i].path;
		} else {
			break;
		}
		return EFI_SUCCESS;
	}
	*iface = NULL;
	return EFI_UNSUPPORTED;
}

static efi_status bs_open_protocol(efi_handle handle, const efi_guid *guid, void **iface, efi_handle agent,
    efi_handle controller, uint32_t attributes)
{
	(void)agent;
	(void)controller;
	(void)attributes;
	return bs_handle_protocol(handle, guid, iface);
}

static efi_status bs_install_multiple(efi_handle *h, ...)
{
	(void)h;
	return EFI_UNSUPPORTED;
}

static efi_status bs_uninstall_multiple(efi_handle h, ...)
{
	(void)h;
	return EFI_UNSUPPORTED;
}

/* --- the screen as GOP ---------------------------------------------------------------------------------------- */
static efi_status gop_query_mode(efi_gop *self, uint32_t mode, uint64_t *size, efi_gop_mode_info **info)
{
	(void)self;
	if (mode != 0 || size == NULL || info == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	*size = sizeof(gop_info);
	*info = &gop_info;
	return EFI_SUCCESS;
}

static efi_status gop_set_mode(efi_gop *self, uint32_t mode)
{
	(void)self;
	return mode == 0 ? EFI_SUCCESS : EFI_UNSUPPORTED;
}

/* Blt, as the spec has it: the screen's pixels are BGRx, as a Blt buffer's, so it is copying 32-bit words */
enum { BltVideoFill, BltVideoToBuffer, BltBufferToVideo, BltVideoToVideo };

static efi_status gop_blt(efi_gop *self, void *buffer, uint32_t op, uint64_t sx, uint64_t sy, uint64_t dx,
    uint64_t dy, uint64_t w, uint64_t h, uint64_t delta)
{
	struct duet_config *c = &duet_config;
	volatile uint32_t *fb = (volatile uint32_t *)(uintptr_t)c->fb_base;
	uint32_t *blt = buffer;
	uint64_t stride = c->fb_stride;

	(void)self;
	if (fb == NULL || w == 0 || h == 0 || op > BltVideoToVideo || (op != BltVideoToVideo && blt == NULL)) {
		return EFI_INVALID_PARAMETER;
	}
	if (delta == 0) {
		delta = w * 4;
	}
	delta /= 4;                                     /* (bytes a Blt buffer line, said in pixels from here) */
	if (op == BltVideoToBuffer || op == BltVideoToVideo) {
		if (sx + w > c->fb_width || sy + h > c->fb_height) {
			return EFI_INVALID_PARAMETER;
		}
	}
	if (op != BltVideoToBuffer && (dx + w > c->fb_width || dy + h > c->fb_height)) {
		return EFI_INVALID_PARAMETER;
	}
	for (uint64_t y = 0; y < h; y++) {
		/* (screen to screen upwards in rows when they overlap downwards) */
		uint64_t row = op == BltVideoToVideo && dy > sy ? h - 1 - y : y;
		for (uint64_t x = 0; x < w; x++) {
			uint64_t col = op == BltVideoToVideo && dy == sy && dx > sx ? w - 1 - x : x;
			switch (op) {
			case BltVideoFill:
				fb[(dy + row) * stride + dx + col] = blt[0];
				break;
			case BltVideoToBuffer:
				blt[(dy + row) * delta + dx + col] = fb[(sy + row) * stride + sx + col];
				break;
			case BltBufferToVideo:
				fb[(dy + row) * stride + dx + col] = blt[(sy + row) * delta + sx + col];
				break;
			default:
				fb[(dy + row) * stride + dx + col] = fb[(sy + row) * stride + sx + col];
				break;
			}
		}
	}
	return EFI_SUCCESS;
}

/* --- text: out to the UART, in from nowhere ------------------------------------------------------------------ */
static struct {
	int32_t max_mode, mode, attribute, cursor_column, cursor_row;
	uint8_t cursor_visible;
} text_mode = { 1, 0, 7, 0, 0, 0 };

static efi_status con_output_string(efi_simple_text_output *self, const char16 *s)
{
	(void)self;
	while (s && *s) {
		putc_(*s < 128 ? (char)*s : '?');
		keep_char(*s < 128 ? (char)*s : '?');
		s++;
	}
	return EFI_SUCCESS;
}

static efi_status con_reset(efi_simple_text_output *self, int extended)
{
	(void)self;
	(void)extended;
	return EFI_SUCCESS;
}

static efi_status con_test_string(efi_simple_text_output *self, const char16 *s)
{
	(void)self;
	(void)s;
	return EFI_SUCCESS;
}

static efi_status con_query_mode(efi_simple_text_output *self, uint64_t mode, uint64_t *columns, uint64_t *rows)
{
	(void)self;
	if (mode != 0) {
		return EFI_UNSUPPORTED;
	}
	if (columns) {
		*columns = 80;
	}
	if (rows) {
		*rows = 25;
	}
	return EFI_SUCCESS;
}

static efi_status con_set_mode(efi_simple_text_output *self, uint64_t mode)
{
	(void)self;
	return mode == 0 ? EFI_SUCCESS : EFI_UNSUPPORTED;
}

static efi_status con_set_attribute(efi_simple_text_output *self, uint64_t attribute)
{
	(void)self;
	text_mode.attribute = (int32_t)attribute;
	return EFI_SUCCESS;
}

static efi_status con_clear_screen(efi_simple_text_output *self)
{
	(void)self;
	return EFI_SUCCESS;
}

static efi_status con_set_cursor_position(efi_simple_text_output *self, uint64_t column, uint64_t row)
{
	(void)self;
	text_mode.cursor_column = (int32_t)column;
	text_mode.cursor_row = (int32_t)row;
	return EFI_SUCCESS;
}

static efi_status con_enable_cursor(efi_simple_text_output *self, int visible)
{
	(void)self;
	text_mode.cursor_visible = (uint8_t)visible;
	return EFI_SUCCESS;
}

static efi_status conin_reset(efi_simple_text_input *self, int extended)
{
	(void)self;
	(void)extended;
	return EFI_SUCCESS;
}

static efi_status conin_read_key_stroke(efi_simple_text_input *self, efi_input_key *key)
{
	(void)self;
	(void)key;
	return EFI_NOT_READY;
}

/* MediaTek's watchdog and reset unit, its registers as Linux's mtk_wdt has them */
#define MTK_WDT_MODE            0x00
#define MTK_WDT_MODE_KEY        0x22000000u
#define MTK_WDT_ON              (1u << 0)
#define MTK_WDT_IRQ             (1u << 3)
#define MTK_WDT_SWRST           0x14
#define MTK_WDT_SWRST_KEY       0x1209u

/* --- the runtime services: reset, through PSCI --------------------------------------------------------------- */
static void rt_reset_system(int type, efi_status status, uint64_t size, const void *data)
{
	(void)status;
	uint64_t fn = type == 2 ? 0x84000008 /* SYSTEM_OFF */ : 0x84000009 /* SYSTEM_RESET */;

	puts_(type == 2 ? "OpenDuet: power off asked\n" : "OpenDuet: reset asked\n");
	/* (reset data "now": asked by somebody who is looking, so nothing is kept on the screen to be read) */
	if (uart == NULL && screen_there() && !(size == 4 && data != NULL && ((const char *)data)[0] == 'n' && ((const char *)data)[1] == 'o' && ((const char *)data)[2] == 'w')) {
		/* (no serial port: the screen, the loader's last lines on it, kept a minute to be read before it goes) */
		show_text("The loader asked for a restart", SPLASH_WHITE);
		for (unsigned n = 1; n <= KEPT_LINES; n++) {
			if (kept[(kept_line + n) % KEPT_LINES][0] != '\0') {
				show_text(kept[(kept_line + n) % KEPT_LINES], SPLASH_GREY);
			}
		}
		uint64_t freq = READ_SYSREG(CNTFRQ_EL0), from = READ_SYSREG(CNTVCT_EL0);
		while (READ_SYSREG(CNTVCT_EL0) - from < 60 * freq) {
		}
	}
	if (psci_hvc) {
		if (type == 1) duet_hvc(0xc4000012 /* SYSTEM_RESET2 warm */, 0, 0, 0);
		duet_hvc(fn, 0, 0, 0);
	} else {
		if (type == 1) duet_smc(0xc4000012 /* SYSTEM_RESET2 warm */, 0, 0, 0);
		duet_smc(fn, 0, 0, 0);
	}
	/* The firmware came back: a phone from before PSCI. Then as Linux did it there: the register that keeps the power on
	 * let go (a Snapdragon's, msm-poweroff; the PMIC restarts the phone, or not, as it was told), or the reset unit asked
	 * (a MediaTek's, mtk_wdt). */
	if (board[BOARD_PS_HOLD]) {
		*(volatile uint32_t *)(uintptr_t)board[BOARD_PS_HOLD] = 0;
		bs_stall(1000000);
	}
	if (board[BOARD_MTK_WATCHDOG] && type != 2) {
		volatile uint32_t *r = (volatile uint32_t *)(uintptr_t)board[BOARD_MTK_WATCHDOG];
		r[MTK_WDT_MODE / 4] = (r[MTK_WDT_MODE / 4] & ~MTK_WDT_IRQ) | MTK_WDT_MODE_KEY;
		for (int i = 0; i < 200; i++) {
			r[MTK_WDT_SWRST / 4] = MTK_WDT_SWRST_KEY;
			bs_stall(5000);
		}
	}
	puts_("OpenDuet: the firmware does not do it: hold the power key\n");
	show_text("Hold the power key", SPLASH_WHITE);
	for (;;) {
		__asm__ volatile ("wfe");
	}
}

NOT_HERE(rt_set_time, void *t)
NOT_HERE(rt_get_wakeup_time, uint8_t *e, uint8_t *p, void *t)
NOT_HERE(rt_set_wakeup_time, uint8_t e, void *t)
NOT_HERE(rt_set_virtual_address_map, uint64_t s, uint64_t d, uint32_t v, efi_memory_descriptor *m)
NOT_HERE(rt_convert_pointer, uint64_t d, void **a)
NOT_HERE(rt_get_next_high_monotonic_count, uint32_t *c)
NOT_HERE(rt_update_capsule, void **c, uint64_t n, uint64_t s)
NOT_HERE(rt_query_capsule_capabilities, void **c, uint64_t n, uint64_t *m, int *r)
NOT_HERE(rt_query_variable_info, uint32_t a, uint64_t *m, uint64_t *r, uint64_t *s)

/* --- the clock: the time OpenCore packed the image, and the counter since OpenDuet started ---------------------
 * A phone gives OpenDuet no clock it can read; `opencore boot` packs the image right before it sends it, so this
 * is the time to within the seconds the sending took. Darwin's loader hands it to the kernel (boot-epoch). */
static uint64_t started_count;

typedef struct {
	uint16_t year;
	uint8_t month, day, hour, minute, second, pad1;
	uint32_t nanosecond;
	int16_t timezone;
	uint8_t daylight, pad2;
} efi_time;

static efi_status rt_get_time(void *time, void *capabilities)
{
	struct duet_config *c = &duet_config;
	efi_time *t = time;

	(void)capabilities;
	if (t == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	if (c->epoch == 0) {
		return EFI_UNSUPPORTED;
	}
	uint64_t freq = READ_SYSREG(CNTFRQ_EL0), ticks = READ_SYSREG(CNTVCT_EL0) - started_count;
	uint64_t secs = c->epoch + (freq ? ticks / freq : 0);
	/* days since 1970 to a date (Howard Hinnant's civil_from_days) */
	int64_t z = (int64_t)(secs / 86400) + 719468, era = z / 146097;
	uint64_t doe = (uint64_t)(z - era * 146097);
	uint64_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
	uint64_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100), mp = (5 * doy + 2) / 153;
	uint64_t day = doy - (153 * mp + 2) / 5 + 1, month = mp < 10 ? mp + 3 : mp - 9;
	memset(t, 0, sizeof(*t));
	t->year = (uint16_t)(yoe + era * 400 + (month <= 2));
	t->month = (uint8_t)month;
	t->day = (uint8_t)day;
	t->hour = (uint8_t)(secs % 86400 / 3600);
	t->minute = (uint8_t)(secs % 3600 / 60);
	t->second = (uint8_t)(secs % 60);
	t->timezone = 0x7FF;                    /* (unspecified: the time is UTC) */
	return EFI_SUCCESS;
}

/* --- the variables: kept in RAM for this boot, an NVRAM with no flash behind it ----------------------------------
 * As OpenCore's NVRAM > Add: boot-args, under Apple's GUID, is there from the start (the payload's command line);
 * a program may set its own. Nothing is written anywhere: a restart forgets them all. */
#define VARIABLES 16
#define VARIABLE_NAME 64
#define VARIABLE_DATA 1024
static struct {
	efi_guid guid;
	char16 name[VARIABLE_NAME];
	uint32_t attributes, size;
	uint8_t data[VARIABLE_DATA];
	uint8_t used;
} variables[VARIABLES];
static const efi_guid apple_guid = { 0x7C436110, 0xAB2A, 0x4BBB, { 0xA8, 0x80, 0xFE, 0x41, 0x99, 0x5C, 0x9F, 0x82 } };

static size_t name_length(const char16 *s)
{
	size_t n = 0;

	while (s[n]) {
		n++;
	}
	return n;
}

static int name_same(const char16 *a, const char16 *b)
{
	while (*a && *a == *b) {
		a++;
		b++;
	}
	return *a == *b;
}

static int variable_find(const char16 *name, const efi_guid *guid)
{
	for (int i = 0; i < VARIABLES; i++) {
		if (variables[i].used && bytes_same(&variables[i].guid, guid, sizeof(*guid)) &&
		    name_same(variables[i].name, name)) {
			return i;
		}
	}
	return -1;
}

static efi_status rt_get_variable(const char16 *name, const efi_guid *guid, uint32_t *attributes, uint64_t *size,
    void *data)
{
	if (name == NULL || guid == NULL || size == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	int i = variable_find(name, guid);
	if (i < 0) {
		return EFI_NOT_FOUND;
	}
	if (*size < variables[i].size) {
		*size = variables[i].size;
		return EFI_BUFFER_TOO_SMALL;
	}
	if (data == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	memcpy(data, variables[i].data, variables[i].size);
	*size = variables[i].size;
	if (attributes) {
		*attributes = variables[i].attributes;
	}
	return EFI_SUCCESS;
}

static efi_status rt_set_variable(const char16 *name, const efi_guid *guid, uint32_t attributes, uint64_t size,
    const void *data)
{
	if (name == NULL || guid == NULL || name[0] == 0 || (size && data == NULL)) {
		return EFI_INVALID_PARAMETER;
	}
	int i = variable_find(name, guid);
	if (size == 0 || attributes == 0) {             /* (deleted) */
		if (i < 0) {
			return EFI_NOT_FOUND;
		}
		variables[i].used = 0;
		return EFI_SUCCESS;
	}
	if (size > VARIABLE_DATA || name_length(name) >= VARIABLE_NAME) {
		return EFI_OUT_OF_RESOURCES;
	}
	for (int j = 0; i < 0 && j < VARIABLES; j++) {
		if (!variables[j].used) {
			i = j;
		}
	}
	if (i < 0) {
		return EFI_OUT_OF_RESOURCES;
	}
	memcpy(&variables[i].guid, guid, sizeof(*guid));
	memcpy(variables[i].name, name, (name_length(name) + 1) * sizeof(char16));
	memcpy(variables[i].data, data, size);
	variables[i].size = (uint32_t)size;
	variables[i].attributes = attributes;
	variables[i].used = 1;
	return EFI_SUCCESS;
}

/* the variable after NAME and GUID (the first for an empty NAME), into them */
static efi_status rt_get_next_variable_name(uint64_t *size, char16 *name, efi_guid *guid)
{
	int from = 0;

	if (size == NULL || name == NULL || guid == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	if (name[0]) {
		int at = variable_find(name, guid);
		if (at < 0) {
			return EFI_INVALID_PARAMETER;
		}
		from = at + 1;
	}
	for (int i = from; i < VARIABLES; i++) {
		if (!variables[i].used) {
			continue;
		}
		uint64_t need = (name_length(variables[i].name) + 1) * sizeof(char16);
		if (*size < need) {
			*size = need;
			return EFI_BUFFER_TOO_SMALL;
		}
		memcpy(name, variables[i].name, need);
		memcpy(guid, &variables[i].guid, sizeof(*guid));
		*size = need;
		return EFI_SUCCESS;
	}
	return EFI_NOT_FOUND;
}

/* boot-args from the payload's command line, as OpenCore puts NVRAM > Add's there */
static void variables_from(const char *cmdline, uint32_t size)
{
	static const char16 boot_args[] = u"boot-args";

	while (size && cmdline[size - 1] == '\0') {
		size--;
	}
	if (size) {
		rt_set_variable(boot_args, &apple_guid, 7 /* non-volatile, boot and runtime */, size, cmdline);
	}
}

/* --- the tables ----------------------------------------------------------------------------------------------- */
static efi_boot_services bs;
static efi_runtime_services rt;
static efi_simple_text_output con_out;
static efi_simple_text_input con_in;
/* (none of the runtime services is there once the memory is the system's: it is told so, and does not call them) */
static efi_rt_properties rt_properties = { 1, sizeof(efi_rt_properties), 0 };
static const char16 vendor[] = u"OpenDuet (Darwin OpenCore)";

static void tables_build(const uint8_t *dtb)
{
	static const efi_guid dtb_guid = EFI_DTB_TABLE_GUID, rt_properties_guid = EFI_RT_PROPERTIES_GUID;
	static const efi_guid log_guid = DUET_LOG_TABLE_GUID;

	bs.hdr.signature = 0x56524553544f4f42ULL;       /* "BOOTSERV" */
	bs.hdr.revision = (2 << 16) | 70;
	bs.hdr.header_size = sizeof(bs);
	bs.raise_tpl = bs_raise_tpl;
	bs.restore_tpl = bs_restore_tpl;
	bs.allocate_pages = bs_allocate_pages;
	bs.free_pages = bs_free_pages;
	bs.get_memory_map = bs_get_memory_map;
	bs.allocate_pool = bs_allocate_pool;
	bs.free_pool = bs_free_pool;
	bs.create_event = bs_create_event;
	bs.set_timer = bs_set_timer;
	bs.wait_for_event = bs_wait_for_event;
	bs.signal_event = bs_signal_event;
	bs.close_event = bs_close_event;
	bs.check_event = bs_check_event;
	bs.install_protocol_interface = bs_install_protocol_interface;
	bs.reinstall_protocol_interface = bs_reinstall_protocol_interface;
	bs.uninstall_protocol_interface = bs_uninstall_protocol_interface;
	bs.handle_protocol = bs_handle_protocol;
	bs.register_protocol_notify = bs_register_protocol_notify;
	bs.locate_handle = bs_locate_handle;
	bs.locate_device_path = bs_locate_device_path;
	bs.install_configuration_table = bs_install_configuration_table;
	bs.load_image = bs_load_image;
	bs.start_image = bs_start_image;
	bs.exit = bs_exit;
	bs.unload_image = bs_unload_image;
	bs.exit_boot_services = bs_exit_boot_services;
	bs.get_next_monotonic_count = bs_get_next_monotonic_count;
	bs.stall = bs_stall;
	bs.set_watchdog_timer = bs_set_watchdog_timer;
	bs.connect_controller = bs_connect_controller;
	bs.disconnect_controller = bs_disconnect_controller;
	bs.open_protocol = bs_open_protocol;
	bs.close_protocol = bs_close_protocol;
	bs.open_protocol_information = bs_open_protocol_information;
	bs.protocols_per_handle = bs_protocols_per_handle;
	bs.locate_handle_buffer = bs_locate_handle_buffer;
	bs.locate_protocol = bs_locate_protocol;
	bs.install_multiple_protocol_interfaces = bs_install_multiple;
	bs.uninstall_multiple_protocol_interfaces = bs_uninstall_multiple;
	bs.calculate_crc32 = bs_calculate_crc32;
	bs.copy_mem = bs_copy_mem;
	bs.set_mem = bs_set_mem;
	bs.create_event_ex = bs_create_event_ex;
	bs_calculate_crc32(&bs, sizeof(bs), &bs.hdr.crc32);

	rt.hdr.signature = 0x56524553544e5552ULL;       /* "RUNTSERV" */
	rt.hdr.revision = (2 << 16) | 70;
	rt.hdr.header_size = sizeof(rt);
	rt.get_time = rt_get_time;
	rt.set_time = rt_set_time;
	rt.get_wakeup_time = rt_get_wakeup_time;
	rt.set_wakeup_time = rt_set_wakeup_time;
	rt.set_virtual_address_map = rt_set_virtual_address_map;
	rt.convert_pointer = rt_convert_pointer;
	rt.get_variable = rt_get_variable;
	rt.get_next_variable_name = rt_get_next_variable_name;
	rt.set_variable = rt_set_variable;
	rt.get_next_high_monotonic_count = rt_get_next_high_monotonic_count;
	rt.reset_system = rt_reset_system;
	rt.update_capsule = rt_update_capsule;
	rt.query_capsule_capabilities = rt_query_capsule_capabilities;
	rt.query_variable_info = rt_query_variable_info;
	bs_calculate_crc32(&rt, sizeof(rt), &rt.hdr.crc32);

	con_out.reset = con_reset;
	con_out.output_string = con_output_string;
	con_out.test_string = con_test_string;
	con_out.query_mode = con_query_mode;
	con_out.set_mode = con_set_mode;
	con_out.set_attribute = con_set_attribute;
	con_out.clear_screen = con_clear_screen;
	con_out.set_cursor_position = con_set_cursor_position;
	con_out.enable_cursor = con_enable_cursor;
	con_out.mode = (void *)&text_mode;
	con_in.reset = conin_reset;
	con_in.read_key_stroke = conin_read_key_stroke;
	bs_create_event(0, 0, NULL, NULL, &con_in.wait_for_key);

	struct duet_config *c = &duet_config;
	if (c->fb_base && c->fb_bpp == 32) {
		gop_info.version = 0;
		gop_info.width = c->fb_width;
		gop_info.height = c->fb_height;
		gop_info.pixel_format = PixelBlueGreenRedReserved8BitPerColor;
		gop_info.pixels_per_scanline = c->fb_stride;
		gop_mode.max_mode = 1;
		gop_mode.mode = 0;
		gop_mode.info = &gop_info;
		gop_mode.size_of_info = sizeof(gop_info);
		gop_mode.fb_base = c->fb_base;
		gop_mode.fb_size = (uint64_t)c->fb_stride * c->fb_height * 4;
		gop.query_mode = gop_query_mode;
		gop.set_mode = gop_set_mode;
		gop.blt = gop_blt;
		gop.mode = &gop_mode;
	}

	st.hdr.signature = 0x5453595320494249ULL;       /* "IBI SYST" */
	st.hdr.revision = (2 << 16) | 70;
	st.hdr.header_size = sizeof(st);
	st.firmware_vendor = vendor;
	st.firmware_revision = 0x00010000;
	st.console_in_handle = &con_in;
	st.con_in = &con_in;
	st.console_out_handle = &con_out;
	st.con_out = &con_out;
	st.standard_error_handle = &con_out;
	st.std_err = &con_out;
	st.rt = &rt;
	st.bs = &bs;
	st.tables = config_tables;
	bs_install_configuration_table(&dtb_guid, (void *)(uintptr_t)dtb);
	bs_install_configuration_table(&rt_properties_guid, &rt_properties);
	bs_install_configuration_table(&log_guid, &duet_log);
}

/* --- the payload, and the program in it ------------------------------------------------------------------------ */
#define PAYLOAD_MAGIC   0x50554e58u     /* "XNUP" */

static const uint8_t *payload_entry(const uint8_t *payload, const char *name, uint32_t *size)
{
	uint32_t total = *(const uint32_t *)(payload + 4);
	uint64_t at = 8, end = 8 + (uint64_t)total;

	while (at + 24 <= end) {
		const char *entry = (const char *)payload + at;
		uint32_t length = *(const uint32_t *)(payload + at + 16);
		if (entry[0] == '\0') {
			break;
		}
		at += 24;
		if (length > end - at) {
			return NULL;            /* (an entry that runs past the payload's end: a payload cut short) */
		}
		if (bytes_same(entry, name, cstrlen(name) + 1)) {
			*size = length;
			return payload + at;
		}
		at += ((uint64_t)length + 15) & ~15ULL;
	}
	return NULL;
}

static uint16_t le16(const uint8_t *p)
{
	return (uint16_t)(p[0] | p[1] << 8);
}

static uint32_t le32(const uint8_t *p)
{
	return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static uint64_t le64(const uint8_t *p)
{
	return le32(p) | (uint64_t)le32(p + 4) << 32;
}

/* a PE32+ program for arm64 laid out in memory and relocated there; its entry, or 0 */
static uint64_t load_pe(const uint8_t *file, uint32_t size)
{
	if (size < 0x40 || file[0] != 'M' || file[1] != 'Z') {
		fail("loader.efi: not a PE file", size);
	}
	const uint8_t *pe = file + le32(file + 0x3c);
	if (pe + 24 > file + size || !bytes_same(pe, "PE\0\0", 4) || le16(pe + 4) != 0xaa64) {
		fail("loader.efi: not a PE32+ program for arm64", le16(pe + 4));
	}
	uint16_t sections = le16(pe + 6), opt_size = le16(pe + 20);
	const uint8_t *opt = pe + 24;
	if (le16(opt) != 0x20b) {
		fail("loader.efi: not PE32+", le16(opt));
	}
	uint32_t entry = le32(opt + 16), image_size = le32(opt + 56), headers = le32(opt + 60);
	uint64_t image_base = le64(opt + 24);
	uint32_t reloc_rva = 0, reloc_size = 0;
	/* (every table read inside the file, every address inside the image: a damaged file stops here, it never has
	 * OpenDuet write outside the memory it was given) */
	if (opt + opt_size + (uint64_t)sections * 40 > file + size || image_size == 0 || entry >= image_size) {
		fail("loader.efi: its headers are damaged", size);
	}
	if (opt_size >= 112 + 6 * 8 && le32(opt + 108) > 5) {
		reloc_rva = le32(opt + 112 + 5 * 8);
		reloc_size = le32(opt + 112 + 5 * 8 + 4);
		if ((uint64_t)reloc_rva + reloc_size > image_size) {
			fail("loader.efi: its relocations are outside the image", reloc_rva);
		}
	}
	uint64_t at;
	if (bs_allocate_pages(AllocateAnyPages, EfiLoaderCode, (image_size + PAGE - 1) / PAGE, &at) != EFI_SUCCESS) {
		fail("loader.efi: no room for it", image_size);
	}
	uint8_t *mem = (uint8_t *)(uintptr_t)at;
	memset(mem, 0, image_size);
	memcpy(mem, file, headers < size ? headers : size);
	const uint8_t *sh = opt + opt_size;
	for (uint16_t i = 0; i < sections; i++, sh += 40) {
		uint32_t vsize = le32(sh + 8), rva = le32(sh + 12), raw = le32(sh + 16), raw_at = le32(sh + 20);
		uint32_t n = raw < vsize || vsize == 0 ? raw : vsize;
		if ((uint64_t)rva + n > image_size || (uint64_t)raw_at + n > size) {
			fail("loader.efi: a section outside the image", i);
		}
		memcpy(mem + rva, file + raw_at, n);
	}
	uint64_t delta = at - image_base;
	for (uint32_t off = 0; reloc_size && off + 8 <= reloc_size; ) {
		const uint8_t *block = mem + reloc_rva + off;
		uint32_t page = le32(block), length = le32(block + 4);
		if (length < 8 || length > reloc_size - off) {
			break;
		}
		for (uint32_t k = 8; k + 2 <= length; k += 2) {
			uint16_t e = le16(block + k);
			if (e >> 12 == 10) {                            /* IMAGE_REL_BASED_DIR64 */
				uint64_t where = (uint64_t)page + (e & 0xfff);
				if (where + 8 > image_size) {
					fail("loader.efi: a relocation outside the image", where);
				}
				uint64_t *p = (uint64_t *)(mem + where);
				*p += delta;
			}
		}
		off += length;
	}
	/* what was written as data is to be fetched as instructions */
	const uint64_t line = CACHE_LINE;
	for (uint64_t p = at; p < at + image_size; p += line) {
		__asm__ volatile ("dc cvau, %0" : : "r"(p) : "memory");
	}
	__asm__ volatile ("dsb ish\n ic iallu\n dsb ish\n isb" : : : "memory");
	loaded_image.revision = 0x1000;
	loaded_image.system_table = &st;
	loaded_image.image_base = mem;
	loaded_image.image_size = image_size;
	loaded_image.image_code_type = EfiLoaderCode;
	loaded_image.image_data_type = EfiLoaderData;
	return at + entry;
}

/* --- the USB controller ABL left running ------------------------------------------------------------------------ */
/* ABL's fastboot leaves its DWC3 controller running, its event buffer and transfers in ABL's memory, which is free RAM
 * here and soon the kernel's: an event on the cable (the host letting go, a bus reset) was written there by the
 * controller and the kernel found a freed zone element changed ("element modified after free"). Halted (DCTL's
 * run/stop off, until DSTS says halted) and its event buffer taken from it; the stock UEFI does the same when its USB
 * driver starts. A controller that does not say it is a DWC3 is left alone.
 *
 * The first one in the tree only, the phone's main port: ABL starts no other. A second one
 * may have no clock then, and a read of its registers never comes back. */

/* whether the controller has no power or no clock, as far as its driver's steps say where that is seen (the registers they
 * wait for, whose bit 31 says it): its own registers must not be read then */
static int usb_off_already(const uint8_t *entry, uint32_t size)
{
	const struct usb_step *s = (const struct usb_step *)(entry + sizeof(struct usb_recipe));
	uint32_t now;

	if (!usb_recipe_good(entry, size)) {
		return 0;
	}
	for (uint32_t i = 0; i < ((const struct usb_recipe *)entry)->count; i++, s++) {
		if (s->what == 4 && s->mask == 1u << 31 && (!duet_probe(s->address, &now) || (now & s->mask) != s->value)) {
			return 1;
		}
	}
	return 0;
}

static void usb_stop(uint64_t base)
{
	volatile uint32_t *r = (volatile uint32_t *)(uintptr_t)base;

	say("USB controller", base);            /* (before the first read: should that hang, the log says where) */
	uint32_t id;
	if (!duet_probe(base + DWC3_GSNPSID, &id)) {
		say("  does not answer: left alone", 0);
		return;
	}
	uint32_t kind = id >> 16;
	say("  its id", id);
	if (kind != 0x5533 && kind != 0x3331 && kind != 0x3332) {
		say("  not a DWC3: left alone", 0);
		return;
	}
	if (((r[DWC3_GCTL / 4] >> 12) & 3) == 2) {             /* (device mode: ABL's fastboot) */
		r[DWC3_DCTL / 4] &= ~(1u << 31);
		uint64_t freq = READ_SYSREG(CNTFRQ_EL0), from = READ_SYSREG(CNTVCT_EL0);
		while (!(r[DWC3_DSTS / 4] & (1u << 22)) && READ_SYSREG(CNTVCT_EL0) - from < freq / 10) {
		}
		say("  halted", (r[DWC3_DSTS / 4] >> 22) & 1);
	}
	r[DWC3_GEVNTSIZ / 4] = 1u << 31;                         /* (its interrupt masked, no room) */
	r[DWC3_GEVNTADRLO / 4] = 0;
	r[DWC3_GEVNTADRHI / 4] = 0;
}

/* --- the start ------------------------------------------------------------------------------------------------- */
void duet_main(const uint8_t *dtb, uint8_t *base)
{
	struct duet_config *c = &duet_config;
	uint64_t image_bytes = (uint64_t)(_image_end - _head);
	const uint8_t *payload = NULL;
	uint64_t payload_size = 0;

	started_count = READ_SYSREG(CNTVCT_EL0);
	if (be32(dtb) == 0xd00dfeed && be32(dtb + 4) <= TREE_MOST) {
		static uint64_t levels[BOARD_LEVELS];

		duet_board(dtb, be32(dtb + 4), board, levels);
		screen_from_tree();
	}
	screen_from_layers();
	screen_start();
	step();                                 /* 1: it runs, and the screen is where it was said to be */
	if (be32(dtb) != 0xd00dfeed) {
		fail("no device tree in x0", (uint64_t)(uintptr_t)dtb);
	}
	read_tree(dtb);
	step();                                 /* 2: the tree read */
	uart_8250 = c->uart_base == 0 && board[BOARD_SERIAL_8250] != 0;
	uart = (volatile uint32_t *)(uintptr_t)(uart_8250 ? board[BOARD_SERIAL_8250] :
	    c->uart_base ? c->uart_base : board[BOARD_SERIAL_PL011]);
	/* Qualcomm's hypervisor (Haven, now Gunyah) keeps a watchdog for the system ABL starts, one Linux feeds
	 * (drivers/virt/haven/hh_virt_wdt.c). Nothing here or in the loader feeds it, and it reset the phone some seconds
	 * after the loader's screen: stopped, as the stock UEFI leaves it. Its control's bit 1 is reserved and set. */
	if (hyp_watchdog) {
		say("hypervisor watchdog stopped", duet_smc(0x86000005, 2, 0, 0));
	}
	/* (MediaTek's LK starts the watchdog for Linux to feed, some 30 s: stopped, as mtk_wdt stops it) */
	if (board[BOARD_MTK_WATCHDOG]) {
		volatile uint32_t *r = (volatile uint32_t *)(uintptr_t)board[BOARD_MTK_WATCHDOG];
		uint32_t mode = r[MTK_WDT_MODE / 4];

		say("MediaTek's watchdog, its mode", mode);
		r[MTK_WDT_MODE / 4] = (mode & ~MTK_WDT_ON) | MTK_WDT_MODE_KEY;
		__asm__ volatile ("dsb sy" ::: "memory");
		say("  stopped, its mode", r[MTK_WDT_MODE / 4]);
	}
	step();                                 /* 3: what ABL left running stopped */

	say("started at", (uint64_t)(uintptr_t)base);
	say("device tree at", (uint64_t)(uintptr_t)dtb);
	say("EL", READ_SYSREG(CurrentEL) >> 2);
	if (c->payload_offset) {
		payload = base + c->payload_offset;
		if (*(const uint32_t *)payload != PAYLOAD_MAGIC) {
			fail("no payload behind the image, at", (uint64_t)(uintptr_t)payload);
		}
		payload_size = 8 + (uint64_t)*(const uint32_t *)(payload + 4);
		image_bytes = c->payload_offset + payload_size;
	}
	if (ram_count == 0) {
		fail("the tree has no memory node", 0);
	}
	if (c->flags & DUET_IN_RAMDISK) {
		/* (read with the MMU off: it must be in the RAM, and aligned) */
		if (initrd_base == 0 || initrd_end < initrd_base + 8) {
			fail("the bootloader gave no RAM disk (linux,initrd-start), where the payload is", initrd_base);
		}
		if ((initrd_base & 15) || !touches_ram(initrd_base, initrd_base + 8)) {
			fail("the RAM disk is not at an address of the RAM", initrd_base);
		}
		payload = (const uint8_t *)(uintptr_t)initrd_base;
		if (*(const uint32_t *)payload != PAYLOAD_MAGIC) {
			fail("the RAM disk is not the payload, at", initrd_base);
		}
		payload_size = 8 + (uint64_t)*(const uint32_t *)(payload + 4);
		if (payload_size > initrd_end - initrd_base) {
			fail("the RAM disk was cut short, its bytes", initrd_end - initrd_base);
		}
		say("payload in the RAM disk at", initrd_base);
	}
	if (usb_dwc3) {
		uint32_t usb_size = 0;
		const uint8_t *usb = payload ? payload_entry(payload, "usb-driver", &usb_size) : NULL;

		if (usb_off_already(usb, usb_size)) {
			say("USB controller: nobody left it on", usb_dwc3);
		} else {
			usb_stop(usb_dwc3);
		}
	}
	for (unsigned i = 0; i < ram_count; i++) {
		usable[usable_count].base = (ram[i].base + PAGE - 1) & ~(PAGE - 1);
		usable[usable_count++].end = ram[i].end & ~(PAGE - 1);
	}
	for (unsigned i = 0; i < reserved_count; i++) {
		/* (the RAM disk itself, which some bootloaders reserve, is free once the payload is copied from it) */
		if ((c->flags & DUET_IN_RAMDISK) && reserved[i].base >= (initrd_base & ~(PAGE - 1)) &&
		    reserved[i].end <= ((initrd_end + PAGE - 1) & ~(PAGE - 1))) {
			continue;
		}
		subtract(reserved[i].base, reserved[i].end);
	}
	/* (the screen, where the tree does not reserve it: nobody's memory) */
	if (c->fb_base) {
		subtract(c->fb_base, c->fb_base + (uint64_t)c->fb_stride * c->fb_height * (c->fb_bpp / 8));
	}
	if (screen_told) {
		subtract(screen_told, screen_told + (uint64_t)c->fb_stride * c->fb_height * 4);
	}
	if ((c->flags & DUET_IN_RAMDISK) && !is_usable(initrd_base, initrd_base + payload_size)) {
		fail("the RAM disk is in memory the tree reserves", initrd_base);
	}
	say("RAM ranges", ram_count);
	say("reserved regions", reserved_count);
	map_all();
	step();                                 /* 4: the MMU on */
	say("MMU on, page tables", tables_used);

	map_build(dtb, base, image_bytes);
	if (payload) {
		uint64_t to = c->payload_base, to_end = c->payload_base + c->payload_max;
		uint64_t me = (uint64_t)(uintptr_t)base, me_end = me + image_bytes;
		uint64_t tree = (uint64_t)(uintptr_t)dtb, tree_end = tree + be32(dtb + 4);
		if (to < me_end && to_end > me) {
			fail("the bootloader put OpenDuet where the payload goes, at", me);
		}
		if (to < tree_end && to_end > tree) {
			fail("the bootloader put the device tree where the payload goes, at", tree);
		}
		if (payload_size > c->payload_max ||
		    !map_take(c->payload_base, c->payload_max / PAGE, EfiLoaderData)) {
			fail("the payload's place is not free RAM on this phone", c->payload_base);
		}
		memmove((void *)(uintptr_t)c->payload_base, payload, payload_size);
		payload = (const uint8_t *)(uintptr_t)c->payload_base;
		say("payload at", c->payload_base);
	}
	step();                                 /* 5: the payload in its place */
	random_find();
	say("random numbers (0 none, 1 the processor's, 2 the firmware's)", random_from);
	tables_build(dtb);
	ufs_start();
	step();                                 /* 6: the UEFI's tables, the storage */
	if (payload) {
		uint32_t cmdline_size = 0;
		const uint8_t *cmdline = payload_entry(payload, "cmdline", &cmdline_size);
		if (cmdline) {
			variables_from((const char *)cmdline, cmdline_size);
		}
		uint32_t usb_size = 0;
		const uint8_t *usb = payload_entry(payload, "usb-driver", &usb_size);
		usb_find(usb, usb_size);
	}

	uint32_t loader_size = 0;
	const uint8_t *loader = payload ? payload_entry(payload, "loader.efi", &loader_size) : NULL;
	if (loader == NULL) {
		fail("no loader.efi in the payload", 0);
	}
	uint64_t entry = load_pe(loader, loader_size);
	loaded_image.parent_handle = NULL;
	/* the payload's command line as the program's LoadOptions, UTF-16, as a UEFI shell gives a program its
	 * arguments (Linux's stub reads them; Darwin's loader reads the payload's own) */
	if (payload) {
		static char16 options[1024];
		uint32_t size = 0, n = 0;
		const uint8_t *cmdline = payload_entry(payload, "cmdline", &size);
		while (cmdline && n < size && n < 1023 && cmdline[n]) {
			options[n] = cmdline[n];
			n++;
		}
		if (n) {
			options[n] = 0;
			loaded_image.load_options = options;
			loaded_image.load_options_size = (n + 1) * sizeof(char16);
		}
	}
	step();                                 /* 7: the loader loaded */
	say("loader.efi at", (uint64_t)(uintptr_t)loaded_image.image_base);
	/* (the loader runs on these; the kernel's atomic instructions are ARMv8.1's, and its interrupts a GICv3's) */
	if (((READ_SYSREG(ID_AA64ISAR0_EL1) >> 20) & 15) == 0) {
		say("this processor has no atomic instructions (ARMv8.0): the kernel needs an ARMv8.2 one. MIDR",
		    READ_SYSREG(MIDR_EL1));
	}
	step();                                 /* 8: and started */
	efi_status status = duet_call_image(&image_handle, &st, entry);
	fail("the loader returned", status);
}
