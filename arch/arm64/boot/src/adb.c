/* Part of the loader (included by loader.c, not compiled alone): the UEFI alone, with no kernel: it answers adb. */
/*
 * "adb devices", "adb shell", "adb reboot" with the UEFI: adb's protocol as the phone's side of it speaks it, over the same
 * USB port as fastboot's (usb.c). What Android has behind "adb shell" is not there: the commands are those below.
 *
 * A message is a header of 24 bytes and then its data. A stream has a number on either side. What is written waits for the
 * other side's OKAY before the next of it. No key is asked for (AUTH): whoever holds the cable holds the phone, and nothing
 * here writes to its storage. "adb push" puts a system and its kernel into RAM (adb_push.c), "adb shell start" starts them;
 * while they run on another core, this one goes on answering (usb_poll_command).
 *
 * The version said is the one from before the data's sums were left out, so that they are sent, and checked.
 */
#define ADB_CNXN        0x4e584e43u
#define ADB_OPEN        0x4e45504fu
#define ADB_OKAY        0x59414b4fu
#define ADB_WRTE        0x45545257u
#define ADB_CLSE        0x45534c43u
#define ADB_VERSION     0x01000000u
#define ADB_MOST        (16u * 1024)            /* data of one message, either way */
#define ADB_TAKES       (256u * 1024)           /* ... and the most a computer is to send in one: a system is gigabytes */
#define ADB_STREAMS     4

struct adb_header {
	uint32_t command, arg0, arg1, length, sum, magic;
};

/* what OpenDuet leaves for the loader (OpenDuet.c, duet_log) */
struct duet_table {
	char magic[8];
	uint32_t version, length;
	int (*probe)(uint64_t address, uint32_t *value);
	char text[];
};

static struct adb_stream {
	uint32_t theirs;                        /* the number the computer has for it; 0: the place is free */
	int shell;                              /* lines are typed into it */
	int waiting;                            /* what was written has had no OKAY */
	int todo;                               /* just opened: its command is still to be run */
	int sync;                               /* files are pushed through it (adb_push.c) */
	uint32_t typed, heard;
	char line[256];                         /* the command; or the line typed so far */
	uint8_t input[256];                     /* what was typed and not looked at yet */
} adb_streams[ADB_STREAMS];
static uint32_t adb_room = 4096;                /* the most the computer takes in a message */
static int adb_online, adb_to_fastboot, adb_to_start;
static int adb_shown = -1;                      /* what the screen says; -1: anything */
static struct adb_stream *adb_to;               /* whose command runs: adb_print()'s */
static char adb_out[ADB_MOST];
static uint32_t adb_out_length;

static void *
efi_table(const efi_guid *guid)
{
	for (uint64_t i = 0; i < ST->nr_tables; i++) {
		if (memcmp(&ST->tables[i].guid, guid, sizeof(*guid)) == 0) {
			return ST->tables[i].table;
		}
	}
	return NULL;
}

static struct duet_table *
duet_table(void)
{
	static const efi_guid guid = DUET_LOG_TABLE_GUID;
	struct duet_table *t = efi_table(&guid);

	return t != NULL && memcmp(t->magic, "DUETLOG", 8) == 0 && t->version == 1 ? t : NULL;
}

/* --- the screen: a line under the word, and a small one where the port has trouble ------------------------------------ */
enum { ADB_STARTING, ADB_WAITING, ADB_CABLE, ADB_HERE, ADB_FASTBOOT, ADB_NONE, ADB_NOT_STARTED, ADB_TAKING, ADB_SYSTEM };

static void
adb_line(struct splash *s, uint32_t top, uint32_t size, const char *text, int color)
{
	int64_t width = 0, pen;

	splash_fill(s, 0, top - size / 2, s->width, size * 2, 0);
	for (const char *c = text; *c; c++) {
		width += splash_advance(size, *c);
	}
	pen = ((int64_t)s->width * 256 - width) / 2;
	for (const char *c = text; *c && pen >= 0; c++) {
		pen = splash_letter(s, pen, top, size, *c, color);
	}
	flush_dcache(s->base + (uint64_t)(top - size / 2) * SCREEN.stride, s->base + (uint64_t)(top + size * 3 / 2) * SCREEN.stride);
}

/* the last thing OpenDuet's driver said of the port, and what it added to it, as one line: with no adb nobody can read its log */
static const char *
adb_trouble(void)
{
	static const char by[] = "OpenDuet: ";
	static char line[96];
	struct duet_table *duet = duet_table();
	const uint32_t skip = sizeof(by) - 1;
	uint32_t n = 0;
	int in = 0;

	for (uint32_t i = 0; duet != NULL && i + skip + 5 < duet->length; i++) {
		if (i != 0 && duet->text[i - 1] != '\n') {
			continue;
		}
		const char *s = &duet->text[i];
		int more;

		if (memcmp(s, by, skip) != 0) {
			continue;
		}
		s += skip;
		more = in && s[0] == ' ' && s[1] == ' ';
		in = more || memcmp(s, "USB: ", 5) == 0;
		if (!in) {
			continue;
		}
		if (!more) {
			n = 0;
			s += 5;
		} else if (n < sizeof(line) - 1) {
			line[n++] = ',';
			s++;
		}
		while (s < &duet->text[duet->length] && *s >= ' ' && n < sizeof(line) - 1) {
			line[n++] = *s++;
			/* (a number without the zeros before it: the line is narrow) */
			while (n >= 2 && line[n - 2] == '0' && line[n - 1] == 'x' && s[0] == '0' && s[1] > ' ') {
				s++;
			}
		}
	}
	line[n] = 0;
	return line;
}

static void
adb_status(int what)
{
	static const char *const text[] = { "", "adb: waiting for a computer", "adb: the cable is in", "adb: connected",
		"fastboot", "no USB driver for this phone", "the USB port did not start", "adb: receiving",
		"starting the system" };
	static int told;
	static uint64_t since;
	struct splash s = { SCREEN.base, SCREEN.width, SCREEN.height, SCREEN.stride / 4 };
	uint64_t now = READ_SYSREG(CNTVCT_EL0);
	uint32_t size, top;

	if (GOP == NULL || running_live != NULL) {
		return;                         /* (a system that runs has the screen) */
	}
	size = splash_short(&s) / 30;
	top = s.height - s.height / 12 - size;
	if (what != adb_shown) {
		if (told) {
			adb_line(&s, top + size * 2, size * 5 / 8, "", SPLASH_GREY);
		}
		adb_shown = what;
		since = now;
		told = 0;
		adb_line(&s, top, size, text[what == ADB_NONE && USB != NULL ? ADB_NOT_STARTED : what],
		    what == ADB_HERE ? SPLASH_WHITE : SPLASH_GREY);
	}
	/* (no computer for longer than one needs to see a cable: what the port says of itself) */
	if (!told && ((what == ADB_NONE && USB != NULL) ||
	    (what == ADB_WAITING && now - since > 12 * READ_SYSREG(CNTFRQ_EL0)))) {
		told = 1;
		adb_line(&s, top + size * 2, size * 5 / 8, adb_trouble(), SPLASH_GREY);
	}
}

static void
adb_still_waits(void)
{
	adb_status(ADB_WAITING);
}

/* --- a push's progress, at the top of the screen ------------------------------------------------------------------------ */
/* TEXT at TOP, SIZE pixels an em, its left edge at X (ALIGN 0), its right edge (1) or its middle (2); what was there cleared */
static void
adb_words(struct splash *s, uint32_t x, uint32_t top, uint32_t size, const char *text, int align, uint32_t color)
{
	int64_t width = 0, pen;

	for (const char *c = text; *c; c++) {
		width += splash_advance(size, *c);
	}
	pen = (int64_t)x * 256 - (align == 1 ? width : align == 2 ? width / 2 : 0);
	for (const char *c = text; *c && pen >= 0; c++) {
		pen = splash_letter(s, pen, top, size, *c, color);
	}
}

/* a bar with round ends, from X0 to X1, H high, its top at Y; filled to FILL (pixels from X0) */
static void
adb_bar(struct splash *s, uint32_t x0, uint32_t x1, uint32_t y, uint32_t h, uint32_t fill)
{
	uint32_t r = h / 2;

	for (uint32_t row = 0; row < h; row++) {
		/* (how far in from each end this row begins: a circle's) */
		int32_t d = (int32_t)row * 2 + 1 - (int32_t)h, in = (int32_t)r - (int32_t)splash_root((uint32_t)((int32_t)(r * r) * 4 -
		    d * d) / 4);
		volatile uint32_t *line = (volatile uint32_t *)(uintptr_t)(s->base + (uint64_t)(y + row) * s->stride * 4);

		for (uint32_t x = x0 + (uint32_t)in; x + (uint32_t)in < x1; x++) {
			line[x] = SPLASH_OPAQUE | (x - x0 < fill ? SPLASH_WHITE : SPLASH_TRACK);
		}
	}
}

/* in MB, or in GB with one decimal from 1 GB on */
static void
adb_amount(char *out, uint32_t size, uint64_t bytes)
{
	uint64_t mb = bytes >> 20;

	if (mb < 1024) {
		format_into(out, size, "%d MB", mb);
	} else {
		format_into(out, size, "%d.%d GB", mb >> 10, ((mb & 1023) * 10) >> 10);
	}
}

/*
 * WHAT (a system's image, a kernel), GOT of WHOLE bytes so far, and how fast; DONE: 1 all of it, -1 refused or cut short.
 * Drawn at most four times a second: the screen is slow memory, the cable is not to wait for it.
 */
static void
adb_progress(const char *what, uint64_t got, uint64_t whole, int done)
{
	static uint64_t began, last, drawn_whole;
	static char title[48], shown_heading[48], shown_percent[8], shown_line[96];
	struct splash s = { SCREEN.base, SCREEN.width, SCREEN.height, SCREEN.stride / 4 };
	uint64_t now = READ_SYSREG(CNTVCT_EL0), freq = READ_SYSREG(CNTFRQ_EL0);
	uint32_t size = splash_short(&s) / 26, margin = s.width / 12, top = s.height / 14, bar_y = top + size * 2;
	uint32_t bar_h = size / 3 < 6 ? 6 : size / 3;
	char line[96], have[16], all[16], left[32] = "";

	if (GOP == NULL || running_live != NULL || whole == 0) {
		return;
	}
	if (whole != drawn_whole || got == 0) {
		drawn_whole = whole;
		began = now;
		last = 0;
		format_into(title, sizeof(title), "Receiving %s", what);
		shown_heading[0] = shown_percent[0] = shown_line[0] = 0;
		splash_fill(&s, 0, top - size, s.width, bar_y + bar_h + size * 3 - (top - size), 0);
	} else if (done == 0 && now - last < freq / 4) {
		return;
	}
	last = now;
	/* each piece drawn again only when it says something else, its own box cleared just before: nothing flickers */
	const char *heading = done > 0 ? "Received" : done < 0 ? "Not received" : title;
	if (!str_eq(heading, shown_heading)) {
		format_into(shown_heading, sizeof(shown_heading), "%s", heading);
		splash_fill(&s, 0, top - size / 2, s.width * 3 / 4, size * 2, 0);
		adb_words(&s, margin, top, size, heading, 0, done < 0 ? SPLASH_FAULT : SPLASH_WHITE);
	}
	format_into(line, sizeof(line), "%d%%", got >= whole ? 100 : got * 100 / whole);
	if (!str_eq(line, shown_percent)) {
		format_into(shown_percent, sizeof(shown_percent), "%s", line);
		splash_fill(&s, s.width * 3 / 4, top - size / 2, s.width / 4, size * 2, 0);
		adb_words(&s, s.width - margin, top, size, line, 1, SPLASH_WHITE);
	}
	adb_bar(&s, margin, s.width - margin, bar_y, bar_h,
	    (uint32_t)((got >= whole ? whole : got) * (s.width - 2 * margin) / whole));
	adb_amount(have, sizeof(have), got);
	adb_amount(all, sizeof(all), whole);
	if (done == 0 && now - began > freq && got > 0) {
		uint64_t rate = got * freq / (now - began);                                     /* bytes a second */
		uint64_t seconds = rate ? (whole - got) / rate : 0;

		if (seconds >= 60) {
			format_into(left, sizeof(left), "   about %d min left", (seconds + 59) / 60);
		} else {
			format_into(left, sizeof(left), "   %d s left", seconds + 1);
		}
		format_into(line, sizeof(line), "%s of %s   %d.%d MB/s%s", have, all, rate >> 20, ((rate & 0xfffff) * 10) >> 20, left);
	} else {
		format_into(line, sizeof(line), "%s of %s", have, all);
	}
	if (!str_eq(line, shown_line)) {
		format_into(shown_line, sizeof(shown_line), "%s", line);
		splash_fill(&s, 0, bar_y + bar_h + size / 2, s.width, size * 2, 0);
		adb_words(&s, margin, bar_y + bar_h + size, size * 5 / 8, line, 0, SPLASH_GREY);
	}
	flush_dcache(s.base + (uint64_t)(top - size) * SCREEN.stride, s.base + (uint64_t)(bar_y + bar_h + size * 3) * SCREEN.stride);
}

#include "adb_push.c"

/* --- messages ----------------------------------------------------------------------------------------------------------- */
static int
adb_send(uint32_t command, uint32_t arg0, uint32_t arg1, const void *data, uint32_t length)
{
	struct adb_header h = { command, arg0, arg1, length, 0, command ^ 0xffffffffu };

	for (uint32_t i = 0; i < length; i++) {
		h.sum += ((const uint8_t *)data)[i];
	}
	if (usb_tx((const uint8_t *)&h, sizeof(h)) != sizeof(h)) {
		return 0;
	}
	return length == 0 || usb_tx(data, length) == (int64_t)length;
}

static uint32_t
adb_number(const struct adb_stream *s)
{
	return (uint32_t)(s - adb_streams) + 1;
}

static struct adb_stream *
adb_stream_of(uint32_t ours, uint32_t theirs)
{
	struct adb_stream *s = ours >= 1 && ours <= ADB_STREAMS ? &adb_streams[ours - 1] : NULL;

	return s != NULL && s->theirs != 0 && s->theirs == theirs ? s : NULL;
}

static void
adb_close(struct adb_stream *s)
{
	uint32_t theirs = s->theirs;

	s->theirs = 0;
	if (s->sync) {
		push_forget();
		s->sync = 0;
	}
	if (theirs != 0 && adb_online) {
		adb_send(ADB_CLSE, adb_number(s), theirs, NULL, 0);
	}
}

static void
adb_offline(void)
{
	adb_online = 0;
	push_forget();
	memset(adb_streams, 0, sizeof(adb_streams));
}

static void
adb_open(uint32_t theirs, const uint8_t *data, uint32_t length)
{
	struct adb_stream *s = adb_streams;
	char name[sizeof(s->line)];
	const char *command = NULL;
	int sync = 0;
	uint32_t n = length < sizeof(name) - 1 ? length : (uint32_t)sizeof(name) - 1;

	memcpy(name, data, n);
	name[n] = 0;
	while (s < adb_streams + ADB_STREAMS && s->theirs != 0) {
		s++;
	}
	if (starts_with(name, "shell:")) {
		command = name + 6;
	} else if (starts_with(name, "exec:")) {
		command = name + 5;
	} else if (starts_with(name, "reboot:")) {
		command = name;
		name[6] = ' ';
	} else if (str_eq(name, "sync:")) {
		sync = 1;
		command = "";
		for (unsigned i = 0; i < ADB_STREAMS; i++) {
			if (adb_streams[i].sync) {
				adb_close(&adb_streams[i]);     /* (one at a time: the new one, a computer has given up the old) */
			}
		}
	}
	if (command == NULL || theirs == 0 || s == adb_streams + ADB_STREAMS) {
		adb_send(ADB_CLSE, 0, theirs, NULL, 0);         /* (forward, root, install: not here) */
		return;
	}
	memset(s, 0, sizeof(*s));
	s->theirs = theirs;
	s->sync = sync;
	s->shell = !sync && *command == 0;
	s->todo = !sync;
	if (sync) {
		memset(&push, 0, sizeof(push));
	}
	for (n = 0; command[n] != 0; n++) {
		s->line[n] = command[n];
	}
	adb_send(ADB_OKAY, adb_number(s), theirs, NULL, 0);
}

/*
 * One message from the computer, waited for. False when there is none to be had: the cable, or a message that is none.
 * What it says of the streams is done here; a command it asks for is only noted (adb_loop runs it), so that this can be
 * called in the middle of another's output. N is what usb_rx() gave for its header.
 */
static int
adb_message_of(int64_t n)
{
	struct adb_header h;
	struct adb_stream *s;
	uint32_t got = 0, sum = 0;

	if (n == 0) {
		return 1;               /* (the empty packet behind data that filled its last one) */
	}
	if (n < 0) {
		return 0;
	}
	if (n != sizeof(h)) {
		return 1;
	}
	memcpy(&h, usb_rx_buf, sizeof(h));
	if (h.magic != (h.command ^ 0xffffffffu) || h.length > USB_CHUNK) {
		return 1;               /* (not a header: the rest of something a computer gave up) */
	}
	host_last_cmd = READ_SYSREG(CNTVCT_EL0);        /* (a computer sending is one there: the watchdog is petted) */
	while (got < h.length) {
		/* bounded: this is called from the picker's poll, and a host that stops mid-message
		 * must not hold the menu past its countdown (chenfeng dual 2026-12-20) */
		n = usb_rx_until(usb_rx_buf + got, h.length - got,
		    READ_SYSREG(CNTVCT_EL0) + 2 * READ_SYSREG(CNTFRQ_EL0));
		if (n < 0) {
			return 0;
		}
		got += (uint32_t)n;
	}
	for (uint32_t i = 0; i < got; i++) {
		sum += usb_rx_buf[i];
	}
	if (h.command == ADB_CNXN) {
		static const char banner[] = "device::ro.product.name=UEFI;ro.product.model=UEFI;ro.product.device=UEFI;features=";

		adb_offline();
		adb_room = h.arg1 < 64 ? 64 : h.arg1 < ADB_MOST ? h.arg1 : ADB_MOST;
		adb_online = 1;
		note("adb: a computer, version %x\n", (uint64_t)h.arg0);
		adb_send(ADB_CNXN, ADB_VERSION, ADB_TAKES, banner, sizeof(banner));
		adb_status(ADB_HERE);
		return 1;
	}
	if (!adb_online) {
		return 1;
	}
	if (h.command == ADB_OPEN) {
		if (h.sum != 0 && h.sum != sum) {
			adb_send(ADB_CLSE, 0, h.arg0, NULL, 0);
			return 1;
		}
		adb_open(h.arg0, usb_rx_buf, got);
		return 1;
	}
	s = adb_stream_of(h.arg1, h.arg0);
	if (h.command == ADB_CLSE) {
		if (s != NULL) {
			adb_close(s);
		}
	} else if (s != NULL && h.command == ADB_OKAY) {
		s->waiting = 0;
	} else if (s != NULL && h.command == ADB_WRTE) {
		if (s->sync) {
			if (h.sum != 0 && h.sum != sum) {
				push_fail("the cable garbled it: push it again");
			}
			push_take(usb_rx_buf, got);
		}
		for (uint32_t i = 0; i < got && !s->sync && s->heard < sizeof(s->input); i++) {
			s->input[s->heard++] = usb_rx_buf[i];
		}
		adb_send(ADB_OKAY, adb_number(s), s->theirs, NULL, 0);
	}
	return 1;
}

static int
adb_message(void)
{
	/* bounded, as above: no message in two seconds is "none", not a wait without end */
	return adb_message_of(usb_rx_until(usb_rx_buf, 512,
	    READ_SYSREG(CNTVCT_EL0) + 2 * READ_SYSREG(CNTFRQ_EL0)));
}

/* While a system runs its core must be watched: a computer that does not answer is not waited for again. */
static int
adb_gave_up(void)
{
	if (usb_connected && running_live == NULL) {
		return 0;
	}
	if (usb_connected) {
		USB->abort_xfer(USB_EP_IN);
		USB->abort_xfer(USB_EP_OUT);
	}
	adb_offline();
	return 1;
}

/* --- what a command says ------------------------------------------------------------------------------------------------- */
/* DATA to the computer, each message once the one before was taken */
static void
adb_write(const void *data, uint64_t length)
{
	const uint8_t *from = data;

	while (length != 0 && adb_to->theirs != 0) {
		uint32_t n = length < adb_room ? (uint32_t)length : adb_room;
		uint64_t until = READ_SYSREG(CNTVCT_EL0) + 3 * READ_SYSREG(CNTFRQ_EL0);

		while (adb_to->waiting) {
			if (!adb_message() && adb_gave_up()) {
				return;
			}
			if (adb_to->theirs == 0) {
				return;                 /* (it was closed: ^C on a long answer) */
			}
			if (READ_SYSREG(CNTVCT_EL0) >= until) {
				/* No OKAY in three seconds: the snapshot is had, the stream is let go.
				 * Waiting without end here froze the picker past its countdown, so
				 * Darwin never started (chenfeng dual 2026-12-20). */
				adb_to->waiting = 0;
				adb_to->theirs = 0;
				return;
			}
		}
		adb_to->waiting = 1;
		if (!adb_send(ADB_WRTE, adb_number(adb_to), adb_to->theirs, from, n)) {
			adb_gave_up();
			return;
		}
		from += n;
		length -= n;
	}
}

static void
adb_flush(void)
{
	uint32_t n = adb_out_length;

	adb_out_length = 0;
	if (n != 0) {
		adb_write(adb_out, n);
	}
}

static void
adb_put(char c, void *unused)
{
	(void)unused;
	if (c == '\n' && adb_to->shell) {
		adb_put('\r', NULL);            /* (the computer's terminal is raw in "adb shell") */
	}
	adb_out[adb_out_length++] = c;
	if (adb_out_length == sizeof(adb_out)) {
		adb_flush();
	}
}

static void
adb_print(const char *fmt, ...)
{
	__builtin_va_list ap;

	__builtin_va_start(ap, fmt);
	format_with(adb_put, NULL, fmt, ap);
	__builtin_va_end(ap);
}

static void
adb_text(const char *text, uint32_t length)
{
	for (uint32_t i = 0; i < length; i++) {
		if (text[i] != 0) {
			adb_put(text[i], NULL);
		}
	}
}

/* --- the commands ----------------------------------------------------------------------------------------------------------- */
static uint32_t
be32_at(const uint8_t *p)
{
	return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static const uint8_t *
phone_tree(uint32_t *size)
{
	static const efi_guid guid = EFI_DTB_TABLE_GUID;
	const uint8_t *tree = efi_table(&guid);

	if (tree == NULL || be32_at(tree) != 0xd00dfeed) {
		return NULL;
	}
	*size = be32_at(tree + 4);
	return tree;
}

/*
 * "read NAME [OFFSET [LENGTH]]" (hex): a partition of the phone's storage as it is, to the computer, read only:
 * adb exec-out read vendor_a > vendor_a.img. With no LENGTH, to its end; with neither, all of it. The OFFSET is in
 * whole blocks; the LENGTH may be any.
 */
static void
adb_read(const char *c)
{
	char name[40];
	unsigned k = 0;
	uint64_t off = 0, len = ~0ULL, size = 0;
	const char *wrong;

	while (*c != 0 && *c != ' ' && k + 1 < sizeof(name)) {
		name[k++] = *c++;
	}
	name[k] = 0;
	while (*c == ' ') {
		c++;
	}
	if (k == 0 || (*c != 0 && !number_given(&c, 16, &off)) || (*c != 0 && !number_given(&c, 16, &len)) || *c != 0) {
		adb_print("read NAME [OFFSET [LENGTH]], the two in hex\n");
		return;
	}
	if ((wrong = partition_read(name, 0, 0x1000, block_buffer, &size)) != NULL && size == 0) {
		adb_print("%s\n", wrong);
		return;
	}
	if (off >= size) {
		adb_print("past its end: %s is %x bytes\n", name, size);
		return;
	}
	if (len > size - off) {
		len = size - off;
	}
	if (adb_to->shell) {
		adb_print("%x bytes, not for a terminal: adb exec-out read %s > %s.img\n", len, name, name);
		return;
	}
	adb_flush();
	while (len != 0 && adb_to->theirs != 0) {
		uint64_t want = len < 0x100000 ? len : 0x100000, whole = (want + 0xfff) & ~0xfffULL;

		if (whole > size - off) {
			whole = size - off;       /* (the last piece: its blocks may be smaller than 4 KB, the partition's end is whole) */
		}
		if ((wrong = partition_read(name, off, whole, block_buffer, NULL)) != NULL) {
			return;                   /* (the computer sees it short) */
		}
		adb_write(block_buffer, want);
		off += want;
		len -= want;
	}
}

/* "partitions": the phone's partitions, each with its size */
static void
adb_partitions(void)
{
	static const efi_guid part_guid = EFI_PARTITION_INFO_GUID;
	static const efi_guid blk_guid = EFI_BLOCK_IO_GUID;
	efi_handle *handles;
	uint64_t count;

	if (EFI_ERROR(BS->locate_handle_buffer(ByProtocol, &part_guid, NULL, &count, &handles))) {
		adb_print("none found\n");
		return;
	}
	for (uint64_t i = 0; i < count; i++) {
		efi_partition_info *info;
		efi_block_io *bio;
		char name[40];

		if (EFI_ERROR(BS->handle_protocol(handles[i], &part_guid, (void **)&info)) || info->type != 2 ||
		    EFI_ERROR(BS->handle_protocol(handles[i], &blk_guid, (void **)&bio))) {
			continue;
		}
		ufs_name(info, name, sizeof(name));
		adb_print("%s %x\n", name, (bio->media->last_block + 1) * bio->media->block_size);
	}
	BS->free_pool(handles);
}

/* "peek ADDRESS [COUNT]": registers, 32 bits each. One nothing answers at says so, instead of stopping the UEFI */
static void
adb_peek(const char *c)
{
	uint64_t at, count = 1;
	uint32_t value;

	if (!number_given(&c, 16, &at) || (*c != 0 && !number_given(&c, 16, &count)) || *c != 0 || (at & 3) || count == 0 ||
	    count > 1024 || at >> 40) {
		adb_print("peek ADDRESS [COUNT], both in hexadecimal: up to 400 registers of 32 bits\n");
		return;
	}
	for (uint64_t i = 0; i < count; i++) {
		if (i % 4 == 0) {
			adb_print("%s%x:", i ? "\n" : "", at + 4 * i);
		}
		if (duet_table()->probe(at + 4 * i, &value)) {
			adb_put(' ', NULL);
			for (int shift = 28; shift >= 0; shift -= 4) {
				adb_put("0123456789abcdef"[value >> shift & 15], NULL);
			}
		} else {
			adb_print(" --------");
		}
	}
	adb_print("\n");
}

static void
adb_info(void)
{
	struct duet_table *duet = duet_table();

	adb_print("OpenDuet (Darwin OpenCore), a UEFI with no kernel in its image\n");
	adb_print("processor  MIDR %x, EL%d\n", READ_SYSREG(MIDR_EL1), READ_SYSREG(CurrentEL) >> 2);
	if (GOP != NULL) {
		adb_print("screen     %d x %d at %x, %d bytes a line\n", (uint64_t)SCREEN.width, (uint64_t)SCREEN.height,
		    SCREEN.base, (uint64_t)SCREEN.stride);
	} else {
		adb_print("screen     none: its address is not known\n");
	}
	adb_print("log        %d bytes of OpenDuet's, %d of the loader's\n", (uint64_t)duet->length, (uint64_t)log_len);
}

/* what "adb push" has brought, and what there is room for */
static int
adb_images(void)
{
	struct payload_info pi;
	int kernel = parse_payload(&pi, 0) && pi.kernel != NULL;
	uint64_t before, room = 0;

	if (kernel) {
		adb_print("kernel     %d bytes, its RAM disk %d\narguments  %s\n", (uint64_t)pi.kernel_size, (uint64_t)pi.ramdisk_size,
		    pi.cmdline);
	} else {
		adb_print("kernel     none: adb push NAME.payload /ram/\n");
	}
	if (resident_rd_size != 0) {
		adb_print("system     %d MB of RAM at %x\n", (resident_rd_size + 0xfffff) >> 20, win_base + RESIDENT_RD_OFFSET);
	} else {
		adb_print("system     none: adb push SYSTEM.apfs /ram/\n");
	}
	if (win_size == 0) {
		choose_window(&pi);
	}
	if (download_room(1, 0, 0, 0, win_size, &before, &room) == NULL) {
		adb_print("set aside  %d MB of RAM, a system's image of up to %d MB in it\n", win_size >> 20, room >> 20);
	}
	return kernel;
}

static int
has_argument(const char *line, const char *name)
{
	for (const char *c = line; *c; c++) {
		if ((c == line || c[-1] == ' ') && starts_with(c, name)) {
			return 1;
		}
	}
	return 0;
}

/* "start [ARGUMENTS]": what was pushed, with these behind the payload's own arguments. adb_loop starts it */
static void
adb_start(const char *more)
{
	static char added[256];
	struct payload_info pi;
	uint64_t lo, hi, entry;

	if (!parse_payload(&pi, 0) || pi.kernel == NULL) {
		adb_print("there is no kernel: adb push NAME.payload /ram/\n");
		return;
	}
	if (!kernel_layout(pi.kernel, pi.kernel_size, &lo, &hi, &entry)) {
		adb_print("the kernel is damaged: push it again (log says what is wrong)\n");
		return;
	}
	if (cores_left_on) {
		adb_print("a core of the last system is still running: adb reboot first\n");
		return;
	}
	if (resident_rd_size == 0 && pi.ramdisk == NULL && pi.resident == NULL && pi.resident_rd == 0) {
		adb_print("there is no system to start: adb push SYSTEM.apfs /ram/\n");
		return;
	}
	/*
	 * All of the phone's cores unless said otherwise: the system starts on the last (on phones the biggest) and takes
	 * every other one but the core this loader stays on to answer adb (run.c lists them, nearest first).
	 */
	int cores = PLAT != NULL && PLAT->cores > 1 && PLAT->cores <= 8 ? PLAT->cores : 1;
	int start_on = has_argument(pi.cmdline, "bootcpu=") || has_argument(more, "bootcpu=") || cores == 1 ? -1 : cores - 1;
	int how_many = has_argument(pi.cmdline, "cpus=") || has_argument(pi.cmdline, "cpumask=") ||
	    has_argument(more, "cpus=") || has_argument(more, "cpumask=") ? 0 : cores > 1 ? cores - 1 : 1;
	char start_text[16] = "", cpus_text[16] = "";

	if (start_on >= 0) {
		format_into(start_text, sizeof(start_text), " bootcpu=%d", (uint64_t)start_on);
	}
	if (how_many > 0) {
		format_into(cpus_text, sizeof(cpus_text), " cpus=%d", (uint64_t)how_many);
	}
	format_into(added, sizeof(added), "%s%s%s", more, start_text, cpus_text);
	picked_args = added;
	adb_print("starting: %s. adb shell log says how it goes\n", added[0] == ' ' ? added + 1 : added);
	if (start_on < 0 && !has_argument(pi.cmdline, "bootcpu=") && !has_argument(more, "bootcpu=")) {
		adb_print("(once it is back: there is one core, the one that answers adb)");
	}
	adb_print("\n");
	adb_to_start = 1;
}

static void
adb_log(void)
{
	struct duet_table *duet = duet_table();

	adb_text(duet->text, duet->length);
	if (running_live != NULL) {
		compose_live_log(running_live, running_slide);
		adb_text(staged_data, (uint32_t)staged_len);
	} else if (kernel_part_len != 0) {
		compose_logs(NULL, 0);
		adb_text(staged_data, (uint32_t)staged_len);
	} else {
		adb_text(log_buf, log_len);
	}
}

static void
adb_reset(const char *to)
{
	static const char now_please[4] = "now";

	if (*to != 0 && !str_eq(to, "off")) {
		adb_print("a plain restart: the UEFI has no way to ask this phone's bootloader for %s\n", to);
	}
	adb_flush();
	adb_close(adb_to);
	BS->stall(200000);
	ST->rt->reset_system(str_eq(to, "off") ? 2 : 0, 0, sizeof(now_please), (void *)now_please);
}

static void
adb_command(const char *given)
{
	/*
	 * (adb exec-out quotes each word of a command of several, 'read' 'boot_a' '0' '1000', as a shell would take them:
	 * the quotes are taken off here, and a quote quoted, '\'', kept. None of these commands has a quote of its own)
	 */
	static char unquoted[256];
	const char *line = unquoted, *arg;
	uint32_t size = 0;
	unsigned k = 0;
	char quote = 0;

	for (const char *c = given; *c != 0 && k + 1 < sizeof(unquoted); c++) {
		if (quote == 0 && *c == '\\' && c[1] != 0) {
			unquoted[k++] = *++c;
		} else if (quote == 0 && (*c == '\'' || *c == '"')) {
			quote = *c;
		} else if (*c == quote) {
			quote = 0;
		} else {
			unquoted[k++] = *c;
		}
	}
	unquoted[k] = 0;
	arg = line;

	while (*arg != 0 && *arg != ' ') {
		arg++;
	}
	while (*arg == ' ') {
		arg++;
	}
	if (*line == 0) {
		return;
	}
	if (running_live != NULL && (str_eq(line, "memory") || str_eq(line, "tree") || starts_with(line, "peek ") ||
	    str_eq(line, "fastboot") || starts_with(line, "read ") || str_eq(line, "partitions") || str_eq(line, "images") ||
	    str_eq(line, "out") || str_eq(line, "drop") || str_eq(line, "start") ||
	    starts_with(line, "start "))) {
		adb_print("a system is running: log, stop, reboot and poweroff are what there is meanwhile\n");
		return;
	}
	if (str_eq(line, "help") || str_eq(line, "?")) {
		adb_print("help                    this\n"
		    "info                    the phone and its screen\n"
		    "log                     what OpenDuet and the loader said since the start\n"
		    "memory                  the memory map\n"
		    "tree                    the device tree as it is (adb exec-out tree > phone.dtb)\n"
		    "peek ADDRESS [COUNT]    registers, in hexadecimal; read only\n"
		    "partitions              the phone's partitions and their sizes\n"
		    "read NAME [OFF [LEN]]   a partition as it is, read only (adb exec-out read vendor_a > vendor_a.img)\n"
		    "images                  what adb push FILE /ram/ has brought, and the RAM there is for it\n"
		    "out                     the files the last run left (boot-arg out_mb=N; adb exec-out out > out.raw)\n"
		    "start [ARGUMENTS]       start it: the kernel pushed, the system pushed as its root, on all cores but one\n"
		    "stop                    end the system that runs\n"
		    "drop                    forget what was pushed\n"
		    "fastboot                this port as fastboot's, for an image with a kernel (fastboot stage)\n"
		    "reboot                  start the phone again\n"
		    "poweroff\n"
		    "exit\n");
	} else if (str_eq(line, "info")) {
		adb_info();
	} else if (str_eq(line, "log") || str_eq(line, "dmesg") || starts_with(line, "logcat") ||
	    starts_with(line, "export ANDROID_LOG_TAGS")) {                       /* (adb logcat) */
		adb_log();
	} else if (str_eq(line, "memory")) {
		uint32_t from = log_len;

		print_memory_map();
		adb_text(log_buf + from, log_len - from);
		log_len = from;
	} else if (str_eq(line, "tree")) {
		const uint8_t *tree = phone_tree(&size);

		if (tree == NULL) {
			adb_print("there is none\n");
		} else if (adb_to->shell) {
			adb_print("%d bytes, not for a terminal: adb exec-out tree > phone.dtb\n", (uint64_t)size);
		} else {
			adb_flush();
			adb_write(tree, size);
		}
	} else if (starts_with(line, "peek ")) {
		adb_peek(arg);
	} else if (starts_with(line, "read ")) {
		adb_read(arg);
	} else if (str_eq(line, "out")) {
		/* what the last kernel was given to hand over: /dev/darwin-out or a recording of the sound (bsd/dev/board/audio.c) */
		if (sound_data == NULL) {
			adb_print("the last run left nothing (boot-arg out_mb=N)\n");
		} else if (adb_to->shell) {
			adb_print("%d bytes, not for a terminal: adb exec-out out > out.raw\n", sound_len);
		} else {
			adb_flush();
			adb_write(sound_data, sound_len);
		}
	} else if (str_eq(line, "partitions")) {
		adb_partitions();
	} else if (str_eq(line, "images")) {
		adb_images();
	} else if (str_eq(line, "start") || starts_with(line, "start ")) {
		adb_start(arg);
	} else if (str_eq(line, "stop")) {
		if (running_live != NULL) {
			((struct kernel_live *)(uintptr_t)running_live)->stop = 1;
			adb_print("asked to stop: it looks once a second\n");
		} else {
			adb_print("nothing runs\n");
		}
	} else if (str_eq(line, "drop")) {
		resident_rd_size = spilled = 0;
		((struct payload_header *)PAYLOAD_BASE)->magic = 0;
		adb_print("forgotten\n");
	} else if (str_eq(line, "fastboot")) {
		adb_print("the port is fastboot's now\n");
		adb_to_fastboot = 1;
	} else if (str_eq(line, "reboot") || starts_with(line, "reboot ")) {
		adb_reset(arg);
	} else if (str_eq(line, "poweroff")) {
		adb_reset("off");
	} else {
		adb_print("%s: there is no such command here (this is the UEFI, not Android). help says which there are\n", line);
	}
}

/* --- "adb shell": a line typed, shown as it is typed -------------------------------------------------------------------------- */
#define ADB_PROMPT      "UEFI> "

static void
adb_run(struct adb_stream *s, const char *line)
{
	if (str_eq(line, "exit")) {
		adb_flush();
		adb_close(s);
		return;
	}
	adb_command(line);
	if (s->shell) {
		adb_print(ADB_PROMPT);
	}
	adb_flush();
}

/* a stream just opened: its command, all of the answer taken, closed; or a shell's first words */
static void
adb_begin(struct adb_stream *s)
{
	s->todo = 0;
	if (s->shell) {
		adb_print("The UEFI of this phone. help says what there is.\n" ADB_PROMPT);
		adb_flush();
		return;
	}
	adb_run(s, s->line);
	/* the last chunk's OKAY, waited for three seconds at most: then the snapshot stands and
	 * the stream is closed anyway, so a command at the picker returns and the countdown ends */
	uint64_t until = READ_SYSREG(CNTVCT_EL0) + 3 * READ_SYSREG(CNTFRQ_EL0);

	while (s->theirs != 0 && s->waiting && READ_SYSREG(CNTVCT_EL0) < until &&
	    (adb_message() || !adb_gave_up())) {
	}
	adb_close(s);
}

static void
adb_typed(struct adb_stream *s)
{
	uint8_t keys[sizeof(s->input)];
	char line[sizeof(s->line)];
	uint32_t n = s->heard;

	memcpy(keys, s->input, n);
	s->heard = 0;                           /* (more may come while a command answers) */
	for (uint32_t i = 0; i < n && s->theirs != 0; i++) {
		uint8_t c = keys[i];

		if (c == 4 && s->typed == 0) {                          /* ^D */
			adb_run(s, "exit");
		} else if (c == 3) {                                    /* ^C: the line anew */
			s->typed = 0;
			adb_print("^C\n" ADB_PROMPT);
		} else if (c == '\r' || c == '\n') {
			s->line[s->typed] = 0;
			memcpy(line, s->line, sizeof(line));
			s->typed = 0;
			adb_print("\n");
			adb_run(s, line);
		} else if (c == 8 || c == 127) {
			if (s->typed != 0) {
				s->typed--;
				adb_print("\b \b");
			}
		} else if (c >= ' ' && c < 127 && s->typed < sizeof(s->line) - 1) {
			s->line[s->typed++] = (char)c;
			adb_put((char)c, NULL);
		}
	}
	adb_flush();
}

/* the answers of a push, then its end */
static void
adb_pushed(struct adb_stream *s)
{
	uint8_t reply[sizeof(push.reply)];
	uint32_t n = push.reply_length;

	memcpy(reply, push.reply, n);
	push.reply_length = 0;                  /* (more may come while this is written) */
	adb_write(reply, n);
	if (push.over && push.reply_length == 0 && s->theirs != 0) {
		adb_close(s);
	}
}

/* what there is to say or to do for each stream; whether there was anything */
static int
adb_serve(void)
{
	int ran = 0;

	for (unsigned i = 0; i < ADB_STREAMS; i++) {
		struct adb_stream *s = adb_to = &adb_streams[i];

		if (s->theirs == 0) {
			continue;
		}
		if (s->sync ? push.reply_length != 0 || push.over : s->todo || s->heard) {
			if (s->sync) {
				adb_pushed(s);
			} else if (s->todo) {
				adb_begin(s);
			} else {
				adb_typed(s);
			}
			ran = 1;
		}
	}
	return ran;
}

/* While a system runs on another core (usb_poll_command): one message, when one has come, and what it asks for. */
static void
adb_poll(int64_t n)
{
	if (!adb_message_of(n)) {
		adb_gave_up();
	}
	adb_serve();
}

/* What was pushed, run as "oem run" does it; back here when it ends, or at once when it cannot start. */
static void
adb_run_system(void)
{
	adb_to_start = 0;
	adb_status(ADB_SYSTEM);
	set_result("running", 0, 0);
	log_len = 0;
	kernel_part_len = 0;
	storage_left_alone = 1;         /* (the log is had over adb: none of it into the phone's logdump) */
	print("== start (adb) ==\n");
	if (!run_kernel(0, 0)) {
		set_result("not-started", 0, 0);
		print("NOT STARTED\n");
	}
	storage_left_alone = 0;
	screen_quiet = 1;
	adb_shown = -1;
	adb_status(usb_connected ? ADB_HERE : ADB_WAITING);
}

/* Until fastboot is asked for. */
static void
adb_loop(void)
{
	screen_quiet = 1;
	adb_to_fastboot = 0;
	usb_is_adb = 1;
	while (!adb_to_fastboot) {
		if (adb_to_start) {
			adb_run_system();
		}
		if (!usb_connected) {
			adb_offline();
			adb_status(ADB_WAITING);
			adb_waits = 1;
			usb_wait(0xff);         /* returns on the next cable state change */
			adb_waits = 0;
			continue;
		}
		if (!adb_online) {
			adb_status(ADB_CABLE);
		}
		if (!adb_serve() && !adb_message() && !usb_connected) {
			adb_offline();
		}
	}
	USB->stop();
	usb_connected = 0;
	usb_is_adb = 0;
	adb_offline();
	adb_status(ADB_FASTBOOT);
}
