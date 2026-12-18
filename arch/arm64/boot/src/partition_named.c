/* Part of the loader (included by loader.c, not compiled alone): a partition of the phone's storage, by its name. */
static efi_block_io *
partition_named(const char *want)
{
	static const efi_guid part_guid = EFI_PARTITION_INFO_GUID;
	static const efi_guid blk_guid = EFI_BLOCK_IO_GUID;
	efi_handle *handles;
	uint64_t count;

	if (EFI_ERROR(BS->locate_handle_buffer(ByProtocol, &part_guid, NULL, &count, &handles))) {
		return NULL;
	}
	for (uint64_t i = 0; i < count; i++) {
		efi_partition_info *info;
		efi_block_io *bio;
		char name[40];
		unsigned k = 0;

		if (EFI_ERROR(BS->handle_protocol(handles[i], &part_guid, (void **)&info)) || info->type != 2 ||
		    EFI_ERROR(BS->handle_protocol(handles[i], &blk_guid, (void **)&bio))) {
			continue;
		}
		ufs_name(info, name, sizeof(name));
		while (want[k] != 0 && name[k] == want[k]) {
			k++;
		}
		if (want[k] == 0 && name[k] == 0) {
			BS->free_pool(handles);
			return bio;
		}
	}
	BS->free_pool(handles);
	return NULL;
}

/* the GPT attributes of the partition NAME (Qualcomm keeps a slot's state in boot_a's and boot_b's): 0 if none */
static uint64_t
partition_attributes(const char *want)
{
	static const efi_guid part_guid = EFI_PARTITION_INFO_GUID;
	efi_handle *handles;
	uint64_t count, found = 0;

	if (EFI_ERROR(BS->locate_handle_buffer(ByProtocol, &part_guid, NULL, &count, &handles))) {
		return 0;
	}
	for (uint64_t i = 0; i < count && found == 0; i++) {
		efi_partition_info *info;
		char name[40];

		if (EFI_ERROR(BS->handle_protocol(handles[i], &part_guid, (void **)&info)) || info->type != 2) {
			continue;
		}
		ufs_name(info, name, sizeof(name));
		if (str_eq(name, want)) {
			found = info->attributes;
		}
	}
	BS->free_pool(handles);
	return found;
}

/*
 * LENGTH bytes of the partition NAME from OFFSET (both whole blocks, LENGTH at most 2 MB) into OUT: 0, or what was
 * wrong. Read only. Fastboot's "oem read" and adb's "read" both come here.
 */
static const char *
partition_read(const char *name, uint64_t off, uint64_t len, void *out, uint64_t *size)
{
	efi_block_io *bio = partition_named(name);
	uint64_t whole;

	if (bio == NULL) {
		return "no such partition";
	}
	whole = (bio->media->last_block + 1) * bio->media->block_size;
	if (size != NULL) {
		*size = whole;
	}
	/* (inside the partition without adding the two: an offset near 2^64 would make the sum small) */
	if (len == 0 || len > 2 * 1024 * 1024 || off % bio->media->block_size || len % bio->media->block_size ||
	    off > whole || len > whole - off) {
		return "out of the partition, or not whole blocks";
	}
	if (EFI_ERROR(bio->read_blocks(bio, bio->media->media_id, off / bio->media->block_size, len, out))) {
		return "the storage did not read it";
	}
	return NULL;
}
