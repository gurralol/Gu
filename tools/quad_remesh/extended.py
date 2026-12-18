# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the opt-in QuadriFlow candidate on a triangle OBJ from fixtures.py.

Requires the Linux x64 BlendPhys Release build's two static libraries. Applies
extended.patch only to temporary source copies, leaving Blender intact. Controls
JSON supports per-vertex density, guides [{points: [[x,y,z],...], strength: 1}],
guide_radius in object units, per-triangle groups and group_strength. Precomputed
guide_directions, guide_weights, group_directions and group_weights are flat.
"""
import argparse
from array import array
import json
import math
import os
from pathlib import Path
import struct
import subprocess


ROOT = Path(__file__).resolve().parents[2]


def build():
    build_dir = Path(os.environ.get("BLENDPHYS_TEST_BUILD", ROOT.parent / "build_blendphys"))
    out = Path("/tmp/bp-extended")
    out.mkdir(exist_ok=True, mode=0o700)
    if out.is_symlink() or out.stat().st_uid != os.getuid() or out.stat().st_mode & 0o002:
        raise PermissionError(out)
    from tempfile import TemporaryDirectory
    from shutil import copyfile
    binary = out / "isolated"
    here = Path(__file__).resolve()
    patch = here.with_suffix(".patch")
    driver = here.with_suffix(".cc")
    files = ("intern/quadriflow/quadriflow_capi.cpp", "intern/quadriflow/quadriflow_capi.hpp",
             "extern/quadriflow/src/parametrizer-flip.cpp", "extern/quadriflow/src/parametrizer.hpp")
    libs = [build_dir / "lib" / f"lib{name}.a" for name in ("extern_quadriflow", "bf_intern_guardedalloc")]
    dependencies = [ROOT / f for f in files] + libs + [here, driver, patch]
    if not binary.exists() or any(p.stat().st_mtime > binary.stat().st_mtime for p in dependencies):
        with TemporaryDirectory(dir=out) as folder:
            temp = Path(folder)
            for f in files:
                (temp / f).parent.mkdir(exist_ok=True, parents=True)
                copyfile(ROOT / f, temp / f)
            subprocess.run(["git", "apply", patch], cwd=temp, check=True)
            intern = temp / "intern/quadriflow"
            extern = temp / "extern/quadriflow/src"
            sources = [intern / "quadriflow_capi.cpp", intern / "quadriflow_organic.cpp",
                       extern / "parametrizer-flip.cpp", driver]
            subprocess.run(["c++", "-I", intern, "-I", extern, "-Iintern/guardedalloc",
                            "-isystem", "extern/quadriflow/src", "-isystem", "lib/linux_x64/eigen/include/eigen3",
                            "-funsigned-char", "-ffp-contract=off", "-march=x86-64-v2", "-std=c++20",
                            "-O3", "-DNDEBUG", "-Wall", "-Wextra", "-Wno-sign-compare", "-Wno-unused-parameter",
                            *sources, *libs, "-o", temp / "candidate"], cwd=ROOT, check=True)
            (temp / "candidate").replace(binary)
    return binary


def pack_controls(path, settings, target):
    xyz = []
    area = 0.0
    faces = 0
    with path.open() as source:
        for line in source:
            kind, *items = line.split()
            if kind == "v":
                xyz.append(tuple(map(float, items)))
            elif kind == "f":
                a, b, c = [xyz[int(i)-1] for i in items]
                u, v, w = math.dist(a, b), math.dist(b, c), math.dist(c, a)
                s = (u + v + w) * .5
                area += math.sqrt(max(0., s * (s-u) * (s-v) * (s-w)))
                faces += 1
    guides = settings.get("guides", [])
    groups = settings.get("groups", [])
    radius = settings.get("guide_radius", math.sqrt(area / target))
    data = bytearray(struct.pack("=ffffii", settings.get("adaptivity", .65), settings.get("alignment", .8),
                                 radius, settings.get("group_strength", .6), len(guides), bool(groups)))
    for field in ("density", "guide_directions", "guide_weights", "group_directions", "group_weights"):
        n = len(xyz) * (3 if field.endswith("directions") else 1)
        values = array("f", settings[field]) if field in settings else array("f", [float(field == "density")]) * n
        if len(values) != n or not all(map(math.isfinite, values)):
            raise ValueError(f"{field} needs {n} finite numbers")
        data.extend(values.tobytes())
    for guide in guides:
        points = guide["points"]
        data.extend(struct.pack("=if", len(points), guide.get("strength", 1.)))
        for p in points:
            data.extend(struct.pack("=fff", *p))
    if groups:
        if len(groups) != faces:
            raise ValueError("Provide one Face Set ID per triangle")
        data.extend(array("i", groups).tobytes())
    return data


def half_portrait(source, output):
    """Clip the closed benchmark portrait on X. Retain one seam index per cut edge."""
    from controls import read_obj
    points, faces = read_obj(source)
    snapped = [(0. if abs(x) < 1e-6 else x, y, z) for x, y, z in points]
    vertices, triangles, indices = [], [], {}

    def add(key, point):
        if key not in indices:
            vertices.append(point)
            indices[key] = len(vertices)
        return indices[key]

    for face in faces:
        polygon = []
        for i, j in zip(face, face[1:] + face[:1]):
            a, b = snapped[i], snapped[j]
            if a[0] >= 0:
                polygon.append(add(i, a))
            if a[0] * b[0] < 0:
                t = a[0] / (a[0] - b[0])
                p = (0., a[1] + t*(b[1]-a[1]), a[2] + t*(b[2]-a[2]))
                polygon.append(add((min(i, j), max(i, j)), p))
        for j in range(2, len(polygon)):
            triangles.append((polygon[0], polygon[j-1], polygon[j]))
    with output.open("w") as out:
        for v in vertices:
            out.write("v %.9g %.9g %.9g\n" % v)
        for f in triangles:
            out.write("f %d %d %d\n" % f)


def mirror_portrait(source, output):
    """Mirror an open hemisphere, welding only its known boundary cycle."""
    from controls import read_obj
    points, faces = read_obj(source)
    edges = {(a, b) for f in faces for a, b in zip(f, f[1:] + f[:1])}
    rim = {a for a, b in edges if (b, a) not in edges}
    if not rim or any(abs(points[v][0]) > .01 for v in rim):
        raise ValueError("Hemisphere boundary is off the symmetry plane")
    vertices = []
    reflected = []
    for i, (x, y, z) in enumerate(points):
        if i not in rim and x <= 0:
            raise ValueError("Hemisphere crosses the symmetry plane")
        vertices.append((0. if i in rim else x, y, z))
    for i, (x, y, z) in enumerate(points):
        if i in rim:
            reflected.append(i)
        else:
            reflected.append(len(vertices))
            vertices.append((-x, y, z))
    with output.open("w") as out:
        for v in vertices:
            out.write("v %.9g %.9g %.9g\n" % v)
        for f in faces:
            out.write("f %d %d %d %d\n" % tuple(v+1 for v in f))
            out.write("f %d %d %d %d\n" % tuple(reflected[v]+1 for v in reversed(f)))


def strict_case(binary, source, output, maximum, symmetry, env):
    """Exercise final-count rejection on the unpainted closed benchmark portrait."""
    from tempfile import TemporaryDirectory
    from shutil import copyfile
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if symmetry:
            half_portrait(source, tmp / "half.obj")
            source = tmp / "half.obj"
        budget = maximum // (2 if symmetry else 1)
        request = budget
        for _ in range(3):
            candidate = tmp / "candidate.obj"
            result = subprocess.run([binary, source, candidate, str(request)], env=env)
            if result.returncode:
                raise RuntimeError("No valid candidate")
            with candidate.open() as f:
                actual = sum(line.startswith("f ") for line in f)
            if actual <= budget:
                if symmetry:
                    mirror_portrait(candidate, output)
                else:
                    copyfile(candidate, output)
                return
            request = max(1, int(.95 * request * budget / actual))
        raise RuntimeError("No valid candidate within the strict maximum")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("target", type=int)
    parser.add_argument("controls", nargs="?", type=Path)
    args = parser.parse_args()
    env = os.environ.copy()
    env.pop("BP_QUAD_FIELDS", None)
    payload = None
    if args.controls:
        settings = json.loads(args.controls.read_text())
        if settings.get("strict"):
            if set(settings) - {"strict", "symmetry"}:
                parser.error("The strict portrait probe expects an unpainted fixture")
            strict_case(build(), args.input, args.output, args.target, settings.get("symmetry"), env)
            raise SystemExit(0)
        if settings.get("symmetry"):
            parser.error("Only the strict portrait probe exercises symmetry")
        payload = pack_controls(args.input, settings, args.target)
        env["BP_QUAD_FIELDS"] = "1"
    result = subprocess.run([build(), args.input, args.output, str(args.target)], input=payload, env=env)
    raise SystemExit(result.returncode)
