/* Part of the loader (included by loader.c, or by tests/fs on a computer): Android's dynamic partitions in "super". */
/*
 * Since Android 10 a phone's vendor, odm, system and product are not partitions of the GPT but pieces of one big one,
 * "super", and its first blocks say where each lies (lp_metadata, from AOSP's system/core/fs_mgr/liblp):
 *
 *   4096      the geometry ("gDla"): the size of one copy of the metadata, how many slots it has copies for
 *   8192      the geometry again
 *   12288     the metadata, one copy for each slot (slot 0 for _a, 1 for _b; a phone without slots has one), each
 *             a header ("0PLA") and its tables: partitions, extents, groups, block devices
 *
 * A partition is a list of extents: so many 512-byte sectors at such a sector of a block device, or so many that read
 * as zeros. Block device 0 is super itself; a phone that got dynamic partitions by an update (a "retrofit": the Pixel
 * 3, some 2019 phones) spreads super over its old system_a and system_b, and names them in the block device table:
 * the caller's OPEN finds those by name.
 *
 * The partitions are named with their slot ("vendor_a"); super_find tries NAME with the slot, then as it is.
 */
#define SUPER_GEOMETRY_MAGIC    0x616c4467u     /* "gDla" */
#define SUPER_HEADER_MAGIC      0x414c5030u     /* "0PLA" */
#define SUPER_MAX_EXTENTS       64
#define SUPER_MAX_DEVICES       4

/* A logical partition: its extents, each on one of the devices */
struct super_part {
	char name[40];
	unsigned extents;
	struct {
		uint64_t at;            /* the logical partition's byte where this extent starts */
		uint64_t length;        /* bytes */
		uint64_t target;        /* the device's byte; ~0: zeros */
		unsigned device;
	} e[SUPER_MAX_EXTENTS];
	struct vol device[SUPER_MAX_DEVICES];
	struct vol vol;                 /* the partition as one volume: super_vol */
};

/* the volume a super_part is: each read split at its extents */
FS_API int
super_read(void *ctx, uint64_t off, uint64_t len, void *buf)
{
	struct super_part *p = ctx;
	uint8_t *out = buf;

	while (len) {
		unsigned i;
		for (i = 0; i < p->extents; i++) {
			if (off >= p->e[i].at && off - p->e[i].at < p->e[i].length)
				break;
		}
		if (i == p->extents)
			return 0;
		uint64_t in = off - p->e[i].at, n = p->e[i].length - in;
		if (n > len)
			n = len;
		if (p->e[i].target == ~0ull) {
			memset(out, 0, n);
		} else {
			struct vol *d = &p->device[p->e[i].device];
			if (!d->read || !d->read(d->ctx, p->e[i].target + in, n, out))
				return 0;
		}
		out += n;
		off += n;
		len -= n;
	}
	return 1;
}

/* The phone's super on SUPER (a volume over the whole partition): does it have dynamic partitions? */
FS_API int
super_is(const struct vol *super)
{
	uint8_t g[8];
	return super->size > 12288 && super->read(super->ctx, 4096, 8, g) && fs_le32(g) == SUPER_GEOMETRY_MAGIC;
}

/*
 * NAME (and NAME with SLOT, "_a", "_b" or "") in SUPER, into P. OPEN finds another block device of a retrofit
 * phone's super by its GPT name (it may be 0: then only super itself is read). BUF is the caller's, 64 KB or more:
 * the metadata is read into it.
 */
FS_API int
super_find(const struct vol *super, const char *name, const char *slot,
	   int (*open)(const char *name, struct vol *out), uint8_t *buf, uint64_t buf_size, struct super_part *p)
{
	uint8_t g[64];

	memset(p, 0, sizeof(*p));
	if (!super->read(super->ctx, 4096, sizeof(g), g) || fs_le32(g) != SUPER_GEOMETRY_MAGIC)
		return FS_BAD;
	uint32_t max = fs_le32(g + 40), slots = fs_le32(g + 44);
	if (max < 4096 || max > buf_size || slots == 0)
		return max > buf_size ? FS_UNSUPPORTED : FS_BAD;

	/* the slot's copy: _b is slot 1 where there are two (a phone without slots, or one A/B only by name, has 1) */
	unsigned copy = slot && slot[0] == '_' && slot[1] == 'b' && slots > 1 ? 1 : 0;
	if (!super->read(super->ctx, 12288 + (uint64_t)copy * max, max, buf) || fs_le32(buf) != SUPER_HEADER_MAGIC)
		return FS_BAD;
	uint32_t header = fs_le32(buf + 8), tables = fs_le32(buf + 44);
	if (header < 128 || (uint64_t)header + tables > max)
		return FS_BAD;
	const uint8_t *t = buf + header;

	/* the tables: where each starts in t, how many entries, each how long */
	uint32_t p_at = fs_le32(buf + 80), p_n = fs_le32(buf + 84), p_size = fs_le32(buf + 88);
	uint32_t x_at = fs_le32(buf + 92), x_n = fs_le32(buf + 96), x_size = fs_le32(buf + 100);
	uint32_t d_at = fs_le32(buf + 116), d_n = fs_le32(buf + 120), d_size = fs_le32(buf + 124);
	if ((uint64_t)p_at + (uint64_t)p_n * p_size > tables || (uint64_t)x_at + (uint64_t)x_n * x_size > tables ||
	    (uint64_t)d_at + (uint64_t)d_n * d_size > tables || p_size < 52 || x_size < 24 || (d_n && d_size < 64))
		return FS_BAD;

	for (int with_slot = 1; with_slot >= 0; with_slot--) {
		char want[40];
		unsigned k = 0;
		for (const char *c = name; *c && k < 36; c++)
			want[k++] = *c;
		for (const char *c = with_slot && slot ? slot : ""; *c && k < 36; c++)
			want[k++] = *c;
		want[k] = 0;
		if (with_slot && (!slot || !slot[0]))
			continue;

		for (uint32_t i = 0; i < p_n; i++) {
			const uint8_t *e = t + p_at + (uint64_t)i * p_size;
			unsigned j = 0;
			while (j < 36 && e[j] && e[j] == (uint8_t)want[j])
				j++;
			if (j > 36 || (j < 36 && e[j]) || want[j])
				continue;

			/* found: its extents */
			uint32_t first = fs_le32(e + 40), n = fs_le32(e + 44);
			if (n > SUPER_MAX_EXTENTS || (uint64_t)first + n > x_n)
				return FS_UNSUPPORTED;
			memcpy(p->name, want, k + 1);
			p->device[0] = *super;
			uint64_t at = 0;
			for (uint32_t x = 0; x < n; x++) {
				const uint8_t *xe = t + x_at + (uint64_t)(first + x) * x_size;
				uint64_t sectors = fs_le64(xe);
				uint32_t type = fs_le32(xe + 8), source = fs_le32(xe + 20);
				p->e[x].at = at;
				p->e[x].length = sectors * 512;
				p->e[x].target = type == 1 ? ~0ull : fs_le64(xe + 12) * 512;
				p->e[x].device = source;
				if (type > 1 || source >= SUPER_MAX_DEVICES || (source && source >= d_n))
					return FS_UNSUPPORTED;
				/* a retrofit phone's other device: the block device table names its partition */
				if (type == 0 && source && !p->device[source].read) {
					const uint8_t *d = t + d_at + (uint64_t)source * d_size;
					char dev[40];
					unsigned m = 0;
					while (m < 36 && d[24 + m]) {
						dev[m] = (char)d[24 + m];
						m++;
					}
					dev[m] = 0;
					if (!open || !open(dev, &p->device[source]))
						return FS_NOT_FOUND;
				}
				at += sectors * 512;
			}
			p->extents = n;
			p->vol.read = super_read;
			p->vol.ctx = p;
			p->vol.size = at;
			return FS_OK;
		}
	}
	return FS_NOT_FOUND;
}

/* Each logical partition's name (with its slot), for a listing: FN gets each, until it returns nonzero */
FS_API int
super_list(const struct vol *super, const char *slot, uint8_t *buf, uint64_t buf_size,
	   int (*fn)(void *arg, const char *name, uint64_t size), void *arg)
{
	uint8_t g[64];

	if (!super->read(super->ctx, 4096, sizeof(g), g) || fs_le32(g) != SUPER_GEOMETRY_MAGIC)
		return FS_BAD;
	uint32_t max = fs_le32(g + 40), slots = fs_le32(g + 44);
	if (max < 4096 || max > buf_size)
		return FS_UNSUPPORTED;
	unsigned copy = slot && slot[0] == '_' && slot[1] == 'b' && slots > 1 ? 1 : 0;
	if (!super->read(super->ctx, 12288 + (uint64_t)copy * max, max, buf) || fs_le32(buf) != SUPER_HEADER_MAGIC)
		return FS_BAD;
	uint32_t header = fs_le32(buf + 8);
	const uint8_t *t = buf + header;
	uint32_t p_at = fs_le32(buf + 80), p_n = fs_le32(buf + 84), p_size = fs_le32(buf + 88);
	uint32_t x_at = fs_le32(buf + 92), x_size = fs_le32(buf + 100);
	if (header + (uint64_t)p_at + (uint64_t)p_n * p_size > max)
		return FS_BAD;
	for (uint32_t i = 0; i < p_n; i++) {
		const uint8_t *e = t + p_at + (uint64_t)i * p_size;
		char n[40];
		unsigned j = 0;
		while (j < 36 && e[j]) {
			n[j] = (char)e[j];
			j++;
		}
		n[j] = 0;
		uint64_t size = 0;
		for (uint32_t x = 0; x < fs_le32(e + 44); x++) {
			uint64_t at = header + x_at + (uint64_t)(fs_le32(e + 40) + x) * x_size;
			if (at + 8 <= max)
				size += fs_le64(buf + at) * 512;
		}
		if (fn(arg, n, size))
			break;
	}
	return FS_OK;
}
