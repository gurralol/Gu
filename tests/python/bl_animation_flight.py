# SPDX-License-Identifier: GPL-2.0-or-later
"""Gu --background --factory-startup --python-exit-code 1 --python tests/python/bl_animation_flight.py"""

import runpy
from pathlib import Path

import bpy
import armature_balance as balance
from mathutils import Vector

TOOLS = Path(__file__).resolve().parents[2] / "tools/armature_preview"


def check_mass():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig, names = runpy.run_path(str(TOOLS / "demo.py"))["create_rig"]()
    mapping = rig.data.armature_preview_map
    mapping.head = names["chest"]
    try:
        balance.segment_weights(rig)
        raise AssertionError("Expected duplicate segment rejection")
    except ValueError as exc:
        assert "map" in str(exc)
    mapping.humanoid = False
    bpy.ops.object.mode_set(mode='EDIT')
    helper = rig.data.edit_bones.new("Giant helper")
    helper.tail.z = 100
    bpy.ops.object.mode_set(mode='POSE')
    for bone in rig.data.bones:
        bone.mass_factor = 0
    try:
        balance.segment_weights(rig)
        raise AssertionError("Expected empty mass rejection")
    except ValueError as exc:
        assert "positive" in str(exc)
    for role, mass in (("chest", 3), ("pelvis", 1)):
        bone = rig.data.bones[names[role]]
        bone.mass_factor = mass / bone.length**3
    parent = bpy.data.objects.new("Parent", None)
    bpy.context.scene.collection.objects.link(parent)
    rig.parent = parent
    parent.rotation_euler.x = .8
    parent.location = (1, 2, 3)
    bpy.context.view_layer.update()
    weights = balance.segment_weights(rig)
    assert len(weights) == 2 and abs(weights[names["chest"]] - .75) < 1e-6
    expected = parent.matrix_world @ Vector((0, 0, .75 * 1.33 + .25 * 1.02))
    assert (balance.mass_center(rig, weights) - expected).length < 1e-6
    print("PASS normalized 3D masses, excluded helper, rotated parent and invalid mappings")


check_mass()


def check_tuck_baseline():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = runpy.run_path(str(TOOLS / "legged_ball.py"))["create_legged_ball"]()
    weights = balance.segment_weights(rig)
    rig.armature_preview.motion = 'JUMP'
    start = balance.mass_center(rig, weights)
    assert bpy.ops.pose.armature_preview_rebuild() == {'FINISHED'}
    bpy.context.scene.frame_set(18)
    rise = balance.mass_center(rig, weights).z - start.z
    assert abs(rise - .5604) < .001
    print(f"PASS control-only arc reproduces {rise:.4f} m center rise during tuck")


check_tuck_baseline()


def check_tuck():
    import armature_ground
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = runpy.run_path(str(TOOLS / "legged_ball.py"))["create_legged_ball"]()
    weights = balance.segment_weights(rig)
    scene = bpy.context.scene
    source = rig.animation_data.action
    baseline = balance.mass_center(rig, weights)
    scene.frame_set(18)
    tuck = rig.pose.bones["Thigh.L"].rotation_quaternion.copy()
    assert bpy.ops.pose.physics_between_keys(motion='FLIGHT', whole_body=True) == {'FINISHED'}
    assert source.flight_intervals[0].whole_body and source.flight_intervals[0].control == "Flight"
    rise = balance.mass_center(rig, weights).z - baseline.z
    assert rig.pose.bones["Thigh.L"].rotation_quaternion.rotation_difference(tuck).angle < 1e-5
    worst = (0, 0)
    for i in reversed(range(145)):
        time = i / 4
        armature_ground.set_frame(scene, time)
        t = time / 36
        target = baseline + Vector((.7 * t, 0, .5 * 9.81 * .6**2 * t * (1 - t)))
        worst = max(worst, ((balance.mass_center(rig, weights) - target).length, time))
    assert worst[0] < .001, worst
    print(f"PASS whole-body rise {rise:.6f} m, worst {worst[0]*1000:.5f} mm at {worst[1]:g}")
    assert bpy.ops.pose.armature_preview_switch(display='SOURCE') == {'FINISHED'}
    assert rig.animation_data.action == source
    assert bpy.ops.pose.armature_preview_rebuild() == {'FINISHED'}
    assert bpy.ops.pose.bake_physics_action() == {'FINISHED'}
    assert not rig.animation_data.action.flight_intervals and source.use_fake_user


def check_object():
    from armature_ground import set_frame
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = .1
    bpy.ops.mesh.primitive_uv_sphere_add()
    ball = bpy.context.object
    parent = bpy.data.objects.new("Rotated", None)
    scene.collection.objects.link(parent)
    parent.rotation_euler.y = .3
    parent.scale = (1, .9, 1.4)
    ball.parent = parent
    ball.delta_location = (0, 0, .7)
    a, b = 1.25, 16.75
    for frame, x in ((a, -2.), (b, 2.)):
        ball.location.x = x
        ball.keyframe_insert("location", index=0, frame=frame)
    set_frame(scene, a)
    start = ball.matrix_world.translation.copy()
    set_frame(scene, b)
    end = ball.matrix_world.translation.copy()
    source = ball.animation_data.action
    for fps in (24, 60, 120, 0):
        scene.render.fps = fps or 24
        scene.use_gravity = bool(fps)
        assert bpy.ops.pose.physics_between_keys() == {'FINISHED'}
        for t in (0., .2, .5, .8, 1.):
            set_frame(scene, a + t * (b - a))
            offset = 5 * 9.81 * ((b - a) / fps)**2 * t * (1 - t) if fps else 0
            expected = start.lerp(end, t) + Vector((0, 0, offset))
            assert (ball.matrix_world.translation - expected).length < .0001
        assert bpy.ops.pose.armature_preview_switch(display='SOURCE') == {'FINISHED'}
        assert ball.animation_data.action == source and ball.location.z == 0
    scene.use_gravity = True
    ball.lock_location[2] = True
    set_frame(scene, 8.5)
    try:
        bpy.ops.pose.physics_between_keys()
        raise AssertionError("Expected locked location rejection")
    except RuntimeError as exc:
        assert "Unlock" in str(exc)
    assert scene.frame_current_final == 8.5 and ball.animation_data.action == source
    print("PASS object arc, unequal heights, scaled rotated parent, units, partial keys, zero gravity and rollback")


check_tuck()
check_object()


def check_rig_object():
    """The object moves every root, including independent IK targets, once."""
    import tempfile
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = runpy.run_path(str(TOOLS / "legged_ball.py"))["create_legged_ball"]()
    bpy.ops.object.mode_set(mode='EDIT')
    bone = rig.data.edit_bones.new("Independent IK")
    bone.head, bone.tail = (.5, .2, .5), (.5, .2, .6)
    bone.use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')
    scene = bpy.context.scene
    scene.frame_set(18)
    adt = rig.animation_data
    source_name = adt.action.name
    target = rig.pose.bones["Independent IK"]
    original = target.head.copy()
    settings = rig.armature_preview
    settings.flight_from_keys = False
    settings.start, settings.end = 0, 36
    settings.whole_body = True
    assert bpy.ops.pose.armature_preview_rebuild() == {'FINISHED'}
    assert .32 < rig.location.z < .33
    assert (rig.matrix_world @ target.head - original - rig.location).length < 1e-6
    with tempfile.TemporaryDirectory() as temp:
        file = str(Path(temp) / "Flight.blend")
        bpy.ops.wm.save_as_mainfile(filepath=file, copy=True)
        bpy.ops.wm.open_mainfile(filepath=file)
        rig = bpy.context.object
        assert .32 < rig.location.z < .33
        assert bpy.ops.pose.armature_preview_switch(display='SOURCE') == {'FINISHED'}
        assert rig.location.length < 1e-6 and rig.animation_data.action.name == source_name
        assert rig.animation_data.action.flight_intervals[0].end == 36
        assert bpy.ops.pose.armature_preview_rebuild(use_saved=True) == {"FINISHED"}
        assert .32 < rig.location.z < .33
    print("PASS independent root, unkeyed armature object translation, save, reopen and restore")


check_rig_object()


def check_guide():
    import animation_flight as flight
    from bpy_extras.anim_utils import action_get_channelbag_for_slot
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = runpy.run_path(str(TOOLS / "legged_ball.py"))["create_legged_ball"]()
    adt = rig.animation_data
    scene = bpy.context.scene
    settings = rig.armature_preview
    settings.motion = 'JUMP'
    scene.frame_set(18)
    for whole in (False, True):
        settings.whole_body = whole
        assert bpy.ops.pose.armature_preview_rebuild() == {'FINISHED'}
        curves = action_get_channelbag_for_slot(adt.action, adt.action_slot).fcurves

        def signature():
            return [(c.data_path, c.array_index, [tuple(k.co) for k in c.keyframe_points]) for c in curves]

        before = signature()
        settings.show_flight = True
        arc, measured = flight.guide(rig)
        assert abs(arc.peak_time() - .3) < 1e-6
        expected = flight.guide_target(scene, settings, arc)
        assert abs(measured.z - expected.z - (0 if whole else .1189)) < .0001
        settings.show_flight = False
        assert flight.guide(rig) is None and signature() == before
    assert bpy.ops.pose.armature_preview_switch(display='SOURCE') == {'FINISHED'}
    settings.show_flight = True
    arc, actual = flight.guide(rig)
    assert actual.z < flight.guide_target(scene, settings, arc).z - .3
    print("PASS center guide compares the original and both flight modes without writing keys")


check_guide()


def check_grounded_mass():
    import time
    from armature_ground import set_frame
    from animation_flight import Arc, acceleration

    bpy.ops.wm.read_factory_settings(use_empty=True)
    demo = runpy.run_path(str(TOOLS / "stance_demo.py"))
    rig, names = demo["create_jump"]()
    scene, settings = bpy.context.scene, rig.armature_preview
    fps = scene.render.fps / scene.render.fps_base
    weights = balance.segment_weights(rig)
    start, end = settings.start, settings.end

    def center(frame):
        set_frame(scene, frame)
        return balance.mass_center(rig, weights)

    def soles():
        return [rig.matrix_world @ rig.pose.bones[names["foot_" + side]].head for side in ("l", "r")]

    arc = Arc(center(start), center(end), acceleration(scene), (end - start) / fps)
    before = time.perf_counter()
    assert bpy.ops.pose.armature_preview_rebuild() == {'FINISHED'}
    elapsed = time.perf_counter() - before
    worst_drift, speed_error = 0, 0
    for contact, sign, duration in ((start, -1, settings.preparation_frames), (end, 1, settings.recovery_frames)):
        origin = center(contact)
        anchors = soles()
        for dt in (-.01, .01):
            velocity = (center(contact + dt) - origin) * (fps / dt)
            speed_error = max(speed_error, (velocity - arc.velocity(0 if sign < 0 else arc.duration)).length)
        assert speed_error < .035, speed_error
        depth = 0
        for i in range(16 * duration + 1):
            depth = max(depth, origin.z - center(contact + sign * i / 16).z)
            worst_drift = max(worst_drift, *((p - q).length for p, q in zip(anchors, soles())))
        assert worst_drift < .001 and .08 < depth < .35, (worst_drift, depth)
    for i in range(4 * (end - start) + 1):
        assert (center(start + i / 4) - arc.position(i / (4 * fps))).length < .001
    assert bpy.ops.pose.armature_contact_timing() == {'FINISHED'}
    timing = settings.contact_timing[names["foot_l"]]
    timing.early, timing.late = 4, 4
    assert bpy.ops.pose.armature_preview_rebuild() == {'FINISHED'}
    for t in (start - 2, end + 2):
        center(t)
        left, right = soles()
        assert left.z > right.z + .03
    print(f"PASS whole-body contacts, staggered IK, {speed_error:.4f} m/s join error, "
          f"{1000 * worst_drift:.3f} mm drift, {elapsed:.2f} s rebuild")


check_grounded_mass()
