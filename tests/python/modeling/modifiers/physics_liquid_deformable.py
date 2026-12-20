# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Live cloth and tetrahedral surfaces push and receive impulses from liquid."""

import sys

import bpy
import numpy as np


def points(obj):
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return np.array([tuple(evaluated.matrix_world @ v.co) for v in evaluated.data.vertices])


def trial(ball, pinned, collide, vertical=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if sys.argv[-1] == "CUDA":
        scene.physics_device = 'CUDA'
    scene.physics_substeps = 2
    scene.physics_frame_end = 10
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 0, 0.1))
    water = bpy.context.object
    water.scale.z = 0.5
    md = water.modifiers.new("Water", 'LIQUID')
    md.use_floor = True
    md.use_collision = collide
    if ball:
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.145, location=(0, 0, 0.375))
        obj = bpy.context.object
        obj.modifiers.new("Fill", 'TETRAHEDRALIZE').target_size = 0.1
        body = obj.modifiers.new("Ball", 'TETRAHEDRAL_SOFT_BODY')
        body.use_floor = False
    else:
        # A sleeve with the top edge held above the water.
        bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.14 if vertical else 0.16, depth=0.4,
                                            end_fill_type='NOTHING', location=(0, 0, 0.39 if vertical else 0.46),
                                            rotation=(0 if vertical else 0.45, 0, 0))
        obj = bpy.context.object
        body = obj.modifiers.new("Sleeve", 'CLOTH')
        body.use_floor = False
    if pinned:
        pins = obj.vertex_groups.new(name="Top")
        pins.add([v.index for v in obj.data.vertices if v.co.z > 0.0], 1, 'REPLACE')
        if ball:
            body.pin_groups.new().vertex_group = pins.name
        else:
            body.settings.vertex_group_mass = pins.name
        obj.keyframe_insert("location", frame=1)
        obj.location.z -= 0.145
        obj.keyframe_insert("location", frame=5)
    scene.frame_set(1)
    first = points(obj)
    for f in range(2, 9):
        scene.frame_set(f)
    final = points(obj)
    liquid = points(water)
    assert len(liquid) == 32 and np.isfinite(final).all() and np.isfinite(liquid).all()
    if pinned:
        assert abs(final[:, 2].max() - first[:, 2].max() + 0.145) < 0.002
    return final, liquid


for ball in (False, True):
    for pinned in (False, True):
        dry, untouched = trial(ball, pinned, False)
        wet, displaced = trial(ball, pinned, True)
        assert np.max(np.abs(displaced - untouched)) > 1e-4, (ball, pinned)
        if not pinned:
            assert wet[:, 2].mean() > dry[:, 2].mean() + 1e-4, (ball, pinned)

# Edge-first entry with no component of velocity along the side normals.
_, untouched = trial(False, True, False, vertical=True)
_, displaced = trial(False, True, True, vertical=True)
assert np.max(np.abs(displaced - untouched)) > 1e-5
