/* Part of the loader (included by loader.c, not compiled alone): the phone's own firmware, read from its partitions. */
/*
 * What Darwin's drivers run on the phone's parts -- the touch controller's firmware, the GPU's, the Wi-Fi and Bluetooth
 * radio's, the audio DSP's that also measures the battery -- is the maker's, and every phone has it where Android finds
 * it: /vendor/firmware (an ext4 or EROFS volume inside super), the modem's image (FAT, "modem_a"), the Bluetooth
 * partition (FAT), /odm. This reads it there, each time a kernel is started, read only, through the loader's file
 * systems (volume.h: super's logical partitions, ext4, EROFS, FAT, exFAT) and the slot the phone runs (slot.c).
 *
 * Which files: the payload's "firmware" entry, a pattern a line (* and ?, any case), made by OpenCore from the phone's
 * board and device tree. What matches is laid end to end in the kernel's memory as one pack ("FWPK", fw_pack below),
 * which the device tree's /chosen/memory-map gives as "FirmwarePack"; the kernel's drivers find their files in it as in
 * a RAM disk's fw/ (drivers/board/image.c). Nothing is written to the storage, and nothing is kept: the next start reads
 * it again, from what the phone has then.
 */
#define FW_MAX_WANT     128
#define FW_MAX_FILES    192
#define FW_NAME         48
#define FW_PACK_MAGIC   0x4b505746u     /* "FWPK" */
#define FW_PACK_MOST    (160ull << 20)  /* (the files a phone's drivers take are some 40 MB: a modem's are not asked for) */

struct fw_pack_entry {
	char name[FW_NAME];
	uint64_t offset, size;          /* from the pack's start; each file starts on a page */
};

static struct {
	char want[FW_MAX_WANT][FW_NAME];
	unsigned wants;
	const char *slot;               /* "_a", "_b" or "" (slot.c) */
	uint8_t *pack;                  /* where the pack is built: its place in the kernel's memory */
	uint64_t room, used;
	unsigned files;
	struct fw_pack_entry *entry;
	uint8_t *work;                  /* EROFS's, at the room's far end: what it decompresses into */
} fw;

static int
fw_lower(int c)
{
	return c >= 'A' && c <= 'Z' ? c + 32 : c;
}

static int
fw_match(const char *pattern, const char *name)
{
	return fs_match(pattern, name, 1);
}

/* --- the storage as volumes (volume.h's struct vol) -------------------------------------------------------------- */

#define FW_MAX_VOLUMES  8
#define FW_WORK         (2ull << 20)    /* EROFS's work area: twice its biggest pcluster, as volume.h asks */

/* LEN bytes at OFF of a partition, through the block buffer's first half (super's metadata goes into the second) */
static int
fw_blk_read(void *ctx, uint64_t off, uint64_t len, void *buf)
{
	efi_block_io *bio = ctx;
	uint32_t bs = bio->media->block_size;
	uint64_t end = (bio->media->last_block + 1) * bs;
	uint8_t *dest = buf;

	if (bs == 0 || bs > 65536 || off > end || len > end - off) {
		return 0;
	}
	while (len > 0) {
		uint64_t first = off / bs, skip = off % bs, blocks = (skip + len + bs - 1) / bs, got;

		if (blocks * bs > BLOCK_BUFFER_SIZE / 2) {
			blocks = BLOCK_BUFFER_SIZE / 2 / bs;
		}
		if (EFI_ERROR(bio->read_blocks(bio, bio->media->media_id, first, blocks * bs, block_buffer))) {
			return 0;
		}
		got = blocks * bs - skip < len ? blocks * bs - skip : len;
		memcpy(dest, block_buffer + skip, got);
		dest += got;
		off += got;
		len -= got;
	}
	return 1;
}

/* a GPT partition by its name as a volume: 1 if there is one */
static int
fw_partition(const char *name, struct vol *out)
{
	efi_block_io *bio = partition_named(name);

	if (bio == NULL) {
		return 0;
	}
	out->read = fw_blk_read;
	out->ctx = bio;
	out->size = (bio->media->last_block + 1) * bio->media->block_size;
	return 1;
}

static struct {
	char name[24];                  /* as asked: "vendor" */
	struct vol vol;                 /* a partition's own, or super_part's */
	struct super_part part;         /* where it is one of super's */
	struct fs fs;
	int mounted;
} fw_vols[FW_MAX_VOLUMES];
static unsigned fw_volumes;

/* BASE with the slot's suffix, else as it is: a partition of its own, else one of super's (super.c, the slot's copy) */
static int
fw_volume(const char *base, unsigned v)
{
	char name[24];
	unsigned k = 0;
	struct vol super;

	for (const char *c = base; *c && k < sizeof(name) - 3; c++) {
		name[k++] = *c;
	}
	name[k] = 0;
	memset(&fw_vols[v], 0, sizeof(fw_vols[v]));
	memcpy(fw_vols[v].name, name, k + 1);
	for (const char *c = fw.slot; *c && k < sizeof(name) - 1; c++) {
		name[k++] = *c;
	}
	name[k] = 0;
	if (fw_partition(name, &fw_vols[v].vol) || fw_partition(fw_vols[v].name, &fw_vols[v].vol)) {
		return 1;
	}
	if (!fw_partition("super", &super) ||
	    super_find(&super, fw_vols[v].name, fw.slot, fw_partition, block_buffer + BLOCK_BUFFER_SIZE / 2,
	    BLOCK_BUFFER_SIZE / 2, &fw_vols[v].part) != FS_OK) {
		return 0;
	}
	fw_vols[v].vol = fw_vols[v].part.vol;
	return 1;
}

/* the volume's file system, mounted once; 0 if it has none this reads */
static struct fs *
fw_fs(unsigned v)
{
	if (!fw_vols[v].mounted) {
		fw_vols[v].mounted = fs_mount(&fw_vols[v].fs, &fw_vols[v].vol, fw.work, FW_WORK) == FS_OK ? 1 : -1;
	}
	return fw_vols[v].mounted > 0 ? &fw_vols[v].fs : NULL;
}

/* --- what is found: listed first, read into the pack after ------------------------------------------------------- */

static struct {
	char name[FW_NAME];
	uint8_t volume;
	struct fs_node node;
} fw_found[FW_MAX_FILES];
static unsigned fw_founds;
static unsigned fw_walking;             /* the volume fs_walk is in */

static int
fw_wanted(const char *name)
{
	for (unsigned i = 0; i < fw.wants; i++) {
		if (fw_match(fw.want[i], name)) {
			return 1;
		}
	}
	return 0;
}

/* a file fs_walk found: kept to be read if it is wanted and not already found somewhere before (the first place wins) */
static int
fw_seen(__attribute__((unused)) void *arg, const char *path, struct fs_node *node)
{
	const char *name = path;
	unsigned length;

	for (const char *c = path; *c; c++) {
		if (*c == '/') {
			name = c + 1;
		}
	}
	length = (unsigned)str_len(name);
	if (length == 0 || length >= FW_NAME || node->size == 0 || !fw_wanted(name)) {
		return 0;
	}
	for (unsigned i = 0; i < fw_founds; i++) {
		if (str_eq(fw_found[i].name, name)) {
			return 0;
		}
	}
	memcpy(fw_found[fw_founds].name, name, length + 1);
	fw_found[fw_founds].volume = (uint8_t)fw_walking;
	fw_found[fw_founds].node = *node;
	return ++fw_founds >= FW_MAX_FILES;
}

/* FOLDER of volume V, two levels of folders down */
static void
fw_search(unsigned v, const char *folder)
{
	struct fs *fs = fw_fs(v);

	if (fs != NULL) {
		fw_walking = v;
		fs_walk(fs, folder, "*", 2, fw_seen, NULL);
	}
}

/* what was listed, read into the pack one after the other, each on a page of its own */
static void
fw_read_found(void)
{
	for (unsigned i = 0; i < fw_founds; i++) {
		uint64_t at = (fw.used + 4095) & ~4095ULL, size = fw_found[i].node.size;
		struct fs *fs = fw_fs(fw_found[i].volume);

		if (at > fw.room || size > fw.room - at) {
			print("firmware: %s: %x bytes, no room left for it\n", fw_found[i].name, size);
			continue;
		}
		if (fs == NULL || fs_read(fs, &fw_found[i].node, 0, size, fw.pack + at) != (int64_t)size) {
			print("firmware: %s in %s: not read\n", fw_found[i].name, fw_vols[fw_found[i].volume].name);
			continue;
		}
		struct fw_pack_entry *entry = &fw.entry[fw.files++];

		memset(entry, 0, sizeof(*entry));
		memcpy(entry->name, fw_found[i].name, str_len(fw_found[i].name) + 1);
		entry->offset = at;
		entry->size = size;
		fw.used = at + size;
	}
}

/* --- what the phone has, from its own device tree ---------------------------------------------------------------- */
/*
 * Which firmware to read, when the payload names none: from the device tree the phone's own firmware gave (any phone's,
 * not a list per model), each node that is on (status "okay", or none) says what it is by its compatible and what it
 * runs by its properties:
 *
 *   qcom,firmware-name, firmware-name     a remote processor's image ("adsp", "wpss", "a660_zap"): NAME.mdt, NAME.b*
 *   adsp-fw-names                         the same, the audio DSP's loader
 *   any *fw*, *firmware* string that      a file by its name ("goodix_firmware_m20.bin", "aw8697_haptic.bin")
 *   names a file
 *   qcom,adreno-gpu-aNNN, qcom,gpu-model  the GPU's microcode: aG*_sqe.fw, aG*_gmu.bin (G its generation)
 *   qcom,wcn6750, icnss, cnss2            the Wi-Fi's board data and regulatory database
 *   *-bt, qca,*bt*                        the Bluetooth radio's patch and NVM
 *   goodix, focaltech, novatek, ...       the touch controller's firmware, by its maker's name
 *   awinic, ...                           the haptic driver's and the amplifier's
 *   qcom,battery-charger (pmic-glink)     the battery, measured by the audio DSP: the DSP's image is wanted then
 *
 * A modem's, a video core's and a secure VM's are left out: no driver of Darwin's runs them, and the modem's alone is
 * bigger than all the rest.
 */
static const uint8_t *phone_tree(uint32_t *size);       /* (adb.c) */
static int starts_with(const char *s, const char *prefix);     /* (usb.c) */

static struct {
	int battery;                    /* 1: pmic-glink, the audio DSP's; 2: the PMIC's fuel gauge itself; 3: MediaTek's */
	int gpu;                        /* the Adreno generation, 0 for none */
	char gpu_model[24], wifi[24], bt[24], touch[24], panel[48];
	int haptic, amplifier;
	struct {                        /* the panel's light, from its node (fw_panel_light) */
		int dcs;                /* 1: the panel takes MIPI DCS 0x51 (qcom,mdss-dsi-bl-pmic-control-type bl_ctrl_dcs) */
		uint32_t min, max, dsi; /* its numbers, and the first DSI controller's registers */
		int msb_first;          /* qcom,mdss-dsi-bl-inverted-dbv */
	} light;
} fw_hw;

static uint32_t fw_be32(const uint8_t *p) { return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3]; }

static void
fw_want(const char *pattern)
{
	unsigned k = 0;

	for (unsigned i = 0; i < fw.wants; i++) {
		if (str_eq(fw.want[i], pattern)) {
			return;
		}
	}
	if (fw.wants >= FW_MAX_WANT) {
		return;
	}
	for (; pattern[k] && k < FW_NAME - 1; k++) {
		fw.want[fw.wants][k] = (char)fw_lower(pattern[k]);
	}
	fw.want[fw.wants++][k] = 0;
}

/* NAME's text has PART in it, case not minded */
static int
fw_has(const char *name, unsigned length, const char *part)
{
	unsigned n = (unsigned)str_len(part);

	for (unsigned i = 0; i + n <= length; i++) {
		unsigned k = 0;

		while (k < n && fw_lower(name[i + k]) == fw_lower(part[k])) {
			k++;
		}
		if (k == n) {
			return 1;
		}
	}
	return 0;
}

static void
fw_copy(char *to, unsigned room, const char *from, unsigned length)
{
	unsigned k = 0;

	for (; k < length && k < room - 1 && from[k]; k++) {
		to[k] = from[k];
	}
	to[k] = 0;
}

/* a remote processor's image NAME: its .mdt and segments, or the file itself when it has an extension */
static void
fw_want_image(const char *name, unsigned length)
{
	static const char *const unused[] = { "modem", "mba", "trustedvm", "venus", "evass", "cvpss", "ipa_fws", "spss",
		"yupik_ipa_fws", "cdsp", "slpi", NULL };
	char pattern[FW_NAME];

	if (length == 0 || length > FW_NAME - 4) {
		return;
	}
	for (unsigned i = 0; unused[i]; i++) {
		if (str_len(unused[i]) == length && fw_has(name, length, unused[i])) {
			return;
		}
	}
	if (length >= 6 && fw_has(name, 6, "camera")) {
		return;                 /* (the camera's processors: no driver of Darwin's starts them) */
	}
	for (unsigned i = 0; i < length; i++) {
		if (name[i] == '.' || name[i] == '/') {
			/* (a path: its last part) */
			const char *last = name;

			for (unsigned k = 0; k < length; k++) {
				if (name[k] == '/') {
					last = name + k + 1;
				}
			}
			fw_copy(pattern, sizeof(pattern), last, (unsigned)(name + length - last));
			fw_want(pattern);
			return;
		}
	}
	fw_copy(pattern, sizeof(pattern) - 4, name, length);
	unsigned k = (unsigned)str_len(pattern);

	memcpy(pattern + k, ".mdt", 5);
	fw_want(pattern);
	memcpy(pattern + k, ".b*", 4);
	fw_want(pattern);
	memcpy(pattern + k, ".mbn", 5);
	fw_want(pattern);
}

/* a string property's value: does one of its strings name a file (letters, digits, _-. and an extension) */
static void
fw_want_files_in(const char *value, unsigned length)
{
	for (unsigned at = 0; at < length;) {
		unsigned n = 0, dot = 0, ok = 1;

		while (at + n < length && value[at + n] != 0) {
			char c = value[at + n];

			ok &= (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '-' ||
			    c == '.' || c == '/';
			dot = c == '.' ? n : dot;
			n++;
		}
		if (ok && dot != 0 && n - dot >= 2 && n - dot <= 5 && n < FW_NAME) {
			fw_want_image(value + at, n);
		}
		at += n + 1;
	}
}

static void
fw_detect_node(const char *node, unsigned node_length, const uint8_t *strings, const uint8_t *props[], unsigned count)
{
	const char *compatible = NULL;
	unsigned compatible_length = 0;

	for (unsigned i = 0; i < count; i++) {
		const char *name = (const char *)strings + fw_be32(props[i] + 4);

		if (str_eq(name, "status")) {
			const char *v = (const char *)props[i] + 8;

			if (!(fw_be32(props[i]) >= 2 && v[0] == 'o' && v[1] == 'k')) {
				return;                 /* (a part this phone does not have, or does not use) */
			}
		}
		if (str_eq(name, "compatible")) {
			compatible = (const char *)props[i] + 8;
			compatible_length = fw_be32(props[i]);
		}
	}
	for (unsigned i = 0; i < count; i++) {
		const char *name = (const char *)strings + fw_be32(props[i] + 4);
		const char *value = (const char *)props[i] + 8;
		unsigned length = fw_be32(props[i]), name_length = (unsigned)str_len(name);

		if (str_eq(name, "qcom,firmware-name") || str_eq(name, "firmware-name") || str_eq(name, "adsp-fw-names")) {
			for (unsigned at = 0; at < length;) {
				unsigned n = 0;

				while (at + n < length && value[at + n]) {
					n++;
				}
				fw_want_image(value + at, n);
				at += n + 1;
			}
		} else if (fw_has(name, name_length, "fw") || fw_has(name, name_length, "firmware") ||
		    fw_has(name, name_length, "cfg") || fw_has(name, name_length, "config-name")) {
			fw_want_files_in(value, length);
		} else if (str_eq(name, "qcom,gpu-model") && length > 1) {
			fw_copy(fw_hw.gpu_model, sizeof(fw_hw.gpu_model), value, length);
		} else if (str_eq(name, "qcom,mdss-dsi-panel-name") && fw_hw.panel[0] == 0 && length > 1) {
			(void)0;                /* (every panel the build knows is listed: the one in use is /chosen's) */
		}
	}
	if (compatible == NULL) {
		return;
	}
	const char *c = compatible;
	unsigned n = compatible_length;

	if (fw_has(c, n, "qcom,dsi-ctrl-hw-v") && fw_hw.light.dsi == 0) {
		/* the first DSI controller (ctrl0): its address is the node's unit address (dsi_ctrl, the first of reg) */
		for (unsigned i = 0; i < node_length; i++) {
			if (node[i] == '@') {
				uint32_t a = 0;

				for (unsigned k = i + 1; k < node_length; k++) {
					char h = node[k];

					a = a << 4 | (uint32_t)(h >= '0' && h <= '9' ? h - '0' : h >= 'a' && h <= 'f' ? h - 'a' + 10 : 0);
				}
				fw_hw.light.dsi = a;
				break;
			}
		}
	}
	if (fw_has(c, n, "qcom,adreno-gpu-a") || fw_has(c, n, "qcom,adreno") || fw_has(c, n, "qcom,kgsl-3d0")) {
		/* the generation: the digit after "adreno-gpu-a", else the model's first */
		for (unsigned i = 0; i + 17 < n; i++) {
			if (fw_has(c + i, 16, "qcom,adreno-gpu-") && c[i + 16] == 'a' && c[i + 17] >= '2' && c[i + 17] <= '8') {
				fw_hw.gpu = c[i + 17] - '0';
				if (fw_hw.gpu_model[0] == 0) {
					fw_copy(fw_hw.gpu_model, sizeof(fw_hw.gpu_model), c + i + 16, n - i - 16);
				}
			}
		}
	}
	if (fw_has(c, n, "qcom,battery-charger") || fw_has(c, n, "qcom,pmic-glink")) {
		fw_hw.battery = 1;
	} else if (fw_hw.battery == 0 && (fw_has(c, n, "qpnp-qg") || fw_has(c, n, "fg-gen") || fw_has(c, n, "qpnp-fg") ||
	    fw_has(c, n, "qcom,pm8150b-fg") || fw_has(c, n, "spmi-fg"))) {
		fw_hw.battery = 2;
	} else if (fw_hw.battery == 0 && (fw_has(c, n, "mediatek,") && (fw_has(c, n, "gauge") || fw_has(c, n, "battery")))) {
		fw_hw.battery = 3;
	}
	if (fw_has(c, n, "qcom,wcn") && !fw_has(c, n, "-bt") && fw_hw.wifi[0] == 0) {
		fw_copy(fw_hw.wifi, sizeof(fw_hw.wifi), c + 5, n - 5);
	} else if ((fw_has(c, n, "icnss") || fw_has(c, n, "cnss2") || fw_has(c, n, "qca6390") || fw_has(c, n, "qca6490")) &&
	    fw_hw.wifi[0] == 0) {
		fw_copy(fw_hw.wifi, sizeof(fw_hw.wifi), c, n);
	}
	if ((fw_has(c, n, "-bt") || fw_has(c, n, "bluetooth")) && fw_hw.bt[0] == 0 && !fw_has(c, n, "btfmslim")) {
		fw_copy(fw_hw.bt, sizeof(fw_hw.bt), c, n);
	}
	static const char *const touch[] = { "goodix", "focaltech", "novatek", "synaptics", "ilitek", "himax", "chipone",
		"fts", "st,", "sec,", "nvt", "xiaomi,m20-spi", NULL };
	static const char *const touch_files[] = { "goodix*", "focaltech*", "novatek*", "synaptics*", "ilitek*", "himax*",
		"chipone*", NULL, NULL, NULL, "nt36*", "focaltech*" };

	if (fw_has(node, node_length, "touch") || fw_has(node, node_length, "_ts") || fw_has(c, n, "-ts") ||
	    fw_has(c, n, "touch") || fw_has(c, n, "m20-spi")) {
		for (unsigned i = 0; touch[i]; i++) {
			if (fw_has(c, n, touch[i]) || fw_has(node, node_length, touch[i])) {
				if (fw_hw.touch[0] == 0) {
					fw_copy(fw_hw.touch, sizeof(fw_hw.touch), touch[i], (unsigned)str_len(touch[i]));
				}
				if (touch_files[i] != NULL) {
					fw_want(touch_files[i]);
				}
			}
		}
		if (fw_has(c, n, "m20-spi")) {
			fw_want("goodix*");     /* (Xiaomi's: either maker's chip, the straps say which) */
		}
	}
	if (fw_has(c, n, "haptic")) {
		fw_hw.haptic = 1;
		if (fw_has(c, n, "awinic")) {
			fw_want("aw86*_haptic.bin");
			fw_want("aw86*_rtp*.bin");
		}
	}
	if (fw_has(c, n, "smartpa") || fw_has(c, n, "aw882") || fw_has(c, n, "tas2") || fw_has(c, n, "cs35l")) {
		fw_hw.amplifier = 1;
		if (fw_has(c, n, "aw882")) {
			fw_want("aw882xx*");
		}
	}
}

/* the phone's device tree, every node's properties read (fw_detect_node), then the radios' and GPU's files */
static void
fw_detect(void)
{
	uint32_t size = 0;
	const uint8_t *tree = phone_tree(&size);

	memset(&fw_hw, 0, sizeof(fw_hw));
	if (tree == NULL || size < 64) {
		return;
	}
	const uint8_t *structure = tree + fw_be32(tree + 8), *strings = tree + fw_be32(tree + 12);
	const uint8_t *end = structure + fw_be32(tree + 36);
	const uint8_t *props[96];
	const char *node = "";
	unsigned count = 0, node_length = 0, depth = 0, chosen = 0;

	for (const uint8_t *p = structure; p + 4 <= end;) {
		uint32_t token = fw_be32(p);

		if (token == 1 /* begin */ || token == 2 /* end */) {
			if (depth > 0 && count > 0) {
				fw_detect_node(node, node_length, strings, props, count);
			}
			count = 0;
			if (token == 2) {
				depth--;
				p += 4;
				continue;
			}
			node = (const char *)p + 4;
			node_length = (unsigned)str_len(node);
			chosen = depth == 1 && str_eq(node, "chosen");
			depth++;
			p += 4 + ((node_length + 1 + 3) & ~3u);
		} else if (token == 3 /* a property */) {
			uint32_t length = fw_be32(p + 4);

			if (count < sizeof(props) / sizeof(props[0])) {
				props[count++] = p + 4;
			}
			/* the panel in use: ABL's command line names it (msm_drm.dsi_display0=qcom,mdss_dsi_NAME:...) */
			if (chosen && str_eq((const char *)strings + fw_be32(p + 8), "bootargs")) {
				const char *v = (const char *)p + 12;

				for (unsigned i = 0; i + 26 < length; i++) {
					if (fw_has(v + i, 26, "dsi_display0=qcom,mdss_dsi")) {
						unsigned k = 0;

						i += 27;
						while (i + k < length && v[i + k] != ':' && v[i + k] != ' ' && v[i + k]) {
							k++;
						}
						fw_copy(fw_hw.panel, sizeof(fw_hw.panel), v + i, k);
						break;
					}
				}
			}
			p += 12 + ((length + 3) & ~3u);
		} else if (token == 4 /* nothing */) {
			p += 4;
		} else {
			break;
		}
	}
	if (fw_hw.gpu >= 5) {
		char pattern[16];

		format_into(pattern, sizeof(pattern), "a%d*_sqe.fw", (uint64_t)fw_hw.gpu);
		fw_want(pattern);
		format_into(pattern, sizeof(pattern), "a%d*_gmu.bin", (uint64_t)fw_hw.gpu);
		fw_want(pattern);
		format_into(pattern, sizeof(pattern), "a%d*_pfp.fw", (uint64_t)fw_hw.gpu);
		fw_want(pattern);
		format_into(pattern, sizeof(pattern), "a%d*_pm4.fw", (uint64_t)fw_hw.gpu);
		fw_want(pattern);
		format_into(pattern, sizeof(pattern), "a%d*_gpmu.fw2", (uint64_t)fw_hw.gpu);
		fw_want(pattern);
	}
	if (fw_hw.wifi[0] != 0) {
		fw_want("bdwlan*");
		fw_want("bd_*.elf");
		fw_want("regdb*.bin");
		fw_want("wpss.*");
		fw_want("amss*.bin");
		fw_want("m3*.bin");
		fw_want("wlanmdsp.mbn");
	}
	if (fw_hw.bt[0] != 0) {
		static const char *const bt[] = { "msbtfw*", "msnv*", "htbtfw*", "htnv*", "crbtfw*", "crnv*", "apbtfw*", "apnv*",
			"hpbtfw*", "hpnv*", "hmtbtfw*", "hmtnv*", NULL };

		for (unsigned i = 0; bt[i]; i++) {
			fw_want(bt[i]);
		}
	}
	if (fw_hw.battery == 1) {
		fw_want("adsp.mdt");    /* (pmic-glink: the battery is the audio DSP's to measure) */
		fw_want("adsp.b*");
	}
	print("hardware: battery %s, GPU %s, Wi-Fi %s, Bluetooth %s, touch %s%s%s, panel %s\n",
	    fw_hw.battery == 1 ? "pmic-glink (the audio DSP's)" : fw_hw.battery == 2 ? "the PMIC's fuel gauge" :
	    fw_hw.battery == 3 ? "MediaTek's gauge" : "none found",
	    fw_hw.gpu_model[0] ? fw_hw.gpu_model : "none found", fw_hw.wifi[0] ? fw_hw.wifi : "none found",
	    fw_hw.bt[0] ? fw_hw.bt : "none found", fw_hw.touch[0] ? fw_hw.touch : "none found",
	    fw_hw.haptic ? ", haptic" : "", fw_hw.amplifier ? ", amplifier" : "", fw_hw.panel[0] ? fw_hw.panel : "not said");
}

/* the pack has a file NAME begins with (a pattern's fixed part) */
static int
fw_packed(const char *pattern)
{
	for (unsigned i = 0; i < fw.files; i++) {
		if (fw_match(pattern, fw.entry[i].name)) {
			return 1;
		}
	}
	return 0;
}

/*
 * The panel in use's light, from its own node (qcom,mdss_dsi_NAME, NAME as ABL's command line gave it): how it is told a
 * brightness and between which numbers. Android's normal range ends at the factory maximum where there is one: above it
 * is the panel's high brightness mode, for sunlight, which only the panel's maker's software should ask for.
 */
static void
fw_panel_light(void)
{
	uint32_t size = 0, factory = 0;
	const uint8_t *tree = phone_tree(&size);
	char want[80];
	unsigned want_length;

	if (tree == NULL || size < 64 || fw_hw.panel[0] == 0) {
		return;
	}
	format_into(want, sizeof(want), "qcom,mdss_dsi_%s", fw_hw.panel);
	want_length = (unsigned)str_len(want);

	const uint8_t *structure = tree + fw_be32(tree + 8), *strings = tree + fw_be32(tree + 12);
	const uint8_t *end = structure + fw_be32(tree + 36);
	unsigned depth = 0, inside = 0;

	for (const uint8_t *p = structure; p + 4 <= end;) {
		uint32_t token = fw_be32(p);

		if (token == 1) {
			const char *node = (const char *)p + 4;
			unsigned n = (unsigned)str_len(node);

			depth++;
			if (inside == 0 && n == want_length && memcmp(node, want, n) == 0) {
				inside = depth;
			}
			p += 4 + ((n + 1 + 3) & ~3u);
		} else if (token == 2) {
			if (inside == depth) {
				break;
			}
			depth--;
			p += 4;
		} else if (token == 3) {
			uint32_t length = fw_be32(p + 4);
			const char *name = (const char *)strings + fw_be32(p + 8), *value = (const char *)p + 12;

			if (inside == depth && inside != 0) {
				uint32_t number = length == 4 ? fw_be32(p + 12) : 0;

				if (str_eq(name, "qcom,mdss-dsi-bl-pmic-control-type")) {
					fw_hw.light.dcs = fw_has(value, length, "bl_ctrl_dcs");
				} else if (str_eq(name, "qcom,mdss-dsi-bl-min-level")) {
					fw_hw.light.min = number;
				} else if (str_eq(name, "qcom,mdss-dsi-bl-max-level")) {
					fw_hw.light.max = number;
				} else if (str_eq(name, "qcom,mdss-dsi-factory-bl-max-level")) {
					factory = number;
				} else if (str_eq(name, "qcom,mdss-dsi-bl-inverted-dbv")) {
					fw_hw.light.msb_first = 1;
				}
			}
			p += 12 + ((length + 3) & ~3u);
		} else if (token == 4) {
			p += 4;
		} else {
			break;
		}
	}
	if (factory > fw_hw.light.min && (fw_hw.light.max == 0 || factory < fw_hw.light.max)) {
		fw_hw.light.max = factory;
	}
	if (fw_hw.light.min == 0 && fw_hw.light.max > 0) {
		fw_hw.light.min = 1;    /* (0 is a dark panel; the kernel wants the lowest that still lights) */
	}
	print("hardware: the panel's light: %s, %d to %d, %s, DSI at %x\n", fw_hw.light.dcs ? "DCS" : "not DCS (a PMIC's or none)",
	    (uint64_t)fw_hw.light.min, (uint64_t)fw_hw.light.max, fw_hw.light.msb_first ? "most significant byte first" :
	    "least significant byte first", (uint64_t)fw_hw.light.dsi);
}

/*
 * The kernel's arguments for what the phone has and what was found for it, each only when the command line does not
 * say it already (said, even =0, it is the payload's to decide); "hw=manual" on the command line: none.
 */
static void
fw_args(char *out, unsigned room, const char *cmdline)
{
	static const char *const names[] = { "adsp=", "gpu=", "touchscreen=", "backlight=", NULL };
	int has[4] = { 0, 0, 0, 0 };
	static char light[128];
	unsigned n = 0;

	out[0] = 0;
	for (const char *c = cmdline; *c; c++) {
		if (c != cmdline && c[-1] != ' ') {
			continue;
		}
		if (starts_with(c, "hw=manual")) {
			return;
		}
		for (unsigned i = 0; names[i]; i++) {
			has[i] |= starts_with(c, names[i]);
		}
	}
	const char *add[4] = { NULL, NULL, NULL, NULL };

	if (!has[0] && fw_hw.battery == 1 && fw_packed("adsp.mdt")) {
		add[0] = "adsp=1";      /* the battery, and the speaker's DSP */
	}
	if (!has[1] && fw_hw.gpu == 6 && fw_packed("a660_sqe.fw") && fw_packed("a660_gmu.bin") && fw_packed("a660_zap.mdt")) {
		add[1] = "gpu=1";       /* (the Adreno 6xx the kernel's driver knows: its microcode by those names) */
	}
	if (!has[2] && fw_hw.touch[0] != 0) {
		add[2] = "touchscreen=1";
	}
	/*
	 * The panel's light, where the board does not describe it (no backlight= of its own): a DCS panel by its own
	 * numbers; anything else by darkening the picture itself, which works on any phone (the kernel's backend soft, which
	 * it falls back to as well where it cannot reach the DSI controller of this SoC).
	 */
	if (!has[3]) {
		if (fw_hw.light.dcs && fw_hw.light.dsi != 0 && fw_hw.light.max > fw_hw.light.min) {
			format_into(light, sizeof(light), "backlight=2 bl_backend=dcs bl_dsi=0x%x bl_min=%d bl_max=%d bl_bytes=%d bl_le=%d",
			    (uint64_t)fw_hw.light.dsi, (uint64_t)fw_hw.light.min, (uint64_t)fw_hw.light.max,
			    (uint64_t)(fw_hw.light.max > 0xff ? 2 : 1), (uint64_t)(fw_hw.light.msb_first ? 0 : 1));
		} else {
			format_into(light, sizeof(light), "backlight=2 bl_backend=soft");
		}
		add[3] = light;
	}
	for (unsigned i = 0; i < 4; i++) {
		for (const char *c = add[i]; c != NULL && *c && n + 2 < room; c++) {
			out[n++] = *c;
		}
		if (add[i] != NULL && n + 1 < room) {
			out[n++] = ' ';
		}
	}
	out[n] = 0;
	if (n != 0) {
		print("hardware: added for it: %s\n", out);
	}
}

/* --- the whole of it ----------------------------------------------------------------------------------------------- */

/* the payload's "firmware" entry: patterns, a line each (# begins a comment) */
static void
fw_wants_from(const char *text, uint32_t size)
{
	fw.wants = 0;
	for (uint32_t i = 0; text != NULL && i < size && fw.wants < FW_MAX_WANT;) {
		unsigned k = 0;

		while (i < size && (text[i] == '\n' || text[i] == '\r' || text[i] == ' ')) {
			i++;
		}
		if (i < size && text[i] == '#') {
			while (i < size && text[i] != '\n') {
				i++;
			}
			continue;
		}
		while (i < size && text[i] != '\n' && text[i] != '\r' && text[i] != 0 && k < FW_NAME - 1) {
			fw.want[fw.wants][k++] = text[i++];
		}
		while (i < size && text[i] != '\n') {
			i++;
		}
		if (k != 0) {
			fw.want[fw.wants][k] = 0;
			fw.wants++;
		}
	}
}

/*
 * Which slot the phone runs (slot.c): misc's boot control block, else Qualcomm's GPT attributes of boot_a and boot_b;
 * "" on a phone without slots. Not "whichever has a modem_a": after an update the phone runs _b, and _a holds the
 * firmware it had before.
 */
static const char *
fw_slot(void)
{
	struct vol misc;
	int has_slots = partition_named("boot_a") != NULL || partition_named("modem_a") != NULL ||
	    partition_named("vendor_boot_a") != NULL;

	return slot_pick(has_slots, NULL, fw_partition("misc", &misc) ? &misc : NULL, partition_attributes("boot_a"),
	    partition_attributes("boot_b"));
}

/*
 * The pack, built at PLACE (in the kernel's memory, ROOM bytes free there): its size, 0 if nothing was asked for or
 * found. Its first page is the table: FW_PACK_MAGIC, the count, then the entries.
 */
static uint64_t
fw_pack(uint8_t *place, uint64_t room, const char *wants, uint32_t wants_size)
{
	static const struct { const char *volume, *mount_at, *folder; } where[] = {
		{ "vendor", "/vendor", "/firmware" }, { "vendor", "/vendor", "/etc/firmware" }, { "vendor", "/vendor", "/etc/wifi" },
		{ "vendor", "/vendor", "/etc/wlan" }, { "odm", "/odm", "/firmware" }, { "odm", "/odm", "/etc/firmware" },
		{ "modem", "/vendor/firmware_mnt", "/" }, { "bluetooth", "/vendor/bt_firmware", "/" }, { "dsp", "/vendor/dsp", "/" },
	};

	fw_wants_from(wants, wants_size);
	fw_detect();                    /* (the phone's own tree adds what it has: the payload's list is not all of it) */
	fw_panel_light();
	if (fw.wants == 0 || room < FW_WORK + (4ull << 20)) {
		return 0;
	}
	if (room > FW_PACK_MOST) {
		room = FW_PACK_MOST;
	}
	/* the room's far end is EROFS's work area while the pack is built (nothing of the pack reaches it) */
	room -= FW_WORK;
	fw.work = place + room;
	fw.slot = fw_slot();
	fw.pack = place;
	fw.room = room;
	fw.entry = (struct fw_pack_entry *)(place + 16);
	fw.used = 16 + FW_MAX_FILES * sizeof(struct fw_pack_entry);
	fw.files = 0;
	fw_volumes = fw_founds = 0;
	for (unsigned i = 0; i < sizeof(where) / sizeof(where[0]); i++) {
		unsigned volume = fw_volumes;

		/* (a volume once: vendor's folders share it) */
		for (unsigned k = 0; k < fw_volumes; k++) {
			if (str_eq(fw_vols[k].name, where[i].volume)) {
				volume = k;
			}
		}
		if (volume == fw_volumes) {
			if (fw_volumes >= FW_MAX_VOLUMES || !fw_volume(where[i].volume, volume)) {
				continue;
			}
			fw_vols[volume].fs.mount_at = where[i].mount_at;
			fw_volumes++;
		}
		fw_search(volume, where[i].folder);
	}
	memset(place, 0, fw.used);
	fw_read_found();
	uint32_t *head = (uint32_t *)place;

	head[0] = FW_PACK_MAGIC;
	head[1] = fw.files;
	head[2] = (uint32_t)((fw.used + 4095) >> 12);
	head[3] = 1;
	print("firmware: %u files, %d KB, from the phone's partitions (slot %s)\n", fw.files, fw.used >> 10,
	    fw.slot[0] ? fw.slot : "none");
	for (unsigned v = 0; v < fw_volumes; v++) {
		if (fw_vols[v].mounted > 0) {
			print("firmware: %s: %s\n", fw_vols[v].name, fs_kind(&fw_vols[v].fs));
		} else if (fw_vols[v].mounted < 0) {
			print("firmware: %s: no file system read here%s%s\n", fw_vols[v].name, fw_vols[v].fs.why ? ": " : "",
			    fw_vols[v].fs.why ? fw_vols[v].fs.why : "");
		}
	}
	return fw.files ? (fw.used + 4095) & ~4095ULL : 0;
}
