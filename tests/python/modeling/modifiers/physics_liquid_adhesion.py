# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""A pair of disconnected wet guides or cloth patches can approach one another."""

import sys

import bpy
import numpy as np


def trial(hair, strength, collide=True, connected=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if sys.argv[-1] == "CUDA":
        scene.physics_device = 'CUDA'
    scene.gravity.z = 0
    scene.physics_substeps = 3
    bpy.ops.mesh.primitive_cube_add(size=0.1)
    water = bpy.context.object.modifiers.new("Water", 'LIQUID')
    water.spacing = 0.1 if hair else 0.074
    water.use_collision = collide
    water.use_drain = True
    for frame, z in ((1, -1), (2, -1), (3, 1)):
        water.drain_height = z
        water.keyframe_insert("drain_height", frame=frame)
    if hair:
        data = bpy.data.hair_curves.new("Guides")
        data.add_curves([6] if connected else [3, 3])
        data.points.foreach_set("position", [c for x in (-0.018, 0.018)
                                             for z in (0.1, 0.05, 0) for c in (x, 0, z)])
    else:
        data = bpy.data.meshes.new("Patches")
        data.from_pydata([(x, y, z) for x in (-0.018, 0.018) for y, z in
                          ((-0.03, -0.02), (0.03, -0.02), (0, 0.03))], [], [(0, 1, 2), (3, 4, 5)])
    obj = bpy.data.objects.new("Pair", data)
    scene.collection.objects.link(obj)
    md = obj.modifiers.new("Receiver", 'STRAND' if hair else 'CLOTH')
    md.use_floor = False
    md.use_liquid_wetness = True
    md.liquid_drying_time = 0.4 if hair else 4
    md.liquid_adhesion = strength
    if hair:
        md.radius = 0.002
    else:
        md.collision_settings.distance_min = 0.001
        md.collision_settings.use_self_collision = False
    history = []
    for frame in range(1, 17 if hair else 121):
        scene.frame_set(frame)
        geom = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        points = np.array([v.position[:] for v in geom.points] if hair else [v.co[:] for v in geom.vertices])
        assert np.isfinite(points).all()
        history.append((points[3:, 0].mean() - points[:3, 0].mean(),
                        max(v.value for v in geom.attributes["liquid_wetness"].data)))
    assert history[-1][1] == 0, history
    return np.array(history)


for guides in (True, False):
    loose = trial(guides, 0)
    sticky = trial(guides, 1)
    assert sticky[1, 1] > 0 and np.any(sticky[:, 0] < loose[:, 0] - 1e-6), (guides, sticky, loose)
    np.testing.assert_array_equal(trial(guides, 0, False), trial(guides, 1, False))

# Joining the guides into one piece must suppress attraction across the fold.
np.testing.assert_array_equal(trial(True, 0, connected=True), trial(True, 1, connected=True))
