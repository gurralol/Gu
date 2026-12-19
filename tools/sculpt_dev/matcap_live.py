# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in an isolated foreground session with --factory-startup --enable-event-simulate -p 0 0 1000 800.

Read the live draw result. A viewport render instead would bypass sculpt's PBVH batches.
"""
import tempfile
import traceback

import bpy
import numpy as np


def read_pixel(area, region):
    # POST_PIXEL exposes only the overlay on some backends. Sample the composed editor.
    with tempfile.TemporaryDirectory() as folder, bpy.context.temp_override(area=area, region=region):
        path = folder + "/editor.png"
        assert bpy.ops.screen.screenshot_area(filepath=path) == {'FINISHED'}
        image = bpy.data.images.load(path)
        try:
            x, y = image.size[0] // 2, image.size[1] // 2
            start = 4 * (y * image.size[0] + x)
            return np.mean(image.pixels[start:start + 3])
        finally:
            bpy.data.images.remove(image)


def check():
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    target = next(r for r in area.regions if r.type == 'WINDOW')
    bpy.context.window.event_simulate(type="ESC", value="PRESS", x=target.x + 10, y=target.y + 10)
    yield .3
    space = area.spaces.active
    space.show_gizmo = False
    space.overlay.show_overlays = False
    view = space.region_3d
    view.view_perspective = 'ORTHO'
    view.view_rotation = (1, 0, 0, 0)
    view.view_location = (0, 0, 0)
    view.view_distance = 1.0
    shading = space.shading
    shading.light = 'MATCAP'
    shading.color_type = 'SINGLE'
    shading.single_color = (1, 1, 1)
    shading.studio_light = 'blendphys_clay_grey.exr'
    shading.shadow_intensity = .75
    assert not shading.use_enhanced_matcap and not shading.matcap_world_space
    for kind in ('mesh', 'multires', 'dyntopo'):
        with bpy.context.temp_override(area=area, region=target):
            if bpy.context.object.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            bpy.ops.object.select_all(action='SELECT')
            bpy.ops.object.delete()
            # Offset the light by (4, 0, 3) so the separate occluder is outside the camera.
            bpy.ops.mesh.primitive_cube_add(size=.7, location=(4, 0, 3))
            block = bpy.context.object
            bpy.ops.mesh.primitive_grid_add(x_subdivisions=96, y_subdivisions=96, size=3)
            block.select_set(True)
            bpy.ops.object.join()
            obj = bpy.context.object
            if kind == 'multires':
                mod = obj.modifiers.new('Multires', 'MULTIRES')
                bpy.ops.object.multires_subdivide(modifier=mod.name, mode='SIMPLE')
            bpy.ops.object.mode_set(mode='SCULPT')
            if kind == 'dyntopo':
                bpy.ops.sculpt.dynamic_topology_toggle()
                assert obj.use_dynamic_topology_sculpting
        yield .5
        values = []
        for enabled, x in [(False, .8), (True, .8), (True, -.8), (False, -.8)]:
            shading.use_enhanced_matcap = enabled
            shading.matcap_light_direction = (x, 0, .6)
            area.tag_redraw()
            yield .45
            sample = read_pixel(area, target)
            assert np.isfinite(sample)
            values.append(float(sample))
        print('Live shadow', kind, values, flush=True)
        base, dark, lit, restored = values
        assert base > .01 and dark < base * .9
        assert abs(lit - base) < .02 and abs(restored - base) < .02
        # Rotate the camera around its axis. In world space the shadow stays on the origin.
        shading.use_enhanced_matcap = True
        shading.matcap_light_direction = (.8, 0, .6)
        view.view_rotation = (0, 0, 0, 1)
        for world, expected in ((False, lit), (True, dark)):
            shading.matcap_world_space = world
            area.tag_redraw()
            yield .45
            assert abs(read_pixel(area, target) - expected) < .02, (kind, world)
        view.view_rotation = (1, 0, 0, 0)
        shading.matcap_world_space = False
        if kind == 'mesh':
            # Exercise all resolve variants and verify X-Ray bypasses the depth map.
            shading.show_cavity = True
            for cavity in ('WORLD', 'SCREEN', 'BOTH'):
                shading.cavity_type = cavity
                area.tag_redraw()
                yield .4
                assert read_pixel(area, target) < base * .9, cavity
            shading.show_cavity = False
            shading.show_xray = True
            shading.xray_alpha = .5
            xray = []
            for enabled in (False, True):
                shading.use_enhanced_matcap = enabled
                area.tag_redraw()
                yield .4
                xray.append(read_pixel(area, target))
            assert abs(xray[0] - xray[1]) < .02
            shading.show_xray = False
            with bpy.context.temp_override(area=area, region=target):
                assert bpy.ops.view3d.toggle_matcap_flip() == {'FINISHED'}
                assert bpy.ops.view3d.toggle_matcap_flip() == {'FINISHED'}
            with bpy.context.temp_override(area=area, region=target):
                bpy.ops.object.mode_set(mode='OBJECT')
                for poly in obj.data.polygons:
                    poly.hide = poly.center.z > 1
                obj.data.update()
                bpy.ops.object.mode_set(mode='SCULPT')
            yield .5
            assert abs(read_pixel(area, target) - lit) < .02, 'Hidden occluder'
        shading.use_enhanced_matcap = False
    print('PASS live MatCap shadows', flush=True)


steps = check()


def advance():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=1)
