# SPDX-License-Identifier: GPL-2.0-or-later
"""Activation on a row of isolated tetrahedra with three fixed corners per cell."""
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np


def fixture(count=3):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    scene.physics_frame_end = 48
    scene.use_gravity = False
    scene.render.fps = 60
    mesh = bpy.data.meshes.new("Muscle")
    vertices = [(i+x, y, z) for i in range(count) for x, y, z in
                ((0, 0, 0), (.125, 0, 0), (0, .125, 0), (0, 0, -.125))]
    mesh.from_pydata(vertices, [], [(i, i+1, i+2) for i in range(0, len(vertices), 4)])
    mesh.attributes.new(".blendphys_tet_center", 'INT', 'FACE').data.foreach_set(
        "value", list(range(3, len(vertices), 4)))
    obj = bpy.data.objects.new("Muscle", mesh)
    scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    fixed = obj.vertex_groups.new(name="Pins")
    fixed.add([i for i in range(len(vertices)) if i % 4 != 3], 1, 'REPLACE')
    mod = obj.modifiers.new("Body", 'TETRAHEDRAL_SOFT_BODY')
    mod.pin_vertex_group = fixed.name
    mod.use_collision = mod.use_floor = False
    mod.volume_compliance = .0001
    mod.fiber_modulus = 100000
    mod.fiber_contraction = .25
    return obj, mod


def sample(obj, frame):
    bpy.context.scene.frame_set(frame)
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return np.array([-ev.data.vertices[i].co.z / .125 for i in range(3, len(obj.data.vertices), 4)])


def motion(enabled, scale):
    obj, mod = fixture()
    assert not mod.use_activation and mod.activation == 0
    mod.use_activation = enabled
    for frame, value in ((1, 0), (12, 1), (24, 1), (36, 0), (48, 0)):
        if enabled:
            mod.activation = value * scale
            mod.keyframe_insert("activation", frame=frame)
        else:
            mod.activation = 0
            mod.fiber_contraction = .25 * value * scale
            mod.keyframe_insert("fiber_contraction", frame=frame)
    return np.array([sample(obj, frame) for frame in range(1, 49)])


def persistence(directory):
    obj, mod = fixture()
    bpy.ops.ed.undo_push(message="Passive")
    mod.use_activation = True
    mod.activation = 2
    assert mod.activation == 1
    mod.activation = .5
    mod.activation_rise = .25
    mod.activation_release = .5
    bpy.ops.ed.undo_push(message="Active")
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert not bpy.data.objects["Muscle"].modifiers[0].use_activation
    assert bpy.ops.ed.redo() == {'FINISHED'}
    obj = bpy.data.objects["Muscle"]
    assert obj.modifiers[0].activation == .5
    assert obj.modifiers[0].activation_rise == .25
    duplicate = obj.copy()
    duplicate.modifiers[0].activation = 0
    assert obj.modifiers[0].activation == .5
    bpy.data.objects.remove(duplicate)
    path = str(directory / "Controls.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    assert bpy.data.objects["Muscle"].modifiers[0].activation == .5
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(path, link=True) as (_, data):
        data.objects = ["Muscle"]
    linked = data.objects[0]
    bpy.context.scene.collection.objects.link(linked)
    assert not linked.is_editable and linked.modifiers[0].activation == .5
    local = linked.override_create(remap_local_usages=True)
    assert local.modifiers[0].activation_release == .5
    local.modifiers[0].activation_release = .25
    assert linked.modifiers[0].activation_release == .5
    local.modifiers[0].activation = .75
    assert local.modifiers[0].activation == .75 and linked.modifiers[0].activation == .5


def regions(directory):
    from bl_operators.muscle import activation_weights
    obj, mod = fixture()
    mod.use_activation = True
    mod.activation = 1
    edit = bpy.ops.object.muscle_region
    bpy.ops.ed.undo_push(message="Uniform")
    assert edit(operation='ADD', name="Head") == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Region")
    bpy.ops.ed.undo()
    assert not bpy.data.objects["Muscle"].modifiers[0].activation_regions
    bpy.ops.ed.redo()
    obj = bpy.data.objects["Muscle"]
    mod = obj.modifiers[0]
    first = mod.activation_regions[0]
    assert first.activation == 1
    np.testing.assert_array_equal(activation_weights(obj, mod), 0)
    group = obj.vertex_groups[first.vertex_group]
    group.add(range(4), 1, 'REPLACE')
    group.add(range(4, 8), .5, 'REPLACE')
    np.testing.assert_allclose(activation_weights(obj, mod), np.repeat([1, .5, 0], 4))
    edit(operation='ADD', name="Head")
    second = mod.activation_regions[1]
    assert first.name != second.name
    obj.vertex_groups[second.vertex_group].add(range(4), 1, 'REPLACE')
    second.activation = .5
    second.keyframe_insert("activation", frame=1)
    np.testing.assert_allclose(activation_weights(obj, mod), np.repeat([.75, .5, 0], 4))
    duplicate = obj.copy()
    duplicate.modifiers[0].activation_regions[0].activation = 0
    assert first.activation == 1
    bpy.data.objects.remove(duplicate)
    path = str(directory / "Regions.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    obj = bpy.data.objects["Muscle"]
    mod = obj.modifiers[0]
    np.testing.assert_allclose(activation_weights(obj, mod), np.repeat([.75, .5, 0], 4))
    assert edit(operation='REMOVE', index=1) == {'FINISHED'}
    assert len(mod.activation_regions) == 1
    assert obj.vertex_groups.get("Head.001")  # Removing a control preserves painted data.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(path, link=True) as (_, data):
        data.objects = ["Muscle"]
    linked = data.objects[0]
    bpy.context.scene.collection.objects.link(linked)
    local = linked.override_create(remap_local_usages=True)
    local.modifiers[0].activation_regions[0].activation = .25
    assert linked.modifiers[0].activation_regions[0].activation == 1


def axes():
    from bl_operators.muscle import paint_axes, topology, AXIS
    from mathutils import Vector
    obj, mod = fixture()
    mesh = obj.data
    mod.use_activation = True
    mod.activation = 1
    obj.rotation_euler.y = 1.2
    obj.scale.x = -1
    before = topology(mesh)
    paint_axes(mesh, Vector((0, 0, 0)), .3, Vector((1, 0, 0)), 1)
    paint_axes(mesh, Vector((0, 0, 0)), .3, Vector((-1, 0, 0)), .5)
    paint_axes(mesh, Vector((0, 0, 0)), .3, Vector((0, 0, 0)), .5, smooth=True)
    data = mesh.attributes[AXIS].data
    for i in range(4):
        assert abs(data[i].vector.x) > .99
    data[1].vector = (-1, 0, 0)
    assert topology(mesh) == before
    for frame in range(1, 25):
        lengths = sample(obj, frame)
    np.testing.assert_allclose(lengths[0], 1, atol=2e-6)
    assert .75 < lengths[1] < .85
    mesh.vertices.add(1)
    assert topology(mesh) != before


def regional_motion():
    obj, mod = fixture()
    mod.use_activation = True
    mod.activation = 1
    group = obj.vertex_groups.new(name="Left")
    group.add(range(4), 1, 'REPLACE')
    group.add(range(4, 8), .5, 'REPLACE')
    first = mod.activation_regions.new(name="Left")
    first.vertex_group = group.name
    opposite = obj.vertex_groups.new(name="Right")
    opposite.add(range(8, 12), 1, 'REPLACE')
    opposite.add(range(4), 1, 'REPLACE')
    second = mod.activation_regions.new(name="Right")
    second.vertex_group = opposite.name
    for frame, value in ((1, 0), (12, 1), (23, 1), (24, 0), (40, 0)):
        first.activation, second.activation = value, 1-value
        for region in (first, second):
            region.keyframe_insert("activation", frame=frame)
    curve = np.array([sample(obj, f) for f in range(1, 41)])
    assert np.isfinite(curve).all()
    assert curve[22, 1] < .95 and curve[22, 2] > .99
    assert curve[-1, 1] > .99 and curve[-1, 2] < .85
    for f in (5, 23, 25, 40):
        np.testing.assert_allclose(sample(obj, f), curve[f-1], atol=2e-6)
    # Opposite drives on overlapping full groups equal one constant half drive.
    obj, mod = fixture()
    mod.fiber_contraction = .125
    reference = np.array([sample(obj, f)[0] for f in range(1, 41)])
    np.testing.assert_allclose(curve[:, 0], reference, atol=2e-6)


def drivers():
    obj, mod = fixture()
    mod.use_activation = True
    mod.activation = 1
    for name in ("Biceps", "Triceps"):
        region = mod.activation_regions.new(name=name)
        group = obj.vertex_groups.new(name=name)
        region.vertex_group = group.name
        group.add(range(4) if name == "Biceps" else range(4, 8), 1, 'REPLACE')
    bpy.ops.object.armature_add()
    rig = bpy.context.object
    bpy.context.view_layer.objects.active = obj
    drive = bpy.ops.object.muscle_driver
    rig.parent = obj
    assert drive(rig=rig.name, index=0, bone="Bone") == {'CANCELLED'}
    rig.parent = None
    assert drive(rig=rig.name, index=0, bone="Bone", relaxed=0, flexed=1) == {'FINISHED'}
    assert drive(rig=rig.name, index=1, source='PROPERTY', control="Tension") == {'FINISHED'}
    bone = rig.pose.bones[0]
    bone.rotation_mode = 'XYZ'
    for f, angle, tension in ((1, 0, 0), (12, .5, 0), (24, .5, 1)):
        bone.rotation_euler.x = angle
        bone.keyframe_insert("rotation_euler", frame=f)
        rig["Tension"] = float(tension)
        rig.keyframe_insert('["Tension"]', frame=f)
    for frame in range(1, 25):
        lengths = sample(obj, frame)
        if frame in {12, 24}:
            np.testing.assert_allclose([r.activation for r in mod.activation_regions],
                                       [.5, float(frame == 24)], atol=1e-5)
    assert lengths[1] < lengths[0] < lengths[2]
    assert all(f.driver.is_valid for f in obj.animation_data.drivers)


def delayed(steps, delay, skip=False):
    obj, mod = fixture()
    scene = bpy.context.scene
    scene.physics_substeps = steps
    mod.use_activation = True
    mod.activation_rise = mod.activation_release = delay
    for frame, value in ((1, 0), (2, 1), (23, 1), (24, 0), (48, 0)):
        mod.activation = value
        mod.keyframe_insert("activation", frame=frame)
    frames = (1, 2, 6, 12, 23, 24, 28, 36, 48) if skip else range(1, 49)
    values = {f: sample(obj, f)[0] for f in frames}
    for f in (6, 28, 2, 48):
        np.testing.assert_allclose(sample(obj, f)[0], values[f], atol=2e-6)
    return np.array([values[f] for f in (6, 12, 23, 28, 36, 48)])


def rebake():
    obj, mod = fixture()
    mod.use_activation = True
    mod.activation = 1
    mod.activation_rise = .12
    scene = bpy.context.scene
    scene.physics_frame_end = 10
    group = scene.physics_groups[0]
    lengths = []
    for rise in (.12, .02, .12):
        scene.frame_set(1)
        mod.activation_rise = rise
        with bpy.context.temp_override(point_cache=group.point_cache):
            assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
            assert group.point_cache.is_baked
            lengths.append(sample(obj, 5)[0])
            assert bpy.ops.ptcache.free_bake() == {'FINISHED'}
    assert lengths[0] > lengths[1] + .02
    np.testing.assert_allclose(lengths[0], lengths[-1], atol=2e-6)


def envelope():
    direct = delayed(8, 0)
    filtered = delayed(8, .12)
    assert filtered[0] > direct[0] + .02 and filtered[3] < direct[3] - .02
    np.testing.assert_allclose(filtered, delayed(8, .12, True), atol=2e-5)
    np.testing.assert_allclose(filtered, delayed(16, .12), atol=.02)


def pulse():
    obj, mod = fixture()
    scene = bpy.context.scene
    mod.use_activation = True
    for frame, value in ((1, .2), (25, .4)):
        mod.activation = value
        mod.keyframe_insert("activation", frame=frame)
        obj.location.x = value
        obj.keyframe_insert("location", frame=frame)
    other = scene.physics_groups.new("Unaffected")
    baseline = np.array([sample(obj, f) for f in range(1, 26)])
    scene.frame_set(1)
    assert bpy.ops.object.muscle_pulse(start=5, duration=16) == {'FINISHED'}
    layer = obj.animation_data.action.layers[-1]
    assert layer.name == "Muscle Activation"
    for f in range(1, 26):
        value = sample(obj, f)
        if f == 13:
            np.testing.assert_allclose(mod.activation, 1)
            np.testing.assert_allclose(obj.location.x, .3, atol=1e-6)
            assert value[0] < baseline[f-1, 0] - .04
    assert abs(mod.activation - .4) < 1e-6
    other_state = other.point_cache.is_outdated
    layer.mute = True
    assert scene.physics_groups[0].point_cache.is_outdated
    assert other.point_cache.is_outdated == other_state
    np.testing.assert_allclose([sample(obj, f) for f in range(1, 26)], baseline, atol=2e-6)
    action = obj.animation_data.action
    action.layers.remove(layer)
    np.testing.assert_allclose([sample(obj, f) for f in range(1, 26)], baseline, atol=2e-6)


if __name__ == "__main__":
    for amount in (0, .5, 1):
        np.testing.assert_allclose(motion(True, amount), motion(False, amount), atol=2e-6)
    with TemporaryDirectory() as directory:
        persistence(Path(directory))
        regions(Path(directory))
    axes()
    regional_motion()
    drivers()
    envelope()
    pulse()
    rebake()
    print("Muscle controls passed")
