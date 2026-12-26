/*
 * OpenPick: Android and Darwin in one boot partition, chosen by the keys the phone was started with.
 *
 * It is what ABL starts as "the kernel" of such a boot image (boot/opencore/Library/OcDualLib.py makes one):
 *
 *   0                 this program
 *   2 MiB             the phone's own Android kernel, byte for byte
 *   after it, 2 MiB   OpenDuet with Darwin behind it
 *
 * On a phone whose recovery lives in the boot partition, ABL puts androidboot.force_normal_boot=1 on the command line of
 * every start except one into recovery (volume up + power, or "reboot recovery"). So: that argument missing means
 * recovery was asked for, and Darwin starts in its place. (Phones from before Android 10 have skip_initramfs in its stead;
 * those with header 4 keep the arguments behind the RAM disk: Bootconfig.c.) Everything unclear starts Android: no device
 * tree, no androidboot. argument anywhere, charging while powered off.
 * darwin.pick=darwin and darwin.pick=android say which by name (a boot image's own command line: for a try with
 * "fastboot boot", which is a normal start).
 * Config version 2 also carries pickerkeys= (core, cnfg, observer, ee, pon, volume-up): on a phone whose
 * recovery has a partition of its own (chenfeng) ABL marks nothing and volume up + power never reaches boot,
 * so OpenPick reads the keys itself for two and a half seconds (Bootconfig.c): volume up held once the logo
 * is up starts Darwin, volume down or no key starts Android.
 *
 * The MMU is off here: memory is read a byte at a time. The stack is the end of this program's own 2 MiB. x0 to x3 reach the next program as ABL
 * gave them.
 */
	.section .text.head, "ax"
	.global _head
_head:
	b	start                   /* code0 */
	.long	0                       /* code1 */
	.quad	0                       /* text_offset: the Android kernel's, filled in */
	.quad	_image_end - _head      /* image_size: filled in to cover everything behind */
	.quad	0xa                     /* flags: little endian, 4K pages, anywhere in RAM */
	.quad	0, 0, 0                 /* res2, res3, res4 */
	.ascii	"ARM\x64"               /* magic */
	.long	0                       /* res5 */

	/* 0x40: filled in when the image is composed (OcDualLib.py) */
	.ascii	"OPCK"
	.long	1                       /* version: 2 when pickerkeys follow, 3 when inverted (no key = Darwin) */
android_at:
	.quad	0                       /* the Android kernel, from _head */
darwin_at:
	.quad	0                       /* OpenDuet, from _head */
android_size:
	.quad	0                       /* the Android kernel's bytes: to take it out again */
pick_keys:
	.quad	0, 0, 0, 0, 0, 0        /* version 2: pickerkeys=, for the volume-up signal */

	.balign	0x80
start:
	mov	x20, x0
	mov	x21, x1
	mov	x22, x2
	mov	x23, x3
	cbz	x0, to_android
	ldrb	w4, [x0]                /* the tree's magic, d0 0d fe ed */
	cmp	w4, #0xd0
	b.ne	to_android
	ldrb	w4, [x0, #1]
	cmp	w4, #0x0d
	b.ne	to_android
	ldrb	w4, [x0, #2]
	cmp	w4, #0xfe
	b.ne	to_android
	ldrb	w4, [x0, #3]
	cmp	w4, #0xed
	b.ne	to_android
	ldrb	w5, [x0, #4]            /* totalsize, big endian */
	ldrb	w6, [x0, #5]
	orr	w5, w6, w5, lsl #8
	ldrb	w6, [x0, #6]
	orr	w5, w6, w5, lsl #8
	ldrb	w6, [x0, #7]
	orr	w5, w6, w5, lsl #8
	cmp	w5, #64
	b.lo	to_android
	mov	w6, #0x1000000          /* 16 MiB */
	cmp	w5, w6
	b.hi	to_android
	add	x24, x0, x5             /* the tree's end */
	mov	x25, x0                 /* where we look */
	mov	x26, #0                 /* bit 0: an androidboot. argument seen; bit 1: this is a start for Android */

look:
	cmp	x25, x24
	b.hs	looked
	ldrb	w4, [x25]
	cmp	w4, #'a'
	b.eq	at_a
	cmp	w4, #'d'
	b.eq	at_d
	cmp	w4, #'s'
	b.eq	at_s
on:
	add	x25, x25, #1
	b	look

at_a:
	mov	x11, x25
	adr	x10, s_androidboot
	bl	match
	cbz	w12, on
	orr	x26, x26, #1
	mov	x9, x11                 /* past "androidboot." */
	adr	x10, s_normal
	bl	match
	cbnz	w12, normal
	mov	x11, x9
	adr	x10, s_charger
	bl	match
	cbz	w12, on
normal:
	orr	x26, x26, #2
	b	on

at_s:
	mov	x11, x25
	adr	x10, s_skip
	bl	match
	cbnz	w12, normal
	b	on

at_d:
	mov	x11, x25
	adr	x10, s_pick
	bl	match
	cbz	w12, on
	cmp	x11, x24
	b.hs	on
	ldrb	w4, [x11]
	cmp	w4, #'d'
	b.eq	to_darwin
	cmp	w4, #'a'
	b.eq	to_android
	b	on

looked:
	adr	x4, _head
	ldr	w5, [x4, #0x44]         /* the config's version */
	cmp	w5, #2
	b.eq	read_keys
	cmp	w5, #3
	b.ne	no_keys
read_keys:
	mov	w27, w5                 /* remember 2 (vol up = Darwin) vs 3 (no key = Darwin) */
	add	x4, x4, #0x1f0, lsl #12
	mov	sp, x4
	cmp	w27, #3
	b.ne	check_keys
	/* One-shot Android boot marker in PMK8550 sdam@7100 reg 0x7e (written by Darwin's picker=3 menu). */
	adr	x0, pick_keys
	bl	android_boot_requested  /* 1 = marker was 0xA5 (now cleared) -> jump straight to Android */
	cbnz	w0, to_android
	b	to_darwin               /* menu-only Android selection: no 2.5s Vol Up wait */
check_keys:
	adr	x0, pick_keys
	bl	darwin_key_held         /* 1 = vol up held, 0 = no key / vol down, -1 = keys unreadable */
	cmp	w27, #3
	b.eq	keys_inverted
	cmp	w0, #1
	b.eq	to_darwin
	b	to_android              /* v2: anything other than volume up is Android */
keys_inverted:
	cbz	w0, to_darwin           /* v3: no key or volume down is Darwin's UEFI menu */
	b	to_android              /* v3: volume up held (or unreadable keys) is Android */
no_keys:
	tbnz	x26, #1, to_android
	adr	x4, _head
	add	x4, x4, #0x1f0, lsl #12
	mov	sp, x4
	mov	x0, x20
	mov	x1, x24
	and	x2, x26, #1
	bl	recovery_asked
	cbz	w0, to_android

to_darwin:
	ldr	x5, darwin_at
	b	go
to_android:
	ldr	x5, android_at
go:
	adr	x4, _head
	add	x4, x4, x5
	ic	iallu
	dsb	nsh
	isb
	mov	x0, x20
	mov	x1, x21
	mov	x2, x22
	mov	x3, x23
	br	x4

/* the string at x10 at x11? w12 = 1, with x11 past it; else 0. Never reads at or past x24. */
match:
	ldrb	w13, [x10], #1
	cbz	w13, 2f
	cmp	x11, x24
	b.hs	1f
	ldrb	w14, [x11], #1
	cmp	w13, w14
	b.eq	match
1:	mov	w12, #0
	ret
2:	mov	w12, #1
	ret

s_androidboot:
	.asciz	"androidboot."
s_normal:
	.asciz	"force_normal_boot=1"
s_skip:
	.asciz	"skip_initramfs"
s_charger:
	.asciz	"mode=charger"
s_pick:
	.asciz	"darwin.pick="
	.balign	16
_image_end:
