# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the automatic comparison from system Python. One solver per invocation."""
import argparse
from pathlib import Path
import os
import shutil
import subprocess
import sys

HERE = Path(__file__).parent
CASES = dict(hair=[500, 1000], sleeve=[800, 1600], portrait=[2500, 5000])


def command(solver, src, dst, count):
    if solver == "baseline":
        binary = os.environ.get("BLENDER", str(Path.home() / "Projects/build_blendphys/bin/blender"))
        return [binary, "-b", "--factory-startup", "-noaudio", "--threads", "2",
                "--python-exit-code", "1", "-P", HERE / "stock.py", "--", src, dst, str(count)]
    if solver == "instant":
        return [os.environ["INSTANT_MESHES"], "-t", "2", "-d", "-b", "-f", str(count),
                "-o", dst, src]
    return [sys.executable, HERE / (solver + ".py"), src, dst, str(count)]


def compare(root, solver, name, target):
    folder = root / solver
    folder.mkdir(exist_ok=True)
    label = f"{name}-{target}"
    final = folder / (label + ".obj")
    if final.exists():
        raise FileExistsError(final)
    attempts = []
    count = target
    for i in range(3):
        path = folder / f"{label}-run{i}.obj"
        source = root / "inputs" / (name + ".obj")
        with path.with_suffix(".log").open("x") as log:
            args = ["/usr/bin/time", "-f", "%e %M", "-o", path.with_suffix(".time"),
                    "timeout", "-k", "5", "300", *command(solver, source, path, count)]
            print(args, file=log, flush=True)
            result = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode or not path.exists():
            print("failed", path, flush=True)
            break
        with path.open() as f:
            actual = sum(l.startswith("f ") for l in f)
        print(path.name, count, actual, flush=True)
        if not actual:
            break
        attempts.append((abs(actual-target), path))
        if abs(actual-target) <= target * .05:
            break
        count = round(count * min(2, max(.2, target / actual)))
    if attempts:
        shutil.copyfile(min(attempts)[1], final)
    return bool(attempts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("solver", choices=["baseline", "instant", "openclare", "quadwild", "extended"])
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    cases = {"holdout": [5000]} if args.holdout else CASES
    results = [compare(args.root, args.solver, name, n) for name, sizes in cases.items() for n in sizes]
    sys.exit(0 if all(results) else 1)
