# SPDX-License-Identifier: GPL-2.0-or-later
"""Benchmark openclare's organic preset on triangle OBJs from fixtures.py.

Use openclare-capi-0.44.0-linux-x64.tar.gz from
https://github.com/marcgardent/openclare/releases/tag/v0.44.0.
Archive SHA-256: f40d9223e040863ba8c13e1b236625e35bd978d7c5653bf6d0f51ec94c92604a
Point OPENCLARE_LIBRARY at the extracted lib/libopenclare_capi.so. This adapter
checks the library before loading it and does not install or download anything.

The optional controls JSON comes from controls.py. A guide at full strength
uses the native free curve. Intermediate strengths are an experimental fit
of an existing edge row after remeshing. They preserve connectivity, unlike
the native curve, and the transition at full strength can change the layout.
"""
import argparse
from array import array
import ctypes as c
import hashlib
import heapq
import json
import math
import os
from pathlib import Path
import sys


LIBRARY_SHA256 = "63949e29d8cb99a6159f673773c024819a34391e706d292ee413586516499a04"
DEFAULT_LIBRARY = "/tmp/bp-openclare/openclare-capi-0.44.0-linux-x64/lib/libopenclare_capi.so"


def load_library():
    path = Path(os.environ.get("OPENCLARE_LIBRARY", DEFAULT_LIBRARY)).resolve()
    if hashlib.sha256(path.read_bytes()).hexdigest() != LIBRARY_SHA256:
        raise ValueError(f"Expected openclare 0.44.0 Linux x64 library at {path}")
    lib = c.CDLL(str(path))
    handle, size, text = c.c_void_p, c.c_size_t, c.c_char_p
    floats, indices, flags = map(c.POINTER, (c.c_float, c.c_uint32, c.c_uint8))

    def bind(name, result, *args):
        function = getattr(lib, "openclare_" + name)
        function.restype, function.argtypes = result, args

    bind("remesh", handle, floats, size, indices, size, indices, size, floats, indices,
         indices, size, floats, indices, flags, size, floats, flags, size, text, text, handle, handle)
    bind("result_ok", c.c_int32, handle)
    bind("result_error", text, handle)
    bind("result_report", text, handle)
    for kind in ("vertex", "face", "corner"):
        bind(f"result_{kind}_count", size, handle)
    bind("result_copy_positions", None, handle, floats)
    bind("result_copy_faces", None, handle, indices, indices)
    bind("result_free", None, handle)
    return lib


def read_fixture(path):
    vertices, triangles = array('f'), array('I')
    with path.open() as source:
        for line in source:
            if line.startswith("v "):
                _, x, y, z = line.split()
                vertices.extend((float(x), float(y), float(z)))
            elif line.startswith("f "):
                _, a, b, d = line.split()
                triangles.extend((int(a) - 1, int(b) - 1, int(d) - 1))
    if not triangles or max(triangles) >= len(vertices) // 3 or not all(map(math.isfinite, vertices)):
        raise ValueError("Invalid fixture geometry")
    return ((c.c_float * len(vertices)).from_buffer(vertices),
            (c.c_uint32 * len(triangles)).from_buffer(triangles))


def controls_for_mesh(data, vertex_count, triangle_count):
    density = groups = None
    if data.get("density"):
        weights = data["density"]
        if len(weights) != vertex_count or not all(.5 <= w <= 2 for w in weights):
            raise ValueError("Expected one density multiplier in [0.5, 2] per vertex")
        # openclare interpolates logarithmically with a density contrast of four.
        density = (c.c_float * vertex_count)(*(math.log(w * 2, 4) for w in weights))
    if data.get("groups"):
        if len(data["groups"]) != triangle_count:
            raise ValueError("Expected one group per triangle")
        groups = (c.c_uint32 * triangle_count)(*data["groups"])

    points, sizes, flags, fits = [], [], [], []
    for guide in data.get("guides", []):
        strength = guide.get("strength", 1.0)
        if strength == 0:
            continue
        if not 0 < strength <= 1:
            raise ValueError("Guide strength must be in [0, 1]")
        line = guide["points"]
        if len(line) < 2 or any(len(p) != 3 or not all(map(math.isfinite, p)) for p in line):
            raise ValueError("Invalid guide")
        closed = line[0] == line[-1]
        if strength < 1:
            if closed or data.get("symmetry"):
                raise ValueError("Fractional fit benchmark requires an open stroke without symmetry")
            fits.append((line, strength))
            continue
        if closed:
            line = line[:-1]
        sizes.append(len(line))
        flags.append(4 | int(closed))  # OPENCLARE_CURVE_FREE and optionally CLOSED.
        points.extend(v for point in line for v in point)
    guides = ((c.c_float * len(points))(*points), (c.c_uint32 * len(sizes))(*sizes),
              (c.c_uint8 * len(flags))(*flags), len(sizes)) if sizes else (None, None, None, 0)
    return density, groups, guides, fits


def closest_on_stroke(point, line):
    closest = None
    best = math.inf
    for a, b in zip(line, line[1:]):
        edge = tuple(v - u for u, v in zip(a, b))
        length_sq = sum(d * d for d in edge)
        if not length_sq:
            continue
        t = sum((p - u) * d for u, p, d in zip(a, point, edge)) / length_sq
        q = tuple(u + max(0., min(1., t)) * d for u, d in zip(a, edge))
        distance = math.dist(q, point)
        if distance < best:
            closest, best = q, distance
    return closest, best


def fit_row(points, faces, line, strength):
    """Find a short path near the stroke and pull it partway toward the stroke."""
    neighbors = [set() for _ in points]
    for face in faces:
        for i, j in zip(face, face[1:] + face[:1]):
            neighbors[i].add(j)
            neighbors[j].add(i)
    start, end = (min(range(len(points)), key=lambda i: math.dist(points[i], p))
                  for p in (line[0], line[-1]))
    cost = {start: 0.}
    previous, projected = {}, {}
    queue = [(0., start)]
    while queue:
        penalty, i = heapq.heappop(queue)
        if i == end:
            break
        if penalty != cost[i]:
            continue
        for j in neighbors[i]:
            if j not in projected:
                projected[j] = closest_on_stroke(points[j], line)
            d = penalty + math.dist(points[i], points[j]) + projected[j][1]
            if d < cost.get(j, math.inf):
                cost[j] = d
                previous[j] = i
                heapq.heappush(queue, (d, j))
    if end not in previous:
        raise ValueError("Stroke endpoints must span a connected row")
    projected[start] = closest_on_stroke(points[start], line)
    result = points.copy()
    while True:
        p = points[end]
        q, distance = projected[end]
        shortest = min(math.dist(p, points[j]) for j in neighbors[end])
        t = min(strength, .35 * shortest / max(distance, 1e-12))
        result[end] = tuple(x + (y - x) * t for x, y in zip(p, q))
        if end == start:
            return result
        end = previous[end]


def write_result(lib, result, path, fits):
    positions = (c.c_float * (3 * lib.openclare_result_vertex_count(result)))()
    sizes = (c.c_uint32 * lib.openclare_result_face_count(result))()
    corners = (c.c_uint32 * lib.openclare_result_corner_count(result))()
    lib.openclare_result_copy_positions(result, positions)
    lib.openclare_result_copy_faces(result, sizes, corners)
    if not sizes or any(size != 4 for size in sizes) or len(corners) != 4 * len(sizes):
        raise ValueError("Expected a non-empty all-quad result")
    points = list(zip(*[iter(positions)] * 3))
    faces = list(zip(*[iter(corners)] * 4))
    for line, strength in fits:
        print(f"Post-fit strength {strength}", file=sys.stderr)
        points = fit_row(points, faces, line, strength)
    with path.open("w") as out:
        for xyz in points:
            out.write("v %.9g %.9g %.9g\n" % xyz)
        for face in faces:
            out.write("f %d %d %d %d\n" % tuple(v + 1 for v in face))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("count", type=int)
    parser.add_argument("controls", nargs="?", type=Path)
    args = parser.parse_args()
    if args.count <= 0 or args.source.resolve() == args.output.resolve():
        parser.error("Use a positive count and separate input and output paths")
    data = json.loads(args.controls.read_text()) if args.controls else {}
    lib = load_library()
    vertices, triangles = read_fixture(args.source)
    nv, nt = len(vertices) // 3, len(triangles) // 3
    density, groups, guides, fits = controls_for_mesh(data, nv, nt)
    target = args.count
    for _ in range(3):
        settings = f"quads = {target}\n"
        if data.get("draft"):
            settings += "draft = true\n"
        if data.get("symmetry"):
            settings += "symmetry = x\n"
        result = lib.openclare_remesh(vertices, nv, triangles, nt, None, 0, density, groups, None, 0,
                                      *guides, None, None, 0, b"organic", settings.encode(), None, None)
        try:
            if not lib.openclare_result_ok(result):
                raise RuntimeError(lib.openclare_result_error(result).decode())
            print(lib.openclare_result_report(result).decode(), file=sys.stderr)
            actual = lib.openclare_result_face_count(result)
            if not data.get("strict") or actual <= args.count:
                write_result(lib, result, args.output, fits)
                return
            target = max(1, int(target * args.count / actual * .97))
        finally:
            lib.openclare_result_free(result)
    raise RuntimeError(f"No result within {args.count} quads after three attempts")


if __name__ == "__main__":
    main()
