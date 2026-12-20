# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""A pinned towel collects water from a tap. Check every particle through replay."""

from pathlib import Path
from tempfile import TemporaryDirectory

import sys

import bpy
import numpy as np


def sample(f, sub=0):
    bpy.context.scene.frame_set(f, subframe=sub)
    graph = bpy.context.evaluated_depsgraph_get()
    md = bpy.data.objects["Tap"].evaluated_get(graph).modifiers[0]
    towel = bpy.data.objects["Towel"].evaluated_get(graph)
    result = (md.particle_count, md.retained_count, md.drained_count, md.evaporated_count,
              md.emitted_count, md.released_count)
    assert sum(result[:4]) == result[4], (f, result)
    attr = towel.data.attributes.get("liquid_retained_mass")
    if towel.modifiers[0].liquid_capacity:
        mass = sum(v.value for v in attr.data)
        np.testing.assert_allclose(mass, md.retained_count * md.density * md.spacing**3, atol=1e-6)
    else:
        assert attr is None
    np.testing.assert_allclose([v.co[:] for v in towel.data.vertices],
                               [v.co[:] for v in bpy.data.objects["Towel"].data.vertices], atol=1e-6)
    return result


def trial(capacity, path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if sys.argv[-1] == "CUDA":
        scene.physics_device = 'CUDA'
    scene.physics_frame_end = 24
    scene.physics_substeps = 3
    scene.render.fps = 24
    bpy.ops.mesh.primitive_cube_add(size=0.1, location=(0.01, 0.01, 0.02))
    tap = bpy.context.object
    tap.name = "Tap"
    md = tap.modifiers.new("Liquid", 'LIQUID')
    md.use_inflow = md.use_drain = True
    md.particle_limit = 16
    md.drain_height = -0.15
    for f, rate in ((1, 24), (6, 24), (7, 0)):
        md.inflow_rate = rate
        md.keyframe_insert("inflow_rate", frame=f)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=3, y_subdivisions=3, size=0.6)
    towel = bpy.context.object
    towel.name = "Towel"
    pins = towel.vertex_groups.new(name="Pins")
    pins.add(range(len(towel.data.vertices)), 1, 'REPLACE')
    cloth = towel.modifiers.new("Cloth", 'CLOTH')
    cloth.settings.vertex_group_mass = pins.name
    cloth.use_liquid_wetness = True
    cloth.liquid_capacity = capacity
    cloth.liquid_evaporation_time = 0.1
    samples = [sample(f) for f in range(1, 25)]
    last = samples[-1]
    assert last[4] == 5, samples
    if not capacity:
        assert all(s[1] == s[3] == s[5] == 0 for s in samples)
        return
    if capacity == 1:
        assert last[5] > 0 and last[2] > 0, samples
    else:
        assert max(s[1] for s in samples) > 0 and last[3] > 0, samples
    with bpy.context.temp_override(point_cache=scene.physics_groups[0].point_cache):
        assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path))
    for f in (24, 3, 5, 1, 12):
        assert sample(f) == samples[f - 1]
    assert sample(3, 0.5) == samples[2]


with TemporaryDirectory() as directory:
    for capacity in (0, 1, 8):
        trial(capacity, Path(directory) / "towel.blend")
