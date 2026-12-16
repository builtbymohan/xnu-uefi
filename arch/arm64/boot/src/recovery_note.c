/* Part of the loader (included by loader.c, not compiled alone): the "start recovery" note in misc cleared. */
/*
 * Where Darwin starts in recovery's place (boot/opencore/Platform/OpenPick), what Android leaves in misc to ask for
 * recovery -- "reboot recovery", a factory reset, an update, a rescue after crashes -- asks for Darwin, and is asked
 * again at every start until recovery clears it. So the loader clears it, as recovery would: the bootloader message,
 * the first 2048 bytes of misc, and only when it says "boot-recovery". What is behind (the state of an update's merge)
 * is not touched. Only for a payload with dualboot=1.
 */
static int
boot_args_have(const char *args, const char *word)
{
	for (const char *c = args; *c; c++) {
		unsigned k = 0;

		while (word[k] != '\0' && c[k] == word[k]) {
			k++;
		}
		if (word[k] == '\0' && (c == args || c[-1] == ' ') && (c[k] == '\0' || c[k] == ' ')) {
			return 1;
		}
	}
	return 0;
}

static void
recovery_note_clear(void)
{
	efi_block_io *misc = partition_named("misc");

	if (misc == NULL || !once_has_room(misc, 4096) ||
	    EFI_ERROR(misc->read_blocks(misc, misc->media->media_id, 0, 4096, block_buffer))) {
		print("recovery note: misc could not be read\n");
		return;
	}
	if (memcmp(block_buffer, "boot-recovery", 14) != 0) {
		print("recovery note: none\n");
		return;
	}
	memset(block_buffer, 0, 2048);
	if (EFI_ERROR(misc->write_blocks(misc, misc->media->media_id, 0, 4096, block_buffer)) ||
	    EFI_ERROR(misc->flush_blocks(misc))) {
		print("recovery note: COULD NOT BE CLEARED. From a computer: fastboot erase misc\n");
		return;
	}
	print("recovery note: cleared, the next start is Android\n");
}
