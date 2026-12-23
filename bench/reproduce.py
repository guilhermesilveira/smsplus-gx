#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check or time one proposed change relative to the same upstream revision."""

import argparse
import datetime
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = "ebb3fe198834b655162aed6a58cba270ff3de508"
HARNESS = "1fad5a3653f652c02e9edcab6266ce71da98fe07"
CANDIDATES = {
    "video": "a5a6c8d22453ef2007f9a1051811e3e9f8d700b4",
    "z80": "9ba5a672f4aabd602f9084c6738051d798028aa5",
    "mixer": "26dafa4660aeddae77ba5cc7055701beff21cd6b",
    "fm": "37886f5782de34d5748e2ece067889a862151769",
}
MAC = sys.platform == "darwin"
CC = "clang" if MAC else "cc"


def command(*args, cwd=None, data=None):
    return subprocess.run(
        args, cwd=cwd, input=data, stdout=subprocess.PIPE, check=True
    ).stdout


def extract(repo, revision, output, *paths):
    output.mkdir()
    data = command("git", "-C", repo, "archive", revision, *paths)
    command("tar", "xf", "-", "-C", output, data=data)


def inject(file, before, after):
    text = file.read_text()
    if text.count(before) != 1:
        raise ValueError("Expected exactly one marker in " + file.name)
    file.write_text(text.replace(before, after))


def count_activity(work, part, file):
    """Add one event counter to a disposable candidate, never a timed build."""
    probes = {
        "z80": ("polling_iterations", "Z80.icount -= 29 * loops;", "loops"),
        "mixer": ("audio_batches", "snd.done_so_far = samples_due;", "1"),
        "fm": (
            "idle_samples",
            "memset(buf[0], 0, samples * sizeof(*buf[0]));",
            "samples",
        ),
    }
    name, statement, amount = probes[part]
    file.write_text("#include <stdint.h>\nuint64_t replay_hits;\n" + file.read_text())
    inject(file, statement, statement + " replay_hits += " + amount + ";")
    driver = work / "tests/bench/compare.c"
    marker = "    unsigned changed = 0, non_silent = 0, modes[256] = {0};"
    inject(
        driver,
        marker,
        marker
        + '\n    uint64_t *hits = symbol(machine + 1, "replay_hits"), total = 0;',
    )
    marker = "        if (frame >= ROUTE_FRAMES) memcpy(prev, machine[0].video, sizeof(prev));"
    inject(
        driver,
        marker,
        marker
        + "\n        if (frame == ROUTE_FRAMES) *hits = 0;\n        if (frame == TOTAL) total = *hits;",
    )
    marker = r'    printf("\"state_bytes\":'
    inject(
        driver,
        marker,
        r'    printf("\"'
        + name
        + r'_extended\":%llu,", (unsigned long long)total);'
        + "\n"
        + marker,
    )


def build_core(target, revision, psg, probe=None):
    extract(
        ROOT,
        revision,
        target,
        "Makefile.libretro",
        "Makefile.common",
        "link.T",
        "source",
    )
    if probe:
        count_activity(target.parent, probe[0], target / probe[1])
    # Keep the normal release flags. Export internals for the differential
    # driver, and set the same libretro version string on both sides.
    make = [
        "make",
        "-s",
        "-j2",
        "-f",
        "Makefile.libretro",
        "CC=" + CC,
        "LD=" + CC,
        "SOUND_ENGINE=" + psg,
        'GIT_VERSION=" replay"',
    ]
    if MAC:
        make += [
            "platform=osx",
            "MINVERSION=-mmacosx-version-min=11.0",
            "SHARED=-dynamiclib -Wl,-install_name,@rpath/smsplus_libretro.dylib",
            "TARGET=smsplus_libretro.dylib",
        ]
    else:
        make += ["platform=unix", "SHARED=-shared -Wl,--no-undefined"]
    # The makefile also queries Git while reading command line overrides.
    git_dir = (
        command("git", "-C", ROOT, "rev-parse", "--absolute-git-dir").decode().strip()
    )
    subprocess.run(
        make,
        cwd=target,
        env={**os.environ, "GIT_DIR": git_dir},
        check=True,
        stdout=subprocess.DEVNULL,
    )
    lib = target / ("smsplus_libretro.dylib" if MAC else "smsplus_libretro.so")
    if MAC:
        command("codesign", "--verify", lib)
    expected = (
        b"SN76489_Update" if psg == "maxim_sn76489" else b"sn76489_execute_samples"
    )
    if expected not in command("nm", "-g", lib):
        raise RuntimeError("Unexpected PSG in " + str(lib))
    return lib


def drivers(work, psg):
    flags = ["-std=gnu11", "-O3", "-Isource/ports/libretro/libretro-common/include"]
    link = []
    if not MAC:
        flags += ["-DRTLD_FIRST=0"]
        link += ["-ldl"]
    tests = work / "tests/bench"
    command(
        CC,
        *flags,
        tests / "measure.c",
        "-o",
        work / "measure",
        *link,
        cwd=work / "base",
    )
    flags += [
        "-Isource",
        "-Isource/ports/libretro",
        "-Isource/cpu_cores/z80",
        "-Isource/sound",
        "-Isource/sound/" + psg,
        "-Isource/sound_output",
        "-D__LIBRETRO__",
        "-DLSB_FIRST",
        "-DUSE_Z80",
        "-DNOZIP_SUPPORT",
    ]
    if psg == "maxim_sn76489":
        flags += ["-DMAXIM_PSG", "-Dsn76489_t=SN76489_Context"]
    command(
        CC,
        *flags,
        tests / "compare.c",
        "-o",
        work / "compare",
        *link,
        cwd=work / "base",
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("part", choices=CANDIDATES)
    cli.add_argument(
        "--harness", required=True, type=Path, help="Full smsplus-gx-crabemu clone"
    )
    cli.add_argument(
        "--psg", choices=["maxim_sn76489", "crabemu_sn76489"], default="maxim_sn76489"
    )
    cli.add_argument("--mode", choices=["verify", "count", "full"], default="verify")
    cli.add_argument(
        "--reload",
        action="store_true",
        help="Reload each core's own state after frame 3117",
    )
    cli.add_argument("--output", type=Path, required=True)
    for opt in ["balloon", "br", "mod", "vdp", "zex"]:
        cli.add_argument("--" + opt, type=Path)
    args = cli.parse_args()
    if not (MAC or sys.platform == "linux") or sys.byteorder != "little":
        cli.error("Use a little-endian macOS or Linux host")
    if args.output.exists() or args.output.is_symlink():
        cli.error("Choose a new output path")
    rev = CANDIDATES[args.part]
    with tempfile.TemporaryDirectory(prefix="sms-replay-") as d:
        work = Path(d)
        extract(args.harness, HARNESS, work / "tests", "bench")
        sys.path.insert(0, str(work / "tests/bench"))
        import run
        import check

        changes = (
            command("git", "-C", ROOT, "diff", "--name-only", BASE, rev)
            .decode()
            .splitlines()
        )
        if changes != [run.CHANGES[args.part]]:
            raise ValueError("Unexpected source changes")
        games = {}
        for name, expected in run.GAMES.items():
            rom = getattr(args, name)
            if rom:
                if (
                    not rom.is_file()
                    or rom.stat().st_size > 524288
                    or run.digest(rom) != expected
                ):
                    cli.error("Unexpected input for --" + name)
                games[name] = rom.resolve()
        suites = {}
        for name in run.TESTS:
            archive = args.vdp if name == "vdp" else args.zex
            if archive:
                suites[name] = run.read_test(archive, name, work)
        if not (games or suites):
            cli.error("Specify a replay or test suite")
        if args.mode == "count" and (args.part == "video" or not games):
            cli.error("Use count with z80, mixer or fm and a replay")
        if not games and (args.reload or args.mode == "full"):
            cli.error("Timing and state reloads require a replay")
        libs = [
            build_core(work / "base", BASE, args.psg),
            build_core(
                work / "candidate",
                rev,
                args.psg,
                (args.part, changes[0]) if args.mode == "count" else None,
            ),
        ]
        drivers(work, args.psg)
        report = {
            "utc": datetime.datetime.now(datetime.timezone.utc).isoformat(
                timespec="seconds"
            ),
            "base": BASE,
            "candidate": rev,
            "harness": HARNESS,
            "source": changes[0],
            "os": platform.system(),
            "version": platform.mac_ver()[0] if MAC else platform.release(),
            "machine": platform.machine(),
            "compiler": command(CC, "--version").decode().splitlines()[0],
            "psg": args.psg,
            "reload": args.reload,
            "mode": args.mode,
            "inputs_sha256": {k: run.digest(p) for k, p in {**games, **suites}.items()},
            "results": {},
        }
        for key, rom in games.items():
            result = run.measure(
                work,
                libs,
                key,
                rom,
                "full" if args.mode == "full" else "verify",
                reload=args.reload,
            )
            v = result["verification"]
            required = {
                "verified_frames" if args.reload else "continuous_frames": 21117,
                "cross_load_frames": 120,
                "z80_fixtures": 32256,
                "audio_fixtures": 32,
                "video_fixtures": 128,
            }
            if not required.items() <= v.items():
                raise ValueError("Incomplete replay")
            if args.mode == "full":
                for phase, count in [("short", 20), ("extended", 12), ("noise", 10)]:
                    check.check_phase(result, phase, count)
            report["results"][key] = result
        for key, rom in suites.items():
            result = json.loads(command(work / "compare", *libs, rom, key))
            if result["passed"] != (55 if key == "vdp" else 79):
                raise ValueError(key + " failed")
            report["results"][key] = result
        with args.output.open("x") as f:
            json.dump(report, f, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
