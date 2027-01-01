# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare recorded world-space surface paths with the original reference tool."""
import sys
from pathlib import Path

import bpy
import numpy as np
from bl_operators import material_surface_tools as tools, material_surface_source as source
from bl_operators import material_surface_mesh as surf

sys.path.insert(0, str(Path(__file__).parent))
from surface_tools_test import setup, handle


def exercise(tool, cap='ROUND', profile='CONSTANT', closed=False, smooth=False, stripe=False):
    obj = setup()
    stack = obj.active_material.paint_stack
    surface = surf.Surface(obj, obj.data)
    points = [handle(surface, x, y) for x, y in ((.23, .22), (1.42, .24), (2., .77), (3.77, .77))]
    if smooth:
        points[1]['tangent'] = handle(surface, 1.65, .35)
    opt = bpy.context.scene.material_surface
    opt.tool = opt.native_tool = tool
    opt.width, opt.spacing, opt.twist, opt.taper = .32, .46, .17, .2
    opt.closed, opt.cap, opt.profile = closed, cap, profile
    opt.smooth, opt.stripe, opt.phase = smooth, stripe, .32
    expected = source.RENDER[tool](surface, stack, 1001, points, source.settings(opt))['coverage']
    assert expected.max() > .5
    obj.data.materials[0] = bpy.data.materials.new("Native")
    assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
    bpy.context.view_layer.update()
    native = obj.active_material.native_paint

    def coverage():
        return np.array(native.entries[native.active_uid].image.pixels[3::4]).reshape(64, 64)

    tools.paint_path(bpy.context, tool, points)
    painted = coverage()
    print(tool, cap, profile, closed, smooth, stripe, np.abs(painted - expected).max(), flush=True)
    np.testing.assert_allclose(painted, expected, atol=1/255)
    obj.location.z = 5
    bpy.context.view_layer.update()
    opt.width = .05
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    assert not coverage().any()
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    np.testing.assert_array_equal(coverage(), painted)


exercise('RIBBON')
exercise('RIBBON', 'FLAT', 'PULSE', smooth=True, stripe=True)
exercise('RIBBON', 'SQUARE', 'BELL')
exercise('RIBBON', closed=True, smooth=True, stripe=True)
exercise('STITCHES', smooth=True)
exercise('STITCHES', closed=True)
print("PASS surface paths, caps, profiles, tangent, loops, stripes, twist and immutable replay")
