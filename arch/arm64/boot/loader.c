/*
 * XNU loader: a UEFI application that plays the role of iBoot for an
 * open-source arm64 XNU kernel on non-Apple hardware.
 *
 *   - finds the "XNUP" payload in RAM (placed there by the boot shim on the
 *     phone, by `-device loader` under QEMU) and the Mach-O kernel inside it
 *   - picks a block of free RAM to be XNU's [physBase, physBase + memSize)
 *   - copies the Mach-O segments there, builds an Apple-format device tree
 *     and a boot_args structure behind the kernel
 *   - exits boot services, turns the MMU off and jumps to the kernel entry
 */
#include "efi.h"
/* who Darwin shall think we are: from the iPhone's own device tree (mkidentity.py). LOADER_IDENTITY (build.sh) names
 * another such header, for a Darwin whose files are another iPhone's */
#ifdef LOADER_IDENTITY
#include LOADER_IDENTITY
#else
#include "identity.h"
#endif


/*
 * The loader is one compilation unit: the parts below are included here, in this order, and are not
 * compiled alone. Each is a topic; a part may use what the parts before it define. arch/arm64/boot/README.md
 * says what each is for.
 */
#include "src/conventions.h"      /* what the boot shim, the packer and the kernel agree on with the loader */
#include "src/xnu.h"              /* the kernel's own structures the loader fills in or reads */
#include "src/base.c"             /* the loader's globals, memory and strings */
#include "src/console.c"          /* what the loader says, on the screen and into its log; the caches */
#include "src/logstore.c"         /* the log kept across runs: a raw write to a partition (phone only) */
#include "src/devicetree.c"       /* the writer of the Apple-format device tree */
#include "src/identity_given.c"   /* which iPhone Darwin is told it runs on: built in, or from the payload */
#include "src/platform.h"         /* struct platform: what the loader needs to know of a machine; includes the generated platforms.h */
#include "src/return.c"           /* the reset, the way back from the kernel, the jump into it */
#include "src/othercore.c"        /* the kernel on another core: the stub it starts in, its log read while it runs */
#include "src/charger.c"          /* the battery, read through the firmware's charger protocols */
#include "src/ufs_survey.c"       /* ufs=1: what the phone's storage holds, read only */
#include "src/block_page.h"       /* the page through which the kernel asks for the storage's blocks, as both sides lay it out */
#include "src/ufs_block.c"        /* ufs=2: the kernel reads the phone's storage through the loader: the page's place, the controller, the firmware's tables */
#include "src/own_partition.c"    /* the one partition a write may reach: is this it? */
#include "src/partition_named.c"  /* a partition of the phone's storage, by its name */
#include "src/boot_once.c"        /* "boot once": the boot partition put back as it was, before anything else */
#include "src/recovery_note.c"    /* Darwin in recovery's place: the "start recovery" note in misc cleared */
#include "src/dsu_extents.c"      /* where the DSU image lies in userdata: Android's lp_metadata, read */
#include "src/dsu_place.c"        /* the DSU image found on the phone, and read through its extents */
#include "src/volume.h"           /* Android's file systems, read only: what a volume is, what is read through it */
#include "src/lz4.c"              /* LZ4's block format, for EROFS */
#include "src/super.c"            /* Android's dynamic partitions */
#include "src/slot.c"             /* which slot the phone runs */
#include "src/ext4.c"             /* ext2, ext3 and ext4 */
#include "src/erofs.c"            /* EROFS */
#include "src/fsfat.c"            /* FAT12, FAT16 and FAT32 */
#include "src/exfat.c"            /* exFAT */
#include "src/volume.c"           /* one door to all of them */
#include "src/fwread.c"           /* the phone's own firmware, read from its partitions for the kernel's drivers */
#include "src/ufs_service.c"      /* ufs=2, the service itself: the storage's units and partitions listed, the kernel's requests answered */
#include "src/charger_start.c"    /* the firmware's charger protocols found, the first reading (charger.c reads) */
#include "src/othercore_start.c"  /* the kernel on another core: started through the firmware's power interface, watched */
#include "src/watchdog.c"         /* the hypervisor's watchdog */
#include "src/exception.c"        /* a fault of the loader into the log instead of onto the screen */
#include "src/payload.c"          /* the payload: kernel, images and boot arguments, found and taken apart */
#include "src/board_given.c"      /* the board OpenCore put into the payload, and which machine this is */
#include "src/nvram.c"            /* the NVRAM image the kernel is given */
#include "src/unit.c"             /* this unit's identity: serial numbers, ECID, addresses, from one seed */
#include "src/window.c"           /* the kernel's memory: the firmware's map and the block chosen from it */
#include "src/pac.c"              /* pointer authentication of the kernel image: keys, and the image's pointers signed */
#include "src/picker.c"           /* what to start, chosen with the phone's keys */
#include "src/spill.c"            /* the end of the system's image in RAM the kernel has no use for */
#include "src/run.c"              /* the kernel loaded, given its device tree and boot arguments, and run */
#include "src/usb.c"              /* the USB command channel: a small server of the fastboot protocol */
#include "src/dsu_write.c"        /* the system image written through its extents, and nowhere else */
#include "src/dsu.c"              /* the Darwin system image as an Android DSU image ("oem dsu") */
#include "src/download.c"         /* where a download over USB goes, and how much of it fits */
#include "src/commands.c"         /* the commands taken over USB */
#include "src/adb.c"              /* the UEFI alone, with no kernel: it answers adb */
#include "src/ramfb.c"            /* QEMU's display in the shape of the phone's screen */

efi_status EFIAPI
efi_main(efi_handle image, efi_system_table *st)
{
	static const efi_guid gop_guid = EFI_GOP_GUID;
	struct payload_info pi;

	ST = st;
	BS = st->bs;
	IMAGE = image;

	BS->set_watchdog_timer(0, 0, 0, NULL);
	console_banner();
	note("XNULOADER v3  |  UEFI recovery\n");
	note("CurrentEL=%x MIDR=%x MMFR0=%x CNTFRQ=%d image=%x\n", READ_SYSREG(CurrentEL) >> 2, READ_SYSREG(MIDR_EL1),
	    READ_SYSREG(ID_AA64MMFR0_EL1), READ_SYSREG(CNTFRQ_EL0), (uint64_t)(uintptr_t)&__ImageBase);
	/* first of all: whatever goes wrong below, the next restart finds the boot partition as it was */
	boot_once_restore();

	if (EFI_ERROR(BS->locate_protocol(&gop_guid, NULL, (void **)&GOP)) || GOP->mode == NULL ||
	    GOP->mode->info == NULL || GOP->mode->fb_base == 0) {
		GOP = NULL;                     /* no display (QEMU without -device ramfb) */
	} else {
		SCREEN.base = GOP->mode->fb_base;
		SCREEN.width = GOP->mode->info->width;
		SCREEN.height = GOP->mode->info->height;
		SCREEN.stride = GOP->mode->info->pixels_per_scanline * 4;
		firmware_fb_base = SCREEN.base;
	}

	/* The payload first: it may say which phone this is (board_given.c). */
	int have_payload = parse_payload(&pi, 0);
	if (have_payload && boot_args_have(pi.cmdline, "dualboot=1")) {
		recovery_note_clear();
	}
	platform_choose(&pi, firmware_fb_base);
	if (GOP != NULL) {
		/* Only QEMU maps fw_cfg at 0x09020000. A real phone with an
		 * unrecognized GOP base still has a usable firmware framebuffer;
		 * don't probe QEMU MMIO just because no board profile matched. */
		if (on_qemu() && SCREEN.base == platform_qemu_virt.fb_base)
			ramfb_phone_screen();
		else if (on_qemu())
			note("display: unknown framebuffer; keeping the firmware mode\n");
		note("display %d x %d at %x\n", (uint64_t)SCREEN.width, (uint64_t)SCREEN.height, SCREEN.base);
	}
	note("platform %s%s\n", PLAT->name, PLAT == &platform_given ? " (from OpenCore's boot data)" : "");

	install_exception_hook();
	wdt_arm();
	/* (no picker here: this payload is the loader alone where a kernel comes over USB later, and its arguments
	 * carry no picker=; run_kernel() asks at every start, with the started payload's own arguments) */

	/* ABL/U-Boot may start the loader without an XNUP payload. That is a
	 * recoverable packaging or transfer error, not a reason to cold-reset the
	 * phone: bring up the same fastboot channel used by --usb payloads so the
	 * host can send a payload and run it. */
	if (!have_payload) {
		print("no XNUP payload; entering USB recovery\n");
	}
	/* OpenDuet, with no kernel in the image: the UEFI itself is what is there, and it answers adb (adb.c) */
	if (have_payload && pi.kernel == NULL && duet_table() != NULL) {
		adb_status(ADB_STARTING);
		fb_can_adb = 1;
		/* adb, fastboot when "adb shell fastboot" asks for it, and adb again on "fastboot oem adb" */
		while (usb_start(1)) {
			adb_loop();             /* (it comes back when fastboot is asked for) */
			if (!usb_start(0)) {
				break;
			}
			usb_command_loop();     /* (it comes back on "oem adb") */
			BS->stall(100000);      /* (the OKAY on its way before the port goes) */
			USB->stop();
			usb_connected = 0;
		}
		adb_status(ADB_NONE);
	} else if ((!have_payload || pi.usb_mode) && usb_start(0)) {
		flush_log();
		usb_command_loop();
	}
	/* (nor is an image without a kernel, OpenCore's UEFI alone: where there is no USB either, what the loader says stays
	 * on the screen. A reset would take it off before anyone has read it) */
	if (!have_payload || pi.kernel == NULL) {
		if (have_payload) {
			console_attribute(EFI_TEXT_ATTRIBUTE(EFI_TEXT_WHITE, EFI_TEXT_BLACK));
			print("\nThe UEFI and the loader are running.\n");
			console_attribute(EFI_TEXT_ATTRIBUTE(EFI_TEXT_LIGHTGRAY, EFI_TEXT_BLACK));
			print("There is no kernel in this image.\n\n");
			print("To leave, hold the power key\n(with volume down on some devices).\n\n");
		}
		console_attribute(EFI_TEXT_ATTRIBUTE(EFI_TEXT_DARKGRAY, EFI_TEXT_BLACK));
		print("USB recovery unavailable; holding in loader\n");
		flush_log();
		for (;;) {
			wdt_pet();
			BS->stall(100000);
		}
	}

	/* One-shot mode: run the kernel that came with the image, then reset. Under OpenDuet the
	 * port is started as adb's first: the picker and the kernel's watcher only poll a port
	 * that is already up (usb_poll_command), and a payload with a kernel never went through
	 * adb_loop -- chenfeng dual 2026-12-20, no adb at the menu, the logo or the end, where
	 * the UEFI alone (kernel pushed over adb, then "start") had it all along. */
	if (have_payload && duet_table() != NULL) {
		usb_is_adb = 1;
		if (usb_start(1)) {
			adb_status(ADB_WAITING);
		} else {
			usb_is_adb = 0;
			adb_status(ADB_NONE);
		}
	}
	if (have_payload) {
		run_kernel(0, 0);
	}
	reboot();
	return 0;
}
