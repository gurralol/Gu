# SPDX-License-Identifier: GPL-2.0-or-later
"""Run separately with blender -b --factory-startup -P to avoid competing with CTest."""
from statistics import median
from time import perf_counter
import bpy
from bl_operators.surface_patterns import control_dab


def profile(n):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=n, y_subdivisions=n, size=2, calc_uvs=False)
    bpy.ops.object.mode_set(mode='SCULPT')
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='PATTERN', pattern_type=1, pattern_size=.04, height_scale=-.01) == {'FINISHED'}
    dabs = [control_dab((x / 20, 0, 0)) for x in range(-10, 11)]
    for action, args in [('UPDATE_PATTERN', dict(pattern_size=.04, height_scale=-.01)),
                         ('VISIBILITY', {}), ('CONTROL', dict(stroke=dabs, radius=.1, control='SCALE', weight=-.2))]:
        times = []
        for i in range(6):
            start = perf_counter()
            assert edit(action=action, pattern_seed=i, **args) == {'FINISHED'}
            bpy.context.view_layer.update()
            times.append((perf_counter() - start) * 1000)
        print(f"{(n+1)**2} points {action} median {median(times[1:]):.2f} ms", flush=True)


profile(999)
profile(2235)
