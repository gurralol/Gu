# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Volume paint and activation overlay regression with --enable-event-simulate."""
import sys
import traceback

import bpy


def review(area, directory):
    from bl_ui import properties_physics_common as physics
    from types import SimpleNamespace
    from pathlib import Path

    class PHYSICS_PT_muscle_review(bpy.types.Panel):
        bl_label = "Tetrahedral Soft Body"
        bl_space_type = 'PROPERTIES'
        bl_region_type = 'WINDOW'
        bl_context = 'physics'
        bl_order = -100

        @classmethod
        def poll(cls, context):
            return context.area.width > 900

        def draw(self, context):
            split = self.layout.split(factor=width)
            row = split.row()
            split.label(text="")
            for panels in ((physics.PHYSICS_PT_tetrahedral_soft_body_physical_properties,
                            physics.PHYSICS_PT_tetrahedral_soft_body_advanced),
                           (physics.PHYSICS_PT_tetrahedral_soft_body_activation,)):
                column = row.column()
                for panel in panels:
                    box = column.box()
                    head = box.row(align=True)
                    if panel == physics.PHYSICS_PT_tetrahedral_soft_body_activation:
                        panel.draw_header(SimpleNamespace(layout=head), context)
                    head.label(text=panel.bl_label)
                    panel.draw(SimpleNamespace(layout=box.column()), context)

    width = .98
    bpy.utils.register_class(PHYSICS_PT_muscle_review)
    area.type = 'PROPERTIES'
    yield .4
    area.spaces.active.context = 'PHYSICS'
    yield .5
    with bpy.context.temp_override(area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
        for name, width in (("normal", .98), ("narrow", .55)):
            area.tag_redraw()
            yield .7
            bpy.ops.screen.screenshot(filepath=str(Path(directory) / (name + ".png")))
    bpy.utils.unregister_class(PHYSICS_PT_muscle_review)
    area.type = 'VIEW_3D'
    yield .5


def check():
    ctx = bpy.context
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value, x=250, y=300)
    yield .4
    obj = ctx.active_object
    obj.modifiers.new("Cells", 'TETRAHEDRALIZE').target_size = .8
    bpy.ops.object.modifier_apply(modifier="Cells")
    mod = obj.modifiers.new("Body", 'TETRAHEDRAL_SOFT_BODY')
    mod.use_activation = True
    mod.fiber_modulus = 100000
    mod.fiber_contraction = .2
    mod.activation = .5
    edit = bpy.ops.object.muscle_region
    for name in ("Inner", "Outer"):
        assert edit(operation='ADD', name=name) == {'FINISHED'}
    props = next(a for a in ctx.screen.areas if a.type == 'PROPERTIES')
    props.spaces.active.context = 'PHYSICS'
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    if "--" in sys.argv:
        yield from review(area, sys.argv[sys.argv.index("--") + 1])
    with ctx.temp_override(area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
        for index in (1, 0):
            assert edit(operation='PAINT', index=index) == {'FINISHED'}
            yield .3
            assert ctx.mode == 'PAINT_WEIGHT'
            assert ctx.tool_settings.weight_paint.brush.falloff_shape == 'VOLUME'
            assert area.spaces.active.shading.show_xray
            assert obj.vertex_groups.active.name == mod.activation_regions[index].vertex_group
        bpy.ops.object.mode_set(mode='OBJECT')
        view = area.spaces.active.region_3d
        view.view_distance = 5
        win = next(r for r in area.regions if r.type == 'WINDOW')
        x, y = win.x + win.width // 2, win.y + win.height // 2
        for key in ('ESC', 'RET'):
            assert bpy.ops.object.muscle_axes(radius=2) == {'RUNNING_MODAL'}
            yield .3
            for event, value, offset in (('MOUSEMOVE', 'NOTHING', 0), ('LEFTMOUSE', 'PRESS', 0),
                                         ('MOUSEMOVE', 'NOTHING', 40), ('LEFTMOUSE', 'RELEASE', 40),
                                         (key, 'PRESS', 40), (key, 'RELEASE', 40)):
                ctx.window.event_simulate(type=event, value=value, x=x+offset, y=y)
                yield .12
            assert ("muscle_fiber_axis" in obj.data.attributes) == (key == 'RET')
        for mode in ('WEIGHTS', 'STATS', 'STATS'):
            bpy.ops.object.muscle_overlay(mode=mode)
            yield .4
        ctx.scene.physics_frame_end = 3
        group = ctx.scene.physics_groups[0]
        with ctx.temp_override(point_cache=group.point_cache):
            bpy.ops.ptcache.bake(bake=True)
        assert group.point_cache.is_baked
        assert not edit.poll() and not bpy.ops.object.muscle_axes.poll()
        assert not bpy.ops.object.muscle_driver.poll() and not bpy.ops.object.muscle_pulse.poll()
    print("MUSCLE UI PASS", flush=True)


steps = check()


def advance():
    try:
        return next(steps)
    except StopIteration:
        bpy.ops.wm.quit_blender()
    except Exception:
        traceback.print_exc()
        sys.exit(1)


bpy.app.timers.register(advance, first_interval=.5)
