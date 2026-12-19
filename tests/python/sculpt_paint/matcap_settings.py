# SPDX-License-Identifier: GPL-2.0-or-later
"""Run with blender -b --factory-startup --python-exit-code 1 -P <script>."""
from pathlib import Path
import tempfile

import bpy
from mathutils import Vector


def view_settings():
    return [area.spaces.active.shading for screen in bpy.data.screens
            for area in screen.areas if area.type == 'VIEW_3D']


def check():
    maps = {s.name for s in bpy.context.preferences.studio_lights if s.type == 'MATCAP'}
    assert {'clay_brown.exr', 'blendphys_clay_brown.exr', 'blendphys_clay_grey.exr'} <= maps
    first, other, *_ = view_settings()
    assert not first.use_enhanced_matcap
    assert not first.matcap_world_space
    assert abs(first.matcap_light_direction.length - 1) < 1e-5
    scene_light = bpy.context.scene.display.light_direction.copy()
    first.light = 'MATCAP'
    first.studio_light = 'blendphys_clay_brown.exr'
    first.use_enhanced_matcap = True
    first.matcap_world_space = True
    direction = Vector((0, .8, .6))
    first.matcap_light_direction = direction
    assert not other.use_enhanced_matcap and not other.matcap_world_space
    assert bpy.context.scene.display.light_direction == scene_light
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'matcap.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
        restored = [s for s in view_settings() if s.use_enhanced_matcap]
        assert len(restored) == 1
        shading = restored[0]
        assert shading.matcap_world_space and shading.matcap_light_direction == direction
        assert shading.studio_light == 'blendphys_clay_brown.exr'
    print('PASS MatCap settings')


check()
