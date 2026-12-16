/* Part of the loader (included by loader.c, not compiled alone): this unit's identity, from one seed. */
/*
 * This unit's identity: what the factory gives each phone and iBoot reads out of it -- the serial number,
 * the logic board's serial number, the chip's unique ID (ECID), the Wi-Fi and Bluetooth addresses, the
 * hash of the boot manifest. MobileGestalt builds the device's identifier (UDID) from them, and waits for
 * ever where one is missing.
 *
 * All of them come from one 64-bit seed, so that a phone keeps its identity from one boot to the next when
 * it is given the same seed (boot argument identity=<16 hex digits>; tools/identity.py makes one and keeps
 * it), and two phones given different seeds never share one. Without a seed the loader takes a random one,
 * and the phone is another device at every boot.
 *
 * Each value has the form a real one has:
 *   serial number   10 characters, digits and capital letters without I and O (the randomised serial
 *                   numbers Apple has given its devices since 2021)
 *   MLB serial      17 characters of the same alphabet
 *   ECID            a 52-bit number, never 0
 *   addresses       6 bytes, unicast and locally administered (bit 1 of the first byte set, bit 0 clear):
 *                   no maker's prefix is claimed
 *   manifest hash   48 bytes, the length of a SHA-384
 */
#define UNIT_SERIAL_LENGTH      10
#define UNIT_MLB_LENGTH         17

struct unit_identity {
	uint64_t seed;
	char serial[32];
	char mlb[32];
	uint64_t ecid;
	uint8_t wifi_address[6], bluetooth_address[6];
	uint8_t manifest_hash[48];
	char model_number[32], region[32];
	char name[64];                  /* the product's name, when one is given: else the identity's own */
};

/* SplitMix64: a 64-bit seed spread over as many well-mixed 64-bit values as are drawn */
static uint64_t
unit_next(uint64_t *state)
{
	uint64_t z = (*state += 0x9e3779b97f4a7c15ULL);

	z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
	z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
	return z ^ (z >> 31);
}

static void
unit_characters(uint64_t *state, char *out, unsigned count)
{
	static const char alphabet[] = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ";       /* 34: no I, no O */

	for (unsigned i = 0; i < count; i++) {
		out[i] = alphabet[unit_next(state) % (sizeof(alphabet) - 1)];
	}
	out[count] = '\0';
}

static void
unit_address(uint64_t *state, uint8_t address[6])
{
	uint64_t r = unit_next(state);

	for (unsigned i = 0; i < 6; i++) {
		address[i] = (uint8_t)(r >> (8 * i));
	}
	address[0] = (uint8_t)((address[0] & ~3u) | 2u);       /* unicast, locally administered */
}

static void
unit_from_seed(uint64_t seed, struct unit_identity *id)
{
	uint64_t state = seed;

	memset(id, 0, sizeof(*id));
	id->seed = seed;
	memcpy(id->model_number, "MQAC2", 6);
	memcpy(id->region, "LL/A", 5);
	unit_characters(&state, id->serial, UNIT_SERIAL_LENGTH);
	unit_characters(&state, id->mlb, UNIT_MLB_LENGTH);
	id->ecid = (unit_next(&state) & 0x000fffffffffffffULL) | 0x0001000000000000ULL;
	unit_address(&state, id->wifi_address);
	unit_address(&state, id->bluetooth_address);
	if (id->bluetooth_address[5] == id->wifi_address[5]) {
		id->bluetooth_address[5] ^= 1;          /* (never the Wi-Fi's) */
	}
	for (unsigned i = 0; i < sizeof(id->manifest_hash); i += 8) {
		uint64_t r = unit_next(&state);

		for (unsigned j = 0; j < 8; j++) {
			id->manifest_hash[i + j] = (uint8_t)(r >> (8 * j));
		}
	}
}

/* identity=<16 hex digits> among the boot arguments: the seed it gives, 1; none or not 16 hex digits, 0 */
static int
unit_seed_from_args(const char *args, uint64_t *seed)
{
	static const char key[] = "identity=";

	for (const char *c = args; *c; c++) {
		uint64_t value = 0;
		unsigned digits = 0, k = 0;

		while (key[k] != '\0' && c[k] == key[k]) {
			k++;
		}
		if ((c != args && c[-1] != ' ') || key[k] != '\0') {
			continue;
		}
		for (c += sizeof(key) - 1; *c && *c != ' '; c++, digits++) {
			unsigned d = *c >= '0' && *c <= '9' ? (unsigned)(*c - '0') : *c >= 'a' && *c <= 'f' ? (unsigned)(*c - 'a' + 10) :
			    *c >= 'A' && *c <= 'F' ? (unsigned)(*c - 'A' + 10) : 16u;

			if (d == 16) {
				return 0;
			}
			value = value << 4 | d;
		}
		if (digits != 16) {
			return 0;
		}
		*seed = value;
		return 1;
	}
	return 0;
}

/*
 * One's own values over the seed's (Darwin OpenCore: PlatformInfo > Generic, as SMBIOS on a PC), each a boot argument
 * of its own: unit_serial= unit_mlb= unit_ecid= unit_wifi= unit_bt= unit_model= unit_region= unit_name= (with _ for a
 * space). A value of the wrong form is left as the seed gave it.
 */

/* KEY's value among ARGS into OUT: its length, 0 when KEY is not there, -1 when it does not fit */
static int
unit_value(const char *args, const char *key, char *out, unsigned size)
{
	for (const char *c = args; *c; c++) {
		unsigned k = 0, n = 0;

		while (key[k] != '\0' && c[k] == key[k]) {
			k++;
		}
		if (key[k] != '\0' || (c != args && c[-1] != ' ')) {
			continue;
		}
		for (c += k; c[n] != '\0' && c[n] != ' '; n++) {
			if (n + 1 >= size) {
				return -1;
			}
			out[n] = c[n];
		}
		out[n] = '\0';
		return (int)n;
	}
	return 0;
}

static int
unit_hex(char c)
{
	return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
}

/* 12 hex digits, with or without colons between the bytes; one device's address (not a group's) */
static int
unit_mac(const char *text, uint8_t out[6])
{
	uint8_t address[6];

	for (unsigned i = 0; i < 6; i++) {
		int high, low;

		if (i != 0 && *text == ':') {
			text++;
		}
		if ((high = unit_hex(text[0])) < 0 || (low = unit_hex(text[1])) < 0) {
			return 0;
		}
		address[i] = (uint8_t)(high << 4 | low);
		text += 2;
	}
	if (*text != '\0' || (address[0] & 1) != 0) {
		return 0;
	}
	memcpy(out, address, 6);
	return 1;
}

/* a serial number: 8 or more digits and capital letters */
static int
unit_is_serial(const char *text)
{
	unsigned n = 0;

	for (; text[n] != '\0'; n++) {
		if (!((text[n] >= '0' && text[n] <= '9') || (text[n] >= 'A' && text[n] <= 'Z'))) {
			return 0;
		}
	}
	return n >= 8;
}

/* the values given among ARGS into ID; how many were not of their form and so left out */
static unsigned
unit_override(const char *args, struct unit_identity *id)
{
	char value[64];
	unsigned wrong = 0;
	int n;

	if ((n = unit_value(args, "unit_serial=", value, 18)) != 0) {
		if (n > 0 && unit_is_serial(value)) {
			memcpy(id->serial, value, (unsigned)n + 1);
		} else {
			wrong++;
		}
	}
	if ((n = unit_value(args, "unit_mlb=", value, 21)) != 0) {
		if (n > 0 && unit_is_serial(value)) {
			memcpy(id->mlb, value, (unsigned)n + 1);
		} else {
			wrong++;
		}
	}
	if ((n = unit_value(args, "unit_ecid=", value, 14)) != 0) {
		uint64_t ecid = 0;
		int digits = 0;

		while (digits < n && unit_hex(value[digits]) >= 0) {
			ecid = ecid << 4 | (unsigned)unit_hex(value[digits++]);
		}
		if (n > 0 && digits == n && ecid != 0) {
			id->ecid = ecid;
		} else {
			wrong++;
		}
	}
	if ((n = unit_value(args, "unit_wifi=", value, 18)) != 0) {
		wrong += n < 0 || !unit_mac(value, id->wifi_address);
	}
	if ((n = unit_value(args, "unit_bt=", value, 18)) != 0) {
		wrong += n < 0 || !unit_mac(value, id->bluetooth_address);
	}
	if ((n = unit_value(args, "unit_model=", value, 32)) != 0) {
		if (n > 0) {
			memcpy(id->model_number, value, (unsigned)n + 1);
		} else {
			wrong++;
		}
	}
	if ((n = unit_value(args, "unit_region=", value, 32)) != 0) {
		if (n > 0) {
			memcpy(id->region, value, (unsigned)n + 1);
		} else {
			wrong++;
		}
	}
	if ((n = unit_value(args, "unit_name=", value, 64)) != 0) {
		if (n > 0) {
			for (int i = 0; i <= n; i++) {
				id->name[i] = value[i] == '_' ? ' ' : value[i];
			}
		} else {
			wrong++;
		}
	}
	return wrong;
}
