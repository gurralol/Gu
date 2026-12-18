# SPDX-License-Identifier: GPL-2.0-or-later
"""Blender background adapter for unmodified QuadriFlow."""
import sys
import time
from pathlib import Path
import bpy

source, target, requested = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.obj_import(filepath=source, forward_axis='Y', up_axis='Z')
ob = bpy.context.object
assert len(bpy.context.scene.objects) == 1
t0 = time.monotonic()
result = bpy.ops.object.quadriflow_remesh(target_faces=int(requested), use_mesh_symmetry=False,
                                         use_preserve_boundary=True, seed=1)
assert result == {'FINISHED'} and all(len(f.vertices) == 4 for f in ob.data.polygons)
print("Solver", time.monotonic()-t0, len(ob.data.polygons), flush=True)
with Path(target).open("x") as f:
    for v in ob.data.vertices:
        f.write("v %.9g %.9g %.9g\n" % v.co[:])
    for face in ob.data.polygons:
        f.write("f %d %d %d %d\n" % tuple(v+1 for v in face.vertices))
