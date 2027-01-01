# SPDX-License-Identifier: GPL-2.0-or-later
"""Run with factory Blender in background. Measure complete dense surface transactions."""
import hashlib
import statistics
import sys
import time

import bpy
import numpy as np
from mathutils import Vector
from bl_operators import material_surface_mesh as surf, material_surface_tools as tools


def measure(tool, size):
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    bpy.ops.mesh.primitive_plane_add()
    obj = bpy.context.object
    obj.data.materials.append(mat)
    assert bpy.ops.paint.native_layer(action='START', resolution=size) == {'FINISHED'}
    surface = surf.Surface(obj, obj.data)
    opt = bpy.context.scene.material_surface
    opt.native_tool = tool
    opt.width = .034
    opt.spacing = .011
    opt.steps, opt.particles = 48, 16
    opt.trail, opt.travel = 'CRACK', .7
    opt.stripe, opt.smooth = True, True
    opt.field = (1, 0, 0)
    coords = [(0., 0.)] if tool == 'TRAILS' else [
        (x, y) for y in np.linspace(-.85, .85, 6) for x in (-.85, .85)]
    points = [surface.anchor(surface.bvh.find_nearest(Vector((x, y, 0)))) for x, y in coords]
    stack = mat.native_paint
    samples = []
    digest = None
    for i in range(4):
        t = time.perf_counter()
        tools.paint_path(bpy.context, tool, points, -1 if i == 0 else 0)
        samples.append(time.perf_counter() - t)
        data = np.empty(size * size * 4, dtype=np.float32)
        stack.entries[stack.active_uid].image.pixels.foreach_get(data)
        assert np.any(data[3::4])
        value = hashlib.sha256(data.tobytes()).hexdigest()
        assert digest is None or value == digest
        digest = value
    print("PATH", size, tool, digest, "first %.3f median %.3f" %
          (samples[0], statistics.median(samples[1:])), flush=True)


for name in ('TRAILS', 'STITCHES', 'RIBBON'):
    measure(name, int(sys.argv[-1]) if "--" in sys.argv else 512)
