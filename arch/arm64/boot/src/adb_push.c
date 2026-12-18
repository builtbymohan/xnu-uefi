/* Part of the loader (included by adb.c, not compiled alone): "adb push": a system's image and its kernel, into RAM. */
/*
 * "adb push FILE /ram/" goes to one of two places, as what the file begins with says, whatever its name is:
 *
 *   a payload ("XNUP", mkpayload.py): the payload's area, as a download of fastboot's: the kernel, its arguments, its RAM disk;
 *   an APFS image ("NXSB"): the resident image's area of the kernel's window, the system's root, as after "oem ramdisk".
 *
 * Anything else is refused. Nothing goes to the phone's storage. Android's protocol for files (sync) is what a computer's adb
 * speaks: a name of four letters and a number, then so many bytes. Its size is not said before and has no limit of 4 GB.
 *
 * An image counts only when all of it has come: what was there before is given up at the first byte, and a push cut short
 * leaves nothing that could be started.
 */
#define SYNC_STAT       0x54415453u
#define SYNC_LIST       0x5453494cu
#define SYNC_SEND       0x444e4553u
#define SYNC_RECV       0x56434552u
#define SYNC_DATA       0x41544144u
#define SYNC_DONE       0x454e4f44u
#define SYNC_OKAY       0x59414b4fu
#define SYNC_FAIL       0x4c494146u
#define SYNC_QUIT       0x54495551u
#define SYNC_DIRECTORY  040755u
#define SYNC_DATA_MOST  (64u * 1024)

enum { PUSH_UNKNOWN, PUSH_PAYLOAD, PUSH_SYSTEM };

/* the one push there is at a time */
static struct {
	uint32_t ask[2], asked;         /* a question, and how many of its bytes have come */
	uint32_t left;                  /* bytes of a name, or of data, still to come */
	uint32_t name_length;
	char name[256];
	int sending, failed, over;
	int kind;
	uint8_t head[64];               /* the file's first bytes, until it is known what it is */
	uint8_t *to;
	uint64_t got, room, whole;      /* (WHOLE: as long as the file says of itself that it is) */
	uint8_t reply[512];
	uint32_t reply_length;
} push;

static void
push_reply(const void *data, uint32_t length)
{
	if (length <= sizeof(push.reply) - push.reply_length) {
		memcpy(push.reply + push.reply_length, data, length);
		push.reply_length += length;
	}
}

/* said at once: the computer stops sending when it hears it. What still comes of the file is let go by */
static void
push_fail(const char *why)
{
	uint32_t answer[2] = { SYNC_FAIL, 0 };

	if (push.failed) {
		return;
	}
	push.failed = 1;
	if (push.kind != PUSH_UNKNOWN) {
		adb_progress(NULL, push.got, push.whole, -1);
	}
	adb_status(ADB_HERE);
	while (why[answer[1]] != 0) {
		answer[1]++;
	}
	push_reply(answer, sizeof(answer));
	push_reply(why, answer[1]);
	note("push: %s\n", why);
}

static void
push_fail_sizes(const char *what, uint64_t needs, uint64_t room)
{
	static char why[128];

	format_into(why, sizeof(why), "%s: %d MB, and there is room for %d MB", what, (needs + 0xfffff) >> 20, room >> 20);
	push_fail(why);
}

/* what is begun and not whole is nothing */
static void
push_forget(void)
{
	if (push.sending && push.kind == PUSH_PAYLOAD) {
		((struct payload_header *)PAYLOAD_BASE)->magic = 0;
	}
	push.sending = 0;
	push.kind = PUSH_UNKNOWN;
}

/* the first 64 bytes are there: what the file is, and whether it fits */
static void
push_begin(void)
{
	const uint8_t *h = push.head;
	struct payload_info pi;
	uint32_t word[2], block;
	uint64_t blocks, before;
	const char *no_room;

	memcpy(word, h, sizeof(word));
	if (word[0] == PAYLOAD_MAGIC) {
		push.room = PAYLOAD_MAX_SIZE;
		push.whole = sizeof(struct payload_header) + (uint64_t)word[1];
		if (push.whole > push.room) {
			push_fail_sizes("the kernel's payload is too big", push.whole, push.room);
			return;
		}
		push.kind = PUSH_PAYLOAD;
		push.to = (uint8_t *)PAYLOAD_BASE;
		adb_progress("the kernel", 0, push.whole, 0);
		adb_status(ADB_TAKING);
		word[0] = 0;                    /* (its first word last: until then it is none) */
		memcpy(push.to, word, sizeof(word));
		memcpy(push.to + sizeof(word), h + sizeof(word), sizeof(push.head) - sizeof(word));
	} else if (memcmp(h + 32, "NXSB", 4) == 0) {
		memcpy(&block, h + 36, 4);
		memcpy(&blocks, h + 40, 8);
		if (block < 4096 || block > 65536 || (block & (block - 1)) || blocks == 0 || blocks >> 40) {
			push_fail("a damaged APFS image");
			return;
		}
		push.whole = block * blocks;
		if (win_size == 0) {
			parse_payload(&pi, 0);
			choose_window(&pi);
		}
		no_room = download_room(1, 0, 0, 0, win_size, &before, &push.room);
		if (no_room != NULL) {
			push_fail(no_room);
			return;
		}
		if (push.whole > push.room) {
			push_fail_sizes("the system's image is too big", push.whole, push.room);
			return;
		}
		push.kind = PUSH_SYSTEM;
		push.to = (uint8_t *)(win_base + RESIDENT_RD_OFFSET);
		adb_progress("the system", 0, push.whole, 0);
		adb_status(ADB_TAKING);
		resident_rd_size = spilled = 0;
		memcpy(push.to, h, sizeof(push.head));
	} else {
		push_fail("neither a kernel's payload nor an APFS image: nothing taken");
	}
}

static void
push_data(const uint8_t *data, uint32_t length)
{
	uint32_t n;

	while (length != 0 && !push.failed) {
		if (push.got < sizeof(push.head)) {
			n = (uint32_t)(sizeof(push.head) - push.got);
			n = length < n ? length : n;
			memcpy(push.head + push.got, data, n);
			push.got += n;
			if (push.got == sizeof(push.head)) {
				push_begin();
				push.over = push.failed;
			}
		} else {
			n = length;
			if (n > push.room - push.got) {
				push_fail("longer than the room for it");
				return;
			}
			memcpy(push.to + push.got, data, n);
			push.got += n;
			adb_progress(NULL, push.got, push.whole, 0);
		}
		data += n;
		length -= n;
	}
}

static void
push_done(void)
{
	static const uint32_t okay[2] = { SYNC_OKAY, 0 };
	struct payload_info pi;

	if (!push.sending) {
		push_fail("no file was begun");
	} else if (!push.failed && (push.kind == PUSH_UNKNOWN || push.got < push.whole)) {
		push_fail("the file is cut short");
	}
	if (!push.failed && push.kind == PUSH_PAYLOAD) {
		((struct payload_header *)PAYLOAD_BASE)->magic = PAYLOAD_MAGIC;
		if (!parse_payload(&pi, 0) || pi.kernel == NULL) {
			push_fail("a payload with no kernel in it, or a damaged one");
		}
	}
	if (!push.failed) {
		if (push.kind == PUSH_SYSTEM) {
			resident_rd_size = push.got;
		}
		note("push: %s, %d bytes\n", push.kind == PUSH_SYSTEM ? "the system's image" : "the kernel's payload", push.got);
		push_reply(okay, sizeof(okay));
		adb_progress(NULL, push.got, push.whole, 1);
		adb_status(ADB_HERE);
		push.sending = 0;
	}
	push_forget();
	push.failed = 0;
}

/* a name has come whole */
static void
push_named(void)
{
	uint32_t answer[5] = { SYNC_STAT, 0, 0, 0, 0 };
	const char *name = push.name;

	push.name[push.name_length] = 0;
	if (push.ask[0] == SYNC_STAT) {
		/* (a directory: so adb puts the file's own name behind it) */
		if (str_eq(name, "/ram") || str_eq(name, "/ram/")) {
			answer[1] = SYNC_DIRECTORY;
		}
		push_reply(answer, 16);
	} else if (push.ask[0] == SYNC_LIST) {
		answer[0] = SYNC_DONE;
		push_reply(answer, sizeof(answer));
	} else if (push.ask[0] == SYNC_RECV) {
		push_fail("there are no files here to pull");
		push.failed = 0;
	} else {
		push_forget();
		push.failed = 0;
		push.got = push.whole = push.room = 0;
		push.sending = 1;
		if (running_live != NULL) {
			push_fail("a system is running (adb shell stop ends it)");
		} else if (!starts_with(name, "/ram/")) {
			push_fail("files go to RAM only: adb push FILE /ram/");
		}
		push.over = push.failed;        /* (the stream is closed after the answer: the file is not sent for nothing) */
	}
}

static void
push_take(const uint8_t *data, uint32_t length)
{
	while (length != 0 && !push.over) {
		uint32_t n = length;

		if (push.asked < sizeof(push.ask)) {
			n = (uint32_t)sizeof(push.ask) - push.asked;
			n = length < n ? length : n;
			memcpy((uint8_t *)push.ask + push.asked, data, n);
			push.asked += n;
			if (push.asked == sizeof(push.ask)) {
				uint32_t what = push.ask[0];

				push.left = push.ask[1];
				push.name_length = 0;
				if (what == SYNC_DONE) {                /* (its number is the file's time) */
					push_done();
					push.asked = push.left = 0;
				} else if (what == SYNC_DATA ? push.left > SYNC_DATA_MOST : what != SYNC_STAT && what != SYNC_LIST &&
				    what != SYNC_SEND && what != SYNC_RECV) {
					if (what != SYNC_QUIT) {
						push_fail("not a question of adb's");
					}
					push.over = 1;
				} else if (what != SYNC_DATA && push.left > 1024) {
					push_fail("too long a name");
					push.over = 1;
				} else if (push.left == 0) {
					if (what != SYNC_DATA) {
						push_named();
					}
					push.asked = 0;
				}
			}
		} else {
			n = length < push.left ? length : push.left;
			if (push.ask[0] == SYNC_DATA) {
				if (push.sending) {
					push_data(data, n);
				} else {
					push_fail("no file was begun");
				}
			} else {
				for (uint32_t i = 0; i < n && push.name_length < sizeof(push.name) - 1; i++) {
					push.name[push.name_length++] = (char)data[i];
				}
			}
			push.left -= n;
			if (push.left == 0) {
				if (push.ask[0] != SYNC_DATA) {
					push_named();
				}
				push.asked = 0;
			}
		}
		data += n;
		length -= n;
	}
}
