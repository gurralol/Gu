# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare portrait controls from ROOT/controls/SOLVER/{case}.obj to the same solver at 5k.

Lower angular errors and distances indicate closer alignment. For each probe,
measure the nearest edge running along the path (within 45 degrees), excluding
the transverse rows of the quad grid. Report mean error in degrees and mean
distance in object units. A nearby edge is not proof of an unbroken loop.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from statistics import mean

from controls import eye_patch, read_obj


def direction(a, b):
    length = math.dist(a, b)
    return tuple((v - u) / length for u, v in zip(a, b))


def guide_samples(points):
    for a, b in zip(points, points[1:]):
        for i in range(4):
            yield tuple(u + (v - u) * (i + .5) / 4 for u, v in zip(a, b)), direction(a, b)


def border_samples(source, groups):
    points, faces = read_obj(source)
    # Cancel internal edges of the painted patch. Its boundary is a single loop.
    edges = set()
    for face, group in zip(faces, groups, strict=True):
        if group != 2:
            continue
        for a, b in zip(face, face[1:] + face[:1]):
            if (b, a) in edges:
                edges.remove((b, a))
            else:
                edges.add((a, b))
    following = dict(edges)
    v = min(following)
    ring = []
    for _ in edges:
        ring.append(points[v])
        v = following.pop(v)
    # Average the tangent across nearby triangles to reduce stair-stepping.
    for i, point in enumerate(ring):
        yield point, direction(ring[i-3], ring[(i+3) % len(ring)])


def mesh_edges(points, faces):
    seen = set()
    for face in faces:
        for a, b in zip(face, face[1:] + face[:1]):
            pair = min(a, b), max(a, b)
            if pair in seen:
                continue
            seen.add(pair)
            start, end = points[a], points[b]
            yield (*start, *direction(start, end), math.dist(start, end))


def nearest(edges, sample):
    (x, y, z), (tx, ty, tz) = sample
    best = math.inf
    cosine = None
    for ax, ay, az, dx, dy, dz, length in edges:
        dot = abs(dx * tx + dy * ty + dz * tz)
        if dot * dot < .5:
            continue
        u, v, w = x - ax, y - ay, z - az
        if u*u + v*v + w*w > (best + length)**2:
            continue
        t = min(length, max(0, u * dx + v * dy + w * dz))
        distance = math.hypot(u - t * dx, v - t * dy, w - t * dz)
        if distance < best:
            best, cosine = distance, dot
    if cosine is None:
        raise ValueError("No edges running along probe")
    return math.degrees(math.acos(min(1., cosine))), best


def evaluate(path, probes):
    points, faces = read_obj(path)
    centers = (tuple(map(mean, zip(*(points[v] for v in face)))) for face in faces)
    counts = Counter(eye_patch(*p) for p in centers)
    result = {"faces": len(faces), "positive_x": counts[1], "negative_x": counts[-1]}
    if probes:
        edges = list(mesh_edges(points, faces))
        for name, samples in probes.items():
            angles, distances = zip(*(nearest(edges, probe) for probe in samples))
            result[name] = {"degrees": round(mean(angles), 3), "distance": round(mean(distances), 6)}
    return result


def compare(root, solver):
    cases = root / "controls"
    outputs = cases / solver

    def control(case):
        return json.loads((cases / (case + ".json")).read_text())

    def stroke(case):
        return list(guide_samples(control(case)["guides"][0]["points"]))

    probes = {"lid": stroke("guide-100"), "brow": stroke("brow"),
              "border": list(border_samples(root / "inputs/portrait.obj", control("groups")["groups"]))}
    report = {"automatic": evaluate(root / solver / "portrait-5000.obj", probes)}
    for case, probe in (("guide-0", "lid"), ("guide-50", "lid"), ("guide-100", "lid"),
                        ("brow", "brow"), ("groups", "border"), ("groups-draft", "border"),
                        ("density-positive", None), ("density-negative", None),
                        ("strict", None), ("symmetry-strict", None), ("symmetry-draft", None)):
        path = outputs / (case + ".obj")
        report[case] = evaluate(path, {probe: probes[probe]} if probe else {}) if path.exists() else None
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("solver")
    args = parser.parse_args()
    print(json.dumps(compare(args.root, args.solver), indent=2))
