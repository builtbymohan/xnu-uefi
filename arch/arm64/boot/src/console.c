/* Part of the loader (included by loader.c, not compiled alone): what the loader says, on the screen and into its log; the caches. */
/*
 * Set once the loader takes commands over USB: its log travels that way, and
 * the screen is left to the kernel (and to "oem screenshot").
 */
static int screen_quiet;

enum {
	EFI_TEXT_LIGHTGRAY = 7,
	EFI_TEXT_DARKGRAY = 8,
	EFI_TEXT_LIGHTCYAN = 11,
	EFI_TEXT_YELLOW = 14,
	EFI_TEXT_WHITE = 15,
	EFI_TEXT_BLACK = 0,
};

#define EFI_TEXT_ATTRIBUTE(fg, bg) ((fg) | ((bg) << 4))

static void print(const char *fmt, ...);

static void
console_attribute(uint64_t attribute)
{
	if (ST->con_out != NULL && ST->con_out->set_attribute != NULL) {
		ST->con_out->set_attribute(ST->con_out, attribute);
	}
}

static void
console_banner(void)
{
	static const char duet[] = "OpenDuet";
	unsigned same = 0;

	if (ST->con_out != NULL && ST->con_out->clear_screen != NULL) {
		ST->con_out->clear_screen(ST->con_out);
	}
	/* (OpenDuet has the word on the screen already, drawn: boot/opencore/Platform/OpenDuet/Splash.h) */
	while (ST->vendor != NULL && duet[same] != '\0' && ST->vendor[same] == (char16)duet[same]) {
		same++;
	}
	if (duet[same] != '\0') {
		console_attribute(EFI_TEXT_ATTRIBUTE(EFI_TEXT_LIGHTCYAN, EFI_TEXT_BLACK));
		print("+--------------------------------------------------+\n");
		console_attribute(EFI_TEXT_ATTRIBUTE(EFI_TEXT_YELLOW, EFI_TEXT_BLACK));
		print("|  HackiOS                                         |\n");
		console_attribute(EFI_TEXT_ATTRIBUTE(EFI_TEXT_LIGHTCYAN, EFI_TEXT_BLACK));
		print("+--------------------------------------------------+\n\n");
	}
	console_attribute(EFI_TEXT_ATTRIBUTE(EFI_TEXT_LIGHTGRAY, EFI_TEXT_BLACK));
}

static void
put_char(char c)
{
	char16 w[3] = { 0, 0, 0 };

	if (log_len < sizeof(log_buf) - 1) {
		log_buf[log_len++] = c;
	}
	if (ST->con_out != NULL && !screen_quiet) {
		if (c == '\n') {
			w[0] = '\r', w[1] = '\n';
		} else {
			w[0] = (char16)c;
		}
		ST->con_out->output_string(ST->con_out, w);
	}
}

static void
console_put(char c, void *unused)
{
	(void)unused;
	put_char(c);
}

/* onto the screen and into the log: the subset of printf format_with() knows */
static void
print(const char *fmt, ...)
{
	__builtin_va_list ap;

	__builtin_va_start(ap, fmt);
	format_with(console_put, NULL, fmt, ap);
	__builtin_va_end(ap);
}

/* into the log only (fastboot's "oem log"): what is no use to who looks at the screen */
static void
note(const char *fmt, ...)
{
	__builtin_va_list ap;
	int quiet = screen_quiet;

	screen_quiet = 1;
	__builtin_va_start(ap, fmt);
	format_with(console_put, NULL, fmt, ap);
	__builtin_va_end(ap);
	screen_quiet = quiet;
}

#define READ_SYSREG(name) ({ uint64_t _v; __asm__ volatile ("mrs %0, " #name : "=r" (_v)); _v; })

/*
 * Write back and drop cached copies of a range. Required for memory the
 * kernel will touch with the MMU (and so the data cache) off: its early code
 * builds page tables that way, and a stale cached copy of those pages would
 * be what the table walker sees once caches are turned on again.
 */
static void
flush_dcache(uint64_t start, uint64_t end)
{
	uint64_t line = 4ULL << ((READ_SYSREG(CTR_EL0) >> 16) & 0xF);
	for (uint64_t p = start & ~(line - 1); p < end; p += line) {
		__asm__ volatile ("dc civac, %0" : : "r" (p) : "memory");
	}
	__asm__ volatile ("dsb sy" ::: "memory");
}

static void
clean_dcache(uint64_t start, uint64_t end)
{
	uint64_t line = 4ULL << ((READ_SYSREG(CTR_EL0) >> 16) & 0xF);
	for (uint64_t p = start & ~(line - 1); p < end; p += line) {
		__asm__ volatile ("dc cvac, %0" : : "r" (p) : "memory");
	}
	__asm__ volatile ("dsb sy" ::: "memory");
}

/*
 * The same over memory the firmware may not have mapped all of: a page by page, each page asked of the MMU first (AT S1E1R,
 * PAR_EL1's bit 0 set: no translation) and left alone if it has none. A cache maintenance instruction on an address with no
 * translation is a data abort on a real core; EDK2 leaves a guard page under its stacks unmapped (PcdCpuStackGuard), and the
 * loader's clean of the whole memory map before the kernel stopped there under a hypervisor (QEMU with HVF), where under
 * QEMU's emulation the instruction had passed.
 */
static void
clean_mapped_dcache(uint64_t start, uint64_t end)
{
	for (uint64_t page = start & ~0xfffULL; page < end; page += 0x1000) {
		uint64_t par;

		__asm__ volatile ("at s1e1r, %1\n\tisb\n\tmrs %0, par_el1" : "=r" (par) : "r" (page) : "memory");
		if ((par & 1) == 0) {
			clean_dcache(page < start ? start : page, page + 0x1000 < end ? page + 0x1000 : end);
		}
	}
}
