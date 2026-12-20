/* Qualcomm's USB controller, Synopsys's DWC3, for Usb.h: at the speeds of USB 2 only (high, full), as its USB 3 PHY is not
 * started. The controller works from memory: it is given transfers (TRBs), and writes what happened (events) into a ring
 * that is read here again and again; no interrupt is taken. All it reads and writes is in dwc3_memory, below, never the
 * caller's: what it reads is cleaned out of the caches, what it wrote is read past them. Its DMA goes through the phone's
 * IOMMU, where its stream is made to pass as it is (dwc3_iommu_open).
 *
 * The registers are those of Synopsys's DWC_usb3, as Linux's dwc3/core.h and gadget.h name them; the first of them are
 * in OpenDuet.c (usb_stop needs them too). Endpoints count one way at a time: 0 is endpoint 0 from the host, 1 to it, 2 and 3
 * endpoint 1's. */
#define DWC3_GUCTL1     0xc11c
#define DWC3_GUSB2PHYCFG 0xc200
#define DWC3_GUSB3PIPECTL 0xc2c0
#define DWC3_GEVNTCOUNT 0xc40c
#define DWC3_DCFG       0xc700
#define DWC3_DEVTEN     0xc708
#define DWC3_DALEPENA   0xc720
#define DWC3_DEPCMDPAR2(ep) (0xc800u + 16u * (ep))
#define DWC3_DEPCMDPAR1(ep) (0xc804u + 16u * (ep))
#define DWC3_DEPCMDPAR0(ep) (0xc808u + 16u * (ep))
#define DWC3_DEPCMD(ep) (0xc80cu + 16u * (ep))

#define DCTL_RUN        (1u << 31)
#define DCTL_CSFTRST    (1u << 30)
#define DSTS_HALTED     (1u << 22)
#define GEVNTSIZ_QUIET  (1u << 31)      /* (no interrupt; the events are written all the same) */

enum { CMD_CONFIG = 1, CMD_RESOURCE, CMD_STALL = 4, CMD_UNSTALL, CMD_START, CMD_END = 8, CMD_NEW_CONFIG = 9 };
#define CMD_ACTIVE      (1u << 10)
#define CMD_FORCE       (1u << 11)
enum { TRB_NORMAL = 1, TRB_SETUP, TRB_STATUS2, TRB_STATUS3, TRB_DATA };
#define TRB_HWO         1u              /* the controller's, until it is done with it */
#define TRB_LST         2u
#define TRB_ISP         (1u << 10)
#define TRB_IOC         (1u << 11)

struct dwc3_trb { uint32_t low, high, size, control; };

#define DWC3_EVENTS     4096u
#define DWC3_CHUNK      16384u
static struct {
	uint32_t events[DWC3_EVENTS / 4];
	struct { struct dwc3_trb trb; uint8_t alone[256 - sizeof(struct dwc3_trb)]; } trb[4];   /* (a cache line is at most 256) */
	uint8_t setup[512], answer[512];
	uint8_t in[DWC3_CHUNK], out[DWC3_CHUNK];
} dwc3_memory __attribute__((aligned(4096)));

static uint32_t dwc3_event;             /* the next event's place */
static uint32_t dwc3_heard;             /* how many there were */
static uint64_t dwc3_began;             /* when it went onto the bus; 0: nobody is to be told any more */
static uint32_t dwc3_resource[4];       /* the transfer's number, as the controller gave it */
static int dwc3_busy[4], dwc3_stalled[4];
static int dwc3_full;                   /* at full speed */
static enum { EP0_SETUP, EP0_DATA, EP0_WAIT, EP0_STATUS } dwc3_phase;   /* WAIT: for the host to want the status */
static int dwc3_three, dwc3_zero;       /* the question had data; an empty packet ends it */

static uint32_t d_rd(uint32_t at) { return *(volatile uint32_t *)(uintptr_t)(usb_base + at); }
static void d_wr(uint32_t at, uint32_t v) { *(volatile uint32_t *)(uintptr_t)(usb_base + at) = v; }

/* whether the bits of MASK became VALUE within so many microseconds */
static int d_until(uint32_t at, uint32_t mask, uint32_t value, uint32_t us)
{
	for (uint32_t waited = 0; (d_rd(at) & mask) != value; waited += 5) {
		if (waited >= us) {
			return 0;
		}
		bs_stall(5);
	}
	return 1;
}

/* --- the IOMMU: an ARM SMMU (v2, MMU-500) ------------------------------------------------------------------------------- */
/* The phone's UEFI before this one, or its hypervisor, may have left the controller's stream translated by tables that are
 * gone, or refused. A stream that passes as it is is left alone. Any other is sent to a context bank whose translation is
 * off: Qualcomm's hypervisors make a refusal of a plain "bypass" (Linux, arm-smmu-qcom.c). What is changed is put back when
 * the port is stopped: a kernel sets the IOMMU up for itself. */
#define SMMU_CR0        0x0
#define SMMU_ID0        0x20
#define SMMU_ID1        0x24
#define SMMU_GFSR       0x48
#define SMMU_SMR(n)     (0x800u + 4u * (n))
#define SMMU_S2CR(n)    (0xc00u + 4u * (n))
#define SMMU_TYPE(v)    ((v) >> 16 & 3)         /* 0: translated by bank (v & 0xff), 1: passes, 2: refused */
#define SMMU_PASS_BANK  (1u << 16)              /* CBAR: stage 1, no stage 2 */

static struct { int changed; uint32_t n, smr, s2cr; } smmu_was;

static uint32_t s_rd(uint64_t at) { return *(volatile uint32_t *)(uintptr_t)(usb_recipe->iommu + at); }
static void s_wr(uint64_t at, uint32_t v)
{
	*(volatile uint32_t *)(uintptr_t)(usb_recipe->iommu + at) = v;
	__asm__ volatile ("dsb sy" ::: "memory");
}

static void dwc3_iommu_open(void)
{
	uint32_t cr0, stream = usb_recipe->stream;

	if (usb_recipe->iommu == 0 || smmu_was.changed) {
		return;
	}
	if (!duet_probe(usb_recipe->iommu + SMMU_CR0, &cr0)) {
		say("USB: its IOMMU does not answer", usb_recipe->iommu);
		return;
	}
	if (cr0 & 1) {
		say("USB: its IOMMU is off", cr0);
		return;
	}
	uint32_t id0 = s_rd(SMMU_ID0), id1 = s_rd(SMMU_ID1), streams = id0 & 0xff, banks = id1 & 0xff;
	uint32_t shift = id1 >> 31 ? 16 : 12, unused = streams, n;
	uint64_t pages = 2ULL << (id1 >> 28 & 7);
	uint32_t taken[8] = { 0 };

	for (n = 0; n < streams; n++) {
		uint32_t smr = s_rd(SMMU_SMR(n));
		if (!(smr >> 31)) {
			unused = unused == streams ? n : unused;
			continue;
		}
		uint32_t to = s_rd(SMMU_S2CR(n));
		if (SMMU_TYPE(to) == 0) {
			taken[(to & 0xff) / 32] |= 1u << (to & 31);
		}
	}
	for (n = 0; n < streams; n++) {
		uint32_t smr = s_rd(SMMU_SMR(n));
		if (smr >> 31 && ((smr ^ stream) & ~(smr >> 16) & 0x7fff) == 0) {
			break;
		}
	}
	if (n < streams) {
		uint32_t to = s_rd(SMMU_S2CR(n));
		if (SMMU_TYPE(to) == 1 || (SMMU_TYPE(to) == 0 && !(s_rd((pages + (to & 0xff)) << shift) & 1))) {
			say("USB: its stream passes the IOMMU, as it was left", to);
			return;
		}
	} else if (!(cr0 >> 10 & 1)) {
		say("USB: its stream is nobody's, and the IOMMU lets those pass", cr0);
		return;
	} else {
		n = unused;
	}
	uint32_t bank = banks;
	while (bank > 0 && taken[(bank - 1) / 32] >> ((bank - 1) & 31) & 1) {
		bank--;
	}
	if (n == streams || bank == 0) {
		say("USB: no room in its IOMMU", (uint64_t)streams << 32 | banks);
		return;
	}
	bank--;
	smmu_was.n = n;
	smmu_was.smr = s_rd(SMMU_SMR(n));
	smmu_was.s2cr = s_rd(SMMU_S2CR(n));
	smmu_was.changed = 1;
	s_wr((pages + bank) << shift, 0);                               /* (its SCTLR: translation off) */
	s_wr((1ULL << shift) + 4 * bank, SMMU_PASS_BANK);               /* (its CBAR) */
	s_wr(SMMU_S2CR(n), bank);
	if (!(smmu_was.smr >> 31)) {
		s_wr(SMMU_SMR(n), 1u << 31 | stream);
	}
	say("USB: its stream passes the IOMMU, by bank", bank);
	say("  as it now says", (uint64_t)s_rd(SMMU_SMR(n)) << 32 | s_rd(SMMU_S2CR(n)));
}

static void dwc3_iommu_back(void)
{
	if (smmu_was.changed) {
		if (smmu_was.smr >> 31) {
			s_wr(SMMU_S2CR(smmu_was.n), smmu_was.s2cr);
		} else {
			s_wr(SMMU_SMR(smmu_was.n), smmu_was.smr);
			s_wr(SMMU_S2CR(smmu_was.n), smmu_was.s2cr);
		}
		smmu_was.changed = 0;
	}
}

/* --- endpoints and their transfers -------------------------------------------------------------------------------------- */
static int dwc3_command(unsigned ep, uint32_t command, uint32_t p0, uint32_t p1)
{
	d_wr(DWC3_DEPCMDPAR0(ep), p0);
	d_wr(DWC3_DEPCMDPAR1(ep), p1);
	d_wr(DWC3_DEPCMDPAR2(ep), 0);
	__asm__ volatile ("dsb sy" ::: "memory");
	d_wr(DWC3_DEPCMD(ep), command | CMD_ACTIVE);
	if (!d_until(DWC3_DEPCMD(ep), CMD_ACTIVE, 0, 5000) || (d_rd(DWC3_DEPCMD(ep)) >> 12 & 0xf)) {
		say("USB: a command refused, endpoint and command", (uint64_t)ep << 32 | command);
		say("  it says", d_rd(DWC3_DEPCMD(ep)));
		return 0;
	}
	return 1;
}

static int dwc3_configure(unsigned ep, uint32_t type, uint32_t packet, int again)
{
	return dwc3_command(ep, CMD_CONFIG, type << 1 | packet << 3 | (ep & 1 ? ep >> 1 : 0) << 17 | (again ? 2u << 30 : 0),
	    1u << 8 | (ep < 2 ? 1u << 10 : 0) | ep << 25);          /* (tell: done; on endpoint 0 also: the host is waiting) */
}

static void dwc3_give(unsigned ep, uint32_t type, const void *at, uint32_t size)
{
	struct dwc3_trb *trb = &dwc3_memory.trb[ep].trb;

	trb->low = (uint32_t)(uintptr_t)at;
	trb->high = (uint32_t)((uint64_t)(uintptr_t)at >> 32);
	trb->size = size;
	__asm__ volatile ("dmb sy" ::: "memory");
	*(volatile uint32_t *)&trb->control = TRB_HWO | TRB_LST | TRB_IOC | (ep < 2 ? TRB_ISP : 0) | type << 4;
	cache_flush(trb, sizeof(*trb));
	if (size) {
		cache_flush(at, size);          /* (to be sent: into memory; to be written: no line of it left to be written over it) */
	}
	dwc3_busy[ep] = dwc3_command(ep, CMD_START, (uint32_t)((uint64_t)(uintptr_t)trb >> 32), (uint32_t)(uintptr_t)trb);
	dwc3_resource[ep] = d_rd(DWC3_DEPCMD(ep)) >> 16 & 0x7f;
}

/* whether the controller is done with what it was given */
static int dwc3_done(unsigned ep)
{
	struct dwc3_trb *trb = &dwc3_memory.trb[ep].trb;

	cache_flush(trb, sizeof(*trb));
	return !(*(volatile uint32_t *)&trb->control & TRB_HWO);
}

static void dwc3_take_back(unsigned ep)
{
	if (dwc3_busy[ep]) {
		dwc3_busy[ep] = 0;
		dwc3_command(ep, CMD_END | CMD_FORCE | dwc3_resource[ep] << 16, 0, 0);
		bs_stall(1000);
	}
}

/* --- endpoint 0 --------------------------------------------------------------------------------------------------------- */
static void dwc3_listen(void)
{
	dwc3_phase = EP0_SETUP;
	dwc3_give(0, TRB_SETUP, dwc3_memory.setup, 8);
}

static void dwc3_refuse(void)                   /* (the next question ends the stall by itself) */
{
	dwc3_command(0, CMD_STALL, 0, 0);
	dwc3_listen();
}

static void dwc3_accept(void)
{
	dwc3_phase = EP0_WAIT;
	dwc3_three = 0;
}

static void dwc3_answer(const uint8_t *data, uint32_t size, uint32_t asked)
{
	uint32_t n = size < asked ? size : asked;

	if (asked == 0) {
		dwc3_accept();
		return;
	}
	if (n > sizeof(dwc3_memory.answer)) {
		n = sizeof(dwc3_memory.answer);
	}
	memcpy(dwc3_memory.answer, data, n);
	dwc3_zero = n < asked && n % 64 == 0 && n != 0;
	dwc3_three = 1;
	dwc3_phase = EP0_DATA;
	dwc3_give(1, TRB_DATA, dwc3_memory.answer, n);
}

static void dwc3_address(uint8_t address)       /* (the controller itself waits for the answer to have gone) */
{
	d_wr(DWC3_DCFG, (d_rd(DWC3_DCFG) & ~(0x7fu << 3)) | (uint32_t)address << 3);
}

static void dwc3_ep0_done(unsigned ep)
{
	uint8_t setup[8];

	switch (dwc3_phase) {
	case EP0_SETUP:
		cache_flush(dwc3_memory.setup, 8);
		memcpy(setup, dwc3_memory.setup, 8);
		/* (data from the host: nothing here asks for any) */
		if (!(setup[0] & 0x80) && (setup[6] || setup[7])) {
			dwc3_refuse();
		} else {
			usb_setup(setup);
		}
		break;
	case EP0_DATA:
		if (dwc3_memory.trb[ep].trb.size >> 28 == 2) {  /* (the host has gone on to another question) */
			dwc3_refuse();
		} else if (dwc3_zero) {
			dwc3_zero = 0;
			dwc3_give(1, TRB_DATA, dwc3_memory.answer, 0);
		} else {
			dwc3_phase = EP0_WAIT;
		}
		break;
	case EP0_STATUS:
		dwc3_listen();
		break;
	case EP0_WAIT:
		break;
	}
}

/* the host waits for the status: only now may it be given */
static void dwc3_ep0_wanted(unsigned ep, uint32_t what)
{
	if ((what & 3) != 2) {
		return;
	}
	if (dwc3_phase == EP0_DATA) {                   /* (it wanted no more of the answer) */
		dwc3_take_back(1);
		dwc3_phase = EP0_WAIT;
	}
	if (dwc3_phase == EP0_WAIT) {
		dwc3_phase = EP0_STATUS;
		dwc3_give(ep, dwc3_three ? TRB_STATUS3 : TRB_STATUS2, dwc3_memory.setup, 0);
	}
}

/* --- endpoint 1: the data ----------------------------------------------------------------------------------------------- */
static void dwc3_bulk_on(void)
{
	dwc3_take_back(2);
	dwc3_take_back(3);
	dwc3_command(0, CMD_NEW_CONFIG | 2u << 16, 0, 0);
	for (unsigned ep = 2; ep < 4; ep++) {
		dwc3_configure(ep, 2, usb_packet, 0);
		dwc3_command(ep, CMD_RESOURCE, 1, 0);
		dwc3_stalled[ep] = 0;
	}
	d_wr(DWC3_DALEPENA, 0xf);
}

static void dwc3_hold(uint8_t endpoint, int held)
{
	unsigned ep = endpoint & 0x80 ? 3 : 2;

	if (!usb_configured) {
		return;
	}
	if (!held && dwc3_busy[ep] && !dwc3_done(ep)) {
		dwc3_take_back(ep);                     /* (given again by dwc3_bulk) */
		(ep == 3 ? &usb_in : &usb_out)->flying = 0;
	}
	dwc3_command(ep, held ? CMD_STALL : CMD_UNSTALL, 0, 0);
	dwc3_stalled[ep] = held != 0;
}

static int dwc3_held(uint8_t endpoint)
{
	return dwc3_stalled[endpoint & 0x80 ? 3 : 2];
}

static void dwc3_end(struct usb_way *way)
{
	dwc3_take_back(way == &usb_in ? 3 : 2);
}

static void dwc3_bulk_done(unsigned ep)
{
	struct usb_way *way = ep == 3 ? &usb_in : &usb_out;
	uint32_t left = dwc3_memory.trb[ep].trb.size & 0xffffff, n = way->flying > left ? way->flying - left : 0;
	uint64_t room = way->size - way->done;

	if (!way->on || !way->flying) {
		return;
	}
	if (ep == 2) {
		cache_flush(dwc3_memory.out, way->flying);
		memcpy(way->at + way->done, dwc3_memory.out, n < room ? n : room);
	}
	way->done += n < room ? n : room;
	if (way->done == way->size || (ep == 2 && left)) {       /* (whole, or a short packet ended it) */
		way->on = 0;
	}
	way->flying = 0;
}

static void dwc3_bulk(void)
{
	if (!usb_configured) {
		return;
	}
	if (usb_in.on && !usb_in.flying) {
		uint64_t left = usb_in.size - usb_in.done;

		usb_in.flying = left < DWC3_CHUNK ? (uint32_t)left : DWC3_CHUNK;
		memcpy(dwc3_memory.in, usb_in.at + usb_in.done, usb_in.flying);
		dwc3_give(3, TRB_NORMAL, dwc3_memory.in, usb_in.flying);
	}
	if (usb_out.on && !usb_out.flying) {
		/* (the controller takes whole packets only: never less than one, however little was asked for) */
		uint64_t left = (usb_out.size - usb_out.done + usb_packet - 1) / usb_packet * usb_packet;

		usb_out.flying = left < DWC3_CHUNK ? (uint32_t)left : DWC3_CHUNK;
		dwc3_give(2, TRB_NORMAL, dwc3_memory.out, usb_out.flying);
	}
}

/* --- the port ----------------------------------------------------------------------------------------------------------- */
static void dwc3_bus(uint32_t what)
{
	if (what == 0 || what == 1) {                   /* the cable out, or the host's reset */
		dwc3_address(0);
		dwc3_take_back(2);
		dwc3_take_back(3);
		for (unsigned ep = 2; ep < 4; ep++) {
			if (dwc3_stalled[ep]) {
				dwc3_command(ep, CMD_UNSTALL, 0, 0);
				dwc3_stalled[ep] = 0;
			}
		}
		d_wr(DWC3_DALEPENA, 3);
		if (dwc3_phase != EP0_SETUP) {
			dwc3_take_back(0);
			dwc3_take_back(1);
			dwc3_refuse();
		}
		usb_bus_reset();
	} else if (what == 2) {                         /* the speed is known */
		dwc3_full = (d_rd(DWC3_DSTS) & 7) != 0;
		usb_packet = dwc3_full ? 64 : 512;
		dwc3_configure(0, 0, 64, 1);
		dwc3_configure(1, 0, 64, 1);
	}
}

static void dwc3_poll(void)
{
	uint32_t bytes = d_rd(DWC3_GEVNTCOUNT) & 0xfffc, fault = 0;

	if (bytes > DWC3_EVENTS) {
		bytes = DWC3_EVENTS;
	}
	for (; bytes; bytes -= 4) {
		uint32_t *at = &dwc3_memory.events[dwc3_event];
		cache_flush(at, 4);
		uint32_t event = *(volatile uint32_t *)at;

		dwc3_heard++;
		dwc3_event = (dwc3_event + 1) % (DWC3_EVENTS / 4);
		d_wr(DWC3_GEVNTCOUNT, 4);
		if (event & 1) {
			if ((event & 0xfe) == 0) {
				dwc3_bus(event >> 8 & 0xf);
			}
			continue;
		}
		unsigned ep = event >> 1 & 0x1f, kind = event >> 6 & 0xf;

		if (ep > 3) {
			continue;
		}
		/* (one of a transfer taken back since: what was given after it is not done) */
		if (kind == 1 && dwc3_busy[ep] && dwc3_done(ep)) {
			dwc3_busy[ep] = 0;
			if (ep < 2) {
				dwc3_ep0_done(ep);
			} else {
				dwc3_bulk_done(ep);
			}
		} else if (kind == 3 && ep < 2) {
			dwc3_ep0_wanted(ep, event >> 12 & 0xf);
		}
	}
	dwc3_bulk();
	if (usb_configured) {
		dwc3_began = 0;
	} else if (dwc3_began && READ_SYSREG(CNTVCT_EL0) - dwc3_began > 10 * READ_SYSREG(CNTFRQ_EL0)) {
		/* (what one needs to know of a port that stays silent, or just has no cable) */
		dwc3_began = 0;
		say("USB: 10 s and no computer. DSTS", d_rd(DWC3_DSTS));
		say("  events", dwc3_heard);
		if (usb_recipe->iommu && !duet_probe(usb_recipe->iommu + SMMU_GFSR, &fault)) {
			fault = 0;
		}
		say("  IOMMU's faults", fault);
	}
}

static int dwc3_high(void)
{
	return !dwc3_full;
}

static void dwc3_off(void)
{
	for (unsigned ep = 0; ep < 4; ep++) {
		dwc3_take_back(ep);
	}
	d_wr(DWC3_DCTL, d_rd(DWC3_DCTL) & ~DCTL_RUN);
	/* (it halts only once its events are taken) */
	for (uint32_t waited = 0; !(d_rd(DWC3_DSTS) & DSTS_HALTED) && waited < 100000; waited += 10) {
		d_wr(DWC3_GEVNTCOUNT, d_rd(DWC3_GEVNTCOUNT) & 0xfffc);
		bs_stall(10);
	}
	say("USB: off the bus, halted", d_rd(DWC3_DSTS) >> 22 & 1);
	d_wr(DWC3_DEVTEN, 0);
	d_wr(DWC3_DALEPENA, 0);
	d_wr(DWC3_GEVNTSIZ, GEVNTSIZ_QUIET);
	d_wr(DWC3_GEVNTADRLO, 0);
	d_wr(DWC3_GEVNTADRHI, 0);
	dwc3_iommu_back();
}

static efi_status dwc3_start(void)
{
	uint32_t id, kind;

	if (!duet_probe(usb_base + DWC3_GSNPSID, &id)) {
		say("USB: the controller does not answer", usb_base);
		return EFI_DEVICE_ERROR;
	}
	kind = id >> 16;
	say("USB: the controller's id", id);
	if (kind != 0x5533 && kind != 0x3331 && kind != 0x3332) {
		say("  not a DWC3", 0);
		return EFI_DEVICE_ERROR;
	}
	bs_stall(200000);                               /* (off the bus, long enough for the computer to see it go) */
	/* On a cold boot (no fastboot before us), ABL never configured the controller: SUSPHY stays
	 * on and GUCTL1 bit 26 (USB 2 clock for USB 3) stays off, so DCTL_CSFTRST never clears
	 * (chenfeng boot_a 2026-12-20: stuck at 0x40f00000). Clear sleep and route the USB 2 clock
	 * before resetting, then restore them after (CSFTRST resets them). */
	d_wr(DWC3_GUSB3PIPECTL, d_rd(DWC3_GUSB3PIPECTL) & ~(1u << 17));
	d_wr(DWC3_GUSB2PHYCFG, d_rd(DWC3_GUSB2PHYCFG) & ~(1u << 6 | 1u << 8));
	d_wr(DWC3_GCTL, (d_rd(DWC3_GCTL) & ~(3u << 12 | 3u << 4)) | 2u << 12 | 1);
	if (kind == 0x3331 || (kind == 0x5533 && (id & 0xffff) >= 0x290a)) {
		d_wr(DWC3_GUCTL1, d_rd(DWC3_GUCTL1) | 1u << 26);
	}
	d_wr(DWC3_DCTL, (d_rd(DWC3_DCTL) & ~DCTL_RUN) | DCTL_CSFTRST);
	if (!d_until(DWC3_DCTL, DCTL_CSFTRST, 0, 500000)) {
		say("USB: the controller stays in its reset", d_rd(DWC3_DCTL));
		say("  GUSB2PHYCFG, GUCTL1", (uint64_t)d_rd(DWC3_GUSB2PHYCFG) << 32 | d_rd(DWC3_GUCTL1));
		return EFI_DEVICE_ERROR;
	}
	if (kind != 0x5533) {
		bs_stall(50000);                        /* (the newer ones' clocks need that long after it) */
	}
	/* (neither PHY sleeps by itself: with SUSPHY on, commands at high speed can go unanswered) */
	d_wr(DWC3_GUSB3PIPECTL, d_rd(DWC3_GUSB3PIPECTL) & ~(1u << 17));
	d_wr(DWC3_GUSB2PHYCFG, d_rd(DWC3_GUSB2PHYCFG) & ~(1u << 6 | 1u << 8));
	d_wr(DWC3_GCTL, (d_rd(DWC3_GCTL) & ~(3u << 12 | 3u << 4)) | 2u << 12 | 1);      /* (a device, its clocks never gated) */
	if (kind == 0x3331 || (kind == 0x5533 && (id & 0xffff) >= 0x290a)) {
		d_wr(DWC3_GUCTL1, d_rd(DWC3_GUCTL1) | 1u << 26);        /* (USB 2's clock also where USB 3's would be) */
	}
	dwc3_iommu_open();

	memset(dwc3_memory.events, 0, sizeof(dwc3_memory.events));
	cache_flush(&dwc3_memory, sizeof(dwc3_memory));
	uint64_t events = (uint64_t)(uintptr_t)dwc3_memory.events;
	d_wr(DWC3_GEVNTADRLO, (uint32_t)events);
	d_wr(DWC3_GEVNTADRHI, (uint32_t)(events >> 32));
	d_wr(DWC3_GEVNTSIZ, GEVNTSIZ_QUIET | DWC3_EVENTS);
	d_wr(DWC3_GEVNTCOUNT, d_rd(DWC3_GEVNTCOUNT) & 0xfffc);
	dwc3_event = 0;
	dwc3_zero = dwc3_three = dwc3_full = 0;
	usb_packet = 512;
	for (unsigned ep = 0; ep < 4; ep++) {
		dwc3_busy[ep] = dwc3_stalled[ep] = 0;
	}

	d_wr(DWC3_DCFG, d_rd(DWC3_DCFG) & ~(7u | 0x7fu << 3 | 1u << 22));       /* (high speed at most, no address, no LPM) */
	d_wr(DWC3_DCTL, d_rd(DWC3_DCTL) & ~(0xfu << 9 | 1u << 19 | 0xfu << 1 | 0xfu << 5));
	if (!dwc3_command(0, CMD_NEW_CONFIG, 0, 0) || !dwc3_configure(0, 0, 64, 0) || !dwc3_command(0, CMD_RESOURCE, 1, 0) ||
	    !dwc3_configure(1, 0, 64, 0) || !dwc3_command(1, CMD_RESOURCE, 1, 0)) {
		dwc3_off();
		return EFI_DEVICE_ERROR;
	}
	d_wr(DWC3_DALEPENA, 3);
	dwc3_listen();
	d_wr(DWC3_DEVTEN, 7);                           /* (the cable out, a reset, the speed) */
	d_wr(DWC3_DCTL, d_rd(DWC3_DCTL) | DCTL_RUN);
	if (!dwc3_busy[0] || !d_until(DWC3_DSTS, DSTS_HALTED, 0, 100000)) {
		say("USB: the controller does not run, DSTS", d_rd(DWC3_DSTS));
		dwc3_off();
		return EFI_DEVICE_ERROR;
	}
	dwc3_heard = 0;
	dwc3_began = READ_SYSREG(CNTVCT_EL0);
	say("USB: on the bus. DSTS", d_rd(DWC3_DSTS));
	return EFI_SUCCESS;
}

static const struct usb_port dwc3_port = {
	dwc3_start, dwc3_off, dwc3_poll, dwc3_high, dwc3_answer, dwc3_accept, dwc3_refuse, dwc3_address, dwc3_bulk_on, dwc3_hold,
	dwc3_held, dwc3_end,
};
