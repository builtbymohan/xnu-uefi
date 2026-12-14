/* Part of the loader (included by loader.c, not compiled alone): "boot once": the boot partition put back as it was. */
/*
 * The HakiOS app starts a phone from itself by writing its image over the start of the boot partition and restarting.
 * Before that it leaves in logdump, past the log, what was there: a record in one block of 4096 and the bytes after it
 * (boot/opencore/Library/OcInstallLib.py makes them). This puts them back, before anything else, so that whatever
 * happens next, the next restart is Android again.
 *
 * It writes a boot partition, so: only boot, boot_a or boot_b; only while the partition holds exactly what the record
 * says was written there (a record left from another day does nothing); only bytes whose CRC is right and that begin as
 * a boot image; read back after, and the record kept until they read back right.
 */
struct boot_once {
	uint64_t magic;                 /* BOOT_ONCE_MAGIC */
	uint64_t length;                /* of what was written and of what was there: whole blocks of 4096 */
	uint32_t crc_written;           /* of the partition's first length bytes as the app left them */
	uint32_t crc_original;          /* of the length bytes after this record's block */
	char target[16];
	uint32_t crc_record;            /* of the members before it */
};

static uint32_t
once_crc(uint32_t c, const uint8_t *p, uint64_t n)
{
	for (uint64_t i = 0; i < n; i++) {
		c ^= p[i];
		for (unsigned b = 0; b < 8; b++) {
			c = (c >> 1) ^ (0xedb88320u & (0u - (c & 1)));
		}
	}
	return c;
}

/* whether the partition has whole blocks that 4096 is made of, and bytes of them */
static int
once_has_room(const efi_block_io *bio, uint64_t bytes)
{
	uint64_t bs = bio->media->block_size;

	return bs != 0 && bs <= 4096 && 4096 % bs == 0 && bio->media->last_block < ~0ULL / bs &&
	       (bio->media->last_block + 1) * bs >= bytes;
}

/* the CRC of length bytes from byte `at`, read a buffer at a time; 0 when they cannot be read */
static int
once_read_crc(efi_block_io *bio, uint64_t at, uint64_t length, uint32_t *crc)
{
	uint32_t c = 0xffffffffu;

	for (uint64_t done = 0; done < length;) {
		uint64_t n = length - done < sizeof(block_buffer) ? length - done : sizeof(block_buffer);

		if (EFI_ERROR(bio->read_blocks(bio, bio->media->media_id, (at + done) / bio->media->block_size, n,
		    block_buffer))) {
			return 0;
		}
		c = once_crc(c, block_buffer, n);
		done += n;
	}
	*crc = ~c;
	return 1;
}

static void
once_forget(efi_block_io *log)
{
	memset(block_buffer, 0, 4096);
	if (!EFI_ERROR(log->write_blocks(log, log->media->media_id, BOOT_ONCE_AT / log->media->block_size, 4096,
	    block_buffer))) {
		log->flush_blocks(log);
	}
}

static void
boot_once_restore(void)
{
	efi_block_io *log = partition_named("logdump"), *boot;
	struct boot_once record;
	uint32_t crc = 0;

	if (log == NULL || !once_has_room(log, BOOT_ONCE_AT + 4096) ||
	    EFI_ERROR(log->read_blocks(log, log->media->media_id, BOOT_ONCE_AT / log->media->block_size, 4096, block_buffer))) {
		return;
	}
	memcpy(&record, block_buffer, sizeof(record));
	if (record.magic != BOOT_ONCE_MAGIC) {
		print("boot-once: nothing to put back\n");
		return;
	}
	record.target[sizeof(record.target) - 1] = 0;
	if (~once_crc(0xffffffffu, block_buffer, __builtin_offsetof(struct boot_once, crc_record)) != record.crc_record ||
	    !(str_eq(record.target, "boot") || str_eq(record.target, "boot_a") || str_eq(record.target, "boot_b")) ||
	    record.length == 0 || record.length % 4096 != 0 || record.length > BOOT_ONCE_MOST ||
	    !once_has_room(log, BOOT_ONCE_AT + 4096 + record.length)) {
		print("boot-once: the record in logdump is not sound: nothing written\n");
		return;
	}
	boot = partition_named(record.target);
	if (boot == NULL || !once_has_room(boot, record.length) || !once_read_crc(boot, 0, record.length, &crc)) {
		print("boot-once: %s could not be read: nothing written\n", record.target);
		return;
	}
	if (crc == record.crc_original) {
		print("boot-once: %s is as it was already\n", record.target);
		once_forget(log);
		return;
	}
	if (crc != record.crc_written) {
		print("boot-once: %s does not hold what the app wrote: left alone\n", record.target);
		return;
	}
	/* the copy, before a byte of it goes anywhere */
	if (!once_read_crc(log, BOOT_ONCE_AT + 4096, record.length, &crc) || crc != record.crc_original ||
	    EFI_ERROR(log->read_blocks(log, log->media->media_id, (BOOT_ONCE_AT + 4096) / log->media->block_size, 4096,
	    block_buffer)) || memcmp(block_buffer, "ANDROID!", 8) != 0) {
		print("boot-once: the copy in logdump is not sound: nothing written\n");
		return;
	}
	for (int attempt = 0; attempt < 2; attempt++) {
		int written = 1;

		for (uint64_t done = 0; written && done < record.length;) {
			uint64_t n = record.length - done < sizeof(block_buffer) ? record.length - done : sizeof(block_buffer);

			written = !EFI_ERROR(log->read_blocks(log, log->media->media_id,
			    (BOOT_ONCE_AT + 4096 + done) / log->media->block_size, n, block_buffer)) &&
			    !EFI_ERROR(boot->write_blocks(boot, boot->media->media_id, done / boot->media->block_size, n,
			    block_buffer));
			done += n;
		}
		if (written && !EFI_ERROR(boot->flush_blocks(boot)) && once_read_crc(boot, 0, record.length, &crc) &&
		    crc == record.crc_original) {
			print("boot-once: %s is back as it was: the next restart is Android\n", record.target);
			once_forget(log);
			return;
		}
	}
	print("boot-once: %s COULD NOT BE PUT BACK. From a computer: fastboot flash boot THE-COPY\n", record.target);
}
