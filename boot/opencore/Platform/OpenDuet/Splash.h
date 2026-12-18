/* The screen of OpenDuet, and of the loader's picker (arch/arm64/boot/src/picker.c): the word in the middle, what it is
 * under it, and, while it starts, a thin line at the bottom that fills; on black. The letters are distance fields (Banner.h,
 * Font.h), smooth at any size. Whole aligned words are written only: OpenDuet draws with the MMU off. */
#include "Banner.h"
#include "Font.h"

struct splash {
	uint64_t base;                  /* the framebuffer, 32 bits a pixel */
	uint32_t width, height, stride; /* pixels, pixels, pixels a line */
};

#define SPLASH_OPAQUE   0xff000000u     /* (MediaTek's screen mixes with what is behind it by the top byte; others leave it) */
#define SPLASH_WHITE    0xf5f5f7
#define SPLASH_GREY     0x98989d
#define SPLASH_TRACK    0x2c2c2e        /* the line, where it has not come to yet */
#define SPLASH_FAULT    0xff453a        /* the line, where it stopped */

static void splash_fill(const struct splash *s, uint32_t x0, uint32_t y0, uint32_t w, uint32_t h, uint32_t rgb)
{
	for (uint32_t y = y0; y < y0 + h && y < s->height; y++) {
		volatile uint32_t *line = (volatile uint32_t *)(uintptr_t)(s->base + (uint64_t)y * s->stride * 4);
		for (uint32_t x = x0; x < x0 + w && x < s->width; x++) {
			line[x] = SPLASH_OPAQUE | rgb;
		}
	}
}

static uint32_t splash_short(const struct splash *s)
{
	return s->width < s->height ? s->width : s->height;
}

/* the square root of N, below 65536 */
static uint32_t splash_root(uint32_t n)
{
	uint32_t root = 0;

	for (uint32_t bit = 128; bit; bit >>= 1) {
		if ((root + bit) * (root + bit) <= n) {
			root += bit;
		}
	}
	return root;
}

/* A to B, PART of 256 of the way as light is mixed, not as its numbers are: a pixel holds about the root of its light. An
 * edge mixed by the numbers is too dark on black, and thin letters look thinner and rough. */
static uint32_t splash_mix(uint32_t a, uint32_t b, uint32_t part)
{
	uint32_t out = 0;

	for (unsigned shift = 0; shift < 24; shift += 8) {
		uint32_t x = (a >> shift) & 255, y = (b >> shift) & 255;

		out |= splash_root((x * x * (256 - part) + y * y * part) >> 8) << shift;
	}
	return out;
}

/* A distance field of W x H cells on the screen, RGB: SCALE pixels a cell (16.16), its corner at X, Y (24.8 pixels). It goes
 * over what is there: drawn twice in one place its edges grow, so clear it first. */
static void splash_field(const struct splash *s, const unsigned char *data, uint32_t w, uint32_t h, uint32_t cell_step,
    int64_t x, int64_t y, uint32_t scale, uint32_t rgb)
{
	int64_t wide = ((int64_t)w * scale) >> 8, high = ((int64_t)h * scale) >> 8;    /* 24.8 */
	int64_t step = (1LL << 40) / scale;                                          /* cells a pixel, 40.24 */

	for (int64_t py = y >> 8; py <= (y + high) >> 8; py++) {
		/* (the middle of the pixel, in cells, from the middle of the first cell) */
		int64_t v = ((py * 256 + 128 - y) * step >> 8) - (1 << 23), row = v >> 24;
		uint32_t fy = (uint32_t)(v >> 16) & 255;

		if (py < 0 || py >= s->height || row < 0 || row + 1 >= h) {
			continue;
		}
		volatile uint32_t *line = (volatile uint32_t *)(uintptr_t)(s->base + (uint64_t)py * s->stride * 4);
		const unsigned char *up = data + row * w, *low = up + w;
		for (int64_t px = x >> 8; px <= (x + wide) >> 8; px++) {
			int64_t u = ((px * 256 + 128 - x) * step >> 8) - (1 << 23), col = u >> 24;
			uint32_t fx = (uint32_t)(u >> 16) & 255;

			if (px < 0 || px >= s->width || col < 0 || col + 1 >= w) {
				continue;
			}
			int32_t at = (int32_t)((up[col] * (256 - fx) + up[col + 1] * fx) * (256 - fy) +
			    (low[col] * (256 - fx) + low[col + 1] * fx) * fy) - (128 << 16);
			int64_t lit = 128 + ((int64_t)at * scale / cell_step >> 24);
			if (lit <= 0) {
				continue;
			}
			line[px] = SPLASH_OPAQUE | (lit >= 256 ? rgb : splash_mix(line[px], rgb, (uint32_t)lit));
		}
	}
}

/* the pixels a cell (16.16) of a picture CELLS wide, when what is in it is to be WIDTH pixels wide */
static uint32_t splash_scale(uint32_t width, uint32_t cells)
{
	return (uint32_t)(((uint64_t)width << 16) / (cells - 2 * BANNER_EDGE));
}

/* how high a word WIDTH pixels wide is */
static uint32_t splash_word_height(uint32_t width)
{
	return (uint32_t)(((uint64_t)splash_scale(width, BANNER_WIDTH) * (BANNER_HEIGHT - 2 * BANNER_EDGE)) >> 16);
}

static inline uint32_t splash_kind_height(uint32_t width)
{
	return (uint32_t)(((uint64_t)splash_scale(width, KIND_WIDTH) * (KIND_HEIGHT - 2 * BANNER_EDGE)) >> 16);
}

/* the word, WIDTH pixels wide, its first letter's edge at X0, its top at Y0; and what it is */
static void splash_word(const struct splash *s, uint32_t x0, uint32_t y0, uint32_t width)
{
	uint32_t scale = splash_scale(width, BANNER_WIDTH);
	int64_t edge = (BANNER_EDGE * (int64_t)scale) >> 8;

	splash_field(s, banner, BANNER_WIDTH, BANNER_HEIGHT, BANNER_STEP, (int64_t)x0 * 256 - edge, (int64_t)y0 * 256 - edge, scale,
	    SPLASH_WHITE);
}

static inline void splash_kind(const struct splash *s, uint32_t x0, uint32_t y0, uint32_t width)
{
	uint32_t scale = splash_scale(width, KIND_WIDTH);
	int64_t edge = (BANNER_EDGE * (int64_t)scale) >> 8;

	splash_field(s, kind, KIND_WIDTH, KIND_HEIGHT, BANNER_STEP, (int64_t)x0 * 256 - edge, (int64_t)y0 * 256 - edge, scale,
	    SPLASH_GREY);
}

/* a letter SIZE pixels an em, its capital's top at Y0, the pen at X (24.8); where the pen goes then */
static uint32_t splash_advance(uint32_t size, char c)
{
	unsigned code = (unsigned char)c;

	return font_glyphs[code >= ' ' && code <= '~' ? code - ' ' : '?' - ' '].advance * size * 16 / FONT_EM;
}

static int64_t splash_letter(const struct splash *s, int64_t x, uint32_t y0, uint32_t size, char c, uint32_t rgb)
{
	unsigned code = (unsigned char)c, i = code >= ' ' && code <= '~' ? code - ' ' : '?' - ' ';
	uint32_t scale = (size << 16) / FONT_EM;

	if (font_glyphs[i].width != 0) {
		splash_field(s, font_data + font_glyphs[i].at, font_glyphs[i].width, font_glyphs[i].height, FONT_STEP,
		    x + ((font_glyphs[i].left * (int64_t)scale) >> 8), (int64_t)y0 * 256 + ((font_glyphs[i].top * (int64_t)scale) >> 8),
		    scale, rgb);
	}
	return x + splash_advance(size, c);
}

/* The line at the bottom: how high it is and where, and PART of WHOLE of it in RGB, the rest dark. Its ends are round. */
static uint32_t splash_line_height(const struct splash *s)
{
	uint32_t high = splash_short(s) / 180;

	return high > 4 ? high : 4;
}

static uint32_t splash_line_top(const struct splash *s)
{
	return s->height - s->height / 9;
}

static inline void splash_line(const struct splash *s, uint32_t part, uint32_t whole, uint32_t rgb)
{
	uint32_t wide = splash_short(s) * 3 / 10, high = splash_line_height(s), x0 = (s->width - wide) / 2, y0 = splash_line_top(s);
	int64_t r = (int64_t)high * 4;                          /* (eighths of a pixel) */

	for (uint32_t y = 0; y < high; y++) {
		volatile uint32_t *line = (volatile uint32_t *)(uintptr_t)(s->base + (uint64_t)(y0 + y) * s->stride * 4);
		for (uint32_t x = 0; x < wide; x++) {
			/* (the end of what is lit is round too: it is a line of its own over the dark one) */
			uint32_t lit = wide * part / whole, in[2] = { 0, 0 }, to[2] = { wide, lit };

			for (unsigned k = 0; k < 2; k++) {
				for (unsigned i = 0; i < 16 && x < to[k]; i++) {
					int64_t px = x * 8 + 1 + (i & 3) * 2, dy = y * 8 + 1 + (i >> 2) * 2 - r, end = (int64_t)to[k] * 8;
					int64_t dx = px < r ? r - px : px > end - r ? px - (end - r) : 0;
					in[k] += dx * dx + dy * dy <= r * r;
				}
			}
			line[x0 + x] = SPLASH_OPAQUE | splash_mix(splash_mix(0, SPLASH_TRACK, in[0] * 16), rgb, in[1] * 16);
		}
	}
}

/* the line taken away */
static inline void splash_line_off(const struct splash *s)
{
	splash_fill(s, 0, splash_line_top(s), s->width, splash_line_height(s), 0);
}
