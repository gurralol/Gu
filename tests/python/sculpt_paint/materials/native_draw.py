# SPDX-License-Identifier: GPL-2.0-or-later
"""Start Painting on a new cube and plane, and draw the 3D view with every painting overlay."""
from pathlib import Path
import sys

import bpy
import gpu
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_channels import view

SIZE = 128


def draw():
    """Draw the 3D view as the window does."""
    ctx = view()
    region = ctx['area'].spaces.active.region_3d
    offscreen = gpu.types.GPUOffScreen(SIZE, SIZE)
    try:
        with bpy.context.temp_override(**ctx):
            offscreen.draw_view3d(bpy.context.scene, bpy.context.view_layer, ctx['area'].spaces.active,
                                  ctx['region'], region.view_matrix, region.window_matrix)
        with offscreen.bind():
            pixels = gpu.state.active_framebuffer_get().read_color(0, 0, SIZE, SIZE, 4, 0, 'FLOAT')
        return np.array(pixels.to_list())
    finally:
        offscreen.free()


def main():
    gpu.init()
    for add in (bpy.ops.mesh.primitive_cube_add, bpy.ops.mesh.primitive_plane_add):
        bpy.ops.wm.read_factory_settings()
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        add()
        bpy.context.object.data.materials.append(bpy.data.materials.new("Material"))
        draw()
        assert bpy.ops.material.native_start(resolution=256) == {'FINISHED'}
        if bpy.context.mode != 'PAINT_TEXTURE':
            bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
        assert np.ptp(draw()[..., :3]) > .01, "nothing was drawn"
    print("native_draw: passed")


main()
