/* SPDX-License-Identifier: GPL-2.0-only
 * Compare both PCM outputs and the entire YM2413 state after each buffer.
 * Link a renamed reference implementation and the candidate into one process. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ym2413.h"

YM2413 *reference_init(int32_t, int32_t);
void reference_update(YM2413 *, int16_t **, int32_t);
void reference_write(YM2413 *, int32_t, uint8_t);
void reference_reset(YM2413 *);
void reference_shutdown(YM2413 *);

static YM2413 *a, *b;
static unsigned buffers, audible, samples;

static void reg(int address, int value)
{
    reference_write(a, 0, address);
    ym2413_write(b, 0, address);
    reference_write(a, 1, value);
    ym2413_write(b, 1, value);
}

static void render(int count)
{
    int16_t x[2][884], y[2][884];
    int16_t *left[] = {x[0] + 1, x[1] + 1};
    int16_t *right[] = {y[0] + 1, y[1] + 1};
    int i;
    memset(x, 0x55, sizeof(x));
    memset(y, 0x55, sizeof(y));
    for (i = 0; i < 2; ++i)
        memset(right[i], 0xaa, count * sizeof(int16_t));
    reference_update(a, left, count);
    ym2413_update(b, right, count);
    if (memcmp(x, y, sizeof(x)) || memcmp(a, b, sizeof(*a))) {
        fprintf(stderr, "YM2413 difference at buffer %u, length %d\n", buffers, count);
        exit(1);
    }
    for (i = 0; i < count; ++i)
        audible += (left[0][i] != 0 || left[1][i] != 0);
    samples += count;
    ++buffers;
}

int main(void)
{
    static const int lengths[] = {0, 1, 2, 3, 4, 7, 16, 51, 128, 735, 882};
    static const int rates[] = {8000, 22050, 44100, 48000};
    unsigned rate, channel, i, pass;
    for (rate = 0; rate < sizeof(rates) / sizeof(*rates); ++rate) {
        for (channel = 0; channel < 9; ++channel) {
            a = reference_init(3579545, rates[rate]);
            b = ym2413_init(3579545, rates[rate]);
            if (!a || !b)
                return 1;
            for (pass = 0; pass < 3; ++pass) {
                /* An empty register bank, then a note and a key-off tail. */
                for (i = 0; i < 64; ++i)
                    reg(i, 0);
                for (i = 0; i < 256; ++i) {
                    if (i == 96) {
                        reg(0x30 + channel, (pass + 1) << 4);
                        reg(0x10 + channel, 0x96);
                        reg(0x20 + channel, 0x18);
                    }
                    if (i == 144)
                        reg(0x20 + channel, 0x08);
                    if (i == 176)
                        reg(0x0e, 0x3f);
                    if (i == 216)
                        reg(0x0e, 0);
                    render(lengths[i % (sizeof(lengths) / sizeof(*lengths))]);
                }
                reference_reset(a);
                ym2413_reset(b);
            }
            reference_shutdown(a);
            ym2413_shutdown(b);
        }
    }
    printf("%u buffers, %u samples, %u non-silent\n", buffers, samples, audible);
    return audible == 0;
}
