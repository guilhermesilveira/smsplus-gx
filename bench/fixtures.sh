#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Run from the root of a full checkout of the benchmark branch.
set -eu
case $# in
    0) report="" ;;
    1) report=$1 ;;
    *) echo 'Usage: sh bench/fixtures.sh [new-results.json]' >&2; exit 1 ;;
esac
if [ -n "$report" ] && { [ -e "$report" ] || [ -L "$report" ]; }; then
    echo 'Choose a new output path.' >&2
    exit 1
fi
cc_cmd="${CC:-cc}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
base=ebb3fe198834b655162aed6a58cba270ff3de508
z80=9ba5a672f4aabd602f9084c6738051d798028aa5
fm=37886f5782de34d5748e2ece067889a862151769
compile() {
    "$cc_cmd" -std=gnu11 -O2 -funroll-loops \
        -Isource -Isource/ports/libretro -Isource/cpu_cores/z80 \
        -Isource/sound -Isource/sound/crabemu_sn76489 -Isource/sound_output \
        -D__LIBRETRO__ -DLSB_FIRST -DUSE_Z80 -DNOZIP_SUPPORT "$@"
}
git show "$base":source/sound/ym2413.c > "$work/ref.c"
git show "$fm":source/sound/ym2413.c > "$work/fm.c"
compile -Dym2413_init=reference_init -Dym2413_shutdown=reference_shutdown \
    -Dym2413_reset=reference_reset -Dym2413_write=reference_write \
    -Dym2413_update=reference_update -Dym2413_read=reference_read \
    -c "$work/ref.c" -o "$work/ref.o"
compile "$work/ref.o" "$work/fm.c" bench/fm.c -lm -o "$work/fm"
"$work/fm"

for rev in "$base" "$z80"; do
    git show "$rev":source/cpu_cores/z80/z80.c > "$work/cpu.c"
    compile "$work/cpu.c" bench/poll.c -o "$work/$rev"
done
for mode in loop control; do
    set --
    if [ "$mode" = control ]; then set -- --control; fi
    echo "$mode"
    for rev in "$base" "$z80"; do
        "$work/$rev" "$@" > "$work/$rev.log"
        printf '%s ' "$rev"
        cat "$work/$rev.log"
        sed 's/ cpu_s=.*//' "$work/$rev.log" > "$work/$rev.state"
    done
    cmp "$work/$base.state" "$work/$z80.state"
done

mixer=26dafa4660aeddae77ba5cc7055701beff21cd6b
for rev in "$base" "$mixer"; do
    git show "$rev":source/sound/sound.c > "$work/sound.c"
    "$cc_cmd" -std=gnu11 -O2 -funroll-loops \
        -Isource -Isource/ports/libretro -Isource/cpu_cores/z80 \
        -Isource/sound -Isource/sound/maxim_sn76489 -Isource/sound_output \
        -D__LIBRETRO__ -DLSB_FIRST -DUSE_Z80 -DNOZIP_SUPPORT -DMAXIM_PSG \
        bench/mixer.c "$work/sound.c" source/sound/fmintf.c source/sound/ym2413.c \
        source/sound/maxim_sn76489/sn76489.c -lm -o "$work/audio-$rev"
    "$work/audio-$rev" pcm > "$work/$rev.pcm"
done
cmp "$work/$base.pcm" "$work/$mixer.pcm"
for mode in sparse dense; do
    for rev in "$base" "$mixer"; do
        printf '%s ' "$rev"
        "$work/audio-$rev" "$mode"
    done
done

if [ -n "$report" ]; then
    python3 -B bench/fixture_pairs.py "$work" "$cc_cmd" > "$work/results.json"
    (set -C; cat "$work/results.json" > "$report")
fi
