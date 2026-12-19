/*
 * This file is part of the libsigrokdecode project.
 *
 * Copyright (C) 2026 Altynbek Isabekov
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, see <http://www.gnu.org/licenses/>.
 */

/*
 * HD44780 4-bit bus decoder core. The 'hd44780' protocol decoder (Python)
 * feeds pin changes into this library and fetches annotations from it.
 */

#ifndef HD44780_H
#define HD44780_H

#include <stdint.h>

#if defined _WIN32
#define HD44780_API __declspec(dllexport)
#else
#define HD44780_API __attribute__((visibility("default")))
#endif

/* Bits of the bus value passed to hd44780_sample(). */
#define HD44780_PIN_DB4 (1u << 0)
#define HD44780_PIN_DB5 (1u << 1)
#define HD44780_PIN_DB6 (1u << 2)
#define HD44780_PIN_DB7 (1u << 3)
#define HD44780_PIN_RS  (1u << 4)
#define HD44780_PIN_RW  (1u << 5)
#define HD44780_PIN_E   (1u << 6)

/* Annotation classes, in the order of the decoder's 'annotations' tuple. */
enum hd44780_ann_class {
	HD44780_ANN_NIBBLE,
	HD44780_ANN_INSTRUCTION,
	HD44780_ANN_DATA,
	HD44780_ANN_READ,
	HD44780_ANN_INIT,
	HD44780_ANN_LINE1,
	HD44780_ANN_LINE2,
	HD44780_ANN_TEXT,
	HD44780_ANN_WARNING,
};

/* How nibbles are grouped into bytes. */
enum hd44780_pairing {
	HD44780_PAIRING_AUTO, /* by gaps between E pulses, else in order */
	HD44780_PAIRING_EVEN, /* 1st+2nd, 3rd+4th, ... */
	HD44780_PAIRING_ODD,  /* skip the first nibble, then in order */
};

#define HD44780_TEXT_LEN 256

struct hd44780_ann {
	uint64_t ss;
	uint64_t es;
	int32_t cls;
	char text[3][HD44780_TEXT_LEN]; /* long, medium, short */
};

struct hd44780_ctx;

HD44780_API struct hd44780_ctx *hd44780_new(int columns, int pairing);
HD44780_API void hd44780_free(struct hd44780_ctx *ctx);
HD44780_API void hd44780_reset(struct hd44780_ctx *ctx);
/* Feed the pin levels (HD44780_PIN_* bits) at a sample where any changed. */
HD44780_API void hd44780_sample(struct hd44780_ctx *ctx, uint64_t samplenum,
		uint32_t pins);
/* End of input: decode what is still buffered. */
HD44780_API void hd44780_finish(struct hd44780_ctx *ctx);
/* Pop the oldest pending annotation. Returns 1 if one was stored in *out. */
HD44780_API int hd44780_get_ann(struct hd44780_ctx *ctx, struct hd44780_ann *out);

#endif
