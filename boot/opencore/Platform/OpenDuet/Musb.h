/* MediaTek's USB 2 controller, Mentor's MUSB, for Usb.h: no interrupts and no DMA, its FIFOs are read and written by the
 * processor. The registers are those of Mentor's MUSBMHDRC, as Linux's musb_regs.h names them. */

/* --- the registers ---------------------------------------------------------------------------------------------------- */
#define M_FADDR         0x00    /* 8 bits: the address the host gave */
#define M_POWER         0x01    /* 8 */
#define  POWER_SUSPENDM 0x02
#define  POWER_HSMODE   0x10
#define  POWER_HSENAB   0x20
#define  POWER_SOFTCONN 0x40
#define M_INTRTX        0x02    /* 16: what happened on each endpoint; written back to clear it (MediaTek's) */
#define M_INTRRX        0x04
#define M_INTRTXE       0x06
#define M_INTRRXE       0x08
#define M_INTRUSB       0x0a    /* 8 */
#define  INTR_RESET     0x04
#define M_INTRUSBE      0x0b
#define M_INDEX         0x0e    /* 8: whose registers are at 0x10 */
#define M_TESTMODE      0x0f
#define M_TXMAXP        0x10
#define M_CSR0          0x12    /* (endpoint 0's) */
#define M_TXCSR         0x12
#define M_RXMAXP        0x14
#define M_RXCSR         0x16
#define M_RXCOUNT       0x18    /* (endpoint 0's too) */
#define M_FIFO(ep)      (0x20u + 4u * (ep))
#define M_DEVCTL        0x60
#define M_TXFIFOSZ      0x62    /* 8: 8 << n bytes */
#define M_RXFIFOSZ      0x63
#define M_TXFIFOADD     0x64    /* 16: in units of 8 bytes */
#define M_RXFIFOADD     0x66
#define M_SWRST         0x74    /* 16, MediaTek's: bit 1 resets the controller, bit 0: a bus reset does not */
#define M_L1INTM        0xa4    /* 32, MediaTek's: which of the interrupts leave the controller */
#define M_HSDMA(ch)     (0x204u + 0x10u * (ch))

#define CSR0_RXPKTRDY   0x0001
#define CSR0_TXPKTRDY   0x0002
#define CSR0_SENTSTALL  0x0004
#define CSR0_DATAEND    0x0008
#define CSR0_SETUPEND   0x0010
#define CSR0_SENDSTALL  0x0020
#define CSR0_SVDRXPKTRDY 0x0040
#define CSR0_SVDSETUPEND 0x0080
#define CSR0_FLUSHFIFO  0x0100

#define TX_PKTRDY       0x0001
#define TX_FIFONOTEMPTY 0x0002
#define TX_FLUSHFIFO    0x0008
#define TX_SENDSTALL    0x0010
#define TX_SENTSTALL    0x0020
#define TX_CLRDATATOG   0x0040
#define TX_MODE         0x2000
#define RX_PKTRDY       0x0001
#define RX_FLUSHFIFO    0x0010
#define RX_SENDSTALL    0x0020
#define RX_SENTSTALL    0x0040
#define RX_CLRDATATOG   0x0080

#define EP0_MOST        64u
#define BULK_MOST       512u

static uint8_t m_rd8(uint32_t at) { return *(volatile uint8_t *)(uintptr_t)(usb_base + at); }
static uint16_t m_rd16(uint32_t at) { return *(volatile uint16_t *)(uintptr_t)(usb_base + at); }
static uint32_t m_rd32(uint32_t at) { return *(volatile uint32_t *)(uintptr_t)(usb_base + at); }
static void m_wr8(uint32_t at, uint8_t v) { *(volatile uint8_t *)(uintptr_t)(usb_base + at) = v; }
static void m_wr16(uint32_t at, uint16_t v) { *(volatile uint16_t *)(uintptr_t)(usb_base + at) = v; }
static void m_wr32(uint32_t at, uint32_t v) { *(volatile uint32_t *)(uintptr_t)(usb_base + at) = v; }

static void musb_fifo_read(unsigned ep, uint8_t *to, uint32_t n)
{
	for (; n >= 4; n -= 4, to += 4) {
		uint32_t word = m_rd32(M_FIFO(ep));
		memcpy(to, &word, 4);
	}
	while (n--) {
		*to++ = m_rd8(M_FIFO(ep));
	}
}

static void musb_fifo_write(unsigned ep, const uint8_t *from, uint32_t n)
{
	for (; n >= 4; n -= 4, from += 4) {
		uint32_t word;
		memcpy(&word, from, 4);
		m_wr32(M_FIFO(ep), word);
	}
	while (n--) {
		m_wr8(M_FIFO(ep), *from++);
	}
}

/* endpoint 0: what is being answered */
static const uint8_t *ep0_at;
static uint32_t ep0_left;
static int ep0_sending, ep0_zero;       /* ZERO: an empty packet ends it */
static int ep0_address;                 /* the address to take once the host has seen the answer; -1: none */

static int musb_high(void)
{
	return (m_rd8(M_POWER) & POWER_HSMODE) != 0;
}

/* endpoint 1 both ways, empty, its data toggles at the start */
static void musb_bulk_on(void)
{
	usb_packet = musb_high() ? BULK_MOST : 64;
	m_wr8(M_INDEX, 1);
	m_wr8(M_TXFIFOSZ, 6);                           /* (8 << 6: 512 bytes, behind endpoint 0's 64) */
	m_wr16(M_TXFIFOADD, EP0_MOST / 8);
	m_wr8(M_RXFIFOSZ, 6);
	m_wr16(M_RXFIFOADD, (EP0_MOST + BULK_MOST) / 8);
	m_wr16(M_TXMAXP, (uint16_t)usb_packet);
	m_wr16(M_TXCSR, TX_MODE | TX_CLRDATATOG | (m_rd16(M_TXCSR) & TX_PKTRDY ? TX_FLUSHFIFO : 0));
	m_wr16(M_TXCSR, TX_MODE);
	m_wr16(M_RXMAXP, (uint16_t)usb_packet);
	m_wr16(M_RXCSR, RX_CLRDATATOG | (m_rd16(M_RXCSR) & RX_PKTRDY ? RX_FLUSHFIFO | RX_PKTRDY : 0));
	m_wr16(M_RXCSR, 0);
	m_wr8(M_INDEX, 0);
}

static void musb_hold(uint8_t endpoint, int held)
{
	m_wr8(M_INDEX, 1);
	if (endpoint & 0x80) {
		uint16_t csr = m_rd16(M_TXCSR) & TX_PKTRDY;
		m_wr16(M_TXCSR, TX_MODE | csr | (held ? TX_SENDSTALL : TX_CLRDATATOG));
	} else {
		uint16_t csr = m_rd16(M_RXCSR) & RX_PKTRDY;
		m_wr16(M_RXCSR, csr | (held ? RX_SENDSTALL : RX_CLRDATATOG));
	}
	m_wr8(M_INDEX, 0);
}

static int musb_held(uint8_t endpoint)
{
	int held;

	m_wr8(M_INDEX, 1);
	held = endpoint & 0x80 ? (m_rd16(M_TXCSR) & TX_SENDSTALL) != 0 : (m_rd16(M_RXCSR) & RX_SENDSTALL) != 0;
	m_wr8(M_INDEX, 0);
	return held;
}

/* --- endpoint 0 --------------------------------------------------------------------------------------------------------- */
static void ep0_stall(void)
{
	m_wr16(M_CSR0, CSR0_SVDRXPKTRDY | CSR0_SENDSTALL);
	ep0_sending = 0;
}

static void ep0_done(void)
{
	m_wr16(M_CSR0, CSR0_SVDRXPKTRDY | CSR0_DATAEND);
}

/* the next packet of the answer; with the last one, that it is the last */
static void ep0_next(void)
{
	uint32_t n = ep0_left < EP0_MOST ? ep0_left : EP0_MOST;

	musb_fifo_write(0, ep0_at, n);
	ep0_at += n;
	ep0_left -= n;
	if (ep0_left == 0 && !(n == EP0_MOST && ep0_zero)) {
		ep0_sending = 0;
		m_wr16(M_CSR0, CSR0_TXPKTRDY | CSR0_DATAEND);
	} else {
		ep0_zero = ep0_zero && n == EP0_MOST;
		m_wr16(M_CSR0, CSR0_TXPKTRDY);
	}
}

static void ep0_answer(const uint8_t *data, uint32_t size, uint32_t asked)
{
	m_wr16(M_CSR0, CSR0_SVDRXPKTRDY);
	ep0_at = data;
	ep0_left = size < asked ? size : asked;
	ep0_zero = size < asked && size % EP0_MOST == 0;
	ep0_sending = 1;
	ep0_next();
}

static void ep0_take(uint8_t address)          /* (once the host has the answer: ep0_poll) */
{
	ep0_address = address;
}

static void ep0_poll(void)
{
	uint16_t events = m_rd16(M_INTRTX), csr;

	if (events) {
		m_wr16(M_INTRTX, events);
	}
	m_wr8(M_INDEX, 0);
	csr = m_rd16(M_CSR0);
	/* (the answer to SET_ADDRESS went out: from now on the host uses it) */
	if (ep0_address >= 0 && ((events & 1) || (csr & CSR0_RXPKTRDY))) {
		m_wr8(M_FADDR, (uint8_t)ep0_address);
		ep0_address = -1;
	}
	if (csr & CSR0_SENTSTALL) {
		m_wr16(M_CSR0, csr & ~(CSR0_SENTSTALL | CSR0_SENDSTALL | CSR0_RXPKTRDY | CSR0_TXPKTRDY));
		ep0_sending = 0;
		csr = m_rd16(M_CSR0);
	}
	if (csr & CSR0_SETUPEND) {                      /* (the host wanted no more of it) */
		m_wr16(M_CSR0, CSR0_SVDSETUPEND);
		ep0_sending = 0;
		csr = m_rd16(M_CSR0);
	}
	if (csr & CSR0_RXPKTRDY) {
		uint8_t setup[8];
		uint32_t n = m_rd16(M_RXCOUNT);

		if (n != 8) {                           /* (data from the host: nothing here asks for any) */
			m_wr16(M_CSR0, CSR0_SVDRXPKTRDY | CSR0_FLUSHFIFO);
			return;
		}
		musb_fifo_read(0, setup, 8);
		m_wr16(M_INTRTX, 1);                    /* (its own: the next one is the answer gone out) */
		ep0_sending = 0;
		usb_setup(setup);
	} else if (ep0_sending && !(csr & CSR0_TXPKTRDY)) {
		ep0_next();
	}
}

/* --- endpoint 1: the data ----------------------------------------------------------------------------------------------- */
static void bulk_poll(void)
{
	uint16_t events = m_rd16(M_INTRRX), csr;

	if (events) {
		m_wr16(M_INTRRX, events);
	}
	if (!usb_configured || (!usb_in.on && !usb_out.on)) {
		return;
	}
	m_wr8(M_INDEX, 1);
	if (usb_in.on) {
		csr = m_rd16(M_TXCSR);
		if (csr & TX_SENTSTALL) {
			m_wr16(M_TXCSR, (csr & ~TX_SENTSTALL) | TX_MODE);
		}
		if (!(csr & TX_PKTRDY)) {
			if (usb_in.last) {
				if (!(csr & TX_FIFONOTEMPTY)) {
					usb_in.on = 0;
				}
			} else {
				uint64_t left = usb_in.size - usb_in.done;
				uint32_t n = left < usb_packet ? (uint32_t)left : usb_packet;

				musb_fifo_write(1, usb_in.at + usb_in.done, n);
				m_wr16(M_TXCSR, TX_MODE | TX_PKTRDY);
				usb_in.done += n;
				usb_in.last = usb_in.done == usb_in.size;
			}
		}
	}
	if (usb_out.on) {
		csr = m_rd16(M_RXCSR);
		if (csr & RX_SENTSTALL) {
			m_wr16(M_RXCSR, (csr & ~RX_SENTSTALL) | RX_PKTRDY);
		}
		if (csr & RX_PKTRDY) {
			uint32_t n = m_rd16(M_RXCOUNT), over = 0;
			uint64_t room = usb_out.size - usb_out.done;

			if (n > room) {                 /* (more than was asked for: what there is room for) */
				over = n - (uint32_t)room;
			}
			musb_fifo_read(1, usb_out.at + usb_out.done, n - over);
			m_wr16(M_RXCSR, over ? RX_FLUSHFIFO | RX_PKTRDY : 0);
			usb_out.done += n - over;
			if (n < usb_packet || usb_out.done == usb_out.size) {
				usb_out.on = 0;
			}
		}
	}
	m_wr8(M_INDEX, 0);
}

/* --- the port ----------------------------------------------------------------------------------------------------------- */
static void musb_listen(void)
{
	m_wr32(M_L1INTM, 0);                            /* (nobody takes an interrupt here: the bits are read) */
	m_wr16(M_INTRTXE, 3);
	m_wr16(M_INTRRXE, 2);
	m_wr8(M_INTRUSBE, INTR_RESET);
}

static void musb_poll(void)
{
	uint8_t bus = m_rd8(M_INTRUSB);

	if (bus) {
		m_wr8(M_INTRUSB, bus);
	}
	if (bus & INTR_RESET) {
		m_wr8(M_INDEX, 0);
		m_wr8(M_FADDR, 0);
		m_wr8(M_TESTMODE, 0);
		musb_listen();
		ep0_sending = 0;
		ep0_address = -1;
		usb_bus_reset();
	}
	ep0_poll();
	bulk_poll();
}

static void musb_end(struct usb_way *way)
{
	(void)way;                                      /* (nothing of it is the controller's) */
}

static void musb_off(void)
{
	m_wr8(M_POWER, (uint8_t)(m_rd8(M_POWER) & ~POWER_SOFTCONN));
}

static efi_status musb_start(void)
{
	uint32_t answered;

	if (!duet_probe(usb_base, &answered)) {
		say("USB: the controller does not answer", usb_base);
		return EFI_DEVICE_ERROR;
	}
	/* off the bus, long enough for the computer to see it go: Android, or the bootloader, may still have been on it */
	m_wr8(M_POWER, (uint8_t)(m_rd8(M_POWER) & ~POWER_SOFTCONN));
	m_wr32(M_L1INTM, 0);
	for (unsigned ch = 0; ch < 8; ch++) {
		m_wr16(M_HSDMA(ch), 0);                 /* (its DMA: to nobody's memory any more) */
	}
	bs_stall(200000);
	m_wr16(M_SWRST, (uint16_t)(m_rd16(M_SWRST) | 3));
	bs_stall(1000);
	m_wr8(M_SWRST, (uint8_t)((m_rd8(M_SWRST) | 0x80) & ~0x40));      /* (as MediaTek's own driver leaves it) */
	m_wr8(M_INDEX, 0);
	m_wr8(M_FADDR, 0);
	m_wr16(M_CSR0, CSR0_FLUSHFIFO);
	m_wr16(M_INTRTX, m_rd16(M_INTRTX));
	m_wr16(M_INTRRX, m_rd16(M_INTRRX));
	m_wr8(M_INTRUSB, m_rd8(M_INTRUSB));
	musb_listen();
	ep0_sending = 0;
	ep0_address = -1;
	m_wr8(M_POWER, POWER_HSENAB | POWER_SOFTCONN);
	say("USB: on the bus. POWER, DEVCTL", (uint64_t)m_rd8(M_POWER) << 8 | m_rd8(M_DEVCTL));
	return EFI_SUCCESS;
}

static const struct usb_port musb_port = {
	musb_start, musb_off, musb_poll, musb_high, ep0_answer, ep0_done, ep0_stall, ep0_take, musb_bulk_on, musb_hold, musb_held,
	musb_end,
};
