/* Part of the loader (included by loader.c, not compiled alone): the USB command channel: a small server of the fastboot protocol. */
/* ------------------------------------------------------------------------ */
/* USB command channel: a small fastboot-protocol server.                    */
/*                                                                          */
/* Host side (stock `fastboot` tool):                                        */
/*   fastboot stage payload.bin    download a new "XNUP" payload            */
/*   fastboot oem run [N]          run its kernel (optionally stop at N)    */
/*   fastboot getvar result        blocks until the kernel is back          */
/*   fastboot get_staged log.txt   fetch loader + kernel log                */
/*   fastboot oem hang             stop petting the watchdog (test)         */
/*   fastboot reboot               cold reset                               */

#define USB_EP_OUT   0x01
#define USB_EP_IN    0x81
#define USB_CHUNK    (1024 * 1024)

static usb_device_protocol *USB;
static int download_to_ramdisk;     /* set by "oem ramdisk" for the one download that follows */
static int download_ramdisk_append; /* ... "oem ramdisk append": after what is there (an image over 4 GB, in pieces) */
static uint8_t *usb_rx_buf, *usb_tx_buf;
static int usb_connected;
static int adb_waits;               /* the screen says that adb waits for a computer (adb.c) */
static void adb_still_waits(void);
static int usb_is_adb;              /* the port speaks adb, not fastboot (adb.c) */
static void adb_poll(int64_t n);
static void adb_offline(void);

static const uint8_t usb_dev_desc[18] = { 18, 1, 0x10, 0x02, 0, 0, 0, 64, 0xd1, 0x18, 0x0d, 0xd0, 0x00, 0x01, 1, 2, 3, 1 };
static const uint8_t usb_ss_dev_desc[18] = { 18, 1, 0x00, 0x03, 0, 0, 0, 9, 0xd1, 0x18, 0x0d, 0xd0, 0x00, 0x01, 1, 2, 3, 1 };
static const uint8_t usb_cfg_desc[32] = {
	9, 2, 32, 0, 1, 1, 0, 0x80, 0x50,
	9, 4, 0, 0, 2, 0xff, 0x42, 0x03, 4,   /* fastboot interface */
	7, 5, USB_EP_IN, 2, 0x00, 0x02, 0,
	7, 5, USB_EP_OUT, 2, 0x00, 0x02, 0,
};
static const uint8_t usb_ss_cfg_desc[44] = {
	9, 2, 44, 0, 1, 1, 0, 0x80, 0x10,
	9, 4, 0, 0, 2, 0xff, 0x42, 0x03, 4,
	7, 5, USB_EP_IN, 2, 0x00, 0x04, 0,   6, 0x30, 4, 0, 0, 0,
	7, 5, USB_EP_OUT, 2, 0x00, 0x04, 0,  6, 0x30, 4, 0, 0, 0,
};
static const uint8_t usb_qualifier[10] = { 10, 6, 0x00, 0x02, 0xff, 0xff, 0xff, 64, 1, 0 };
static const uint8_t usb_bos[42] = {
	5, 0x0f, 42, 0, 3,
	7, 0x10, 0x02, 0x06, 0, 0, 0,
	10, 0x10, 0x03, 0x00, 0x0e, 0x00, 0x01, 0x07, 0x65, 0x00,
	20, 0x10, 0x0a, 0x00, 0x01, 0, 0, 0, 0x00, 0x11, 0, 0, 0x30, 0x40, 0x0a, 0x00, 0xb0, 0x40, 0x0a, 0x00,
};
static const uint8_t usb_str0[4] = { 4, 3, 0x09, 0x04 };
static const uint8_t usb_str_mfr[8] = { 8, 3, 'X', 0, 'N', 0, 'U', 0 };
static const uint8_t usb_str_prod[20] = { 20, 3, 'x', 0, 'n', 0, 'u', 0, 'l', 0, 'o', 0, 'a', 0, 'd', 0, 'e', 0, 'r', 0 };
static const uint8_t usb_str_serial[20] = { 20, 3, 'x', 0, 'n', 0, 'u', 0, 'l', 0, 'o', 0, 'a', 0, 'd', 0, 'e', 0, 'r', 0 };
static const uint8_t usb_str_iface[18] = { 18, 3, 'f', 0, 'a', 0, 's', 0, 't', 0, 'b', 0, 'o', 0, 'o', 0, 't', 0 };

/* the same port as adb's (adb.c): the numbers Android's recoveries have, which a computer's adb and its drivers know */
static const uint8_t adb_dev_desc[18] = { 18, 1, 0x00, 0x02, 0, 0, 0, 64, 0xd1, 0x18, 0x01, 0xd0, 0x00, 0x01, 1, 2, 3, 1 };
static const uint8_t adb_cfg_desc[32] = {
	9, 2, 32, 0, 1, 1, 0, 0x80, 0xfa,
	9, 4, 0, 0, 2, 0xff, 0x42, 0x01, 4,   /* adb interface */
	7, 5, USB_EP_IN, 2, 0x00, 0x02, 0,
	7, 5, USB_EP_OUT, 2, 0x00, 0x02, 0,
};
static const uint8_t adb_str_mfr[14] = { 14, 3, 'D', 0, 'a', 0, 'r', 0, 'w', 0, 'i', 0, 'n', 0 };
static const uint8_t adb_str_prod[10] = { 10, 3, 'U', 0, 'E', 0, 'F', 0, 'I', 0 };
static const uint8_t adb_str_serial[22] = { 22, 3, 'U', 0, 'E', 0, 'F', 0, 'I', 0, '0', 0, '0', 0, '0', 0, '0', 0, '0', 0, '1', 0 };
static const uint8_t adb_str_iface[8] = { 8, 3, 'a', 0, 'd', 0, 'b', 0 };

static void EFIAPI
usb_dummy_notify(void *event, void *ctx)
{
}

/* the port on, as fastboot's or (ADB) as adb's */
static int
usb_start(int adb)
{
	static const efi_guid usb_guid = DARWIN_USB_DEVICE_GUID;
	static const efi_guid qcom_usb_guid = QCOM_USB_DEVICE_GUID;
	static const efi_guid init_guid = QCOM_USB_INIT_EVENT_GUID;
	static const void *cfg = usb_cfg_desc, *ss_cfg = usb_ss_cfg_desc;
	static const void *strings[5] = { usb_str0, usb_str_mfr, usb_str_prod, usb_str_serial, usb_str_iface };
	static const void *adb_cfg = adb_cfg_desc;
	static const void *adb_strings[5] = { usb_str0, adb_str_mfr, adb_str_prod, adb_str_serial, adb_str_iface };
	static usb_device_descriptor_set set;
	void *event;

	if (EFI_ERROR(BS->locate_protocol(&usb_guid, NULL, (void **)&USB))) {
		/* Stock Qualcomm UEFI uses its private protocol and event to enable device mode. */
		if (!EFI_ERROR(BS->create_event_ex(0x200 /* EVT_NOTIFY_SIGNAL */, 8 /* TPL_CALLBACK */, usb_dummy_notify, NULL,
		    &init_guid, &event))) {
			BS->signal_event(event);
			BS->close_event(event);
		}
		if (EFI_ERROR(BS->locate_protocol(&qcom_usb_guid, NULL, (void **)&USB))) {
			note("usb: Darwin and vendor device protocols not found\n");
			return 0;
		}
	}
	set.device_descriptor = usb_dev_desc;
	set.descriptors = &cfg;
	set.ss_device_descriptor = usb_ss_dev_desc;
	set.ss_descriptors = &ss_cfg;
	set.device_qualifier = usb_qualifier;
	set.bos = usb_bos;
	set.string_count = 5;
	set.strings = strings;
	if (adb) {                      /* (USB 2 only: nothing to say of SuperSpeed) */
		set.device_descriptor = adb_dev_desc;
		set.descriptors = &adb_cfg;
		set.bos = NULL;
		set.strings = adb_strings;
	}
	efi_status s = USB->start_ex(&set);
	if (EFI_ERROR(s)) {
		print("usb: start failed %x\n", s);
		return 0;
	}
	if (usb_rx_buf == NULL && (EFI_ERROR(USB->allocate_transfer_buffer(USB_CHUNK, (void **)&usb_rx_buf)) ||
	    EFI_ERROR(USB->allocate_transfer_buffer(USB_CHUNK, (void **)&usb_tx_buf)))) {
		print("usb: no transfer buffers\n");
		return 0;
	}
	print("usb: started\n");
	return 1;
}

/*
 * A transfer that finished while the other endpoint was being waited for. handle_event() tells of
 * each completion once and clears it, so a wait that only looks for its own endpoint throws the
 * other's away: chenfeng dual 2026-12-20, the host's OKAY to a log chunk completed while the next
 * chunk's IN transfer was waited for, adb_write() then waited for an OKAY that had already come,
 * and the picker froze inside usb_poll_command() past its countdown. Kept here, one a way, for
 * whoever waits for that endpoint next (the bytes are already in the buffer it was queued with).
 */
static int usb_rx_queued;       /* a receive is with the controller: usb_poll_command()'s, or a timed-out usb_rx_until()'s */

static struct {
	int done;
	uint32_t status;
	uint64_t bytes;
} usb_pending[2];               /* [0] OUT, [1] IN */

static unsigned
usb_way_of(uint8_t endpoint)
{
	return endpoint == USB_EP_IN ? 1 : 0;
}

static void
usb_stash(const usb_device_event_data *data)
{
	unsigned way = usb_way_of((uint8_t)data->transfer.endpoint_index);

	usb_pending[way].done = 1;
	usb_pending[way].status = data->transfer.status;
	usb_pending[way].bytes = data->transfer.bytes_completed;
}

/* one event for usb_poll_command(): a stashed OUT completion first; an IN one is stashed, not told */
static void
usb_poll_event(uint32_t *msg, uint64_t *size, usb_device_event_data *data)
{
	*msg = UsbDeviceEventNoEvent;
	*size = 0;
	if (usb_pending[0].done) {
		usb_pending[0].done = 0;
		*msg = UsbDeviceEventTransferNotification;
		*size = sizeof(data->transfer);
		data->transfer.status = usb_pending[0].status;
		data->transfer.endpoint_index = USB_EP_OUT;
		data->transfer.bytes_completed = usb_pending[0].bytes;
		data->transfer.data_buffer = usb_rx_buf;
		return;
	}
	USB->handle_event(msg, size, data);
	if (*msg == UsbDeviceEventDeviceStateChange) {
		usb_pending[0].done = usb_pending[1].done = 0;
		usb_rx_queued = 0;
	} else if (*msg == UsbDeviceEventTransferNotification && data->transfer.endpoint_index == USB_EP_IN) {
		usb_stash(data);
		*msg = UsbDeviceEventNoEvent;
		*size = 0;
	}
}

/*
 * Pump controller events until a transfer on `endpoint` finishes.
 * Returns the byte count, or -1 if the transfer was cancelled, the cable
 * state changed, or UNTIL (a counter reading, 0 for no limit) passed.
 * Keeps the watchdog fed while idle.
 */
static int64_t
usb_wait_until(uint8_t endpoint, uint64_t until)
{
	/* static: a long transfer is many short waits, and the watchdog must be fed across them */
	static uint64_t last_pet;
	uint64_t freq = READ_SYSREG(CNTFRQ_EL0), began = READ_SYSREG(CNTVCT_EL0);
	unsigned way = usb_way_of(endpoint);

	if (usb_pending[way].done) {
		usb_pending[way].done = 0;
		return usb_pending[way].status == UsbDeviceTransferStatusCompleteOK ? (int64_t)usb_pending[way].bytes : -1;
	}
	for (;;) {
		uint32_t msg = UsbDeviceEventNoEvent;
		uint64_t size = 0;
		usb_device_event_data data;

		if (running_live != NULL) {
			watch_stage(WATCH_USB_WAIT, endpoint);
		}
		USB->handle_event(&msg, &size, &data);
		if (adb_waits) {
			adb_still_waits();
		}
		if (msg == UsbDeviceEventDeviceStateChange) {
			usb_connected = (data.device_state == UsbDeviceStateConnected);
			usb_pending[0].done = usb_pending[1].done = 0;
			usb_rx_queued = 0;
			return -1;
		}
		/* with a kernel running, a host that went away must not keep this core from watching it */
		if (running_live != NULL && READ_SYSREG(CNTVCT_EL0) - began > 3 * freq) {
			return -1;
		}
		if (msg == UsbDeviceEventTransferNotification) {
			if (data.transfer.endpoint_index == endpoint) {
				return data.transfer.status == UsbDeviceTransferStatusCompleteOK ?
				    (int64_t)data.transfer.bytes_completed : -1;
			}
			usb_stash(&data);       /* the other way finished meanwhile: kept, not thrown away */
		}
		if (until != 0 && READ_SYSREG(CNTVCT_EL0) >= until) {
			return -1;
		}
		if (READ_SYSREG(CNTVCT_EL0) - last_pet > freq) {
			last_pet = READ_SYSREG(CNTVCT_EL0);
			if (running_live != NULL) {
				watch_stage(WATCH_USB_WDT, 0);
			}
			wdt_pet();
		}
	}
}

static int64_t
usb_wait(uint8_t endpoint)
{
	return usb_wait_until(endpoint, 0);
}

static int64_t
usb_rx_until(uint8_t *buf, uint64_t len, uint64_t until)
{
	int64_t n;

	if (usb_pending[0].done) {
		usb_rx_queued = 0;
		return usb_wait_until(USB_EP_OUT, until);       /* already here, in the buffer it was queued with */
	}
	if (!usb_rx_queued) {
		if (EFI_ERROR(USB->send(USB_EP_OUT, len, buf))) {
			return -1;
		}
		usb_rx_queued = 1;
	}
	n = usb_wait_until(USB_EP_OUT, until);
	if (n >= 0 || !usb_connected) {
		usb_rx_queued = 0;      /* done, or the cable went and the controller cancelled it */
	}
	/* a timeout leaves it queued: the next call waits on the same receive, not a second one.
	 * If a body read (buf != usb_rx_buf) timed out, abort it and drain the CANCELLED event so
	 * the next header read never lands at a stale offset in usb_rx_buf and desyncs adb. */
	if (n < 0 && usb_rx_queued && buf != usb_rx_buf) {
		USB->abort_xfer(USB_EP_OUT);
		for (int tries = 0; tries < 4; tries++) {
			uint32_t msg = UsbDeviceEventNoEvent;
			uint64_t size = 0;
			usb_device_event_data data;

			USB->handle_event(&msg, &size, &data);
			if (msg == UsbDeviceEventNoEvent) {
				break;
			}
			if (msg == UsbDeviceEventDeviceStateChange) {
				usb_connected = (data.device_state == UsbDeviceStateConnected);
				usb_pending[0].done = usb_pending[1].done = 0;
				break;
			}
			if (msg == UsbDeviceEventTransferNotification) {
				if (data.transfer.endpoint_index == USB_EP_OUT) {
					break;
				}
				usb_stash(&data);
			}
		}
		usb_pending[0].done = 0;
		usb_rx_queued = 0;
	}
	return n;
}

static int64_t
usb_rx(uint8_t *buf, uint64_t len)
{
	return usb_rx_until(buf, len, 0);
}

static int64_t
usb_tx(const uint8_t *data, uint64_t len)
{
	if (data != usb_tx_buf) {
		memcpy(usb_tx_buf, data, len);
	}
	usb_pending[1].done = 0;        /* a completion stashed from before is not this transfer's */
	if (EFI_ERROR(USB->send(USB_EP_IN, len, usb_tx_buf))) {
		return -1;
	}
	return usb_wait(USB_EP_IN);
}

static void
fb_reply(const char *code, const char *text)
{
	uint32_t n = 0;
	for (; *code; code++) {
		usb_tx_buf[n++] = (uint8_t)*code;
	}
	for (; *text && n < 63; text++) {
		usb_tx_buf[n++] = (uint8_t)*text;
	}
	usb_tx(usb_tx_buf, n);
}

static void
fb_reply_data(uint64_t len)
{
	char msg[13] = "DATA00000000";
	for (int i = 0; i < 8; i++) {
		msg[4 + i] = "0123456789abcdef"[(len >> (28 - 4 * i)) & 0xf];
	}
	usb_tx((const uint8_t *)msg, 12);
}

static int
starts_with(const char *s, const char *prefix)
{
	while (*prefix) {
		if (*s++ != *prefix++) {
			return 0;
		}
	}
	return 1;
}

/*
 * One command from the host. While a kernel runs on another core (running_live) only what does
 * not disturb it: questions, the screen, the log so far, and "oem stop".
 */
