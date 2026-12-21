# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""A swinging cord, its attached cloth tag, and a Curves guide moving through water."""

import math

import sys

import bpy
import numpy as np


def coords(obj):
    obj = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    if obj.type == 'CURVES':
        return np.array([tuple(obj.matrix_world @ p.position) for p in obj.data.points])
    return np.array([tuple(obj.matrix_world @ v.co) for v in obj.data.vertices])


def trial(curves, wet):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if sys.argv[-1] == "CUDA":
        scene.physics_device = 'CUDA'
    scene.physics_substeps = 2
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 0, 0.1))
    water = bpy.context.object
    water.scale.z = 0.5
    md = water.modifiers.new("Liquid", 'LIQUID')
    md.use_floor = True
    md.use_collision = wet
    points = [(-0.15 + 0.03 * i, 0.05, 0.25) for i in range(11)]
    if curves:
        data = bpy.data.hair_curves.new("Guide")
        data.add_curves([len(points)])
        data.points.foreach_set("position", np.array(points).ravel())
    else:
        data = bpy.data.meshes.new("Cord")
        data.from_pydata(points, [(i, i + 1) for i in range(len(points) - 1)], [])
    line = bpy.data.objects.new("Line", data)
    scene.collection.objects.link(line)
    body = line.modifiers.new("Strand", 'STRAND')
    body.radius = 0.008
    body.bending_compliance = 1000000
    body.use_rods = curves
    if curves:
        body.tip_radius_ratio = 0.25
    else:
        root = line.vertex_groups.new(name="Root")
        root.add([0], 1, 'REPLACE')
        body.pin_groups[0].vertex_group = root.name
        # The tag cannot receive water impulses directly.
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=3, y_subdivisions=3, size=0.02,
                                        location=(0.15, 0.05, 0.239), rotation=(math.pi / 2, 0, 0))
        tag = bpy.context.object
        bpy.ops.object.transform_apply(location=True, rotation=True)
        cloth = tag.modifiers.new("Tag", 'CLOTH')
        cloth.collision_settings.use_collision = False
        hook = tag.vertex_groups.new(name="Hook")
        hook.add([v.index for v in tag.data.vertices if v.co.z > 0.248], 1, 'REPLACE')
        link = cloth.attachments.new()
        link.vertex_group = hook.name
        link.target = line
        link.max_distance = 0.02
    for frame, z in ((1, 0), (5, -0.10), (16, 0.4)):
        line.location.z = z
        line.keyframe_insert("location", frame=frame)
    for frame in range(1, 17):
        scene.frame_set(frame)
        if frame == 6:
            immersed = coords(line)
            dye = coords(water)
            tag_pos = coords(tag) if not curves else None
    final = coords(line)
    assert final[:, 2].min() > 0.25
    np.testing.assert_allclose(final[0], (-0.15, 0.05, 0.65), atol=1e-5)
    return immersed, dye, tag_pos


for curves in (False, True):
    dry = trial(curves, False)
    wet = trial(curves, True)
    for a, b in zip(dry, wet):
        if a is not None:
            assert np.max(np.abs(a - b)) > 1e-6, curves


def painted(amount, adhesion):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    data = bpy.data.hair_curves.new("Dry Style")
    data.add_curves([16, 16])
    style = np.array([(i*.01, y, 0.) for y in (0., .009) for i in range(16)])
    data.points.foreach_set("position", style.ravel())
    obj = bpy.data.objects.new("Wet Hair", data)
    scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    body = obj.modifiers.new("Strand", 'STRAND')
    body.radius = .001
    body.bending_compliance = 100000
    body.liquid_adhesion = adhesion
    assert bpy.ops.sculpt_curves.groom_wetness(value=amount) == {'FINISHED'}
    obj.keyframe_insert('["Groom Wetness"]', frame=5)
    obj["Groom Wetness"] = 0.
    obj.keyframe_insert('["Groom Wetness"]', frame=9)
    for frame in range(1, 11):
        scene.frame_set(frame)
        if frame in (5, 10):
            geom = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            values = [x.value for x in geom.attributes["liquid_wetness"].data]
            np.testing.assert_allclose(values, amount if frame == 5 else 0., atol=1e-6)
            if frame == 5:
                wet = coords(obj)
    np.testing.assert_allclose([tuple(p.position) for p in data.points], style, atol=1e-7)
    return wet


dry = painted(0., 0.)
damped = painted(1., 0.)
clumped = painted(1., 1.)
assert np.max(abs(dry - damped)) > 1e-5
assert np.mean(abs(clumped[:16, 1] - clumped[16:, 1])) < .009 - 1e-5
print("Strand wetness passed")
