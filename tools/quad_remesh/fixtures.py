# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in Blender with -- <new output directory> [Native Studies directory]."""
from math import cos, sin, tau, pi
from pathlib import Path
import hashlib
import sys

import bpy


def shape(hair, n=64, rows=64):
    """Swept hair with a longitudinal groove or an open, pleated tubular sleeve."""
    xyz, faces = [], []
    for j in range(rows + 1):
        t = j / rows
        for i in range(n):
            a = tau * i / n
            if hair:
                r = (.065 + .35 * sin(pi * (.25 + .75 * t))) * (1 + .14 * cos(4 * a))
                p = (r * cos(a) + .25 * sin(5 * t), .66 * r * sin(a) + t * t * .3, 2 * t)
            else:
                r = .6 + .1 * t + .09 * cos(6 * a - 2 * t) + .035 * cos(3 * a + 15 * t)
                p = (r * cos(a), r * sin(a), 2 * t + .08 * sin(a * 2))
            xyz.append(p)
            if j:
                u, v = j * n + i, j * n + (i + 1) % n
                faces.extend(((u-n, v-n, v), (v, u, u-n)))
    if hair:
        for j in (0, rows):
            ring = j * n
            xyz.append(tuple(sum(xyz[ring + i][k] for i in range(n)) / n for k in range(3)))
            for i in range(n):
                u, v = ring + i, ring + (i + 1) % n
                faces.append((u, v, len(xyz)-1) if j else (v, u, len(xyz)-1))
    return xyz, faces


def portrait(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    mesh = bpy.context.object.data
    stack = mesh["_bp_sculpt_layers"]
    print(path.name, mesh.name, [stack[f"layer_{i}"]["name"] for i in stack["order"]])
    mesh.calc_loop_triangles()
    return [v.co[:] for v in mesh.vertices], [t.vertices[:] for t in mesh.loop_triangles]


def export(root, name, geometry):
    points, faces = geometry
    path = root / (name + ".obj")
    with path.open("x") as f:
        for p in points:
            f.write("v %.9g %.9g %.9g\n" % p)
        for tri in faces:
            f.write("f %d %d %d\n" % tuple(v + 1 for v in tri))
    print(name, len(points), len(faces), hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    out, *studies = [Path(p) for p in sys.argv[sys.argv.index("--") + 1:]]
    out.mkdir(parents=True, exist_ok=True)
    for name in ("sleeve", "hair"):
        export(out, name, shape(name == "hair"))
    if studies:
        for name, file in (("portrait", "Sienna"), ("holdout", "Sunstone")):
            export(out, name, portrait(studies[0] / (file + ".blend")))
    # Object coordinates are frozen. Use the same orthographic front view for every solver.
    (out / "views.txt").write_text(
        "portrait and holdout: look along +Y, Z up, center and fit input bounds\n"
        "hair and sleeve: look along +Y, Z up, center and fit input bounds\n", encoding="utf-8")
