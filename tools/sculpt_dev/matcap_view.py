# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground check. Run blender --factory-startup -P matcap_view.py -- OUT_DIR MATCAP..."""
from pathlib import Path
import math
import sys
import traceback

import bpy
from mathutils import Euler


def captures():
    args = sys.argv[sys.argv.index('--') + 1:]
    out = Path(args[0])
    out.mkdir(parents=True, exist_ok=True)
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    space.overlay.show_overlays = False
    space.show_gizmo = False
    view = space.region_3d
    view.view_perspective = 'ORTHO'
    shading = space.shading
    shading.type = 'SOLID'
    shading.light = 'MATCAP'
    shading.color_type = 'SINGLE'
    shading.single_color = (1, 1, 1)
    shading.show_object_outline = False
    shading.background_type = 'VIEWPORT'
    shading.background_color = (.028, .025, .025)
    enhanced = hasattr(shading, 'use_enhanced_matcap')
    if enhanced:
        assert not shading.use_enhanced_matcap
    scene = bpy.context.scene
    scene.render.image_settings.file_format = 'PNG'
    for shape in ('sphere', 'head'):
        with bpy.context.temp_override(area=area, region=region):
            bpy.ops.object.select_all(action='SELECT')
            bpy.ops.object.delete()
            if shape == 'sphere':
                bpy.ops.mesh.primitive_uv_sphere_add(segments=128, ring_count=96)
            else:
                bpy.ops.mesh.primitive_monkey_add()
                bpy.ops.object.subdivision_set(level=3)
                bpy.ops.object.modifier_apply(modifier=bpy.context.object.modifiers[0].name)
            bpy.ops.object.shade_smooth()
            view.view_rotation = Euler((math.radians(84), 0, .48)).to_quaternion()
            bpy.ops.view3d.view_selected()
            if shape == 'head':
                bpy.ops.object.mode_set(mode='SCULPT')
        yield .5
        for name in args[1:]:
            shading.studio_light = name
            assert shading.studio_light == name
            variants = ['base', 'diffuse', 'cavity', 'shadow']
            if enhanced:
                variants += ['enhanced', 'world', 'restored']
            for mode in variants:
                shading.show_cavity = mode == 'cavity'
                shading.show_shadows = mode == 'shadow'
                shading.show_specular_highlight = mode != 'diffuse'
                if enhanced:
                    shading.use_enhanced_matcap = mode in {'enhanced', 'world'}
                    shading.matcap_world_space = mode == 'world'
                yield .35
                scene.render.filepath = str(out / f"{Path(name).stem}-{shape}-{mode}.png")
                with bpy.context.temp_override(area=area, region=region):
                    assert bpy.ops.render.opengl(write_still=True, view_context=True) == {'FINISHED'}
    print('PASS MatCap captures', flush=True)


steps = captures()


def advance():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=1)
