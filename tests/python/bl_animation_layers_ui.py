# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Action and Graph editor test with --enable-event-simulate."""

import sys
import traceback
import bpy


def check():
    ctx = bpy.context
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value, x=350, y=300)
    yield .4
    obj = ctx.active_object
    obj.keyframe_insert("location", frame=1)
    action = obj.animation_data.action
    edit = bpy.ops.anim.layer_edit
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    curves = bpy.data.hair_curves.new("Guide")
    curves.add_curves([8])
    for i, point in enumerate(curves.points):
        point.position = (i * .03, 0, 0)
    hair = bpy.data.objects.new("Guide", curves)
    ctx.scene.collection.objects.link(hair)
    ctx.view_layer.objects.active = hair
    obj.select_set(False)
    hair.select_set(True)
    hair.modifiers.new("Hair", 'STRAND')
    with ctx.temp_override(area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
        bpy.ops.object.mode_set(mode='SCULPT_CURVES')
        groom = bpy.ops.sculpt_curves.groom_layer
        for op in ('CAPTURE', 'ADD', 'DUPLICATE', 'DOWN'):
            assert groom(action=op) == {'FINISHED'}
        stack = curves["_gu_groom"]
        active = stack["active"]
        assert active == stack["order"][-2]
        assert groom(action='MUTE', index=active) == {'FINISHED'}
        assert curves["_gu_groom"]["layer_%d" % active]["mute"]
        yield .4
        bpy.ops.object.mode_set(mode='OBJECT')
    hair.select_set(False)
    ctx.view_layer.objects.active = obj
    obj.select_set(True)
    for editor in ('DOPESHEET_EDITOR', 'GRAPH_EDITOR'):
        area.type = editor
        if editor == 'DOPESHEET_EDITOR':
            area.spaces.active.mode = 'ACTION'
        area.spaces.active.show_region_ui = True
        yield .5
        sidebar = next(r for r in area.regions if r.type == 'UI')
        sidebar.active_panel_category = 'Action'
        yield .5
        with ctx.temp_override(area=area, region=sidebar):
            if editor == 'DOPESHEET_EDITOR':
                edit(operation='ADD')
                obj.location.x = 2
                obj.keyframe_insert("location", index=0, frame=2)
                edit(operation='DUPLICATE')
                edit(operation='DOWN')
                action.layers[1].mute = True
                yield .3
                edit(operation='REMOVE')
            else:
                assert len(action.layers) == 2
                edit(operation='SELECT', index=1)
                obj.location.x = 4
                assert obj.keyframe_insert("location", index=0, frame=4)
                bag = action.layers[1].strips[0].channelbags[0]
                assert bag.fcurves[0].keyframe_points[-1].co.x == 4
                assert action.layers[0].strips[0].channelbags[0].fcurves[0].keyframe_points[-1].co.x == 1
                bpy.ops.anim.layer_ghost()
                yield .3
                bpy.ops.anim.layer_ghost()
        yield .5
        if editor == 'GRAPH_EDITOR':
            window = next(r for r in area.regions if r.type == 'WINDOW')
            for key, index in (('DOWN_ARROW', 0), ('UP_ARROW', 1)):
                for value in ('PRESS', 'RELEASE'):
                    ctx.window.event_simulate(type=key, value=value, ctrl=True, alt=True,
                                              x=window.x+90, y=window.y+80)
                yield .3
                assert action.layers.active_index == index
    print("LIVE LAYERS PASS", flush=True)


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
