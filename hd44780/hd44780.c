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
 * HD44780 4-bit bus decoder core.
 *
 * 1. The bus is latched for each pulse of E. The HD44780 latches on the
 *    falling edge, and the bus is held stable around the whole pulse, so the
 *    value in the middle of the pulse is taken (robust against a blurred
 *    edge).
 * 2. Nibbles are grouped into bytes. The two nibbles of a byte are sent in
 *    quick succession, bytes are separated by the execution time of the
 *    previous instruction. When the gaps between E pulses are bimodal, the
 *    grouping follows the gaps, which also finds the single nibbles of the
 *    initialization sequence and a capture that starts in the middle of a
 *    byte. Otherwise the nibbles are paired in order.
 * 3. The bytes are replayed through a model of the display RAM (DDRAM).
 *    Before each jump back to the start of the screen (set DDRAM address
 *    0x00, clear display, return home) a snapshot of the display is shown.
 */

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "hd44780.h"

#define DDRAM_SIZE   0x68
#define LINE_LEN     0x28
#define LEARN_COUNT  32   /* nibbles used to learn the gap threshold */
#define MAX_CHANGES  32   /* bus changes remembered during one E pulse */

struct nibble {
	uint64_t ss;    /* rising edge of E */
	uint64_t es;    /* falling edge of E */
	uint64_t t;     /* last sample with E high: the latch time */
	uint8_t val;    /* DB7..DB4 */
	uint8_t rs, rw;
};

struct hd44780_ctx {
	int columns;
	int pairing;

	/* Pin tracking. */
	int have_prev;
	uint32_t prev_pins;
	int e_high;
	uint64_t rise;
	uint32_t pins_at_rise;
	struct { uint64_t s; uint32_t v; } chg[MAX_CHANGES];
	int nchg;

	/* Nibble pairing. */
	int learned;
	int use_gap;
	uint64_t thr;
	struct nibble learn[LEARN_COUNT];
	int nlearn;
	int have_pending;
	struct nibble pending;
	int first_done;

	/* Display model. */
	uint8_t ddram[DDRAM_SIZE];
	uint8_t written[DDRAM_SIZE];
	int addr, inc, cgram, cgaddr, shift;
	int frame_valid;
	uint64_t frame_ss;
	uint64_t last_es;

	/* Annotation queue. */
	struct hd44780_ann *q;
	size_t qhead, qlen, qcap;
};

/* ------------------------------------------------------------------------ */
/* Annotation output */

static struct hd44780_ann *ann_new(struct hd44780_ctx *ctx,
		uint64_t ss, uint64_t es, int cls)
{
	struct hd44780_ann *a, *nq;

	if (ctx->qhead == ctx->qlen) {
		ctx->qhead = ctx->qlen = 0;
	}
	if (ctx->qlen == ctx->qcap) {
		ctx->qcap = ctx->qcap ? 2 * ctx->qcap : 64;
		nq = realloc(ctx->q, ctx->qcap * sizeof(*ctx->q));
		if (!nq)
			abort();
		ctx->q = nq;
	}
	a = &ctx->q[ctx->qlen++];
	memset(a, 0, sizeof(*a));
	a->ss = ss;
	a->es = es;
	a->cls = cls;
	return a;
}

static void put(struct hd44780_ctx *ctx, uint64_t ss, uint64_t es, int cls,
		const char *t_long, const char *t_med, const char *t_short)
{
	struct hd44780_ann *a = ann_new(ctx, ss, es, cls);

	snprintf(a->text[0], HD44780_TEXT_LEN, "%s", t_long);
	snprintf(a->text[1], HD44780_TEXT_LEN, "%s", t_med);
	snprintf(a->text[2], HD44780_TEXT_LEN, "%s", t_short);
}

/* Character as text: printable ASCII as is, anything else as \xNN. */
static const char *show_char(uint8_t c, char *buf)
{
	if (c >= 32 && c < 127)
		sprintf(buf, "%c", c);
	else
		sprintf(buf, "\\x%02x", c);
	return buf;
}

/* ------------------------------------------------------------------------ */
/* Display model */

static void model_clear(struct hd44780_ctx *ctx)
{
	memset(ctx->ddram, ' ', sizeof(ctx->ddram));
	memset(ctx->written, 0, sizeof(ctx->written));
	ctx->addr = 0;
	ctx->inc = 1;
	ctx->cgram = 0;
	ctx->shift = 0;
}

/* Move the address counter by one, in the direction dir (+1 / -1). */
static void model_step(struct hd44780_ctx *ctx, int dir)
{
	int a = ctx->addr + dir;

	if (dir > 0) {
		if (a == 0x28)
			a = 0x40;
		else if (a == 0x68)
			a = 0x00;
	} else {
		if (a == 0x3f)
			a = 0x27;
		else if (a == -1)
			a = 0x67;
	}
	ctx->addr = a;
}

static int model_any_written(struct hd44780_ctx *ctx)
{
	int i;

	for (i = 0; i < DDRAM_SIZE; i++)
		if (ctx->written[i])
			return 1;
	return 0;
}

/* Written part of a line: from its start up to the last written cell. */
static int model_line_len(struct hd44780_ctx *ctx, int base)
{
	int i, len = 0;

	for (i = 0; i < LINE_LEN; i++)
		if (ctx->written[base + i])
			len = i + 1;
	return len;
}

/* The visible window of a line, with escapes (esc) or '.' for other chars. */
static void model_visible(struct hd44780_ctx *ctx, int base, int esc,
		char *out, size_t size)
{
	char buf[8];
	size_t n = 0;
	int c;
	uint8_t ch;

	out[0] = '\0';
	for (c = 0; c < ctx->columns && c < LINE_LEN; c++) {
		ch = ctx->ddram[base + (ctx->shift + c) % LINE_LEN];
		if (esc)
			show_char(ch, buf);
		else
			sprintf(buf, "%c", (ch >= 32 && ch < 127) ? ch : '.');
		if (n + strlen(buf) + 1 > size)
			break;
		strcpy(out + n, buf);
		n += strlen(buf);
	}
}

/*
 * Text of both lines. A full first line (>= columns) is assumed to continue
 * on line 2 (text wrapped by the sender); otherwise the lines are separated
 * by a space.
 */
static void model_text(struct hd44780_ctx *ctx, char *out, size_t size)
{
	char l[2][LINE_LEN + 1];
	int len[2], k, i, n;
	char *s1, *s2, *e;
	int full;

	for (k = 0; k < 2; k++) {
		int base = k ? 0x40 : 0x00;
		len[k] = model_line_len(ctx, base);
		n = 0;
		for (i = 0; i < len[k]; i++) {
			uint8_t c = ctx->ddram[base + i];
			if (c >= 32 && c < 127)
				l[k][n++] = (char)c;
		}
		l[k][n] = '\0';
	}

	/* Strip leading and trailing blanks. */
	s1 = l[0];
	s2 = l[1];
	full = len[0] >= ctx->columns;
	{
		int blank1 = strspn(s1, " ") == strlen(s1);
		int blank2 = strspn(s2, " ") == strlen(s2);
		char joined[2 * LINE_LEN + 2];

		if (full || blank1 || blank2) {
			snprintf(joined, sizeof(joined), "%s%s", s1, s2);
			s1 = joined + strspn(joined, " ");
			e = s1 + strlen(s1);
			while (e > s1 && e[-1] == ' ')
				*--e = '\0';
			snprintf(out, size, "%s", s1);
		} else {
			e = s1 + strlen(s1);
			while (e > s1 && e[-1] == ' ')
				*--e = '\0';
			s2 += strspn(s2, " ");
			e = s2 + strlen(s2);
			while (e > s2 && e[-1] == ' ')
				*--e = '\0';
			snprintf(out, size, "%s %s", s1, s2);
		}
	}
}

/* Show the display as it looked during the frame that ends at es. */
static void model_snapshot(struct hd44780_ctx *ctx, uint64_t es)
{
	char vis[HD44780_TEXT_LEN], dots[HD44780_TEXT_LEN];
	char t_long[HD44780_TEXT_LEN + 16], text[2 * LINE_LEN + 2];
	int k;

	if (ctx->frame_valid && es > ctx->frame_ss && model_any_written(ctx)) {
		for (k = 0; k < 2; k++) {
			model_visible(ctx, k ? 0x40 : 0x00, 1, vis, sizeof(vis));
			model_visible(ctx, k ? 0x40 : 0x00, 0, dots, sizeof(dots));
			snprintf(t_long, sizeof(t_long), "Line %d: \"%s\"", k + 1, vis);
			put(ctx, ctx->frame_ss, es,
				k ? HD44780_ANN_LINE2 : HD44780_ANN_LINE1,
				t_long, dots, dots);
		}
		model_text(ctx, text, sizeof(text));
		snprintf(t_long, sizeof(t_long), "Text: \"%s\"", text);
		put(ctx, ctx->frame_ss, es, HD44780_ANN_TEXT, t_long, text, text);
	}
	ctx->frame_ss = es;
	ctx->frame_valid = 1;
}

static void model_command(struct hd44780_ctx *ctx, uint8_t b)
{
	if (b & 0x80) {
		ctx->addr = b & 0x7f;
		ctx->cgram = 0;
	} else if (b & 0x40) {
		ctx->cgaddr = b & 0x3f;
		ctx->cgram = 1; /* writes go to custom-character RAM */
	} else if (b & 0x20) {
		/* function set */
	} else if (b & 0x10) {
		if (b & 0x08) /* display shift */
			ctx->shift = (ctx->shift + ((b & 0x04) ? LINE_LEN - 1 : 1)) % LINE_LEN;
		else          /* cursor move */
			model_step(ctx, (b & 0x04) ? 1 : -1);
	} else if (b & 0x08) {
		/* display on/off */
	} else if (b & 0x04) {
		ctx->inc = (b & 0x02) ? 1 : -1;
		ctx->cgram = 0;
	} else if (b & 0x02) {
		ctx->addr = 0;
		ctx->cgram = 0;
		ctx->shift = 0;
	} else if (b & 0x01) {
		model_clear(ctx);
	}
}

static void model_data(struct hd44780_ctx *ctx, uint8_t b)
{
	if (ctx->cgram) {
		ctx->cgaddr = (ctx->cgaddr + ctx->inc) & 0x3f;
		return;
	}
	if (ctx->addr >= 0 && ctx->addr < DDRAM_SIZE &&
			!(ctx->addr >= 0x28 && ctx->addr < 0x40)) {
		ctx->ddram[ctx->addr] = b;
		ctx->written[ctx->addr] = 1;
	}
	model_step(ctx, ctx->inc);
}

/* ------------------------------------------------------------------------ */
/* Bytes */

static void decode_instruction(uint8_t b, char *l, char *m, char *s, size_t n)
{
	if (b & 0x80) {
		int a = b & 0x7f;
		int line = a >= 0x40 ? 2 : 1;
		int col = a - (a >= 0x40 ? 0x40 : 0);
		snprintf(l, n, "Set DDRAM address 0x%02X (line %d, column %d)",
			a, line, col + 1);
		snprintf(m, n, "DDRAM 0x%02X", a);
		snprintf(s, n, "DD");
	} else if (b & 0x40) {
		int a = b & 0x3f;
		snprintf(l, n, "Set CGRAM address 0x%02X (char %d, row %d)",
			a, a >> 3, a & 7);
		snprintf(m, n, "CGRAM 0x%02X", a);
		snprintf(s, n, "CG");
	} else if (b & 0x20) {
		snprintf(l, n, "Function set: %s interface, %s, 5x%d dots",
			(b & 0x10) ? "8-bit" : "4-bit",
			(b & 0x08) ? "2 lines" : "1 line",
			(b & 0x04) ? 10 : 8);
		snprintf(m, n, "Function set DL=%d N=%d F=%d",
			!!(b & 0x10), !!(b & 0x08), !!(b & 0x04));
		snprintf(s, n, "FS");
	} else if (b & 0x10) {
		snprintf(l, n, "Shift: %s %s",
			(b & 0x08) ? "display" : "cursor",
			(b & 0x04) ? "right" : "left");
		snprintf(m, n, "Shift S/C=%d R/L=%d", !!(b & 0x08), !!(b & 0x04));
		snprintf(s, n, "SH");
	} else if (b & 0x08) {
		snprintf(l, n, "Display control: display %s, cursor %s, blink %s",
			(b & 0x04) ? "on" : "off",
			(b & 0x02) ? "on" : "off",
			(b & 0x01) ? "on" : "off");
		snprintf(m, n, "Display D=%d C=%d B=%d",
			!!(b & 0x04), !!(b & 0x02), !!(b & 0x01));
		snprintf(s, n, "DC");
	} else if (b & 0x04) {
		snprintf(l, n, "Entry mode set: %s, %s",
			(b & 0x02) ? "increment" : "decrement",
			(b & 0x01) ? "shift display" : "no shift");
		snprintf(m, n, "Entry mode I/D=%d S=%d", !!(b & 0x02), !!(b & 0x01));
		snprintf(s, n, "EM");
	} else if (b & 0x02) {
		snprintf(l, n, "Return home");
		snprintf(m, n, "Home");
		snprintf(s, n, "H");
	} else if (b & 0x01) {
		snprintf(l, n, "Clear display");
		snprintf(m, n, "Clear");
		snprintf(s, n, "C");
	} else {
		snprintf(l, n, "Invalid instruction 0x00");
		snprintf(m, n, "Invalid 0x00");
		snprintf(s, n, "?");
	}
}

static void handle_byte(struct hd44780_ctx *ctx, const struct nibble *h,
		const struct nibble *lo)
{
	char l[HD44780_TEXT_LEN], m[HD44780_TEXT_LEN], s[HD44780_TEXT_LEN];
	char cb[8];
	uint8_t b = (uint8_t)((h->val << 4) | lo->val);
	uint64_t ss = h->ss, es = lo->es;

	if (!ctx->frame_valid) {
		ctx->frame_ss = ss;
		ctx->frame_valid = 1;
	}
	ctx->last_es = es;

	if (h->rs != lo->rs || h->rw != lo->rw)
		put(ctx, ss, es, HD44780_ANN_WARNING,
			"RS/RW changed between the nibbles of a byte",
			"RS/RW changed", "RS/RW");

	if (h->rw) {
		if (h->rs) {
			snprintf(l, sizeof(l), "Read data 0x%02X '%s'", b, show_char(b, cb));
			snprintf(m, sizeof(m), "Read 0x%02X", b);
			snprintf(s, sizeof(s), "R");
			if (!ctx->cgram)
				model_step(ctx, ctx->inc);
		} else {
			snprintf(l, sizeof(l), "Read busy flag: BF=%d, address 0x%02X",
				b >> 7, b & 0x7f);
			snprintf(m, sizeof(m), "BF=%d AC=0x%02X", b >> 7, b & 0x7f);
			snprintf(s, sizeof(s), "BF");
		}
		put(ctx, ss, es, HD44780_ANN_READ, l, m, s);
		return;
	}

	if (h->rs) {
		if (ctx->cgram) {
			int a = ctx->cgaddr, i;
			char pat[6];
			for (i = 0; i < 5; i++)
				pat[i] = (b & (0x10 >> i)) ? '#' : '.';
			pat[5] = '\0';
			snprintf(l, sizeof(l), "Write CGRAM 0x%02X (char %d, row %d): %s",
				a, a >> 3, a & 7, pat);
			snprintf(m, sizeof(m), "CG %s", pat);
			snprintf(s, sizeof(s), "%s", pat);
		} else {
			snprintf(l, sizeof(l), "Write data 0x%02X '%s' to DDRAM 0x%02X",
				b, show_char(b, cb), ctx->addr);
			snprintf(m, sizeof(m), "'%s'", show_char(b, cb));
			snprintf(s, sizeof(s), "%s", show_char(b, cb));
		}
		put(ctx, ss, es, HD44780_ANN_DATA, l, m, s);
		model_data(ctx, b);
		return;
	}

	/* Show the screen before each jump back to its start. */
	if (b == 0x80 || b == 0x01 || b == 0x02 || b == 0x03)
		model_snapshot(ctx, ss);
	decode_instruction(b, l, m, s, sizeof(l));
	put(ctx, ss, es, HD44780_ANN_INSTRUCTION, l, m, s);
	model_command(ctx, b);
}

/* A nibble that has no partner: an 8-bit mode instruction during init. */
static void handle_single(struct hd44780_ctx *ctx, const struct nibble *n)
{
	char l[HD44780_TEXT_LEN], m[HD44780_TEXT_LEN];

	if (!n->rs && !n->rw && n->val == 0x3) {
		put(ctx, n->ss, n->es, HD44780_ANN_INIT,
			"Function set (8-bit mode): 8-bit interface",
			"Init: 8-bit", "I8");
	} else if (!n->rs && !n->rw && n->val == 0x2) {
		put(ctx, n->ss, n->es, HD44780_ANN_INIT,
			"Function set (8-bit mode): switch to 4-bit interface",
			"Init: 4-bit", "I4");
	} else {
		snprintf(l, sizeof(l), "Unpaired nibble 0x%X (RS=%d)", n->val, n->rs);
		snprintf(m, sizeof(m), "Unpaired 0x%X", n->val);
		put(ctx, n->ss, n->es, HD44780_ANN_WARNING, l, m, "?");
	}
}

/* ------------------------------------------------------------------------ */
/* Nibbles */

static void process_nibble(struct hd44780_ctx *ctx, const struct nibble *n)
{
	char l[64], m[32], s[8];

	snprintf(l, sizeof(l), "Nibble 0x%X (RS=%d%s)", n->val, n->rs,
		n->rw ? ", read" : "");
	snprintf(m, sizeof(m), "0x%X", n->val);
	snprintf(s, sizeof(s), "%X", n->val);
	put(ctx, n->ss, n->es, HD44780_ANN_NIBBLE, l, m, s);

	if (!ctx->first_done) {
		ctx->first_done = 1;
		if (ctx->pairing == HD44780_PAIRING_ODD) {
			handle_single(ctx, n);
			return;
		}
	}

	if (!ctx->have_pending) {
		ctx->pending = *n;
		ctx->have_pending = 1;
		return;
	}
	if (ctx->use_gap && n->t - ctx->pending.t >= ctx->thr) {
		handle_single(ctx, &ctx->pending);
		ctx->pending = *n;
		return;
	}
	ctx->have_pending = 0;
	handle_byte(ctx, &ctx->pending, n);
}

static int cmp_u64(const void *a, const void *b)
{
	uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;

	return x < y ? -1 : x > y;
}

/*
 * Learn the gap threshold from the buffered nibbles: if the gaps between
 * latch times are bimodal (short inside a byte, long between bytes) the
 * threshold lies between the two groups. The first large jump in the sorted
 * gap values is used, since idle times and slow instructions add more
 * groups of long gaps.
 */
static void learn_threshold(struct hd44780_ctx *ctx)
{
	uint64_t g[LEARN_COUNT], gs[LEARN_COUNT];
	int n = ctx->nlearn, ng = 0, nu = 0, i, k, pairs;
	uint64_t thr;

	ctx->learned = 1;
	ctx->use_gap = 0;
	if (ctx->pairing != HD44780_PAIRING_AUTO || n < 3)
		return;

	for (i = 0; i + 1 < n; i++)
		g[ng++] = ctx->learn[i + 1].t - ctx->learn[i].t;
	memcpy(gs, g, ng * sizeof(g[0]));
	qsort(gs, ng, sizeof(gs[0]), cmp_u64);
	for (i = 0; i < ng; i++)
		if (gs[i] > 0 && (nu == 0 || gs[nu - 1] != gs[i]))
			gs[nu++] = gs[i];

	for (k = 0; k + 1 < nu; k++)
		if ((double)gs[k + 1] / (double)gs[k] > 1.8)
			break;
	if (k + 1 >= nu)
		return;
	thr = (uint64_t)ceil(sqrt((double)gs[k] * (double)gs[k + 1]));

	/* Greedy pairing; require that it explains a fair part of the bus. */
	pairs = 0;
	for (i = 0; i < ng; ) {
		if (g[i] < thr) {
			pairs++;
			i += 2;
		} else {
			i++;
		}
	}
	if (pairs >= 2 && pairs >= n / 4) {
		ctx->use_gap = 1;
		ctx->thr = thr;
	}
}

static void flush_learn(struct hd44780_ctx *ctx)
{
	int i;

	learn_threshold(ctx);
	for (i = 0; i < ctx->nlearn; i++)
		process_nibble(ctx, &ctx->learn[i]);
	ctx->nlearn = 0;
}

static void got_nibble(struct hd44780_ctx *ctx, const struct nibble *n)
{
	if (ctx->learned) {
		process_nibble(ctx, n);
		return;
	}
	ctx->learn[ctx->nlearn++] = *n;
	if (ctx->nlearn == LEARN_COUNT)
		flush_learn(ctx);
}

/* ------------------------------------------------------------------------ */
/* API */

HD44780_API struct hd44780_ctx *hd44780_new(int columns, int pairing)
{
	struct hd44780_ctx *ctx = calloc(1, sizeof(*ctx));

	if (!ctx)
		return NULL;
	ctx->columns = (columns > 0 && columns <= LINE_LEN) ? columns : 16;
	ctx->pairing = (pairing >= HD44780_PAIRING_AUTO &&
		pairing <= HD44780_PAIRING_ODD) ? pairing : HD44780_PAIRING_AUTO;
	hd44780_reset(ctx);
	return ctx;
}

HD44780_API void hd44780_free(struct hd44780_ctx *ctx)
{
	if (!ctx)
		return;
	free(ctx->q);
	free(ctx);
}

HD44780_API void hd44780_reset(struct hd44780_ctx *ctx)
{
	struct hd44780_ann *q = ctx->q;
	size_t qcap = ctx->qcap;
	int columns = ctx->columns, pairing = ctx->pairing;

	memset(ctx, 0, sizeof(*ctx));
	ctx->q = q;
	ctx->qcap = qcap;
	ctx->columns = columns;
	ctx->pairing = pairing;
	model_clear(ctx);
}

HD44780_API void hd44780_sample(struct hd44780_ctx *ctx, uint64_t samplenum,
		uint32_t pins)
{
	int e_now = !!(pins & HD44780_PIN_E);
	int e_prev = !!(ctx->prev_pins & HD44780_PIN_E);
	struct nibble n;
	uint64_t mid;
	uint32_t v;
	int i;

	if (!ctx->have_prev) {
		/* A pulse already in progress at the start is ignored. */
		ctx->have_prev = 1;
		ctx->prev_pins = pins;
		return;
	}

	if (e_now && !e_prev) {
		ctx->e_high = 1;
		ctx->rise = samplenum;
		ctx->pins_at_rise = pins;
		ctx->nchg = 0;
	} else if (!e_now && e_prev && ctx->e_high) {
		n.ss = ctx->rise;
		n.es = samplenum;
		n.t = samplenum - 1;
		mid = (ctx->rise + n.t) / 2;
		v = ctx->pins_at_rise;
		for (i = 0; i < ctx->nchg && ctx->chg[i].s <= mid; i++)
			v = ctx->chg[i].v;
		n.val = v & 0x0f;
		n.rs = !!(v & HD44780_PIN_RS);
		n.rw = !!(v & HD44780_PIN_RW);
		ctx->e_high = 0;
		got_nibble(ctx, &n);
	} else if (e_now && ctx->e_high && pins != ctx->prev_pins) {
		i = ctx->nchg < MAX_CHANGES ? ctx->nchg++ : MAX_CHANGES - 1;
		ctx->chg[i].s = samplenum;
		ctx->chg[i].v = pins;
	}
	ctx->prev_pins = pins;
}

HD44780_API void hd44780_finish(struct hd44780_ctx *ctx)
{
	if (!ctx->learned)
		flush_learn(ctx);
	if (ctx->have_pending) {
		ctx->have_pending = 0;
		handle_single(ctx, &ctx->pending);
	}
	if (ctx->frame_valid)
		model_snapshot(ctx, ctx->last_es);
}

HD44780_API int hd44780_get_ann(struct hd44780_ctx *ctx, struct hd44780_ann *out)
{
	if (ctx->qhead >= ctx->qlen)
		return 0;
	*out = ctx->q[ctx->qhead++];
	return 1;
}
