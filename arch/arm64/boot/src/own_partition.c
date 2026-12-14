/* Part of the loader (included by loader.c, not compiled alone): the one partition a write may reach: is this it?. */
static char block_darwin_part[40];      /* darwin_part=NAME: the partition NAME is Darwin's, given to the kernel as "darwin" */
static unsigned block_darwin_renamed;   /* how many partitions were handed on as "darwin" this run */

/*
 * The names the kernel and this loader look for are "darwin"; a person may have called the partition something else
 * (the app's Disk page renames them). With darwin_part=NAME that one is handed on as "darwin", and one that really is
 * called "darwin" stays out of the way as "darwin_".
 */
static void
block_darwin_alias(char *name)
{
	unsigned k = 0;

	if (block_darwin_part[0] == '\0') {
		return;
	}
	while (block_darwin_part[k] != '\0' && name[k] == block_darwin_part[k]) {
		k++;
	}
	if (block_darwin_part[k] == '\0' && name[k] == '\0') {
		name[0] = 'd', name[1] = 'a', name[2] = 'r', name[3] = 'w', name[4] = 'i', name[5] = 'n', name[6] = '\0';
		block_darwin_renamed++;
	} else if (name[0] == 'd' && name[1] == 'a' && name[2] == 'r' && name[3] == 'w' && name[4] == 'i' &&
	    name[5] == 'n' && name[6] == '\0') {
		name[6] = '_', name[7] = '\0';
	}
}
/*
 * Is this partition the one a write may reach? Everything about it has to be what it was when the
 * port was set up; one field out of place and nothing is written this run. The name UEFI reports
 * is already in bp->name (ufs_name), in ASCII.
 */
static int
block_is_darwin(const efi_partition_info *info, const efi_block_io *bio, const struct loader_block_part *bp)
{
	static const char name[] = "darwin";
	const char *why = NULL;

	for (unsigned i = 0; i < sizeof(name); i++) {
		if (bp->name[i] != name[i]) {
			return 0;               /* another partition: nothing to say about it */
		}
	}
	if (BLOCK_DARWIN_LAST == 0 || BLOCK_DARWIN_LAST < BLOCK_DARWIN_FIRST) {
		why = "this board's file does not say which partition that is (storage { })";
	} else if (memcmp(&info->type_guid, &PLAT->own.type, sizeof(efi_guid)) != 0) {
		why = "its type GUID is not the one it had";
	} else if (memcmp(&info->unique_guid, &PLAT->own.unique, sizeof(efi_guid)) != 0) {
		why = "its unique GUID is not the one it had";
	} else if (info->start_lba != BLOCK_DARWIN_FIRST || info->end_lba != BLOCK_DARWIN_LAST) {
		why = "it does not begin and end where it did";
	} else if (bp->unit != 0) {
		/* the first unit UEFI lists: this firmware's device paths say no logical unit number
		 * (device_path_print finds no 3.19 node), so bp->lun is 0xff for every unit */
		why = "it is not on the first logical unit";
	} else if (bp->block_size != 4096 || bp->blocks != BLOCK_DARWIN_LAST - BLOCK_DARWIN_FIRST + 1) {
		why = "its blocks are not what they were";
	} else if (bio->media->read_only) {
		why = "UEFI gives it out read only";
	}
	if (why != NULL) {
		print("ufs: darwin: no write will be served: %s\n", why);
		return 0;
	}
	print("ufs: darwin (LBA %d..%d of unit 0): its blocks from %d on may be written this run\n",
	    info->start_lba, info->end_lba, BLOCK_WRITE_FIRST);
	return 1;
}
