/* SPDX-License-Identifier: GPL-2.0-only
 * Exercise a frame of PSG writes without the CPU or renderer. */
#include <time.h>
#include "shared.h"

sms_t sms;
t_config option;

int main(int argc, char **argv)
{
    const int dump = argc == 2 && !strcmp(argv[1], "pcm");
    const int dense = argc == 2 && !strcmp(argv[1], "dense");
    const int frames = dump ? 256 : 18000;
    int frame, line;
    clock_t start, end;
    if (!dump && !dense && (argc != 2 || strcmp(argv[1], "sparse")))
        return 1;
    sms.console = CONSOLE_SMS;
    sms.display = DISPLAY_NTSC;
    sms.use_fm = 1;
    option.soundlevel = 1;
    if (!SMSPLUS_sound_init() || snd.sample_count != 735)
        return 1;
    SMSPLUS_sound_reset();
    start = clock();
    for (frame = 0; frame < frames; ++frame) {
        for (line = 0; line < 262; ++line) {
            /* Change one tone four times per frame, or on every scanline. */
            if (dense || (dump && frame % 2) || line % 66 == 0) {
                psg_write(0x80 | ((frame + line) & 15));
                psg_write(0x18);
                psg_write(0x93);
            }
            if (dump && (line == 1 || line == 260 || line == 261)) {
                psg_stereo_w(line == 260 ? 0xff : 0x81);
                fmunit_write(0, 0x30); fmunit_write(1, 0x10);
                fmunit_write(0, 0x10); fmunit_write(1, (frame + line) & 255);
                fmunit_write(0, 0x20); fmunit_write(1, frame & 2 ? 0x18 : 0x08);
            }
            SMSPLUS_sound_update(line);
        }
        if (dump && fwrite(snd.output, sizeof(int16_t), 1470, stdout) != 1470)
            return 1;
    }
    end = clock();
    SMSPLUS_sound_shutdown();
    if (start == (clock_t)-1 || end <= start)
        return 1;
    if (!dump)
        printf("%s frames=%d cpu_s=%.6f\n", argv[1], frames,
               (double)(end - start) / CLOCKS_PER_SEC);
    return 0;
}
