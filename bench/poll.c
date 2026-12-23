/* SPDX-License-Identifier: GPL-2.0-only
 * Exercise the Z80 polling loop without loading a cartridge or a BIOS.
 * The control has an equivalent nonzero condition but a different opcode. */
#include <time.h>
#include "shared.h"

sms_t sms;
bios_t bios;
extern uint8_t *cpu_readmap[64];

static uint8_t memory[65536];

int main(int argc, char **argv)
{
    /* LD A,($C000) / OR A / JR NZ,-6 */
    const uint8_t code[] = {0x3a, 0x00, 0xc0, 0xb7, 0x20, 0xfa};
    int i, debt = 0;
    clock_t start, end;
    if (argc > 2 || (argc == 2 && strcmp(argv[1], "--control")))
        return 1;
    memcpy(memory, code, sizeof(code));
    if (argc == 2)
        memory[3] = 0xa7; /* AND A */
    memory[0xc000] = 1;
    sms.console = CONSOLE_SMS;
    z80_init(NULL);
    for (i = 0; i < 64; i++)
        cpu_readmap[i] = memory + 1024 * i;
    z80_reset();
    z80_reset_cycle_count();
    start = clock();
    for (i = 0; i < 4000000; i++) {
        int budget = 228 - debt;
        debt = z80_execute(budget) - budget;
    }
    end = clock();
    if (start == (clock_t)-1 || end <= start || debt < 0 || debt >= 13 ||
        z80_cycle_count != 228 * i + debt)
        return 1;
    printf("cycles=%d pc=%u wz=%u af=%u r=%u cpu_s=%.6f\n",
           z80_cycle_count, (unsigned)Z80.pc.w.l, (unsigned)Z80.wz.w.l,
           (unsigned)Z80.af.w.l, (unsigned)Z80.r,
           (double)(end - start) / CLOCKS_PER_SEC);
    return 0;
}
