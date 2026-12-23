#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Optional balanced timings of the standalone Z80 and PSG workloads."""

import json
from pathlib import Path
import platform
from statistics import quantiles
import subprocess
import sys
from reproduce import BASE, CANDIDATES


def measure(binaries, options):
    rows = []
    expected = None
    for i in range(12):
        order = [i % 2, 1 - i % 2]
        values = [None, None]
        for j in order:
            text = subprocess.check_output([binaries[j], *options], text=True)
            state, seconds = text.strip().split(" cpu_s=")
            if expected is None:
                expected = state
            if expected != state:
                raise ValueError("Inconsistent workload or final registers")
            values[j] = float(seconds)
        rows.append({"order": order, "cpu_s": values})
    changes = [100 * (1 - r["cpu_s"][1] / r["cpu_s"][0]) for r in rows]
    return {
        "output": expected,
        "pairs": rows,
        "paired_reduction_pct_q1_q2_q3": [
            round(x, 3) for x in quantiles(changes, n=4, method="inclusive")
        ],
    }


def main():
    directory, compiler = Path(sys.argv[1]), sys.argv[2]
    results = {}
    for name, opts in (
        ("poll", []),
        ("control", ["--control"]),
        ("sparse", ["sparse"]),
        ("dense", ["dense"]),
    ):
        audio = name in ("sparse", "dense")
        prefix = "audio-" if audio else ""
        candidate = CANDIDATES["mixer" if audio else "z80"]
        binaries = [directory / (prefix + rev) for rev in (BASE, candidate)]
        results[name] = {"candidate": candidate, **measure(binaries, opts)}
    print(
        json.dumps(
            {
                "base": BASE,
                "system": platform.system(),
                "machine": platform.machine(),
                "compiler": subprocess.check_output(
                    [compiler, "--version"], text=True
                ).splitlines()[0],
                "results": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
