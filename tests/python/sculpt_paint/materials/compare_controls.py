# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare warm interactive runs to a frozen control. Use system Python, no Blender required."""
import argparse
import json
import math
from pathlib import Path
import statistics


def load(path):
    report = json.loads(path.read_text())
    m = report["measurements"]
    device = report["device"]
    if report["case"] != "interactive" or m["events"] != 65:
        raise ValueError(f"{path} is not a 65-sample stroke benchmark")
    if len(m["stroke_swap_ms"]) != 5 or not all(math.isfinite(x) and x > 0 for x in m["stroke_swap_ms"]):
        raise ValueError(f"{path} needs five valid warm samples")
    return (report["size"], m["channels"], device["renderer"], device["backend"], device["driver"]), report


def compare(baseline, runs):
    key, control = load(baseline)
    old = statistics.median(control["measurements"]["stroke_swap_ms"])
    print(f"{key[0]} px, {key[1]} channels. Control {control['build']} median {old:.2f} ms")
    samples = []
    passed = True
    for path in runs:
        current_key, run = load(path)
        if current_key != key:
            raise ValueError(f"{path} uses a different workload, GPU, backend or driver")
        values = run["measurements"]["stroke_swap_ms"]
        new = statistics.median(values)
        slow = new > old * 1.05
        print(f"{'FAIL' if slow else 'PASS'} {run['build']} {path.name} {new:.2f} ms ({(new/old-1):+.2%})")
        passed &= not slow
        samples.extend(values)
    print(f"Pooled median {statistics.median(samples):.2f} ms across {len(samples)} strokes")
    return passed


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('runs', type=Path, nargs='+')
    args = parser.parse_args()
    raise SystemExit(0 if compare(args.baseline, args.runs) else 1)
