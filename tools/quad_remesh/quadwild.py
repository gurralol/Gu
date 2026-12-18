# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare QuadWild-BiMDF v0.0.2 (eef4fc390f071c4194196b0bea3b6fc243893adf).

Use the organic preset and LEMON solver from https://github.com/cgg-bern/quadwild-bimdf.
Set QUADWILD_ROOT to the source directory and QUADWILD_BIN to the binary directory.
Apply quadwild_spacing.patch in that checkout before compiling quad_from_patches.
It adds a missing success return and optional patch spacing factors. Disable
QUADRETOPOLOGY_WITH_GUROBI and SATSUMA_ENABLE_BLOSSOM5.
Build cli_trace as well for stroke and Face Set trials. These experiments use
Euclidean distance on single-surface fixtures, so nearby folds can interfere.
With CMake 4 set CMP0048 to NEW in libs/lemon/CMakeLists.txt, pass
-DCMAKE_POLICY_VERSION_MINIMUM=3.10 and point GMM_INCLUDE_DIR at the headers
of GMM 5.4.2. The reference build uses GCC 15 and Release with -O1 -DNDEBUG
and -Wno-template-body for vcglib's unused PLY importer templates.
Pass --artifacts with a new directory to retain the tracing mesh, partitions and
all calibration attempts for inspection. With compare.py set QUADWILD_ARTIFACTS
to the parent directory for these files. Each normal run produces one result.
"""
import argparse
import filecmp
from itertools import product
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def mesh(path, size):
    points, faces = [], []
    with path.open() as src:
        for line in src:
            if line.startswith("v "):
                p = tuple(map(float, line.split()[1:4]))
                if len(p) != 3 or not all(map(math.isfinite, p)):
                    raise ValueError(f"{path}: invalid coordinate")
                points.append(p)
            elif line.startswith("f "):
                face = tuple(int(item.split('/')[0]) - 1 for item in line.split()[1:])
                if len(face) != size or len(set(face)) != size or min(face) < 0 or max(face) >= len(points):
                    raise ValueError(f"{path}: invalid face {face}")
                faces.append(face)
    if not faces:
        raise ValueError(f"{path}: no faces")
    return points, faces


def vector(a, b):
    return tuple(y - x for x, y in zip(a, b))


def cross(u, v):
    x, y, z = u
    i, j, k = v
    return y * k - z * j, z * i - x * k, x * j - y * i


def normal(a, b, c):
    return cross(vector(a, b), vector(a, c))


def triangle_area(a, b, c):
    return .5 * math.hypot(*normal(a, b, c))


def guide_segments(source, controls):
    for guide in controls.get("guides", []):
        points = guide["points"]
        if len(points) < 2 or any(len(p) != 3 or not all(map(math.isfinite, p)) for p in points):
            raise ValueError("Invalid guide")
        for a, b in zip(points, points[1:]):
            yield a, b, guide.get("strength", 1.0)
    if controls.get("groups"):
        points, triangles = mesh(source, 3)
        neighbors = {}
        for tri, label in zip(triangles, controls["groups"], strict=True):
            for a, b in zip(tri, tri[1:] + tri[:1]):
                previous = neighbors.pop((b, a), None)
                if previous is None:
                    neighbors[a, b] = label
                elif previous != label:
                    yield points[a], points[b], controls.get("group_strength", .6)


def steer_field(work, segments, target):
    """Blend soft controls into the prepared four-way directions before tracing."""
    points, faces = mesh(work / "input_rem.obj", 3)
    field = work / "input_rem.rosy"
    count, degree, *rows = field.read_text().splitlines()
    if int(count) != len(faces) or int(degree) != 4 or len(rows) != len(faces):
        raise ValueError("Field does not match prepared triangles")
    radius = math.sqrt(sum(triangle_area(*(points[i] for i in tri)) for tri in faces) / target)
    strokes = []
    for a, b, strength in segments:
        if not 0 <= strength <= 1:
            raise ValueError("Invalid guide strength")
        if a != b and strength:
            strokes.append((a, vector(a, b), math.dist(a, b), strength))
    for i, tri in enumerate(faces):
        xyz = [points[index] for index in tri]
        center = tuple(sum(axis) / 3 for axis in zip(*xyz))
        weight, direction = 0, None
        for p, d, length, strength in strokes:
            if math.dist(p, center) > radius + length:
                continue
            t = max(0, min(1, math.sumprod(vector(p, center), d) / (length * length)))
            distance = math.dist(center, tuple(x + t * y for x, y in zip(p, d)))
            w = strength * max(0., 1 - distance / radius)
            if w > weight:
                weight, direction = w, d
        if direction is None:
            continue
        # A quarter turn describes the same cross. Take the nearest equivalent axis.
        u = tuple(map(float, rows[i].split()))
        v = cross(normal(*xyz), u)
        scale = math.hypot(*v)
        if not scale:
            raise ValueError("Degenerate direction field on prepared mesh")
        v = tuple(x / scale for x in v)
        angle = math.remainder(math.atan2(math.sumprod(v, direction), math.sumprod(u, direction)), math.pi / 2)
        angle *= weight
        rows[i] = " ".join(f"{math.cos(angle) * x + math.sin(angle) * y:.9g}" for x, y in zip(u, v))
    field.write_text("\n".join((count, degree, *rows)) + "\n")


def patch_spacing(source, paint, prepared, areas, cell_size, patch_path):
    """Approximate vertex paint by one area-weighted density per traced patch."""
    points, _ = mesh(source, 3)
    if len(paint) != len(points) or any(not .5 <= value <= 2 for value in paint):
        raise ValueError("Expected one density multiplier in [0.5, 2] per source vertex")
    vertices, triangles = prepared
    count, *patches = map(int, patch_path.read_text().split())
    if count != len(triangles) or len(patches) != count or min(patches) < 0:
        raise ValueError("Invalid patch labels")

    # Nearest vertex projection for the comparison fixtures. Search all points
    # if the nearest hit is too far to guarantee it lies in these 27 cells.
    def cell(p):
        return tuple(math.floor(x / cell_size) for x in p)

    cells = {}
    for i, p in enumerate(points):
        cells.setdefault(cell(p), []).append(i)
    weights = []
    for p in vertices:
        x, y, z = cell(p)
        candidates = (i for a, b, c in product((-1, 0, 1), repeat=3)
                      for i in cells.get((x + a, y + b, z + c), ()))
        distance, nearest = min(((math.dist(p, points[i]), i) for i in candidates), default=(math.inf, 0))
        if distance > cell_size:
            nearest = min(range(len(points)), key=lambda i: math.dist(p, points[i]))
        weights.append(paint[nearest])

    weighted = [0.0] * (1 + max(patches))
    totals = [0.0] * len(weighted)
    for patch, tri, area in zip(patches, triangles, areas):
        weighted[patch] += area * sum(weights[i] for i in tri) / 3
        totals[patch] += area
    # At equal total count, spacing varies inversely with the square root of density.
    mean = sum(weighted) / sum(totals)
    return [math.sqrt(mean * a / w) if w else 1.0 for a, w in zip(totals, weighted)]


def remesh(source, target, controls, work, prepared=None):
    root = Path(os.environ.get("QUADWILD_ROOT", "/tmp/bp-quadwild/source"))
    binaries = Path(os.environ.get("QUADWILD_BIN", "/tmp/bp-quadwild/build/Build/bin")).resolve()
    shutil.copytree(root / "config", work / "config")
    shutil.copyfile(source, work / "input.obj")
    env = os.environ.copy()
    env.pop("BP_QUADWILD_EDGE_FACTORS", None)
    # Stop at tracing. The standalone second program supports the open flow solver.
    segments = list(guide_segments(source, controls))
    if prepared:
        if not filecmp.cmp(source, prepared / "input.obj", shallow=False):
            raise ValueError("The prepared surface came from a different input")
        for suffix in ("obj", "sharp", "rosy"):
            shutil.copyfile(prepared / f"input_rem.{suffix}", work / f"input_rem.{suffix}")
        print("Reusing prepared surface and field for control trial", flush=True)
    else:
        stage = "1" if segments else "2"
        subprocess.run([binaries / "quadwild", "input.obj", stage, "config/prep_config/basic_setup_Organic.txt"],
                       cwd=work, env=env, check=True)
    if segments:
        steer_field(work, segments, target)
    if segments or prepared:
        subprocess.run([binaries / "cli_trace", "input_rem"], cwd=work, env=env, check=True)
    traced = work / "input_rem_p0.obj"
    vertices, triangles = mesh(traced, 3)
    areas = [triangle_area(*(vertices[i] for i in tri)) for tri in triangles]
    length = sum(math.dist(vertices[tri[i]], vertices[tri[i - 1]])
                 for tri in triangles for i in range(3)) / (3 * len(triangles))
    if length <= 0 or sum(areas) <= 0:
        raise ValueError("Degenerate tracing mesh")
    if controls.get("density"):
        factors = patch_spacing(source, controls["density"], (vertices, triangles), areas,
                                length, traced.with_suffix(".patch"))
        (work / "spacing.txt").write_text("".join(f"{value}\n" for value in factors))
        env["BP_QUADWILD_EDGE_FACTORS"] = "spacing.txt"

    # QuadWild multiplies the tracing mesh's average triangle edge by scaleFact.
    scale = math.sqrt(sum(areas) / target) / length
    config = (work / "config/main_config/flow_noalign_lemon.txt").read_text()
    strict = controls.get("strict")
    for attempt in range(3 if strict else 1):
        setup = work / f"setup_{attempt}.txt"
        setup.write_text(config.replace("scaleFact 1\n", f"scaleFact {scale:.10g}\n"))
        run = subprocess.run([binaries / "quad_from_patches", traced.name, str(attempt), setup.name],
                             cwd=work, env=env, check=True, stdout=subprocess.PIPE, text=True)
        print(run.stdout, end="")
        if controls.get("density") and "Applied patch spacing factors:" not in run.stdout:
            raise RuntimeError("Rebuild quad_from_patches with quadwild_spacing.patch")
        result = mesh(work / f"{traced.stem}_{attempt}_quadrangulation_smooth.obj", 4)
        actual = len(result[1])
        print(f"Attempt {attempt + 1}: scale={scale:.8g} target={target} actual={actual}", flush=True)
        if not strict or actual <= target:
            return result
        scale *= math.sqrt(actual / (target * .98))
    raise RuntimeError("No result within the strict limit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("count", type=int)
    parser.add_argument("controls", type=Path, nargs="?")
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--prepared", type=Path, help="Reuse an automatic run's artifacts for controls only")
    args = parser.parse_args()
    if args.count <= 0 or args.source.resolve() == args.output.resolve():
        parser.error("Use a positive count and separate input and output paths")
    controls = json.loads(args.controls.read_text()) if args.controls else {}
    if args.prepared and not args.controls:
        parser.error("Automatic comparisons must include preparation")
    if controls.get("symmetry"):
        parser.error("This adapter has no symmetry mode")
    artifacts = args.artifacts
    if not artifacts and os.environ.get("QUADWILD_ARTIFACTS"):
        artifacts = Path(os.environ["QUADWILD_ARTIFACTS"]) / args.output.stem
    with tempfile.TemporaryDirectory() as tmp:
        work = artifacts or Path(tmp)
        if artifacts:
            work.mkdir(parents=True)
        points, quads = remesh(args.source, args.count, controls, work, args.prepared)
    with args.output.open("w") as out:
        for p in points:
            out.write("v %.9g %.9g %.9g\n" % p)
        for face in quads:
            out.write("f %d %d %d %d\n" % tuple(i + 1 for i in face))


if __name__ == "__main__":
    main()
