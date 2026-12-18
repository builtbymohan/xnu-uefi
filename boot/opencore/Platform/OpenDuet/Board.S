/*
 * Swift/Board.swift as Swift 6.1.2 compiled it. Made by tools/mk-duetboard.py, not by hand.
 * sources ddfe57e4ec5767a3523bf041b7cf0d91006cd9c06adcef0cb6fcd39fabbe2beb
 */
	.text
	.p2align	2
	.type	$ss4TreeV4wordys6UInt32VSiF,@function
$ss4TreeV4wordys6UInt32VSiF:
	tbnz	x0, #63, .LBB0_6
	cmp	x0, x2
	b.ge	.LBB0_6
	add	x10, x0, #1
	ldrb	w8, [x1, x0]
	cmp	x10, x2
	b.lt	.LBB0_9
	adds	x9, x0, #2
	b.mi	.LBB0_26
	cmp	x9, x2
	b.ge	.LBB0_23
	mov	w10, wzr
	b	.LBB0_19
.LBB0_6:
	adds	x10, x0, #1
	b.mi	.LBB0_12
	cmp	x10, x2
	b.ge	.LBB0_15
	mov	w8, wzr
.LBB0_9:
	add	x9, x0, #2
	ldrb	w10, [x1, x10]
	cmp	x9, x2
	b.lo	.LBB0_19
	adds	x12, x0, #3
	mov	w9, wzr
	b.mi	.LBB0_30
	cmp	x12, x2
	mov	w11, w9
	b.lt	.LBB0_33
	b	.LBB0_34
.LBB0_12:
	adds	x8, x0, #2
	b.mi	.LBB0_25
	cmp	x8, x2
	b.ge	.LBB0_22
	mov	w10, wzr
	mov	x9, xzr
	b	.LBB0_18
.LBB0_15:
	adds	x9, x0, #2
	b.mi	.LBB0_22
	cmp	x9, x2
	b.ge	.LBB0_31
	mov	w10, wzr
.LBB0_18:
	mov	w8, wzr
.LBB0_19:
	add	x12, x0, #3
	ldrb	w11, [x1, x9]
	cmp	x12, x2
	b.hs	.LBB0_21
	mov	w9, w11
	b	.LBB0_33
.LBB0_21:
	mov	w9, wzr
	b	.LBB0_34
.LBB0_22:
	mov	w9, wzr
	mov	w11, wzr
	mov	w10, wzr
	mov	w8, wzr
	b	.LBB0_34
.LBB0_23:
	adds	x12, x0, #3
	mov	w9, wzr
	b.mi	.LBB0_29
	cmp	x12, x2
	mov	w11, w9
	mov	w10, w9
	b.lt	.LBB0_33
	b	.LBB0_34
.LBB0_25:
	mov	w8, wzr
.LBB0_26:
	adds	x10, x0, #3
	mov	w9, wzr
	b.mi	.LBB0_29
	cmp	x10, x2
	b.ge	.LBB0_29
	mov	x12, xzr
	mov	w10, w9
	b	.LBB0_33
.LBB0_29:
	mov	w11, w9
	mov	w10, w9
	b	.LBB0_34
.LBB0_30:
	mov	w11, w9
	b	.LBB0_34
.LBB0_31:
	adds	x12, x0, #3
	mov	w9, wzr
	b.mi	.LBB0_35
	cmp	x12, x2
	mov	w11, w9
	mov	w10, w9
	mov	w8, w9
	b.ge	.LBB0_34
.LBB0_33:
	mov	w11, w9
	ldrb	w9, [x1, x12]
.LBB0_34:
	lsl	w10, w10, #16
	orr	w8, w10, w8, lsl #24
	orr	w8, w8, w11, lsl #8
	orr	w0, w8, w9
	ret
.LBB0_35:
	mov	w11, w9
	mov	w10, w9
	mov	w8, w9
	b	.LBB0_34
.Lfunc_end0:
	.size	$ss4TreeV4wordys6UInt32VSiF, .Lfunc_end0-($ss4TreeV4wordys6UInt32VSiF)

	.p2align	2
	.type	$ss4TreeV6number_5cellss6UInt64VSi_SitF,@function
$ss4TreeV6number_5cellss6UInt64VSi_SitF:
	stp	x29, x30, [sp, #-48]!
	stp	x20, x19, [sp, #32]
	mov	x19, x3
	mov	x20, x2
	cmp	x1, #1
	stp	x22, x21, [sp, #16]
	mov	x29, sp
	b.ne	.LBB1_2
	bl	OUTLINED_FUNCTION_9
	mov	w0, w0
	b	.LBB1_5
.LBB1_2:
	cmp	x1, #2
	b.ge	.LBB1_4
	mov	x0, xzr
	b	.LBB1_5
.LBB1_4:
	add	x22, x0, x1, lsl #2
	mov	x1, x20
	mov	x2, x19
	sub	x0, x22, #8
	bl	($ss4TreeV4wordys6UInt32VSiF)
	mov	w21, w0
	sub	x0, x22, #4
	bl	OUTLINED_FUNCTION_9
	mov	w8, w0
	orr	x0, x8, x21, lsl #32
.LBB1_5:
	ldp	x20, x19, [sp, #32]
	ldp	x22, x21, [sp, #16]
	ldp	x29, x30, [sp], #48
	ret
.Lfunc_end1:
	.size	$ss4TreeV6number_5cellss6UInt64VSi_SitF, .Lfunc_end1-($ss4TreeV6number_5cellss6UInt64VSi_SitF)

	.p2align	2
	.type	$ss4TreeV6little_5bytess6UInt64VSi_SitF,@function
$ss4TreeV6little_5bytess6UInt64VSi_SitF:
	subs	x9, x1, #1
	b.lt	.LBB2_7
	mov	x8, x0
	mov	x0, xzr
	add	x10, x2, x8
.LBB2_2:
	adds	x12, x8, x9
	mov	x11, xzr
	b.mi	.LBB2_5
	cmp	x12, x3
	b.ge	.LBB2_5
	ldrb	w11, [x10, x9]
.LBB2_5:
	add	x12, x9, #1
	orr	x0, x11, x0, lsl #8
	sub	x9, x9, #1
	cmp	x12, #1
	b.hi	.LBB2_2
	ret
.LBB2_7:
	mov	x0, xzr
	ret
.Lfunc_end2:
	.size	$ss4TreeV6little_5bytess6UInt64VSi_SitF, .Lfunc_end2-($ss4TreeV6little_5bytess6UInt64VSi_SitF)

	.p2align	2
	.type	$ss4TreeV6beginsySbSi_s12StaticStringVtF,@function
$ss4TreeV6beginsySbSi_s12StaticStringVtF:
	subs	x9, x2, #1
	b.lt	.LBB3_6
.LBB3_1:
	mov	w8, wzr
	tbnz	x0, #63, .LBB3_4
	cmp	x0, x4
	b.ge	.LBB3_4
	ldrb	w8, [x3, x0]
.LBB3_4:
	ldrb	w11, [x1], #1
	subs	x9, x9, #1
	cset	w10, hs
	cmp	w8, w11
	cset	w8, eq
	b.ne	.LBB3_7
	add	x0, x0, #1
	tbnz	w10, #0, .LBB3_1
	b	.LBB3_7
.LBB3_6:
	mov	w8, #1
.LBB3_7:
	mov	w0, w8
	ret
.Lfunc_end3:
	.size	$ss4TreeV6beginsySbSi_s12StaticStringVtF, .Lfunc_end3-($ss4TreeV6beginsySbSi_s12StaticStringVtF)

	.p2align	2
	.type	$ss4TreeV4sameySbSi_s12StaticStringVtF,@function
$ss4TreeV4sameySbSi_s12StaticStringVtF:
	stp	x29, x30, [sp, #-48]!
	stp	x22, x21, [sp, #16]
	mov	x29, sp
	mov	x21, x2
	stp	x20, x19, [sp, #32]
	mov	x20, x4
	mov	x19, x3
	mov	x22, x0
	bl	($ss4TreeV6beginsySbSi_s12StaticStringVtF)
	tbz	w0, #0, .LBB4_4
	adds	x8, x21, x22
	mov	w0, #1
	b.mi	.LBB4_5
	cmp	x8, x20
	b.ge	.LBB4_5
	ldrb	w8, [x19, x8]
	cmp	w8, #0
	cset	w0, eq
	b	.LBB4_5
.LBB4_4:
	mov	w0, wzr
.LBB4_5:
	ldp	x20, x19, [sp, #32]
	ldp	x22, x21, [sp, #16]
	ldp	x29, x30, [sp], #48
	ret
.Lfunc_end4:
	.size	$ss4TreeV4sameySbSi_s12StaticStringVtF, .Lfunc_end4-($ss4TreeV4sameySbSi_s12StaticStringVtF)

	.p2align	2
	.type	$ss4TreeV6lengthyS2iF,@function
$ss4TreeV6lengthyS2iF:
	mov	x8, xzr
	tbnz	x0, #63, .LBB5_7
	cmp	x0, x2
	b.ge	.LBB5_7
	ldrb	w8, [x1, x0]
	cbz	w8, .LBB5_6
	add	x9, x1, x0
	mov	w10, #1
.LBB5_4:
	mov	x8, x10
	add	x10, x0, x10
	cmp	x10, x2
	b.ge	.LBB5_7
	ldrb	w11, [x9, x8]
	add	x10, x8, #1
	cbnz	w11, .LBB5_4
	b	.LBB5_7
.LBB5_6:
	mov	x8, xzr
.LBB5_7:
	mov	x0, x8
	ret
.Lfunc_end5:
	.size	$ss4TreeV6lengthyS2iF, .Lfunc_end5-($ss4TreeV6lengthyS2iF)

	.p2align	2
	.type	$ss4TreeV5listsySbSi_Sis12StaticStringVtF,@function
$ss4TreeV5listsySbSi_Sis12StaticStringVtF:
	stp	x29, x30, [sp, #-80]!
	cmp	x0, x1
	str	x25, [sp, #16]
	mov	x29, sp
	stp	x24, x23, [sp, #32]
	stp	x22, x21, [sp, #48]
	stp	x20, x19, [sp, #64]
	b.ge	.LBB6_5
	mov	x20, x4
	mov	x21, x3
	mov	x22, x1
	mov	x24, x2
	mov	x1, x2
	mov	x2, x3
	mov	x3, x4
	mov	x4, x5
	mov	x19, x5
	mov	x23, x0
	bl	($ss4TreeV4sameySbSi_s12StaticStringVtF)
	tbz	w0, #0, .LBB6_3
	mov	w25, #1
	b	.LBB6_6
.LBB6_3:
	mov	x0, x23
	mov	x1, x20
	mov	x2, x19
	bl	($ss4TreeV6lengthyS2iF)
	add	x8, x23, x0
	add	x23, x8, #1
	cmp	x23, x22
	cset	w25, lt
	b.ge	.LBB6_6
	mov	x0, x23
	mov	x1, x24
	mov	x2, x21
	mov	x3, x20
	mov	x4, x19
	bl	($ss4TreeV4sameySbSi_s12StaticStringVtF)
	tbz	w0, #0, .LBB6_3
	b	.LBB6_6
.LBB6_5:
	mov	w25, wzr
.LBB6_6:
	ldp	x20, x19, [sp, #64]
	mov	w0, w25
	ldp	x22, x21, [sp, #48]
	ldr	x25, [sp, #16]
	ldp	x24, x23, [sp, #32]
	ldp	x29, x30, [sp], #80
	ret
.Lfunc_end6:
	.size	$ss4TreeV5listsySbSi_Sis12StaticStringVtF, .Lfunc_end6-($ss4TreeV5listsySbSi_Sis12StaticStringVtF)

	.p2align	2
	.type	$ss4TreeV21listsMediatekWatchdogySbSi_SitF,@function
$ss4TreeV21listsMediatekWatchdogySbSi_SitF:
	cmp	x0, x1
	b.ge	.LBB7_7
	stp	x29, x30, [sp, #-80]!
	stp	x26, x25, [sp, #16]
	mov	x25, x0
	mov	x29, sp
	stp	x24, x23, [sp, #32]
	adrp	x23, .L.str.6.toprgu
	add	x23, x23, :lo12:.L.str.6.toprgu
	stp	x22, x21, [sp, #48]
	mov	x21, x2
	adrp	x22, ".L.str.9.mediatek,"
	add	x22, x22, :lo12:".L.str.9.mediatek,"
	stp	x20, x19, [sp, #64]
	mov	x19, x3
	mov	x20, x1
	adrp	x24, ".L.str.4.-wdt"
	add	x24, x24, :lo12:".L.str.4.-wdt"
.LBB7_2:
	mov	x0, x25
	mov	x1, x21
	mov	x2, x19
	bl	($ss4TreeV6lengthyS2iF)
	mov	x26, x0
	mov	x0, x25
	mov	x1, x22
	mov	w2, #9
	mov	x3, x21
	mov	x4, x19
	bl	($ss4TreeV6beginsySbSi_s12StaticStringVtF)
	add	x25, x26, x25
	tbz	w0, #0, .LBB7_5
	sub	x0, x25, #6
	mov	x1, x23
	mov	w2, #6
	bl	OUTLINED_FUNCTION_1
	tbnz	w0, #0, .LBB7_8
	sub	x0, x25, #4
	mov	x1, x24
	mov	w2, #4
	bl	OUTLINED_FUNCTION_1
	tbnz	w0, #0, .LBB7_8
.LBB7_5:
	add	x25, x25, #1
	cmp	x25, x20
	b.lt	.LBB7_2
	mov	w0, wzr
	b	.LBB7_9
.LBB7_7:
	mov	w0, wzr
	ret
.LBB7_8:
	mov	w0, #1
.LBB7_9:
	ldp	x20, x19, [sp, #64]
	ldp	x22, x21, [sp, #48]
	ldp	x24, x23, [sp, #32]
	ldp	x26, x25, [sp, #16]
	ldp	x29, x30, [sp], #80
	ret
.Lfunc_end7:
	.size	$ss4TreeV21listsMediatekWatchdogySbSi_SitF, .Lfunc_end7-($ss4TreeV21listsMediatekWatchdogySbSi_SitF)

	.p2align	2
	.type	$ss5BoardV9argumentsyySi_SitF,@function
$ss5BoardV9argumentsyySi_SitF:
	cmp	x0, x1
	b.ge	.LBB8_47
	stp	x29, x30, [sp, #-96]!
	str	x27, [sp, #16]
	mov	x27, x0
	mov	x29, sp
	stp	x26, x25, [sp, #32]
	adrp	x25, ".L.str.22.earlycon=pl011,mmio32,"
	add	x25, x25, :lo12:".L.str.22.earlycon=pl011,mmio32,"
	stp	x24, x23, [sp, #48]
	mov	x23, x2
	adrp	x24, ".L.str.25.earlycon=uart8250,mmio32,"
	add	x24, x24, :lo12:".L.str.25.earlycon=uart8250,mmio32,"
	stp	x22, x21, [sp, #64]
	mov	x21, x1
	stp	x20, x19, [sp, #80]
	mov	x19, x5
	mov	x20, x3
	mov	x22, x0
	adrp	x26, ".L.str.15.earlycon=pl011,"
	add	x26, x26, :lo12:".L.str.15.earlycon=pl011,"
.LBB8_2:
	cmp	x27, x22
	b.ne	.LBB8_23
.LBB8_3:
	mov	x0, x27
	mov	x1, x24
	mov	w2, #25
	bl	OUTLINED_FUNCTION_6
	tbz	w0, #0, .LBB8_14
	adds	x8, x27, #25
	mov	x9, xzr
	b.mi	.LBB8_12
	cmp	x8, x20
	b.ge	.LBB8_12
	ldrb	w9, [x23, x8]
	cmp	w9, #48
	add	x9, x27, #26
	ccmp	x9, x20, #0, eq
	b.lt	.LBB8_35
.LBB8_7:
	mov	x9, xzr
.LBB8_8:
	ldrb	w11, [x23, x8]
	sub	w10, w11, #48
	cmp	w10, #9
	b.ls	.LBB8_11
	bl	OUTLINED_FUNCTION_5
	b.hi	.LBB8_12
	sub	w10, w10, #87
.LBB8_11:
	and	x10, x10, #0xff
	add	x8, x8, #1
	orr	x9, x10, x9, lsl #4
	cmp	x8, x20
	b.lt	.LBB8_8
.LBB8_12:
	ldr	x8, [x19, #56]
	cbnz	x8, .LBB8_14
	str	x9, [x19, #56]
.LBB8_14:
	mov	x0, x27
	mov	x1, x25
	mov	w2, #22
	bl	OUTLINED_FUNCTION_6
	tbz	w0, #0, .LBB8_26
	adds	x9, x27, #22
	mov	x8, xzr
	b.mi	.LBB8_43
	cmp	x9, x20
	b.ge	.LBB8_43
	ldrb	w8, [x23, x9]
	cmp	w8, #48
	add	x8, x27, #23
	ccmp	x8, x20, #0, eq
	b.lt	.LBB8_38
.LBB8_18:
	mov	x8, xzr
.LBB8_19:
	ldrb	w11, [x23, x9]
	sub	w10, w11, #48
	cmp	w10, #9
	b.ls	.LBB8_22
	bl	OUTLINED_FUNCTION_5
	b.hi	.LBB8_43
	sub	w10, w10, #87
.LBB8_22:
	bl	OUTLINED_FUNCTION_11
	b.lt	.LBB8_19
	b	.LBB8_43
.LBB8_23:
	subs	x8, x27, #1
	b.mi	.LBB8_45
	cmp	x8, x20
	b.ge	.LBB8_45
	ldrb	w8, [x23, x8]
	cmp	w8, #32
	b.eq	.LBB8_3
	b	.LBB8_45
.LBB8_26:
	mov	x0, x27
	mov	x1, x26
	mov	w2, #15
	bl	OUTLINED_FUNCTION_6
	tbz	w0, #0, .LBB8_45
	adds	x9, x27, #15
	mov	x8, xzr
	b.mi	.LBB8_43
	cmp	x9, x20
	b.ge	.LBB8_43
	ldrb	w8, [x23, x9]
	cmp	w8, #48
	add	x8, x27, #16
	ccmp	x8, x20, #0, eq
	b.lt	.LBB8_40
.LBB8_30:
	mov	x8, xzr
.LBB8_31:
	ldrb	w11, [x23, x9]
	sub	w10, w11, #48
	cmp	w10, #9
	b.ls	.LBB8_34
	bl	OUTLINED_FUNCTION_5
	b.hi	.LBB8_43
	sub	w10, w10, #87
.LBB8_34:
	bl	OUTLINED_FUNCTION_11
	b.lt	.LBB8_31
	b	.LBB8_43
.LBB8_35:
	ldrb	w9, [x23, x9]
	and	w9, w9, #0xffffffdf
	cmp	w9, #88
	b.ne	.LBB8_7
	add	x8, x27, #27
	cmp	x8, x20
	b.lo	.LBB8_7
	mov	x9, xzr
	b	.LBB8_12
.LBB8_38:
	ldrb	w8, [x23, x8]
	and	w8, w8, #0xffffffdf
	cmp	w8, #88
	b.ne	.LBB8_18
	add	x9, x27, #24
	cmp	x9, x20
	b.lo	.LBB8_18
	b	.LBB8_42
.LBB8_40:
	ldrb	w8, [x23, x8]
	and	w8, w8, #0xffffffdf
	cmp	w8, #88
	b.ne	.LBB8_30
	add	x9, x27, #17
	cmp	x9, x20
	b.lo	.LBB8_30
.LBB8_42:
	mov	x8, xzr
.LBB8_43:
	ldr	x9, [x19, #64]
	cbnz	x9, .LBB8_45
	str	x8, [x19, #64]
.LBB8_45:
	add	x27, x27, #1
	cmp	x27, x21
	b.lt	.LBB8_2
	bl	OUTLINED_FUNCTION_4
	ldp	x29, x30, [sp], #96
.LBB8_47:
	ret
.Lfunc_end8:
	.size	$ss5BoardV9argumentsyySi_SitF, .Lfunc_end8-($ss5BoardV9argumentsyySi_SitF)

	.p2align	2
	.type	$ss5BoardV14mediatekScreenyySi_S2itF,@function
$ss5BoardV14mediatekScreenyySi_S2itF:
	stp	x29, x30, [sp, #-64]!
	stp	x24, x23, [sp, #16]
	mov	x24, x2
	mov	w2, #13
	stp	x22, x21, [sp, #32]
	mov	x22, x1
	adrp	x1, ".L.str.13.atag,videolfb"
	add	x1, x1, :lo12:".L.str.13.atag,videolfb"
	stp	x20, x19, [sp, #48]
	mov	x29, sp
	mov	x19, x6
	mov	x20, x4
	mov	x21, x3
	mov	x23, x0
	bl	($ss4TreeV4sameySbSi_s12StaticStringVtF)
	tbz	w0, #0, .LBB9_16
	cmp	x24, #20
	b.lt	.LBB9_16
	mov	x8, xzr
	add	x9, x21, x22
	mov	w10, #7
.LBB9_3:
	adds	x12, x22, x10
	mov	x11, xzr
	b.mi	.LBB9_6
	cmp	x12, x20
	b.ge	.LBB9_6
	ldrb	w11, [x9, x10]
.LBB9_6:
	add	x12, x10, #1
	orr	x8, x11, x8, lsl #8
	sub	x10, x10, #1
	cmp	x12, #1
	b.hi	.LBB9_3
	ldr	x9, [x19]
	cbnz	x9, .LBB9_9
	str	x8, [x19]
.LBB9_9:
	mov	x8, xzr
	add	x9, x22, #19
	mov	w10, #5
.LBB9_10:
	mov	x11, xzr
	tbnz	x9, #63, .LBB9_13
	cmp	x9, x20
	b.ge	.LBB9_13
	ldrb	w11, [x21, x9]
.LBB9_13:
	sub	x10, x10, #1
	orr	x8, x11, x8, lsl #8
	sub	x9, x9, #1
	cmp	x10, #1
	b.hi	.LBB9_10
	ldr	x9, [x19, #32]
	cbnz	x9, .LBB9_22
.LBB9_15:
	str	x8, [x19, #32]
	b	.LBB9_22
.LBB9_16:
	cmp	x24, #4
	b.ne	.LBB9_22
	adrp	x1, ".L.str.23.atag,videolfb-fb_base_h"
	add	x1, x1, :lo12:".L.str.23.atag,videolfb-fb_base_h"
	mov	x0, x23
	mov	w2, #23
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB9_19
	ldr	x23, [x19]
	mov	x0, x22
	bl	OUTLINED_FUNCTION_2
	orr	x8, x23, x0, lsl #32
	b	.LBB9_21
.LBB9_19:
	adrp	x1, ".L.str.23.atag,videolfb-fb_base_l"
	add	x1, x1, :lo12:".L.str.23.atag,videolfb-fb_base_l"
	mov	x0, x23
	mov	w2, #23
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB9_23
	ldr	x23, [x19]
	mov	x0, x22
	bl	OUTLINED_FUNCTION_2
	mov	w8, w0
	orr	x8, x23, x8
.LBB9_21:
	str	x8, [x19]
.LBB9_22:
	ldp	x20, x19, [sp, #48]
	ldp	x22, x21, [sp, #32]
	ldp	x24, x23, [sp, #16]
	ldp	x29, x30, [sp], #64
	ret
.LBB9_23:
	adrp	x1, ".L.str.22.atag,videolfb-vramSize"
	add	x1, x1, :lo12:".L.str.22.atag,videolfb-vramSize"
	mov	x0, x23
	mov	w2, #22
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB9_22
	ldr	x8, [x19, #32]
	cbnz	x8, .LBB9_22
	mov	x0, x22
	bl	OUTLINED_FUNCTION_2
	mov	w8, w0
	b	.LBB9_15
.Lfunc_end9:
	.size	$ss5BoardV14mediatekScreenyySi_S2itF, .Lfunc_end9-($ss5BoardV14mediatekScreenyySi_S2itF)

	.p2align	2
	.type	$ss5BoardV8propertyyySi_SbS3itF,@function
$ss5BoardV8propertyyySi_SbS3itF:
	stp	x29, x30, [sp, #-96]!
	str	x27, [sp, #16]
	mov	x29, sp
	mov	w27, w1
	stp	x26, x25, [sp, #32]
	mov	x26, x2
	adrp	x1, ".L.str.14.#address-cells"
	add	x1, x1, :lo12:".L.str.14.#address-cells"
	stp	x24, x23, [sp, #48]
	mov	x24, x4
	stp	x22, x21, [sp, #64]
	mov	x22, x3
	mov	x23, x0
	stp	x20, x19, [sp, #80]
	mov	x0, x2
	mov	w2, #14
	ldr	x25, [x29, #96]
	mov	x3, x5
	mov	x4, x6
	mov	x20, x7
	mov	x19, x6
	mov	x21, x5
	bl	($ss4TreeV4sameySbSi_s12StaticStringVtF)
	tbz	w0, #0, .LBB10_3
	cmp	x24, #4
	b.ne	.LBB10_3
	bl	OUTLINED_FUNCTION_8
	lsl	x8, x23, #6
	and	w9, w0, #0x3
	str	x9, [x20, x8]
	b	.LBB10_8
.LBB10_3:
	adrp	x1, ".L.str.11.#size-cells"
	add	x1, x1, :lo12:".L.str.11.#size-cells"
	mov	x0, x26
	mov	w2, #11
	bl	OUTLINED_FUNCTION_1
	tbz	w0, #0, .LBB10_6
	cmp	x24, #4
	b.ne	.LBB10_6
	bl	OUTLINED_FUNCTION_8
	add	x8, x20, x23, lsl #6
	and	w9, w0, #0x3
	str	x9, [x8, #8]
	b	.LBB10_8
.LBB10_6:
	adrp	x1, .L.str.6.ranges
	add	x1, x1, :lo12:.L.str.6.ranges
	mov	x0, x26
	mov	w2, #6
	bl	OUTLINED_FUNCTION_1
	tbz	w0, #0, .LBB10_9
	cmp	x24, #0
	add	x8, x20, x23, lsl #6
	csel	x9, xzr, x22, eq
	stp	x9, x24, [x8, #16]
.LBB10_8:
	bl	OUTLINED_FUNCTION_4
	ldp	x29, x30, [sp], #96
	ret
.LBB10_9:
	adrp	x1, .L.str.6.status
	add	x1, x1, :lo12:.L.str.6.status
	mov	x0, x26
	mov	w2, #6
	bl	OUTLINED_FUNCTION_1
	tbz	w0, #0, .LBB10_13
	adrp	x1, .L.str.4.okay
	add	x1, x1, :lo12:.L.str.4.okay
	mov	x0, x22
	mov	w2, #4
	bl	OUTLINED_FUNCTION_1
	tbnz	w0, #0, .LBB10_8
	adrp	x1, .L.str.2.ok
	add	x1, x1, :lo12:.L.str.2.ok
	mov	x0, x22
	mov	w2, #2
	bl	OUTLINED_FUNCTION_1
	tbnz	w0, #0, .LBB10_8
	add	x8, x20, x23, lsl #6
	mov	w9, #1
	str	x9, [x8, #56]
	b	.LBB10_8
.LBB10_13:
	adrp	x1, .L.str.3.reg
	add	x1, x1, :lo12:.L.str.3.reg
	mov	x0, x26
	mov	w2, #3
	bl	OUTLINED_FUNCTION_1
	tbz	w0, #0, .LBB10_17
	cmp	x23, #1
	b.lt	.LBB10_17
	add	x8, x20, x23, lsl #6
	ldp	x26, x25, [x8, #-64]
	add	x8, x25, x26
	cmp	x24, x8, lsl #2
	b.lt	.LBB10_8
	mov	x0, x22
	mov	x1, x26
	mov	x2, x21
	mov	x3, x19
	lsl	x23, x23, #3
	bl	($ss4TreeV6number_5cellss6UInt64VSi_SitF)
	add	x20, x20, x23, lsl #3
	add	x8, x22, x26, lsl #2
	mov	x1, x25
	mov	x2, x21
	mov	x3, x19
	str	x0, [x20, #32]
	mov	x0, x8
	bl	($ss4TreeV6number_5cellss6UInt64VSi_SitF)
	str	x0, [x20, #40]
	b	.LBB10_8
.LBB10_17:
	adrp	x1, .L.str.10.compatible
	add	x1, x1, :lo12:.L.str.10.compatible
	mov	x0, x26
	mov	w2, #10
	bl	OUTLINED_FUNCTION_1
	tbz	w0, #0, .LBB10_20
	adrp	x2, ".L.str.11.qcom,pshold"
	add	x2, x2, :lo12:".L.str.11.qcom,pshold"
	add	x1, x24, x22
	mov	x0, x22
	mov	w3, #11
	mov	x4, x21
	mov	x5, x19
	bl	($ss4TreeV5listsySbSi_Sis12StaticStringVtF)
	tbz	w0, #0, .LBB10_24
	add	x8, x20, x23, lsl #6
	mov	w9, #3
	b	.LBB10_26
.LBB10_20:
	tbz	w27, #0, .LBB10_8
	cmp	x23, #1
	b.ne	.LBB10_8
	adrp	x1, .L.str.8.bootargs
	add	x1, x1, :lo12:.L.str.8.bootargs
	mov	x0, x26
	mov	w2, #8
	bl	OUTLINED_FUNCTION_1
	tbz	w0, #0, .LBB10_27
	bl	OUTLINED_FUNCTION_10
	mov	x5, x25
	ldr	x27, [sp, #16]
	ldp	x20, x19, [sp, #80]
	ldp	x22, x21, [sp, #64]
	ldp	x24, x23, [sp, #48]
	ldp	x26, x25, [sp, #32]
	ldp	x29, x30, [sp], #96
	b	($ss5BoardV9argumentsyySi_SitF)
.LBB10_24:
	bl	OUTLINED_FUNCTION_10
	bl	($ss4TreeV21listsMediatekWatchdogySbSi_SitF)
	tbz	w0, #0, .LBB10_8
	add	x8, x20, x23, lsl #6
	mov	w9, #2
.LBB10_26:
	str	x9, [x8, #48]
	b	.LBB10_8
.LBB10_27:
	mov	x0, x26
	mov	x1, x22
	mov	x2, x24
	mov	x3, x21
	mov	x4, x19
	mov	x6, x25
	bl	OUTLINED_FUNCTION_4
	ldp	x29, x30, [sp], #96
	b	($ss5BoardV14mediatekScreenyySi_S2itF)
.Lfunc_end10:
	.size	$ss5BoardV8propertyyySi_SbS3itF, .Lfunc_end10-($ss5BoardV8propertyyySi_SbS3itF)

	.p2align	2
	.type	$ss5BoardV12simpleScreenySbSi_SitF,@function
$ss5BoardV12simpleScreenySbSi_SitF:
	cmp	x0, x3
	b.ge	.LBB11_38
	sub	sp, sp, #128
	stp	x29, x30, [sp, #32]
	add	x29, sp, #32
	stp	x28, x27, [sp, #48]
	mov	x28, x0
	stp	x26, x25, [sp, #64]
	mov	w25, wzr
	stp	x22, x21, [sp, #96]
	mov	x21, x2
	mov	x22, x1
	stp	x20, x19, [sp, #112]
	mov	x20, x3
	mov	x19, xzr
	stp	x24, x23, [sp, #80]
	stp	x5, xzr, [sp]
	str	xzr, [sp, #16]
	stur	wzr, [x29, #-4]
.LBB11_2:
	mov	x0, x28
	bl	OUTLINED_FUNCTION_2
	cmp	w0, #3
	b.eq	.LBB11_5
	cmp	w0, #4
	b.ne	.LBB11_30
	add	x28, x28, #4
	b	.LBB11_29
.LBB11_5:
	add	x0, x28, #4
	bl	OUTLINED_FUNCTION_2
	mov	w27, w0
	add	x0, x28, #8
	bl	OUTLINED_FUNCTION_2
	add	x24, x28, #12
	sub	x8, x20, x24
	cmp	x8, w27, uxtw
	b.lt	.LBB11_30
	add	x26, x22, w0, uxtw
	adrp	x1, .L.str.10.compatible
	add	x1, x1, :lo12:.L.str.10.compatible
	mov	w2, #10
	mov	x3, x21
	mov	x4, x20
	mov	x0, x26
	mov	w27, w27
	bl	($ss4TreeV4sameySbSi_s12StaticStringVtF)
	tbz	w0, #0, .LBB11_15
	add	x23, x24, x27
	cmp	x24, x23
	b.ge	.LBB11_14
	mov	x0, x24
	adrp	x1, ".L.str.18.simple-framebuffer"
	add	x1, x1, :lo12:".L.str.18.simple-framebuffer"
	mov	w2, #18
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB11_10
.LBB11_9:
	mov	w25, #1
	b	.LBB11_15
.LBB11_10:
	mov	x0, x24
	mov	x1, x21
	mov	x2, x20
	bl	($ss4TreeV6lengthyS2iF)
	add	x8, x28, x0
	add	x28, x8, #13
	cmp	x28, x23
	b.ge	.LBB11_14
	mov	x0, x28
	adrp	x1, ".L.str.18.simple-framebuffer"
	add	x1, x1, :lo12:".L.str.18.simple-framebuffer"
	mov	w2, #18
	bl	OUTLINED_FUNCTION_0
	tbnz	w0, #0, .LBB11_9
.LBB11_12:
	mov	x0, x28
	mov	x1, x21
	mov	x2, x20
	bl	($ss4TreeV6lengthyS2iF)
	add	x8, x28, x0
	add	x28, x8, #1
	cmp	x28, x23
	cset	w25, lt
	b.ge	.LBB11_15
	mov	x0, x28
	adrp	x1, ".L.str.18.simple-framebuffer"
	add	x1, x1, :lo12:".L.str.18.simple-framebuffer"
	mov	w2, #18
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB11_12
	b	.LBB11_15
.LBB11_14:
	mov	w25, wzr
.LBB11_15:
	mov	x0, x26
	adrp	x1, .L.str.6.format
	add	x1, x1, :lo12:.L.str.6.format
	mov	w2, #6
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB11_19
	mov	x0, x24
	adrp	x1, .L.str.8.a8r8g8b8
	add	x1, x1, :lo12:.L.str.8.a8r8g8b8
	mov	w2, #8
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB11_18
	mov	w8, #1
	stur	w8, [x29, #-4]
	b	.LBB11_19
.LBB11_18:
	mov	x0, x24
	adrp	x1, .L.str.8.x8r8g8b8
	add	x1, x1, :lo12:.L.str.8.x8r8g8b8
	mov	w2, #8
	bl	OUTLINED_FUNCTION_0
	stur	w0, [x29, #-4]
.LBB11_19:
	mov	x0, x26
	adrp	x1, .L.str.5.width
	add	x1, x1, :lo12:.L.str.5.width
	mov	w2, #5
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB11_21
	mov	x0, x24
	bl	OUTLINED_FUNCTION_2
	mov	w19, w0
.LBB11_21:
	mov	x0, x26
	adrp	x1, .L.str.6.height
	add	x1, x1, :lo12:.L.str.6.height
	mov	w2, #6
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB11_23
	mov	x0, x24
	bl	OUTLINED_FUNCTION_2
	mov	w8, w0
	str	x8, [sp, #16]
.LBB11_23:
	mov	x0, x26
	adrp	x1, .L.str.6.stride
	add	x1, x1, :lo12:.L.str.6.stride
	mov	w2, #6
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB11_25
	mov	x0, x24
	bl	OUTLINED_FUNCTION_2
	mov	w8, w0
	str	x8, [sp, #8]
.LBB11_25:
	mov	x0, x26
	adrp	x1, .L.str.6.status
	add	x1, x1, :lo12:.L.str.6.status
	mov	w2, #6
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB11_28
	mov	x0, x24
	adrp	x1, .L.str.4.okay
	add	x1, x1, :lo12:.L.str.4.okay
	mov	w2, #4
	bl	OUTLINED_FUNCTION_0
	tbnz	w0, #0, .LBB11_28
	mov	x0, x24
	adrp	x1, .L.str.2.ok
	add	x1, x1, :lo12:.L.str.2.ok
	mov	w2, #2
	bl	OUTLINED_FUNCTION_0
	tbz	w0, #0, .LBB11_37
.LBB11_28:
	add	x8, x27, #3
	and	x8, x8, #0x1fffffffc
	add	x28, x8, x24
.LBB11_29:
	cmp	x28, x20
	b.lt	.LBB11_2
.LBB11_30:
	mov	w0, wzr
	tbz	w25, #0, .LBB11_40
	ldur	w8, [x29, #-4]
	tbz	w8, #0, .LBB11_40
	cbz	x19, .LBB11_40
	ldr	x10, [sp, #16]
	cbz	x10, .LBB11_40
	ldr	x11, [sp, #8]
	and	x8, x11, #0x3
	cbnz	x8, .LBB11_40
	lsl	x8, x19, #2
	cmp	x11, x8
	b.lt	.LBB11_40
	ldr	x9, [sp]
	ldr	x8, [x9, #8]
	cbz	x8, .LBB11_39
.LBB11_37:
	mov	w0, wzr
	b	.LBB11_40
.LBB11_38:
	mov	w0, wzr
	ret
.LBB11_39:
	lsr	x8, x11, #2
	mov	w0, #1
	stp	x19, x10, [x9, #8]
	str	x8, [x9, #24]
.LBB11_40:
	ldp	x20, x19, [sp, #112]
	ldp	x22, x21, [sp, #96]
	ldp	x24, x23, [sp, #80]
	ldp	x26, x25, [sp, #64]
	ldp	x28, x27, [sp, #48]
	ldp	x29, x30, [sp, #32]
	add	sp, sp, #128
	ret
.Lfunc_end11:
	.size	$ss5BoardV12simpleScreenySbSi_SitF, .Lfunc_end11-($ss5BoardV12simpleScreenySbSi_SitF)

	.p2align	2
	.type	$ss5BoardV4readyyF,@function
$ss5BoardV4readyyF:
	sub	sp, sp, #208
	stp	x28, x27, [sp, #128]
	mov	x27, x1
	stp	x20, x19, [sp, #192]
	mov	x19, x0
	mov	w0, #12
	stp	x22, x21, [sp, #176]
	mov	x21, x2
	mov	x1, x19
	mov	x2, x27
	stp	x29, x30, [sp, #112]
	add	x29, sp, #112
	stp	x26, x25, [sp, #144]
	mov	x20, x3
	stp	x24, x23, [sp, #160]
	bl	($ss4TreeV4wordys6UInt32VSiF)
	mov	w23, w0
	mov	w0, #8
	bl	OUTLINED_FUNCTION_3
	mov	w28, w0
	cmp	x28, x27
	b.ge	.LBB12_49
	mov	w25, w23
	mov	x23, #-1
	adrp	x26, .LJTI12_0
	add	x26, x26, :lo12:.LJTI12_0
	mov	w22, #5
	stur	wzr, [x29, #-20]
.LBB12_2:
	stur	x23, [x29, #-16]
.LBB12_3:
	mov	x0, x28
	bl	OUTLINED_FUNCTION_3
	sub	w8, w0, #1
	cmp	w8, #3
	b.hi	.LBB12_49
	adr	x9, .LBB12_5
	ldrb	w10, [x26, x8]
	add	x9, x9, x10, lsl #2
	ldur	x24, [x29, #-16]
	add	x0, x28, #4
	add	x8, x21, x24, lsl #6
	br	x9
.LBB12_5:
	tbnz	x24, #63, .LBB12_49
	ldr	x11, [x8, #48]
	ldur	x24, [x29, #-16]
	cbz	x11, .LBB12_8
	lsl	x9, x24, #3
	add	x8, x21, x9, lsl #3
	ldr	x10, [x8, #56]
	cbz	x10, .LBB12_13
.LBB12_8:
	sub	x24, x24, #1
	b	.LBB12_12
.LBB12_9:
	bl	OUTLINED_FUNCTION_3
	tbnz	x24, #63, .LBB12_49
	add	x23, x28, #12
	mov	w24, w0
	sub	x8, x27, x23
	cmp	x8, x24
	b.lt	.LBB12_49
	add	x0, x28, #8
	bl	OUTLINED_FUNCTION_3
	ldur	w8, [x29, #-20]
	ldur	x28, [x29, #-16]
	add	x2, x25, w0, uxtw
	mov	x3, x23
	mov	x4, x24
	mov	x5, x19
	and	w1, w8, #0x1
	mov	x0, x28
	mov	x6, x27
	mov	x7, x21
	str	x20, [sp]
	bl	($ss5BoardV8propertyyySi_SbS3itF)
	add	x8, x24, #3
	mov	x24, x28
	and	x8, x8, #0x1fffffffc
	add	x0, x8, x23
.LBB12_12:
	cmp	x0, x27
	mov	x28, x0
	stur	x24, [x29, #-16]
	b.lt	.LBB12_3
	b	.LBB12_49
.LBB12_13:
	orr	x9, x9, x22
	str	x9, [sp, #16]
	ldr	x9, [x21, x9, lsl #3]
	cbz	x9, .LBB12_8
	ldr	x8, [x8, #32]
	cmp	x24, #2
	stp	x11, x25, [sp, #24]
	str	x20, [sp, #40]
	stur	x8, [x29, #-8]
	b.lo	.LBB12_24
	sub	x10, x24, #1
	stp	x0, x21, [sp, #48]
.LBB12_16:
	add	x8, x21, x10, lsl #6
	sub	x11, x10, #1
	lsl	x9, x11, #6
	ldp	x24, x23, [x8]
	ldr	x12, [x21, x9]
	ldp	x26, x8, [x8, #16]
	add	x9, x24, x23
	add	x9, x12, x9
	add	x25, x8, x26
	lsl	x22, x9, #2
	cmp	x22, #1
	add	x8, x22, x26
	ccmp	x26, #1, #8, ge
	ccmp	x8, x25, #0, ge
	b.gt	.LBB12_23
	lsl	x8, x24, #2
	stp	x11, x10, [x29, #-40]
	stur	x12, [x29, #-48]
	add	x21, x8, x12, lsl #2
	add	x28, x21, x23, lsl #2
.LBB12_18:
	mov	x0, x26
	mov	x1, x24
	bl	OUTLINED_FUNCTION_7
	ldur	x8, [x29, #-8]
	subs	x20, x8, x0
	b.lo	.LBB12_20
	add	x0, x21, x26
	mov	x1, x23
	bl	OUTLINED_FUNCTION_7
	cmp	x20, x0
	b.lo	.LBB12_21
.LBB12_20:
	add	x26, x26, x22
	add	x8, x28, x26
	cmp	x8, x25
	b.le	.LBB12_18
	b	.LBB12_22
.LBB12_21:
	add	x0, x26, x24, lsl #2
	ldur	x1, [x29, #-48]
	bl	OUTLINED_FUNCTION_7
	add	x8, x0, x20
	stur	x8, [x29, #-8]
.LBB12_22:
	ldp	x0, x21, [sp, #48]
	ldp	x11, x10, [x29, #-40]
.LBB12_23:
	cmp	x10, #1
	mov	x10, x11
	b.gt	.LBB12_16
.LBB12_24:
	ldp	x25, x20, [sp, #32]
	adrp	x26, .LJTI12_0
	add	x26, x26, :lo12:.LJTI12_0
	ldp	x24, x8, [x29, #-16]
	ldr	x9, [sp, #24]
	mov	w22, #5
	cbz	x8, .LBB12_8
	cmp	x9, #1
	b.eq	.LBB12_32
	cmp	x9, #3
	b.eq	.LBB12_30
	cmp	x9, #2
	b.ne	.LBB12_8
	ldr	x8, [x20, #40]
	cbnz	x8, .LBB12_8
	ldur	x8, [x29, #-8]
	str	x8, [x20, #40]
	b	.LBB12_8
.LBB12_30:
	ldr	x8, [x20, #48]
	cbnz	x8, .LBB12_8
	ldur	x8, [x29, #-8]
	str	x8, [x20, #48]
	b	.LBB12_8
.LBB12_32:
	ldr	x8, [x20, #8]
	cbz	x8, .LBB12_8
	ldr	x8, [x20, #16]
	cbz	x8, .LBB12_8
	ldr	x8, [x20, #24]
	cbz	x8, .LBB12_8
	ldur	x8, [x29, #-8]
	str	x8, [x20]
	ldr	x8, [sp, #16]
	ldr	x8, [x21, x8, lsl #3]
	str	x8, [x20, #32]
	b	.LBB12_8
.LBB12_36:
	add	x23, x24, #1
	cmp	x23, #15
	b.gt	.LBB12_49
	ldur	x12, [x29, #-16]
	mov	x22, x19
	add	x10, x21, x23, lsl #6
	mov	w19, #6
	mov	w9, #7
	mov	x11, #9223372036854775806
	bfi	x19, x23, #3, #61
	orr	x9, x9, x23, lsl #3
	cmp	x12, x11
	mov	w11, #2
	stp	xzr, xzr, [x10, #16]
	str	x11, [x10]
	mov	w11, #1
	stp	xzr, xzr, [x10, #32]
	str	xzr, [x21, x19, lsl #3]
	str	xzr, [x21, x9, lsl #3]
	str	x11, [x10, #8]
	b.hi	.LBB12_43
	ldr	x8, [x8, #56]
	str	x8, [x21, x9, lsl #3]
	cbnz	x12, .LBB12_43
	adrp	x1, .L.str.6.chosen
	add	x1, x1, :lo12:.L.str.6.chosen
	mov	w2, #6
	mov	x3, x22
	mov	x4, x27
	mov	x28, x0
	mov	x24, x22
	bl	($ss4TreeV4sameySbSi_s12StaticStringVtF)
	tbz	w0, #0, .LBB12_41
	mov	w8, #1
	stur	w8, [x29, #-20]
	b	.LBB12_42
.LBB12_41:
	mov	x0, x28
	adrp	x1, ".L.str.8.chosen@0"
	add	x1, x1, :lo12:".L.str.8.chosen@0"
	mov	w2, #8
	mov	x3, x24
	mov	x4, x27
	bl	($ss4TreeV4sameySbSi_s12StaticStringVtF)
	stur	w0, [x29, #-20]
.LBB12_42:
	mov	x0, x28
.LBB12_43:
	mov	x1, x22
	mov	x2, x27
	mov	x24, x0
	bl	($ss4TreeV6lengthyS2iF)
	add	x8, x0, x24
	and	x8, x8, #0xfffffffffffffffc
	add	x28, x8, #4
	ldur	w8, [x29, #-20]
	tbz	w8, #0, .LBB12_47
	cmp	x23, #2
	b.ne	.LBB12_47
	mov	x0, x28
	mov	x1, x25
	mov	x2, x22
	mov	x3, x27
	mov	x5, x20
	bl	($ss5BoardV12simpleScreenySbSi_SitF)
	tbz	w0, #0, .LBB12_47
	cmp	x28, x27
	mov	w8, #1
	str	x8, [x21, x19, lsl #3]
	b	.LBB12_48
.LBB12_47:
	cmp	x28, x27
.LBB12_48:
	mov	x19, x22
	mov	w22, #5
	b.lt	.LBB12_2
.LBB12_49:
	ldp	x20, x19, [sp, #192]
	ldp	x22, x21, [sp, #176]
	ldp	x24, x23, [sp, #160]
	ldp	x26, x25, [sp, #144]
	ldp	x28, x27, [sp, #128]
	ldp	x29, x30, [sp, #112]
	add	sp, sp, #208
	ret
.Lfunc_end12:
	.size	$ss5BoardV4readyyF, .Lfunc_end12-($ss5BoardV4readyyF)
	.section	.rodata,"a",@progbits
.LJTI12_0:
	.byte	(.LBB12_36-.LBB12_5)>>2
	.byte	(.LBB12_5-.LBB12_5)>>2
	.byte	(.LBB12_9-.LBB12_5)>>2
	.byte	(.LBB12_12-.LBB12_5)>>2

	.text
	.globl	duet_board
	.p2align	2
	.type	duet_board,@function
duet_board:
	stp	x29, x30, [sp, #-48]!
	stp	x22, x21, [sp, #16]
	mov	x21, x1
	mov	x22, x0
	stp	x20, x19, [sp, #32]
	mov	x20, x2
	mov	x0, x2
	mov	w1, wzr
	mov	w2, #72
	mov	x29, sp
	mov	x19, x3
	bl	memset
	mov	x0, x22
	mov	x1, x21
	mov	x2, x19
	mov	x3, x20
	ldp	x20, x19, [sp, #32]
	ldp	x22, x21, [sp, #16]
	ldp	x29, x30, [sp], #48
	b	($ss5BoardV4readyyF)
.Lfunc_end13:
	.size	duet_board, .Lfunc_end13-duet_board

	.p2align	2
	.type	OUTLINED_FUNCTION_0,@function
OUTLINED_FUNCTION_0:
	mov	x3, x21
	mov	x4, x20
	b	($ss4TreeV4sameySbSi_s12StaticStringVtF)
.Lfunc_end14:
	.size	OUTLINED_FUNCTION_0, .Lfunc_end14-OUTLINED_FUNCTION_0

	.p2align	2
	.type	OUTLINED_FUNCTION_1,@function
OUTLINED_FUNCTION_1:
	mov	x3, x21
	mov	x4, x19
	b	($ss4TreeV4sameySbSi_s12StaticStringVtF)
.Lfunc_end15:
	.size	OUTLINED_FUNCTION_1, .Lfunc_end15-OUTLINED_FUNCTION_1

	.p2align	2
	.type	OUTLINED_FUNCTION_2,@function
OUTLINED_FUNCTION_2:
	mov	x1, x21
	mov	x2, x20
	b	($ss4TreeV4wordys6UInt32VSiF)
.Lfunc_end16:
	.size	OUTLINED_FUNCTION_2, .Lfunc_end16-OUTLINED_FUNCTION_2

	.p2align	2
	.type	OUTLINED_FUNCTION_3,@function
OUTLINED_FUNCTION_3:
	mov	x1, x19
	mov	x2, x27
	b	($ss4TreeV4wordys6UInt32VSiF)
.Lfunc_end17:
	.size	OUTLINED_FUNCTION_3, .Lfunc_end17-OUTLINED_FUNCTION_3

	.p2align	2
	.type	OUTLINED_FUNCTION_4,@function
OUTLINED_FUNCTION_4:
	ldp	x20, x19, [sp, #80]
	ldr	x27, [sp, #16]
	ldp	x22, x21, [sp, #64]
	ldp	x24, x23, [sp, #48]
	ldp	x26, x25, [sp, #32]
	ret
.Lfunc_end18:
	.size	OUTLINED_FUNCTION_4, .Lfunc_end18-OUTLINED_FUNCTION_4

	.p2align	2
	.type	OUTLINED_FUNCTION_5,@function
OUTLINED_FUNCTION_5:
	orr	w10, w11, #0x20
	sub	w11, w10, #97
	and	w11, w11, #0xff
	cmp	w11, #5
	ret
.Lfunc_end19:
	.size	OUTLINED_FUNCTION_5, .Lfunc_end19-OUTLINED_FUNCTION_5

	.p2align	2
	.type	OUTLINED_FUNCTION_6,@function
OUTLINED_FUNCTION_6:
	mov	x3, x23
	mov	x4, x20
	b	($ss4TreeV6beginsySbSi_s12StaticStringVtF)
.Lfunc_end20:
	.size	OUTLINED_FUNCTION_6, .Lfunc_end20-OUTLINED_FUNCTION_6

	.p2align	2
	.type	OUTLINED_FUNCTION_7,@function
OUTLINED_FUNCTION_7:
	mov	x2, x19
	mov	x3, x27
	b	($ss4TreeV6number_5cellss6UInt64VSi_SitF)
.Lfunc_end21:
	.size	OUTLINED_FUNCTION_7, .Lfunc_end21-OUTLINED_FUNCTION_7

	.p2align	2
	.type	OUTLINED_FUNCTION_8,@function
OUTLINED_FUNCTION_8:
	mov	x0, x22
	mov	x1, x21
	mov	x2, x19
	b	($ss4TreeV4wordys6UInt32VSiF)
.Lfunc_end22:
	.size	OUTLINED_FUNCTION_8, .Lfunc_end22-OUTLINED_FUNCTION_8

	.p2align	2
	.type	OUTLINED_FUNCTION_9,@function
OUTLINED_FUNCTION_9:
	mov	x1, x20
	mov	x2, x19
	b	($ss4TreeV4wordys6UInt32VSiF)
.Lfunc_end23:
	.size	OUTLINED_FUNCTION_9, .Lfunc_end23-OUTLINED_FUNCTION_9

	.p2align	2
	.type	OUTLINED_FUNCTION_10,@function
OUTLINED_FUNCTION_10:
	add	x1, x24, x22
	mov	x0, x22
	mov	x2, x21
	mov	x3, x19
	ret
.Lfunc_end24:
	.size	OUTLINED_FUNCTION_10, .Lfunc_end24-OUTLINED_FUNCTION_10

	.p2align	2
	.type	OUTLINED_FUNCTION_11,@function
OUTLINED_FUNCTION_11:
	and	x10, x10, #0xff
	add	x9, x9, #1
	orr	x8, x10, x8, lsl #4
	cmp	x9, x20
	ret
.Lfunc_end25:
	.size	OUTLINED_FUNCTION_11, .Lfunc_end25-OUTLINED_FUNCTION_11

	.type	".L.str.9.mediatek,",@object
	.section	.rodata.str1.4,"aMS",@progbits,1
	.p2align	2, 0x0
".L.str.9.mediatek,":
	.asciz	"mediatek,"
	.size	".L.str.9.mediatek,", 10

	.type	.L.str.6.toprgu,@object
	.p2align	2, 0x0
.L.str.6.toprgu:
	.asciz	"toprgu"
	.size	.L.str.6.toprgu, 7

	.type	".L.str.4.-wdt",@object
	.p2align	2, 0x0
".L.str.4.-wdt":
	.asciz	"-wdt"
	.size	".L.str.4.-wdt", 5

	.type	".L.str.25.earlycon=uart8250,mmio32,",@object
	.section	.rodata.str1.16,"aMS",@progbits,1
	.p2align	4, 0x0
".L.str.25.earlycon=uart8250,mmio32,":
	.asciz	"earlycon=uart8250,mmio32,"
	.size	".L.str.25.earlycon=uart8250,mmio32,", 26

	.type	".L.str.22.earlycon=pl011,mmio32,",@object
	.p2align	4, 0x0
".L.str.22.earlycon=pl011,mmio32,":
	.asciz	"earlycon=pl011,mmio32,"
	.size	".L.str.22.earlycon=pl011,mmio32,", 23

	.type	".L.str.15.earlycon=pl011,",@object
	.section	.rodata.str1.4,"aMS",@progbits,1
	.p2align	2, 0x0
".L.str.15.earlycon=pl011,":
	.asciz	"earlycon=pl011,"
	.size	".L.str.15.earlycon=pl011,", 16

	.type	".L.str.13.atag,videolfb",@object
	.p2align	2, 0x0
".L.str.13.atag,videolfb":
	.asciz	"atag,videolfb"
	.size	".L.str.13.atag,videolfb", 14

	.type	".L.str.23.atag,videolfb-fb_base_h",@object
	.section	.rodata.str1.16,"aMS",@progbits,1
	.p2align	4, 0x0
".L.str.23.atag,videolfb-fb_base_h":
	.asciz	"atag,videolfb-fb_base_h"
	.size	".L.str.23.atag,videolfb-fb_base_h", 24

	.type	".L.str.23.atag,videolfb-fb_base_l",@object
	.p2align	4, 0x0
".L.str.23.atag,videolfb-fb_base_l":
	.asciz	"atag,videolfb-fb_base_l"
	.size	".L.str.23.atag,videolfb-fb_base_l", 24

	.type	".L.str.22.atag,videolfb-vramSize",@object
	.p2align	4, 0x0
".L.str.22.atag,videolfb-vramSize":
	.asciz	"atag,videolfb-vramSize"
	.size	".L.str.22.atag,videolfb-vramSize", 23

	.type	".L.str.14.#address-cells",@object
	.section	.rodata.str1.4,"aMS",@progbits,1
	.p2align	2, 0x0
".L.str.14.#address-cells":
	.asciz	"#address-cells"
	.size	".L.str.14.#address-cells", 15

	.type	".L.str.11.#size-cells",@object
	.p2align	2, 0x0
".L.str.11.#size-cells":
	.asciz	"#size-cells"
	.size	".L.str.11.#size-cells", 12

	.type	.L.str.6.ranges,@object
	.p2align	2, 0x0
.L.str.6.ranges:
	.asciz	"ranges"
	.size	.L.str.6.ranges, 7

	.type	.L.str.6.status,@object
	.p2align	2, 0x0
.L.str.6.status:
	.asciz	"status"
	.size	.L.str.6.status, 7

	.type	.L.str.3.reg,@object
	.p2align	2, 0x0
.L.str.3.reg:
	.asciz	"reg"
	.size	.L.str.3.reg, 4

	.type	.L.str.10.compatible,@object
	.p2align	2, 0x0
.L.str.10.compatible:
	.asciz	"compatible"
	.size	.L.str.10.compatible, 11

	.type	.L.str.8.bootargs,@object
	.p2align	2, 0x0
.L.str.8.bootargs:
	.asciz	"bootargs"
	.size	.L.str.8.bootargs, 9

	.type	".L.str.11.qcom,pshold",@object
	.p2align	2, 0x0
".L.str.11.qcom,pshold":
	.asciz	"qcom,pshold"
	.size	".L.str.11.qcom,pshold", 12

	.type	.L.str.4.okay,@object
	.p2align	2, 0x0
.L.str.4.okay:
	.asciz	"okay"
	.size	.L.str.4.okay, 5

	.type	.L.str.2.ok,@object
	.p2align	2, 0x0
.L.str.2.ok:
	.asciz	"ok"
	.size	.L.str.2.ok, 3

	.type	.L.str.6.format,@object
	.p2align	2, 0x0
.L.str.6.format:
	.asciz	"format"
	.size	.L.str.6.format, 7

	.type	.L.str.5.width,@object
	.p2align	2, 0x0
.L.str.5.width:
	.asciz	"width"
	.size	.L.str.5.width, 6

	.type	.L.str.6.height,@object
	.p2align	2, 0x0
.L.str.6.height:
	.asciz	"height"
	.size	.L.str.6.height, 7

	.type	.L.str.6.stride,@object
	.p2align	2, 0x0
.L.str.6.stride:
	.asciz	"stride"
	.size	.L.str.6.stride, 7

	.type	.L.str.8.a8r8g8b8,@object
	.p2align	2, 0x0
.L.str.8.a8r8g8b8:
	.asciz	"a8r8g8b8"
	.size	.L.str.8.a8r8g8b8, 9

	.type	.L.str.8.x8r8g8b8,@object
	.p2align	2, 0x0
.L.str.8.x8r8g8b8:
	.asciz	"x8r8g8b8"
	.size	.L.str.8.x8r8g8b8, 9

	.type	".L.str.18.simple-framebuffer",@object
	.section	.rodata.str1.16,"aMS",@progbits,1
	.p2align	4, 0x0
".L.str.18.simple-framebuffer":
	.asciz	"simple-framebuffer"
	.size	".L.str.18.simple-framebuffer", 19

	.type	.L.str.6.chosen,@object
	.section	.rodata.str1.4,"aMS",@progbits,1
	.p2align	2, 0x0
.L.str.6.chosen:
	.asciz	"chosen"
	.size	.L.str.6.chosen, 7

	.type	".L.str.8.chosen@0",@object
	.p2align	2, 0x0
".L.str.8.chosen@0":
	.asciz	"chosen@0"
	.size	".L.str.8.chosen@0", 9
