/* Part of the loader (included by loader.c, not compiled alone): the picker: what to start, chosen with the keys. */
/*
 * OpenCore's picker on a phone. Where Darwin starts in recovery's place (volume up + power), this asks first: Darwin,
 * Darwin verbose or safe, Android, or off. The volume keys move, power chooses; with no key touched the first one
 * starts when the time is up.
 *
 * Only for a payload that says picker=SECONDS and where the keys are, pickerkeys=CORE,CNFG,OBSERVER,EE,PON,UP (in
 * hexadecimal: the SoC file's spmi { } and the board file's buttons { }). Where they cannot be read there is no picker.
 *
 * The keys are read as the kernel's driver reads them (drivers/board/buttons.c has what each register is, and why):
 * power and volume down are inputs of a PMIC's power-on block, volume up a PMIC GPIO, both on the SPMI bus behind the
 * SoC's PMIC arbiter (versions 5 and 7; 7 as the kernel's spmi.h maps it -- chenfeng's, 896 channels, is one).
 * READS ONLY: the one thing written is the arbiter's command word that asks
 * for a read; nothing is written to a PMIC.
 */
#include "../../../../boot/opencore/Platform/OpenDuet/Splash.h"

#define KEY_POWER       1u
#define KEY_UP          2u
#define KEY_DOWN        4u

static void usb_poll_command(void);            /* commands.c: adb/fastboot stays alive while the menu waits */
#ifndef PICKER_MODEL
static const char *adb_trouble(void);          /* adb.c: last OpenDuet USB: line, visible even on cold boot */
#endif
static char picker_partition[40];               /* darwin_part=, shown with the entries */
static const char *picked_args = "";            /* what a start over USB adds (adb.c: bootcpu=/cpus=); run.c merges */
static const char *picker_args = "";            /* what the choice adds to the boot arguments (run.c merges both) */
static int starts_with(const char *s, const char *prefix);

static struct {
	uint64_t core, cnfg, observer, ee, pon, up;     /* of pickerkeys= */
	uint64_t pon_channel, up_channel;               /* where each is read through */
	uint8_t power_bit, down_bit;
	int has_up;
	int v7;                                         /* the arbiter is version 7's (its tables moved) */
} keys;

/* the arbiter's registers: device memory, mapped by the firmware as it is (workbench/loader_picker_test.c has a model) */
#ifndef PICKER_MODEL
static uint32_t
key_rd(uint64_t at)
{
	uint32_t value = *(volatile uint32_t *)(uintptr_t)at;

	__asm__ volatile ("dsb sy" ::: "memory");
	return value;
}

static void
key_wr(uint64_t at, uint32_t value)
{
	__asm__ volatile ("dsb sy" ::: "memory");
	*(volatile uint32_t *)(uintptr_t)at = value;
}
#endif

/* COUNT (1 to 8) registers from REG on, through CHANNEL: 1 when the arbiter says the transfer was made */
static int
key_read(uint64_t channel, uint8_t reg, uint8_t *bytes, unsigned count)
{
	uint64_t freq = READ_SYSREG(CNTFRQ_EL0), from = READ_SYSREG(CNTVCT_EL0);
	uint32_t status, data[2];

	key_wr(channel, 1u << 27 | (uint32_t)reg << 4 | (count - 1));
	do {
		status = key_rd(channel + 0x08);
	} while ((status & 1) == 0 && READ_SYSREG(CNTVCT_EL0) - from < freq / 500);
	if ((status & 1) == 0 || (status & 0xe) != 0) {          /* no answer, failed, refused, dropped */
		return 0;
	}
	data[0] = key_rd(channel + 0x18);
	data[1] = count > 4 ? key_rd(channel + 0x1c) : 0;
	for (unsigned i = 0; i < count; i++) {
		bytes[i] = (uint8_t)(data[i / 4] >> (8 * (i % 4)));
	}
	return 1;
}

/* the channel of the peripheral ID (slave << 8 | peripheral) to read it through; 0 when none is */
static uint64_t
key_channel(uint64_t id, unsigned channels)
{
	uint64_t found = 0;

	for (unsigned n = 0; n < channels; n++) {
		/* version 7: the table at core+0x2000, the owners at cnfg+4n, a system's observer
		 * block 0x8000 with 0x20 a channel (the kernel's spmi.h); version 5 as before */
		uint32_t map = key_rd(keys.core + (keys.v7 ? 0x2000 : 0x900) + 4 * n);

		if (map == 0 || ((map >> 8) & 0xfff) != id) {
			continue;
		}
		if (found == 0 || (key_rd(keys.cnfg + (keys.v7 ? 0 : 0x700) + 4 * n) & 7) == keys.ee) {
			found = keys.v7 ? keys.observer + 0x8000 * keys.ee + 0x20 * n
			    : keys.observer + 0x10000 * keys.ee + 0x80 * n;
		}
	}
	return found;
}

/* The arbiter looked at and both peripherals asked what they are: 1 when power and volume down can be read */
static int
keys_open(void)
{
	uint32_t version = key_rd(keys.core), channels = key_rd(keys.core + 4) & 0x7ff;
	uint8_t is[2] = { 0, 0 }, setup[8];

	keys.v7 = version >= 0x70000000u && version < 0x80000000u;
	print("picker: arbiter at %x: version %x, %d channels%s\n", keys.core, (uint64_t)version, (uint64_t)channels,
	    keys.v7 ? " (version 7's tables)" : "");
	if ((version < 0x50000000u || version >= 0x80000000u) || channels == 0 ||
	    channels > (keys.v7 ? 1024u : 512u)) {
		print("picker: a PMIC arbiter of version %x: not one this reads\n", (uint64_t)version);
		return 0;
	}
	keys.pon_channel = key_channel(keys.pon, channels);
	if (keys.pon_channel == 0 || !key_read(keys.pon_channel, 0x04, is, 2) || is[0] != 0x01) {
		print("picker: no power-on block where the board says (pon %x, channel %x, it says %x %x)\n", keys.pon,
		    keys.pon_channel, (uint64_t)is[0], (uint64_t)is[1]);
		return 0;
	}
	if (is[1] == 0x09) {
		keys.power_bit = 0x80, keys.down_bit = 0x40;
	} else if (is[1] == 0x01 || is[1] == 0x04) {
		keys.power_bit = 0x01, keys.down_bit = 0x02;
	} else {
		print("picker: a power-on block of subtype %x, which has no keys this reads\n", (uint64_t)is[1]);
		return 0;
	}
	/* volume up is believed only if its pin is an enabled input with a pull-up */
	keys.up_channel = key_channel(keys.up, channels);
	keys.has_up = keys.up_channel != 0 && key_read(keys.up_channel, 0x04, is, 2) && is[0] == 0x10 && is[1] >= 0x10 &&
	    is[1] <= 0x13 && key_read(keys.up_channel, 0x40, setup, 8) && (setup[0] & 3) == 0 && (setup[2] & 7) < 4 &&
	    (setup[6] & 0x80) != 0;
	print("picker: power-on channel %x, volume up %x channel %x: %s\n", keys.pon_channel, keys.up, keys.up_channel,
	    keys.has_up ? "read" : "not read (power and volume down only)");
	return 1;
}

/* which keys are held now */
static unsigned
keys_held(void)
{
	unsigned held = 0;
	uint8_t status;

	if (key_read(keys.pon_channel, 0x10, &status, 1)) {
		held |= (status & keys.power_bit) ? KEY_POWER : 0;
		held |= (status & keys.down_bit) ? KEY_DOWN : 0;
	}
	if (keys.has_up && key_read(keys.up_channel, 0x10, &status, 1)) {
		held |= (status & 1) ? 0 : KEY_UP;
	}
	return held;
}

/* ---- the screen: Darwin's mark in greys on black, as the boot logo -------------------------------------- */

#include "picker_mark.h"

#define PICKER_BG    0x000000
#define PICKER_LIGHT 0xe4e4e4   /* (the mark, the chosen entry) */
#define PICKER_ROW   0x181818
#define PICKER_WORDS 0xb4b4b4
#define PICKER_DIM   0x707070

static void
picker_fill(uint32_t x0, uint32_t y0, uint32_t w, uint32_t h, uint32_t rgb)
{
	for (uint32_t y = y0; y < y0 + h && y < SCREEN.height; y++) {
		volatile uint32_t *line = (volatile uint32_t *)(uintptr_t)(SCREEN.base + (uint64_t)y * SCREEN.stride);

		for (uint32_t x = x0; x < x0 + w && x < SCREEN.width; x++) {
			line[x] = rgb;
		}
	}
}

/* TEXT, its capitals' top at Y; SIZE in pixels an em (Splash.h) */
static void
picker_text(uint32_t x, uint32_t y, uint32_t size, const char *text, uint32_t rgb)
{
	struct splash s = { SCREEN.base, SCREEN.width, SCREEN.height, SCREEN.stride / 4 };

	for (int64_t pen = (int64_t)x * 256; *text; text++) {
		pen = splash_letter(&s, pen, y, size, *text, rgb);
	}
}

enum { PICK_DARWIN, PICK_VERBOSE, PICK_SAFE, PICK_ANDROID, PICK_FASTBOOT, PICK_RECOVERY, PICK_OFF, PICKS };
static const char *const pick_names[PICKS] = { "Darwin", "Darwin verbose", "Darwin safe mode", "Android", "Fastboot", "Recovery", "Power off" };

/* the entry's words: Darwin's three say which partition they start (when darwin_part= names one) */
static void
picker_label(unsigned i, char *out, unsigned size)
{
	if (i <= PICK_SAFE && picker_partition[0] != '\0') {
		format_into(out, size, "%s  (%s)", pick_names[i], picker_partition);
	} else {
		format_into(out, size, "%s", pick_names[i]);
	}
}

/* the mark, picker_mark's 64 x 64 greys, each a square of `cell` pixels, over the black */
static void
picker_logo(uint32_t x0, uint32_t y0, uint32_t cell)
{
	for (uint32_t row = 0; row < PICKER_MARK; row++) {
		for (uint32_t col = 0; col < PICKER_MARK; col++) {
			unsigned grey = picker_mark[row * PICKER_MARK + col];

			if (grey > 8) {
				picker_fill(x0 + col * cell, y0 + row * cell, cell, cell, grey * 0x010101u);
			}
		}
	}
}

/* what stays as it is: the mark, the word */
static void
picker_head(void)
{
	uint32_t unit = SCREEN.width / 180 > 0 ? SCREEN.width / 180 : 1;
	uint32_t margin = 12 * unit, top = SCREEN.height / 4;
	uint32_t cell = unit / 2 > 0 ? unit / 2 : 1, logo = PICKER_MARK * cell;

	/* (the mark on the left, the name beside it, as high as the screen allows) */
	if (top > logo + 4 * unit) {
		picker_logo(margin, top - logo - 4 * unit, cell);
	}
	struct splash s = { SCREEN.base, SCREEN.width, SCREEN.height, SCREEN.stride / 4 };
	uint32_t word = 84 * unit;

	splash_word(&s, margin + logo + 8 * unit, top - 4 * unit - (logo + splash_word_height(word)) / 2, word);
}

static void
picker_draw(unsigned chosen, uint64_t seconds)
{
	/* (28 letters across, with their margins) */
	uint32_t unit = SCREEN.width / 180 > 0 ? SCREEN.width / 180 : 1;
	uint32_t margin = 12 * unit, row = 24 * unit, top = SCREEN.height / 4;
	char text[40];

	for (unsigned i = 0; i < PICKS; i++) {
		uint32_t y = top + i * (row + 4 * unit);
		char label[64];

		picker_label(i, label, sizeof(label));

		picker_fill(margin, y, SCREEN.width - 2 * margin, row, i == chosen ? PICKER_LIGHT : PICKER_ROW);
		picker_text(margin + 8 * unit, y + (row - 6 * unit) / 2, 8 * unit, label, i == chosen ? PICKER_BG : PICKER_WORDS);
	}
	uint32_t under = top + PICKS * (row + 4 * unit) + 10 * unit;

	picker_fill(0, under, SCREEN.width, 52 * unit, PICKER_BG);
	picker_text(margin, under, 7 * unit, "Volume: move  Power: start", PICKER_DIM);
	if (seconds != 0) {
		format_into(text, sizeof(text), "%s in %d", pick_names[chosen], seconds);
		picker_text(margin, under + 14 * unit, 7 * unit, text, PICKER_DIM);
	}
#ifndef PICKER_MODEL
	/* Show OpenDuet's last USB: line under the menu so cold-boot USB failures aren't hidden by picker_fill. */
	const char *usb_line = adb_trouble();

	if (usb_line[0] != '\0') {
		picker_text(margin, under + 30 * unit, 5 * unit, usb_line, PICKER_DIM);
	}
#endif
	flush_dcache(SCREEN.base, SCREEN.base + (uint64_t)SCREEN.stride * SCREEN.height);
}

/* "picker=SECONDS pickerkeys=A,B,C,D,E,F" of the boot arguments: SECONDS, or 0 for no picker */
static uint64_t
picker_asked(const char *args)
{
	uint64_t seconds = 0, *values[] = { &keys.core, &keys.cnfg, &keys.observer, &keys.ee, &keys.pon, &keys.up };
	unsigned given = 0;
	int asked = 0;

	for (const char *c = args; *c; c++) {
		if (c != args && c[-1] != ' ') {
			continue;
		}
		if (starts_with(c, "picker=")) {
			asked = 1;
			seconds = parse_number(c + 7, 10);
		} else if (starts_with(c, "pickerkeys=")) {
			asked = 1;
			const char *v = c + 11;

			for (given = 0; given < 6 && digit_of(*v) < 16; given++) {
				*values[given] = parse_number(v, 16);
				while (digit_of(*v) < 16 || *v == 'x') {
					v++;
				}
				v += *v == ',';
			}
		}
	}
	if (given == 6 && keys.core != 0 && keys.cnfg != 0 && keys.observer != 0 && keys.ee < 8) {
		return seconds;
	}
	if (asked) {    /* asked for and refused: say why, a silent no-menu is indistinguishable from never asked */
		print("picker: refused: %d seconds, %d of 6 keys given (core %x cnfg %x observer %x ee %d pon %x up %x)\n",
		    seconds, (uint64_t)given, keys.core, keys.cnfg, keys.observer, keys.ee, keys.pon, keys.up);
	}
	return 0;
}

/* a key moved the choice: up and down, round the ends */
static unsigned
picker_move(unsigned chosen, unsigned pressed)
{
	if (pressed & KEY_UP) {
		return (chosen + PICKS - 1) % PICKS;
	}
	if (pressed & KEY_DOWN) {
		return (chosen + 1) % PICKS;
	}
	return chosen;
}

#define PICKER_IDLE_SECONDS     60      /* after a key was touched and left alone */

/*
 * The menu, if the payload asks for one. run_kernel() asks, at every start -- one-shot, adb "start", fastboot
 * "oem run" -- because a RAM payload's arguments only exist when it is started: efi_main's payload is the loader
 * alone (no kernel, no picker=), so asking there asked nothing and said nothing (chenfeng, 2026-12-20). What the
 * choice adds goes to picker_args (run.c merges it behind picked_args, which a USB start may already hold);
 * Android and off do not come back.
 */
static void
picker(const char *args)
{
	uint64_t seconds = picker_asked(args), freq = READ_SYSREG(CNTFRQ_EL0), from, shown = ~0ULL;
	unsigned chosen = PICK_DARWIN, held, last, down, live = 0;
	int touched = 0, quiet = screen_quiet;

	picker_args = "";
	if (seconds == 0) {
		return;
	}
	print("picker: asked for %d seconds; screen %d x %d at %x\n", seconds, (uint64_t)SCREEN.width,
	    (uint64_t)SCREEN.height, SCREEN.base);
	if (SCREEN.base == 0 || !keys_open()) {
		print("picker: asked for %d seconds, but %s: no menu\n", seconds,
		    SCREEN.base == 0 ? "no screen" : "the keys cannot be read");
		return;
	}
	print("picker: %d seconds, keys: power, volume down%s\n", seconds, keys.has_up ? ", volume up" : "");
	/* (the partition Darwin starts from) */
	picker_partition[0] = '\0';
	if (unit_value(args, "darwin_part=", picker_partition, sizeof(picker_partition)) <= 0) {
		picker_partition[0] = '\0';
	}
	screen_quiet = 1;
	picker_fill(0, 0, SCREEN.width, SCREEN.height, PICKER_BG);
	picker_head();
	/* (a key held on the way here -- volume up, to get to recovery -- counts only once it has been let go) */
	last = down = keys_held();
	from = READ_SYSREG(CNTVCT_EL0);
	for (;;) {
		uint64_t limit = touched ? PICKER_IDLE_SECONDS : seconds;
		uint64_t passed = (READ_SYSREG(CNTVCT_EL0) - from) / freq;
		uint64_t left = passed < limit ? limit - passed : 0;
		uint64_t say = touched ? 0 : left;

		if (left == 0) {
			break;
		}
		if (say != shown) {
			shown = say;
			picker_draw(chosen, say);
		}
		usb_poll_command();                    /* adb shell log/reboot work at the menu, not only in UEFI alone */
		BS->stall(20000);
		host_last_cmd = READ_SYSREG(CNTVCT_EL0);        /* (somebody may be looking: the watchdog is petted) */
		wdt_pet();
		held = keys_held();
		/* two looks in a row that say the same */
		unsigned steady = ~(held ^ last), now = (down & ~steady) | (held & steady);
		unsigned pressed = now & ~down & live;

		last = held;
		live |= ~now & ~held;
		down = now;
		if (pressed & KEY_POWER) {
			break;
		}
		if (pressed & (KEY_UP | KEY_DOWN)) {
			chosen = picker_move(chosen, pressed);
			touched = 1;
			from = READ_SYSREG(CNTVCT_EL0);
			shown = ~0ULL;
		}
	}
	print("picker: %s\n", pick_names[chosen]);
	picker_fill(0, 0, SCREEN.width, SCREEN.height, 0);
	flush_dcache(SCREEN.base, SCREEN.base + (uint64_t)SCREEN.stride * SCREEN.height);
	screen_quiet = quiet;
	if (chosen == PICK_ANDROID || chosen == PICK_FASTBOOT || chosen == PICK_RECOVERY || chosen == PICK_OFF) {
		static char now_please[4] = "now";

		if (chosen != PICK_OFF && keys.v7 && keys.core != 0) {
			/* PMK8550 sdam@7100 (slave 0, periph 0x71, EE-0 owned):
			 *   0x7e = 0xA5: OpenPick one-shot Android boot marker
			 *   0x48 = 0x02: Qualcomm qcom-reboot-reason 'bootloader' (fastboot)
			 *   0x48 = 0x01: Qualcomm qcom-reboot-reason 'recovery' */
			uint8_t reg = chosen == PICK_ANDROID ? 0x7eu : 0x48u;
			uint8_t val = chosen == PICK_ANDROID ? 0xa5u : chosen == PICK_FASTBOOT ? 0x02u : 0x01u;
			uint32_t channels = key_rd(keys.core + 4) & 0x7ffu;
			for (uint32_t n = 0; n < channels && n < 1024u; n++) {
				uint32_t map = key_rd(keys.core + 0x2000 + 4 * n);
				if (map != 0 && ((map >> 8) & 0xfffu) == 0x071u && (key_rd(keys.cnfg + 4 * n) & 7u) == keys.ee) {
					uint64_t ch_wr = 0x0c500000ULL + 0x1000ULL * n;
					uint64_t from = READ_SYSREG(CNTVCT_EL0), rate = READ_SYSREG(CNTFRQ_EL0);
					uint32_t st;
					/* Clear the opposite marker so Android/Fastboot/Recovery never collide */
					key_wr(ch_wr + 0x10, 0x00u);
					key_wr(ch_wr + 0x00, (uint32_t)(chosen == PICK_ANDROID ? 0x48u : 0x7eu) << 4);
					do {
						st = key_rd(ch_wr + 0x08);
					} while ((st & 1u) == 0 && READ_SYSREG(CNTVCT_EL0) - from < rate / 500);
					from = READ_SYSREG(CNTVCT_EL0);
					key_wr(ch_wr + 0x10, val);
					key_wr(ch_wr + 0x00, (uint32_t)reg << 4);
					do {
						st = key_rd(ch_wr + 0x08);
					} while ((st & 1u) == 0 && READ_SYSREG(CNTVCT_EL0) - from < rate / 500);
					print("picker: %s marker sdam@7100[%x]=%x ch %d st %x\n", pick_names[chosen], (uint32_t)reg, (uint32_t)val, n, st);
					break;
				}
			}
		}
		flush_log();
		/* Always pass "now" so OpenDuet skips the 60s debug hold; Fastboot/Recovery use EfiResetWarm (SYSTEM_RESET2). */
		ST->rt->reset_system(chosen == PICK_OFF ? 2 /* EfiResetShutdown */ :
		    (chosen == PICK_FASTBOOT || chosen == PICK_RECOVERY) ? 1 /* EfiResetWarm */ : 0 /* EfiResetCold */,
		    0, sizeof(now_please), now_please);
		for (;;) {
		}
	}
	picker_args = chosen == PICK_VERBOSE ? "-v console_screen=1 console_scale=2" :
	    chosen == PICK_SAFE ? "-x -v console_screen=1 console_scale=2" : "";
}
