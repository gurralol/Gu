# SPDX-License-Identifier: GPL-2.0-or-later
"""Render animated live masks with factory preferences. Pass -- output_directory."""
from pathlib import Path
import json
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from integrations_test import pose_keys
from bl_operators import material_integrations as live, material_surface_mesh as surf


def run(folder):
    ctx = bpy.context
    scene = ctx.scene
    camera = scene.camera
    camera.location = (0., 0., 6.)
    camera.rotation_euler = (0., 0., 0.)
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 3.65
    bpy.data.objects['Light'].location = (.25, .6, 3.5)
    mat = ctx.object.active_material
    bpy.ops.object.delete()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=64, y_subdivisions=48, size=3.)
    obj = ctx.object
    obj.data.materials.append(mat)
    stack = mat.paint_stack
    stack.resolution = 512
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    stack.active.fill = True
    stack.active.color = (.61, .32, .22)
    pose_keys(obj, local=True)
    opt = scene.material_input
    opt.kind, opt.full_strain = 'POSE_FOLD', 25.
    layer = live.add(obj, live.options(opt))
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 384
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.use_lock_interface = True
    report = {}
    for frame in (1, 3, 7, 9, 3):
        start = time.perf_counter()
        scene.frame_set(frame)
        ms = round((time.perf_counter()-start)*1000, 1)
        alpha = surf.pixels(layer.coverage, 1001)[..., 3]
        entry = dict(average=float(alpha.mean()), elapsed_ms=ms)
        if frame in report:
            assert report[frame]['average'] == entry['average']
            continue
        path = folder / f"15.5-pose-{frame}.png"
        scene.render.filepath = str(path)
        assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
        result = bpy.data.images.load(str(path), check_existing=False)
        pixels = surf.pixels(result, 1001)
        entry['render'] = float(pixels[60:-60, 60:-60, :3].mean())
        bpy.data.images.remove(result)
        report[frame] = entry
    print(report)
    for name in ('average', 'render'):
        assert np.isclose(report[1][name], report[9][name], atol=.002)
    assert report[1]['average'] < report[7]['average'] < report[3]['average']
    assert report[1]['render'] > report[7]['render'] > report[3]['render']
    (folder/"15.5-performance.json").write_text(json.dumps(report, indent=2))
    print("PASS pose reference, frame changes, rendered mask contrast and repeat")


if __name__ == '__main__':
    run(Path(sys.argv[-1]))
