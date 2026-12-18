# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in Blender with -- <inputs dir> <results.obj>... . No arguments runs self tests."""
from collections import Counter
import json
from pathlib import Path
import sys
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree


def read(path):
    vertices, faces = [], []
    with path.open() as file:
        for line in file:
            if line.startswith("v "):
                vertices.append(tuple(map(float, line.split()[1:4])))
            if line.startswith("f "):
                faces.append(tuple(int(x.split("/")[0])-1 for x in line.split()[1:]))
    return vertices, faces


def components(edges):
    parent = {}

    def root(i):
        parent.setdefault(i, i)
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in edges:
        parent[root(b)] = root(a)
    return len({root(v) for v in parent})


def topology(v, faces):
    assert np.isfinite(v).all() and len(faces)
    if any(len(set(f)) != 4 or len(f) != 4 or min(f) < 0 or max(f) >= len(v) for f in faces):
        raise ValueError("Invalid quad indices")
    edges = Counter((a, b) for f in faces for a, b in zip(f, f[1:] + f[:1]))
    border = [(a, b) for a, b in edges if (b, a) not in edges]
    valence = Counter(a for a, b in edges)
    degree = Counter(a for edge in border for a in edge)
    # Test all four corners against the sum of the oriented triangle normals.
    p = np.asarray(v)[np.array(faces)]
    e = np.roll(p, -1, axis=1)-p
    cross = np.cross(e, np.roll(e, -1, axis=1))
    normal = cross.sum(axis=1)
    dots = np.einsum("ijk,ik->ij", cross, normal)
    bad = np.any(dots <= 0, axis=1)
    return dict(quads=len(faces), parts=components(edges), loops=components(border),
                euler=len(v)-(sum(edges.values())+len(border))//2+len(faces),
                irregular=sum(n != 4 for a, n in valence.items() if not degree.get(a)),
                bad_edges=sum(n != 1 for n in edges.values()) + sum(n != 2 for n in degree.values()),
                bad_corners=int(bad.sum()), loose=len(v)-len(valence.keys() | degree.keys()))


def tree(v, f):
    return BVHTree.FromPolygons(v, f, all_triangles=len(f[0]) == 3)


def intersections(bvh, faces):
    return sum(i < j and not set(faces[i]).intersection(faces[j]) for i, j in bvh.overlap(bvh))


def surface_error(v, bvh):
    # Same deterministic sample for every method regardless of vertex order on the other mesh.
    sample = np.linspace(0, len(v)-1, min(16000, len(v)), dtype=int)
    return float(np.percentile([bvh.find_nearest(v[i])[3] for i in sample], 95))


def subdivide(v, f):
    mesh = bpy.data.meshes.new("Check")
    mesh.from_pydata(v, [], f)
    ob = bpy.data.objects.new("Check", mesh)
    bpy.context.scene.collection.objects.link(ob)
    try:
        ob.modifiers.new("Check", "SUBSURF").levels = 2
        sub = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        return [v.co[:] for v in sub.vertices], [p.vertices[:] for p in sub.polygons]
    finally:
        bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.meshes.remove(mesh)


def alignment(v, f, curve):
    # Average angle to the more closely aligned edge direction, independent of edge order.
    grid = tree(v, f)
    angles = []
    for a, b in zip(curve, curve[1:]):
        a, b = np.array(a), np.array(b)
        for t in (.1, .3, .5, .7, .9):
            idx = grid.find_nearest(a+t*(b-a))[2]
            coords = np.array([v[i] for i in f[idx]])
            d = np.roll(coords, -1, axis=0)-coords
            cosine = np.abs(d @ (a-b))/np.maximum(np.linalg.norm(d, axis=1)*np.linalg.norm(a-b), 1e-14)
            angles.append(np.degrees(np.arccos(np.clip(cosine, 0, 1))).min())
    return float(np.mean(angles))


def landmarks(name, xyz):
    if name == "hair":
        return [xyz[48::64][:65]]
    if name == "sleeve":
        return [[xyz[i*64+round((k*2*np.pi + 2*i/64)*64/(12*np.pi)) % 64]
                 for i in range(65)] for k in (4, 5)]
    if name == "portrait":
        return [[(.183, -.80705, .175), (.290, -.78050, .137), (.420, -.70421, .170)],
                [(.119, -.89609, .412), (.31, -.87557, .475), (.53, -.63602, .416)]]
    return []


def measure(path, name, reference):
    source, source_tree = reference
    v, f = read(path)
    report = topology(v, f)
    mesh = tree(v, f)
    report["crossings"] = intersections(mesh, f)
    errors = [alignment(v, f, c) for c in landmarks(name, source)]
    if errors:
        report["angle"] = round(float(np.mean(errors)), 2)
    for label in ("raw", "sub"):
        if label == "sub":
            v, f = subdivide(v, f)
            mesh = tree(v, f)
        report[label] = round(max(surface_error(v, source_tree), surface_error(source, mesh)), 6)
    return report


def selftest():
    v = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    f = [(0, 1, 2, 3)]
    result = topology(v, f)
    assert result["loops"] == result["parts"] == result["euler"] == 1
    assert not (result["bad_edges"] or result["bad_corners"])
    assert topology(v, f+f)["bad_edges"]
    assert topology(v, [(0, 2, 1, 3)])["bad_corners"]
    try:
        topology(v, [(0, 1, 2, 1)])
    except ValueError:
        pass
    else:
        raise AssertionError("repeated corner")
    assert alignment(v, f, v[:2]) == 0 and surface_error(v, tree(v, f)) == 0
    v += [(.5, 0, -.5), (.5, 1, -.5), (.5, 1, .5), (.5, 0, .5)]
    f += [(4, 5, 6, 7)]
    assert intersections(tree(v, f), f) and topology(v, f)["parts"] == 2
    assert topology(v, f+[(0, 4, 5, 1)])["parts"] == 1
    print("Quality checks passed", flush=True)


if __name__ == "__main__":
    selftest()
    if "--" in sys.argv:
        root, *files = map(Path, sys.argv[sys.argv.index("--")+1:])
        last = None
        for path in sorted(files, key=lambda x: x.stem):
            name = path.stem.split("-")[0]
            if name != last:
                v, f = read(root / (name+".obj"))
                ref = (v, tree(v, f))
                last = name
            try:
                print("METRIC", path, json.dumps(measure(path, name, ref)), flush=True)
            except ValueError as ex:
                print("INVALID", path, ex, flush=True)
