/* A phone's USB port as a device, with no interrupts: whoever uses it asks again and again what happened (handle_event). It
 * offers the loader the same protocol U-Boot does (arch/arm64/boot/efi.h, usb_device_protocol); what is said over the port,
 * adb's or fastboot's, is the loader's.
 *
 * Here is what does not depend on the controller: the protocol and the host's questions. The controllers are in Musb.h
 * (MediaTek's) and Dwc3.h (Qualcomm's). Where the phone's is, and how its power, its clocks and its PHY are switched on, is in
 * neither: Darwin OpenCore puts those steps together from the phone's own device tree (Library/OcUsbLib.py) and packs them
 * with the payload ("usb-driver"). Nothing of the controller is touched before the loader asks for it, and no wait is without
 * an end: a port that does not work does not keep the UEFI from starting. */

/* --- what OpenCore packed ------------------------------------------------------------------------------------------ */
struct usb_recipe {
	char magic[4];                  /* "ODUS" */
	uint32_t version, kind, count;  /* 2; 1: a MUSB, 2: a DWC3; steps behind it */
	uint64_t base;                  /* the controller's registers */
	uint64_t iommu;                 /* those of the IOMMU its DMA goes through, or 0 */
	uint32_t stream, pad;           /* its number there */
};
struct usb_step {
	uint32_t what, mask;            /* 1: write VALUE, 2: make the bits of MASK those of VALUE, 3: wait VALUE microseconds, */
	uint64_t address;               /* 4: wait until the bits of MASK are VALUE */
	uint32_t value, pad;
};
#define USB_UNTIL_MOST  20000           /* microseconds a step waits for its bits */

/* --- the protocol: as the loader knows it ---------------------------------------------------------------------------- */
enum { USB_EVENT_NONE, USB_EVENT_STATE, USB_EVENT_TRANSFER };
enum { USB_TRANSFER_OK = 1, USB_TRANSFER_CANCELLED = 2 };
enum { USB_STATE_CONNECTED, USB_STATE_DISCONNECTED };

typedef union {
	uint32_t device_state;
	struct { uint32_t status; uint8_t endpoint_index; uint64_t bytes_completed; void *data_buffer; } transfer;
	uint64_t raw[8];
} usb_event_data;

typedef struct {
	const uint8_t *device;
	const uint8_t **configuration;
	const uint8_t *ss_device;
	const uint8_t **ss_configuration;
	const uint8_t *qualifier;
	const uint8_t *bos;             /* (or NULL) */
	uint8_t string_count;
	const uint8_t **strings;
} usb_descriptors;

typedef struct {
	uint64_t revision;
	void *start;
	efi_status (*send)(uint8_t endpoint, uint64_t size, void *buffer);
	efi_status (*handle_event)(uint32_t *event, uint64_t *size, usb_event_data *data);
	efi_status (*allocate_transfer_buffer)(uint64_t size, void **buffer);
	efi_status (*free_transfer_buffer)(void *buffer);
	efi_status (*stop)(void);
	efi_status (*abort_xfer)(uint8_t endpoint);
	efi_status (*set_endpoint_stall_state)(uint8_t endpoint, uint8_t state);
	efi_status (*start_ex)(usb_descriptors *set);
} usb_device_protocol;

/* --- the transfers, one at a time each way ---------------------------------------------------------------------------- */
struct usb_way {
	uint8_t *at;
	uint64_t size, done;
	int on, last;                   /* LAST (a MUSB's): all of it is with the controller, which has not sent it all yet */
	uint32_t flying;                /* (a DWC3's): what the controller was given of it */
	uint32_t failed;                /* why it ended without being whole; told by the next handle_event */
};
static struct usb_way usb_in, usb_out;
static int usb_configured, usb_told;    /* whether the host has chosen the configuration, and whether the loader knows */
static int usb_started;
static uint32_t usb_packet;             /* the bulk endpoints': 512, or 64 at full speed */
static usb_descriptors *usb_set;
static uint8_t usb_text[256];           /* an answer put together here */

/* what a controller does */
struct usb_port {
	efi_status (*start)(void);      /* its power, clocks and PHY are on: onto the bus */
	void (*off)(void);              /* off it, and nothing of it writes to memory any more */
	void (*poll)(void);             /* what happened: usb_bus_reset, usb_setup, the transfers */
	int (*high)(void);              /* high speed, or full */
	void (*answer)(const uint8_t *data, uint32_t size, uint32_t asked);
	void (*accept)(void);           /* done as asked, with nothing to answer */
	void (*refuse)(void);
	void (*address)(uint8_t address);       /* the host's SET_ADDRESS, before its accept */
	void (*bulk_on)(void);          /* endpoint 1 both ways, empty, its data toggles at the start */
	void (*hold)(uint8_t endpoint, int held);       /* held back (STALL), or let go with its toggle at the start */
	int (*held)(uint8_t endpoint);
	void (*end)(struct usb_way *way);       /* the controller is to forget the transfer */
};
static const struct usb_port *usb_port; /* NULL: there is no driver */
static uint64_t usb_base;
static const struct usb_recipe *usb_recipe;

static void usb_cancel(struct usb_way *way)
{
	if (way->on) {
		usb_port->end(way);
		way->on = 0;
		way->flying = 0;
		way->failed = USB_TRANSFER_CANCELLED;
	}
}

static void usb_cancel_all(void)
{
	usb_cancel(&usb_in);
	usb_cancel(&usb_out);
}

static void usb_bus_reset(void)
{
	usb_configured = 0;
	usb_cancel_all();
}

/* --- endpoint 0: the host's questions ----------------------------------------------------------------------------------- */
/* what Windows asks a device with no driver of its own for ("MSFT100"): it is WinUSB's, and adb and fastboot find it by the
 * name they look for. Without them Windows wants a driver installed by hand */
#define MSFT_ASK        0x42
static const uint8_t msft_string[18] = { 18, 3, 'M', 0, 'S', 0, 'F', 0, 'T', 0, '1', 0, '0', 0, '0', 0, MSFT_ASK, 0 };
static const uint8_t msft_compatible[40] = {
	40, 0, 0, 0, 0x00, 0x01, 4, 0, 1, 0, 0, 0, 0, 0, 0, 0,
	0, 1, 'W', 'I', 'N', 'U', 'S', 'B', 0, 0,
};

static uint32_t msft_properties(uint8_t *out)
{
	static const char name[] = "DeviceInterfaceGUID", value[] = "{F72FE0D4-CBCB-407d-8814-9ED673D0DD6B}";
	uint32_t n = 10 + 4 + 4 + 2 + 2 * sizeof(name) + 4 + 2 * sizeof(value), at = 0;

	memset(out, 0, n);
	out[0] = (uint8_t)n;
	out[5] = 1, out[6] = 5, out[8] = 1;             /* (version 1.00, the properties, one of them) */
	out[10] = (uint8_t)(n - 10);
	out[14] = 1;                                    /* (a string) */
	out[18] = 2 * sizeof(name);
	for (at = 0; at < sizeof(name); at++) {
		out[20 + 2 * at] = (uint8_t)name[at];
	}
	uint8_t *data = out + 20 + 2 * sizeof(name);
	data[0] = 2 * sizeof(value);
	for (at = 0; at < sizeof(value); at++) {
		data[4 + 2 * at] = (uint8_t)value[at];
	}
	return n;
}

/* the configuration as it is at this speed (HIGH), its bulk packets the size that goes with it, as a descriptor of TYPE */
static uint32_t usb_configuration(uint8_t *out, int high, uint8_t type)
{
	const uint8_t *from = usb_set->configuration[0];
	uint32_t total = (uint32_t)from[2] | (uint32_t)from[3] << 8;

	if (total > sizeof(usb_text)) {
		total = sizeof(usb_text);
	}
	memcpy(out, from, total);
	out[1] = type;
	for (uint32_t at = 0; at + 7 <= total && out[at] >= 2; at += out[at]) {
		if (out[at + 1] == 5 && (out[at + 3] & 3) == 2) {
			out[at + 4] = high ? 0x00 : 0x40;
			out[at + 5] = high ? 0x02 : 0x00;
		}
	}
	return total;
}

static void usb_descriptor(uint8_t type, uint8_t index, uint32_t asked)
{
	int high = usb_port->high();

	switch (type) {
	case 1:
		usb_port->answer(usb_set->device, usb_set->device[0], asked);
		return;
	case 2:
		usb_port->answer(usb_text, usb_configuration(usb_text, high, 2), asked);
		return;
	case 3:
		if (index == 0xee) {
			usb_port->answer(msft_string, sizeof(msft_string), asked);
			return;
		}
		if (index < usb_set->string_count) {
			usb_port->answer(usb_set->strings[index], usb_set->strings[index][0], asked);
			return;
		}
		break;
	case 6:
		if (usb_set->qualifier) {
			usb_port->answer(usb_set->qualifier, usb_set->qualifier[0], asked);
			return;
		}
		break;
	case 7:
		usb_port->answer(usb_text, usb_configuration(usb_text, !high, 7), asked);
		return;
	case 15:
		if (usb_set->bos) {
			usb_port->answer(usb_set->bos, (uint32_t)usb_set->bos[2] | (uint32_t)usb_set->bos[3] << 8, asked);
			return;
		}
		break;
	}
	usb_port->refuse();
}

static void usb_setup(const uint8_t *s)
{
	uint32_t value = (uint32_t)s[2] | (uint32_t)s[3] << 8, index = (uint32_t)s[4] | (uint32_t)s[5] << 8;
	uint32_t asked = (uint32_t)s[6] | (uint32_t)s[7] << 8;

	if ((s[0] & 0x60) == 0x40 && (s[0] & 0x80) && s[1] == MSFT_ASK) {
		if (index == 4) {
			usb_port->answer(msft_compatible, sizeof(msft_compatible), asked);
		} else if (index == 5) {
			usb_port->answer(usb_text, msft_properties(usb_text), asked);
		} else {
			usb_port->refuse();
		}
		return;
	}
	if ((s[0] & 0x60) != 0) {
		usb_port->refuse();
		return;
	}
	switch (s[1]) {
	case 0:                                         /* GET_STATUS */
		usb_text[0] = usb_text[1] = 0;
		if ((s[0] & 0x1f) == 2 && (index & 0x7f) == 1) {
			usb_text[0] = usb_port->held((uint8_t)index) != 0;
		}
		usb_port->answer(usb_text, 2, asked);
		return;
	case 1:                                         /* CLEAR_FEATURE, SET_FEATURE: an endpoint held back */
	case 3:
		if ((s[0] & 0x1f) == 2 && value == 0) {
			if ((index & 0x7f) == 1) {
				usb_port->hold((uint8_t)index, s[1] == 3);
			}
			usb_port->accept();
			return;
		}
		break;
	case 5:                                         /* SET_ADDRESS */
		usb_port->address((uint8_t)(value & 0x7f));
		usb_port->accept();
		return;
	case 6:                                         /* GET_DESCRIPTOR */
		usb_descriptor((uint8_t)(value >> 8), (uint8_t)value, asked);
		return;
	case 8:                                         /* GET_CONFIGURATION */
		usb_text[0] = usb_configured ? 1 : 0;
		usb_port->answer(usb_text, 1, asked);
		return;
	case 9:                                         /* SET_CONFIGURATION */
		if (value > 1) {
			break;
		}
		usb_cancel_all();
		if (value) {
			usb_port->bulk_on();
		}
		usb_configured = (int)value;
		usb_told = 0;                           /* (chosen again is a new start for what is said over it) */
		usb_port->accept();
		return;
	case 10:                                        /* GET_INTERFACE */
		usb_text[0] = 0;
		usb_port->answer(usb_text, 1, asked);
		return;
	case 11:                                        /* SET_INTERFACE: there is the one */
		if (value == 0 && index == 0) {
			usb_cancel_all();
			usb_port->bulk_on();
			usb_told = 0;
			usb_port->accept();
			return;
		}
		break;
	}
	usb_port->refuse();
}

#include "Musb.h"
#include "Dwc3.h"

/* --- the protocol's functions ------------------------------------------------------------------------------------------- */
static efi_status usb_handle_event(uint32_t *event, uint64_t *size, usb_event_data *data)
{
	if (event == NULL || size == NULL || data == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	*event = USB_EVENT_NONE;
	*size = 0;
	if (!usb_started) {
		return EFI_NOT_READY;
	}
	usb_port->poll();

	struct usb_way *done = !usb_in.on && usb_in.size ? &usb_in : !usb_out.on && usb_out.size ? &usb_out : NULL;
	if (usb_told != 1 + usb_configured) {
		/* (first, and the transfers it ended with it: whoever waits for one hears this instead) */
		usb_told = 1 + usb_configured;
		usb_cancel_all();
		usb_in.size = usb_out.size = usb_in.failed = usb_out.failed = 0;
		*event = USB_EVENT_STATE;
		*size = sizeof(data->device_state);
		data->device_state = usb_configured ? USB_STATE_CONNECTED : USB_STATE_DISCONNECTED;
		say(usb_configured ? "USB: a computer has chosen it, bytes a packet" : "USB: no computer", usb_configured ? usb_packet : 0);
	} else if (done) {
		*event = USB_EVENT_TRANSFER;
		*size = sizeof(data->transfer);
		data->transfer.status = done->failed ? done->failed : USB_TRANSFER_OK;
		data->transfer.endpoint_index = done == &usb_in ? 0x81 : 0x01;
		data->transfer.bytes_completed = done->done;
		data->transfer.data_buffer = done->at;
		done->size = 0;
		done->failed = 0;
	}
	return EFI_SUCCESS;
}

static efi_status usb_send(uint8_t endpoint, uint64_t size, void *buffer)
{
	struct usb_way *way = endpoint == 0x81 ? &usb_in : endpoint == 0x01 ? &usb_out : NULL;

	if (way == NULL || buffer == NULL || size == 0) {
		return EFI_INVALID_PARAMETER;
	}
	if (!usb_started || !usb_configured || usb_told != 2 || way->on || way->size) {
		return EFI_NOT_READY;
	}
	way->at = buffer;
	way->size = size;
	way->done = 0;
	way->last = 0;
	way->flying = 0;
	way->on = 1;
	return EFI_SUCCESS;
}

static efi_status usb_buffer(uint64_t size, void **buffer)
{
	return bs_allocate_pool(EfiBootServicesData, size, buffer);
}

static efi_status usb_abort(uint8_t endpoint)
{
	struct usb_way *way = endpoint == 0x81 ? &usb_in : endpoint == 0x01 ? &usb_out : NULL;

	if (way == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	usb_cancel(way);
	return EFI_SUCCESS;
}

static efi_status usb_stall_state(uint8_t endpoint, uint8_t state)
{
	if (!usb_started) {
		return EFI_NOT_READY;
	}
	if ((endpoint & 0x7f) == 1) {
		usb_port->hold(endpoint, state);
	}
	return EFI_SUCCESS;
}

static efi_status usb_off(void)
{
	if (usb_started) {
		usb_cancel_all();
		usb_port->off();
		usb_configured = 0;
		usb_in.size = usb_out.size = usb_in.failed = usb_out.failed = 0;
		usb_started = 0;
	}
	return EFI_SUCCESS;
}

/* the steps of the phone's tree: whether all of them went as they say */
static int usb_steps_run(void)
{
	const struct usb_step *s = (const struct usb_step *)(usb_recipe + 1);
	uint32_t answered;

	say("USB: its power, clocks and PHY, steps", usb_recipe->count);
	for (uint32_t i = 0; i < usb_recipe->count; i++, s++) {
		volatile uint32_t *r = (volatile uint32_t *)(uintptr_t)s->address;

		if (s->what == 3) {
			bs_stall(s->value);
			continue;
		}
		if (s->what != 1 && !duet_probe(s->address, &answered)) {
			say("USB: no answer from the register", s->address);
			return 0;
		}
		if (s->what == 4) {
			for (uint32_t waited = 0; (*r & s->mask) != s->value; waited += 10) {
				if (waited >= USB_UNTIL_MOST) {
					say("USB: stopped at the register", s->address);
					say("  it stays", *r);
					return 0;
				}
				bs_stall(10);
			}
			continue;
		}
		*r = s->what == 2 ? (answered & ~s->mask) | s->value : s->value;
		__asm__ volatile ("dsb sy" ::: "memory");
	}
	return 1;
}

static efi_status usb_start_ex(usb_descriptors *set)
{
	if (set == NULL || set->device == NULL || set->configuration == NULL || set->configuration[0] == NULL) {
		return EFI_INVALID_PARAMETER;
	}
	usb_off();
	usb_set = set;
	usb_configured = 0;
	usb_told = 1;                                   /* (no computer: known) */
	if (!usb_steps_run()) {
		return EFI_DEVICE_ERROR;
	}
	efi_status s = usb_port->start();
	usb_started = s == EFI_SUCCESS;
	return s;
}

static efi_status usb_start_old(void)
{
	return EFI_UNSUPPORTED;
}

static usb_device_protocol usb_device = {
	0x00010000, (void *)usb_start_old, usb_send, usb_handle_event, usb_buffer, bs_free_pool, usb_off, usb_abort,
	usb_stall_state, usb_start_ex,
};

static int usb_recipe_good(const uint8_t *entry, uint32_t size)
{
	const struct usb_recipe *r = (const struct usb_recipe *)entry;

	return entry != NULL && size >= sizeof(*r) && bytes_same(r->magic, "ODUS", 4) && r->version == 2 &&
	    (r->kind == 1 || r->kind == 2) && r->count <= 128 && size >= sizeof(*r) + r->count * sizeof(struct usb_step) &&
	    r->base != 0;
}

/* the payload's "usb-driver", looked at only: whether the loader is offered a port */
static void usb_find(const uint8_t *entry, uint32_t size)
{
	const struct usb_recipe *r = (const struct usb_recipe *)entry;

	if (entry == NULL) {
		say("USB: no driver for this phone in the image", 0);
		return;
	}
	if (!usb_recipe_good(entry, size)) {
		say("USB: the driver in the image is not one OpenDuet knows", size);
		return;
	}
	/* (kept: the payload it is in is written over by the one the loader is sent, and the port may be started again after) */
	static uint64_t kept[(sizeof(struct usb_recipe) + 128 * sizeof(struct usb_step)) / 8];
	memcpy(kept, r, sizeof(*r) + r->count * sizeof(struct usb_step));
	usb_recipe = (const struct usb_recipe *)kept;
	usb_base = r->base;
	usb_port = r->kind == 1 ? &musb_port : &dwc3_port;
	say(r->kind == 1 ? "USB: a MUSB controller at" : "USB: a DWC3 controller at", usb_base);
}
