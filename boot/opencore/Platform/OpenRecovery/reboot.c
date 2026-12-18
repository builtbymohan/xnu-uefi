/*
 * Restart into the recovery partition, once: reboot(2) with the word "recovery", as the kernel hands it to the bootloader.
 * ("reboot recovery" goes through init, which since Android 10 also writes it into misc, where it stays until a recovery
 * clears it. OpenDuet is none, and the phone would start it for ever.) Static, with no C library; made by
 * tools/opencore-kit.py. It returns only if the kernel refused: exit status 1.
 */
static long
call(long number, long a, long b, long c, long d)
{
	register long x8 __asm__("x8") = number;
	register long x0 __asm__("x0") = a;
	register long x1 __asm__("x1") = b;
	register long x2 __asm__("x2") = c;
	register long x3 __asm__("x3") = d;

	__asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
	return x0;
}

enum { SYS_exit = 93, SYS_reboot = 142 };

void
_start(void)
{
	static const char word[] = "recovery";

	/* LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2, LINUX_REBOOT_CMD_RESTART2 */
	call(SYS_reboot, (long)0xfee1dead, 672274793, (long)0xa1b2c3d4, (long)word);
	for (;;) {
		call(SYS_exit, 1, 0, 0, 0);
	}
}
