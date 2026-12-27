# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in a disposable foreground Gu with --factory-startup --enable-event-simulate --python this-file."""

import traceback
import bpy


def trial():
    scene = bpy.context.scene
    cube = bpy.context.object
    for frame, x in ((1, -1), (25, 1)):
        cube.location.x = x
        cube.keyframe_insert("location", frame=frame)
    scene.frame_set(13)
    original = cube.animation_data.action.name
    bpy.ops.ed.undo_push(message="Authored flight")
    yield
    assert bpy.ops.pose.physics_between_keys('EXEC_DEFAULT', True) == {'FINISHED'}
    preview = bpy.context.object.animation_data.action.name
    assert preview != original and bpy.context.object.location.z > .1
    yield
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield
    obj = bpy.context.object
    assert obj.animation_data.action.name == original and abs(obj.location.z) < 1e-6
    assert not obj.armature_preview.result
    assert bpy.ops.ed.redo() == {'FINISHED'}
    yield
    assert bpy.context.object.animation_data.action.name == preview
    assert bpy.ops.pose.bake_physics_action('EXEC_DEFAULT', True) == {'FINISHED'}
    yield
    assert bpy.context.object.animation_data.action.name != preview
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield
    assert bpy.context.object.animation_data.action.name == preview
    assert bpy.ops.pose.armature_preview_switch(display='SOURCE') == {'FINISHED'}
    assert bpy.context.object.animation_data.action.name == original
    print("PASS undo and redo of flight, undo of editable bake and restore", flush=True)

    # Drive a modal translate in the test window and let the existing live
    # timer observe both the actual unkeyed drag and its cancellation.
    import runpy
    from pathlib import Path
    from mathutils import Vector
    demo = runpy.run_path(str(Path(__file__).resolve().parents[2] / "tools/armature_preview/stance_demo.py"))
    bpy.ops.object.select_all(action='DESELECT')
    rig, names = demo["create_step"]()
    scene = bpy.context.scene
    area = bpy.context.area
    region = bpy.context.region
    view = area.spaces.active.region_3d
    view.view_rotation = Vector((0, 1, -.1)).to_track_quat('-Z', 'Y')
    view.view_distance, view.view_location, view.view_perspective = 3, (0, 0, 1), 'ORTHO'
    window = bpy.context.window
    x, y = region.x + region.width // 2, region.y + region.height // 2
    settings = rig.armature_preview
    foot = rig.pose.bones[settings.balance_lift]
    pelvis = rig.pose.bones[names["pelvis"]]
    scene.frame_set(0)
    for mode in ('BALANCE', 'BODY_BALANCE'):
        settings.motion = mode
        assert bpy.ops.pose.balance_select_control(bone=foot.name) == {'FINISHED'}
        assert bpy.ops.pose.armature_live_balance() == {'FINISHED'}
        yield
        location = foot.location.copy()
        hip = pelvis.head.copy()
        window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
        yield
        assert bpy.ops.transform.translate('INVOKE_DEFAULT', constraint_axis=(False, False, True),
                                           orient_type='GLOBAL') == {'RUNNING_MODAL'}
        yield
        window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y+50)
        yield
        yield
        assert (foot.location - location).length > .03
        assert (pelvis.head - hip).length > .02, (mode, pelvis.head, hip)
        window.event_simulate(type='ESC', value='PRESS', x=x, y=y+50)
        window.event_simulate(type='ESC', value='RELEASE', x=x, y=y+50)
        yield
        yield
        assert (foot.location - location).length < .0001
        assert (pelvis.head - hip).length < .001, (mode, pelvis.head, hip)
        assert bpy.ops.pose.armature_live_balance() == {'FINISHED'}
        assert not settings.balance_offset and not pelvis.constraints
        print("PASS cancelled foot drag and restored hip in", mode, flush=True)


steps = trial()


def tick():
    try:
        window = bpy.context.window_manager.windows[0]
        area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with bpy.context.temp_override(window=window, area=area, region=region):
            next(steps)
        return .15
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    bpy.app.timers.register(tick, first_interval=.75)
