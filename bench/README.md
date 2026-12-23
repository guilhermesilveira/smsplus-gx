# Independent SMS Plus GX performance tests

Each change below starts from [libretro/smsplus-gx at ebb3fe1](https://github.com/libretro/smsplus-gx/tree/ebb3fe198834b655162aed6a58cba270ff3de508). Only one core source file changes at a time. The tests and measurements live on this separate branch of the fork. The four proposed changes do not depend on one another or on this test code.

## Reproduce

Use full Git clones, Python 3.9 or newer, GNU Make, a C compiler and `nm`. The replay driver targets little-endian macOS and Linux. It extracts pinned commits into temporary directories and never loads an existing save, system BIOS or RetroArch configuration. Every output path must be new.

~~~sh
git clone --branch bench/reproduce https://github.com/guilhermesilveira/smsplus-gx.git sms-tests
cd sms-tests
sh bench/fixtures.sh
~~~

[The fixture script](fixtures.sh) works without external inputs. It compares the original and patched YM2413 after silence, key-on, key-off, percussion and resets on all nine channels at four output rates. It checks both PCM buffers and the entire chip state. It also compares 256 frames of raw stereo output from the two mixers and times both sparse and dense PSG writes. The Z80 test executes a polling loop and an `AND A` control for four million 228-cycle slices each. The script checks that cycle counts and the reported registers agree within each pair. The CPU times from a single fixture run are illustrative. The control and dense-write cases help expose the cost of testing for work that cannot be batched.

To repeat [12 alternating pairs per synthetic workload](results/fixtures.json), run the script with an unused output filename. On the M2 the matching polling loop saved 80.5% of CPU time. The otherwise similar `AND A` control used 6.3% more. The mixer saved 18.5% for four tone changes per frame and used 11.7% more in the stress test with three PSG writes on every line. These deliberately repetitive workloads measure the costs of the individual operations. See [the full-core measurements](#timing-method) for their effect on actual replays.

~~~sh
sh bench/fixtures.sh "$(mktemp -d)/fixtures.json"
~~~

For a full-system replay, use the [Balloon Master release from its author](https://github.com/joergsf4/balloon-master) and the fixed [test drivers](https://github.com/guilhermesilveira/smsplus-gx-crabemu/tree/1fad5a3653f652c02e9edcab6266ce71da98fe07/bench). Only the test code comes from the latter repository. The full clones make all five source revisions available to the script. Both core builds come from this fork and default to the original project's Maxim PSG.

~~~sh
work="$(mktemp -d)"
git clone https://github.com/guilhermesilveira/smsplus-gx-crabemu.git "$work/harness"
curl -fsSL --proto '=https' --max-filesize 1048576 \
  https://joergsf4.github.io/balloon-master/balloon-master.sms \
  -o "$work/balloon.sms"

sms_replay() {
  python3 -B bench/reproduce.py --harness "$work/harness" "$@"
}
for part in video z80 mixer fm; do
  sms_replay "$part" --balloon "$work/balloon.sms" --output "$work/$part-check.json" || exit 1
done
~~~

[The replay script](reproduce.py) verifies the input hashes, compares the cores and checks that a proposal changes only the expected file. Add `--psg crabemu_sn76489` for the other libretro build. For raw CPU and wall timings use `--mode full`. To count events without timing, use `--mode count` with the Z80, mixer or FM change. It instruments only disposable copies. Event counts cover frames 3,118 to 21,117 (inclusive).

## Video

~~~sh
sms_replay video --mode full --balloon "$work/balloon.sms" --output "$work/video.json"
~~~

The [renderer patch](https://github.com/guilhermesilveira/smsplus-gx/commit/a5a6c8d22453ef2007f9a1051811e3e9f8d700b4) processes eight-pixel tile rows and uses ARM64 NEON for sprite selection and palette expansion where supported. The [50 and 60 Hz comparison](results/portability.json) also covers the portable C path under Rosetta. The x86-64 builds ran on the same Mac. The Intel linker reduced the alignment of a common section in both libraries.

## Z80

~~~sh
sms_replay z80 --mode full --balloon "$work/balloon.sms" --output "$work/z80-control.json"
sms_replay z80 --mode count --balloon "$work/balloon.sms" --output "$work/z80-events.json"
~~~

The [Z80 patch](https://github.com/guilhermesilveira/smsplus-gx/commit/9ba5a672f4aabd602f9084c6738051d798028aa5) groups whole 29-cycle iterations of `LD A,(nn) / OR A / JR NZ,-6`. The [event counts](results/count-z80.json) show zero grouped iterations in the long Balloon Master replay, which is useful as a control. The same window in Phantasy Star (Brazil) had 23,025,508 grouped iterations. To reproduce the latter with a matching local copy, replace `--balloon "$work/balloon.sms"` with `--br "/path/to/Phantasy Star (Brazil).sms"` and choose a new output file.

## Mixer

~~~sh
sms_replay mixer --mode count --balloon "$work/balloon.sms" --output "$work/mixer-events.json"
sms_replay mixer --mode full --balloon "$work/balloon.sms" --output "$work/mixer.json"
~~~

The [mixer patch](https://github.com/guilhermesilveira/smsplus-gx/commit/26dafa4660aeddae77ba5cc7055701beff21cd6b) defers synthesis until the next audio register write or frame end. The reference calls the PSG and FM update functions once per scanline, including empty updates. At 262 lines per frame, the reference makes 4,716,000 calls to each function in the extended replay. The [instrumented builds](results/count-mixer.json) issued 72,397 batches in Balloon Master and 84,663 in Phantasy Star (Brazil). Each batch still renders all samples due. Changes in call counts and changes in CPU time are different measurements.

## FM

~~~sh
sms_replay fm --mode full --balloon "$work/balloon.sms" --output "$work/fm.json"
sms_replay fm --mode full --reload --balloon "$work/balloon.sms" --output "$work/fm-reload.json"
~~~

The [YM2413 patch](https://github.com/guilhermesilveira/smsplus-gx/commit/37886f5782de34d5748e2ece067889a862151769) skips synthesis only if all operators are idle. In the [continuous replay](results/count-fm.json) no samples took the idle path. With `--reload` each core serializes and reloads its own state after frame 3,117, outside the timed windows. Restoring registers can enable synthesis even for an idle chip. All [13,230,000 samples](results/count-fm-reload.json) in the next 18,000 frames then used the idle path. This comparison is between two restored cores. It does not establish that a reload is identical to uninterrupted play.

## Checks

The [macOS comparison](results/equivalence.json) covers three replays for each change in isolation and for all four together, on both PSG backends. Every replay covers 21,117 frames, 120 more after exchanging states, 32,256 Z80 slices, 128 video fixtures and 32 audio fixtures. The checks compare RGB565 video, stereo PCM, RAM, SRAM, serialized state and Z80 cycle balance. The one normalized field is a native callback address, verified against its own library before comparing the other bytes. A [separate run](results/z80-suites.json) exercises only the Z80 change with both CPU test suites.

Optional independent tests require the original archives of [SMS VDP Test 1.31](https://www.smspower.org/Homebrew/SMSVDPTest-SMS) or [ZEXALL for SMS 0.20](https://www.smspower.org/Homebrew/ZEXALL-SMS).

~~~sh
sms_replay video --vdp /path/to/SMSVDPTest-SMS-1.31.zip --output "$work/vdp.json"
sms_replay z80 --zex /path/to/ZEXALL-SMS-0.20.zip --output "$work/zex.json"
~~~

The [Linux ARM64 checks](results/linux-arm64.json) ran in an offline Alpine guest with GCC 14.2.0. The normal shared libraries each exported 25 libretro functions and ran the initial replay. The differential driver needs additional symbols, so it used the same objects linked without the export filter. The [other Linux targets](results/cross.json) were cross-compiled using Zig CC 0.14.1. Those x86-64, x86 and ARM32 builds were not executed.

## Timing method

The samples below use an Apple M2, macOS 26.6.2, Apple Clang 21.0.0 and the makefile's default release optimization flags. Both libraries use the default PSG, the same deployment target and the same version string. The driver runs the single-player core without a graphical frontend and requires a video frame and 735 stereo samples per emulated frame. Each measurement uses a fresh process. The initial warm-up pair is excluded.

For each pair the reduction is `100 × (1 − candidate CPU time / baseline CPU time)`. The table reports the median and the middle half of the paired reductions. Each test balances the two execution orders. Each initial window of 3,117 frames has 20 pairs. The next 18,000 frames have 12 pairs. Ten additional short pairs use the baseline on both sides to estimate noise. Negative values mean higher measured CPU time. CPU frequency, workload and execution order can influence these results. Do not add the independent percentages or use them to predict whole-application CPU usage.

| Isolated change | Replay | First 3,117 frames | Next 18,000 frames | Baseline control, short |
| --- | --- | ---: | ---: | ---: |
| [Video](results/video.json) | Balloon Master | 28.0% (27.8% to 28.2%) | 29.6% (22.2% to 34.5%) | −0.2% (−0.2% to −0.1%) |
| [Z80](results/z80.json) | Phantasy Star BR | 22.8% (20.6% to 25.0%) | 25.3% (18.8% to 32.9%) | 1.2% (−1.3% to 2.9%) |
| [Z80 control](results/z80-control.json) | Balloon Master | 0.6% (−2.8% to 5.6%) | 0.4% (−7.5% to 8.1%) | −0.1% (−2.2% to 0.4%) |
| [Mixer](results/mixer.json) | Balloon Master | 5.5% (1.6% to 11.0%) | −0.1% (−8.7% to 8.8%) | 0.2% (−0.5% to 3.1%) |
| [FM continuous](results/fm.json) | Balloon Master | 0.0% (−5.4% to 6.7%) | −5.0% (−7.4% to 4.9%) | −0.2% (−1.7% to 0.1%) |
| [FM after reload](results/fm-reload.json) | Balloon Master | −1.0% (−3.3% to 1.5%) | 19.1% (10.9% to 25.3%) | −0.2% (−2.2% to 1.4%) |

The first window of the FM reload test ends before restoration. The mixer reduced calls, with no clear long-window CPU benefit in this replay. The Z80 control did not enter the polling shortcut. The FM control did not enter the idle path. See the linked raw reports for order splits and individual samples.
