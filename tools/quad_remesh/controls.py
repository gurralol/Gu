# SPDX-License-Identifier: GPL-2.0-or-later
"""Write shared Sienna control cases for the quad remeshing benchmarks.

Run with the portrait.obj exported by fixtures.py and an output directory.
Each JSON file is a separate fourth argument after input, output and count.
Use 5,000 quads for paint, groups and strokes, 4,999 for the strict tests.
"""
import argparse
import json
from pathlib import Path


# The local XZ paths of Sienna's visible strokes in tools/sculpt_dev/studies.py.
LOWER_LID = ((.183, .175), (.29, .137), (.42, .17))
BROW = ((.119, .412), (.31, .475), (.53, .416))


def read_obj(path):
    points, faces = [], []
    with path.open() as obj:
        for line in obj:
            if line.startswith("v "):
                points.append(tuple(map(float, line.split()[1:])))
            elif line.startswith("f "):
                faces.append(tuple(int(v) - 1 for v in line.split()[1:]))
    return points, faces


def stroke(path, points, faces):
    """Project from the front (-Y), sampling the visible surface, not the brush plane."""
    samples = [(ax + (bx - ax) * i / 4, az + (bz - az) * i / 4)
               for (ax, az), (bx, bz) in zip(path, path[1:]) for i in range(4)]
    samples.append(path[-1])
    depths = [float("inf")] * len(samples)
    for a, b, c in faces:
        ax, ay, az = points[a]
        bx, by, bz = points[b]
        cx, cy, cz = points[c]
        if max(ax, bx, cx) < path[0][0] or min(ax, bx, cx) > path[-1][0]:
            continue
        det = (bx - ax) * (cz - az) - (cx - ax) * (bz - az)
        if det == 0:
            continue
        for i, (x, z) in enumerate(samples):
            u = ((x - ax) * (cz - az) - (z - az) * (cx - ax)) / det
            v = ((bx - ax) * (z - az) - (bz - az) * (x - ax)) / det
            if u >= 0 and v >= 0 and u + v <= 1:
                depths[i] = min(depths[i], ay + u * (by - ay) + v * (cy - ay))
    if max(depths) >= 0:
        raise ValueError("Sienna stroke missed the front of the portrait")
    return [(x, y, z) for (x, z), y in zip(samples, depths)]


def eye_patch(x, y, z):
    """Two mirrored elliptical regions. Return the X sign, or zero outside."""
    if y < 0 and ((abs(x) - .31) / .18)**2 + ((z - .20) / .11)**2 <= 1:
        return 1 if x > 0 else -1
    return 0


def write_controls(source, output):
    points, faces = read_obj(source)
    output.mkdir(parents=True, exist_ok=True)

    def save(name, **settings):
        with (output / (name + ".json")).open("w") as file:
            json.dump(settings, file, allow_nan=False, separators=(",", ":"))
            file.write("\n")

    save("strict", strict=True)
    save("symmetry-strict", symmetry=True, strict=True)
    lid = stroke(LOWER_LID, points, faces)
    brow = stroke(BROW, points, faces)
    for percent in (0, 50, 100):
        save(f"guide-{percent}", guides=[{"points": lid, "strength": percent / 100}])
    save("brow", guides=[{"points": brow, "strength": 1.0}])

    # Label only the positive X orbit to isolate Face Set influence.
    groups = []
    for a, b, c in faces:
        center = [sum(axis) / 3 for axis in zip(points[a], points[b], points[c])]
        groups.append(2 if eye_patch(*center) == 1 else 1)
    save("groups", groups=groups)
    patches = [eye_patch(*p) for p in points]
    for sign, side in ((1, "positive"), (-1, "negative")):
        save("density-" + side, density=[2.0**(sign * patch) for patch in patches])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("portrait", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_controls(args.portrait, args.output)
