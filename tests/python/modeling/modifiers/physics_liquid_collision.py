# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Group, rigid and swept triangle contact for native liquid."""

import sys

import bpy
import numpy as np


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if sys.argv[-1] == "CUDA":
        scene.physics_device = "CUDA"
    scene.physics_frame_end = 12
    scene.physics_substeps = 2
    return scene


def water(z=0.25, size=0.2):
    bpy.ops.mesh.primitive_cube_add(size=size, location=(0, 0, z))
    obj = bpy.context.object
    obj.modifiers.new("Liquid", 'LIQUID')
    return obj


def heights(obj, last):
    for frame in range(1, last + 1):
        bpy.context.scene.frame_set(frame)
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    assert evaluated.data.attributes.get("velocity")
    return np.array([(evaluated.matrix_world @ v.co).z for v in evaluated.data.vertices])


def check_floor():
    reset()
    obj = water()
    md = obj.modifiers[0]
    md.use_floor = True
    md.use_collision = False
    md.floor_height = 0.05
    assert min(heights(obj, 10)) >= 0.0999
    md.use_floor = False
    assert max(heights(obj, 10)) < 0


def check_wall():
    scene = reset()
    obj = water()
    md = obj.modifiers[0]
    bpy.ops.mesh.primitive_plane_add(size=4)
    plane = bpy.context.object
    bpy.ops.object.modifier_add(type='COLLISION')
    assert min(heights(obj, 10)) >= 0.0249
    md.use_collision = False
    assert max(heights(obj, 10)) < 0
    md.use_collision = True
    md.collision_layers = [False, True] + [False] * 18
    assert max(heights(obj, 10)) < 0
    md.collision_pair_object = plane
    md.collision_pair_enabled = True
    assert min(heights(obj, 10)) >= 0.0249
    group = scene.physics_groups[0]
    group.override_colliders = True
    group.effective_colliders = bpy.data.collections.new("No colliders")
    assert max(heights(obj, 10)) < 0
    group.override_colliders = False
    # The wall crosses the whole fill in one frame.
    scene.gravity.z = 0
    plane.keyframe_insert("location", frame=1)
    plane.location.z = 0.6
    plane.keyframe_insert("location", frame=2)
    assert min(heights(obj, 2)) >= 0.62


def check_baked():
    scene = reset()
    bpy.ops.mesh.primitive_plane_add(size=4)
    plane = bpy.context.object
    cloth = plane.modifiers.new("Pad", 'CLOTH')
    pins = plane.vertex_groups.new(name="Pins")
    pins.add(range(4), 1.0, 'REPLACE')
    cloth.settings.vertex_group_mass = pins.name
    source = scene.physics_groups[0]
    obj = water()
    group = scene.physics_groups.new("Liquid")
    group.assign(obj)
    with bpy.context.temp_override(point_cache=source.point_cache):
        assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
    assert max(heights(obj, 10)) < 0
    group.baked_source = source
    assert min(heights(obj, 10)) >= 0.0249
    assert source.point_cache.is_baked


def check_rigid():
    reset()
    obj = water(0.15, 0.6)
    obj.scale.z = 0.5
    obj.modifiers[0].spacing = 0.075
    obj.modifiers[0].use_floor = True
    bpy.ops.mesh.primitive_cube_add(size=0.3, location=(0, 0, 0.45))
    box = bpy.context.object
    bpy.ops.rigidbody.object_add()
    box.rigid_body.collision_shape = 'BOX'
    box.rigid_body.mass = 13.5
    heights(obj, 3)
    z = box.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.z
    obj.modifiers[0].use_collision = False
    heights(obj, 3)
    free = box.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.z
    assert z > free + 1e-4, (z, free)


check_floor()
check_wall()
check_baked()
check_rigid()


def check_moving_container():
    reset()
    obj = water()
    bpy.ops.mesh.primitive_cube_add(size=0.5, location=(0, 0, 0.25))
    tank = bpy.context.object
    bpy.ops.object.modifier_add(type='COLLISION')
    tank.keyframe_insert("location", frame=1)
    tank.location.x = 0.35
    tank.keyframe_insert("location", frame=12)
    z = heights(obj, 12)
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    x = [(evaluated.matrix_world @ v.co).x for v in evaluated.data.vertices]
    assert min(z) >= 0.024 and min(x) >= 0.124 and max(x) <= 0.576, (z, x)


check_moving_container()


def limited_shot(device):
    scene = reset()
    scene.physics_device = device
    obj = water()
    md = obj.modifiers[0]
    md.use_inflow = True
    md.particle_limit = 5
    md.inflow_rate = 240
    md.use_floor = True
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0, 0.1))
    bpy.context.object.modifiers.new("Wall", 'COLLISION')
    group = scene.physics_groups[0]

    def snapshot(frame):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(graph)
        liquid = ev.modifiers[0]
        assert liquid.particle_count == liquid.emitted_count == len(ev.data.vertices) == 5
        if not group.point_cache.is_baked:
            assert graph.scene_eval.physics_groups[0].active_device == ('CUDA' if device == 'CUDA' else 'CPU')
        return np.array([(*v.co, *vel.vector, ident.value) for v, vel, ident in
                         zip(ev.data.vertices, ev.data.attributes["velocity"].data, ev.data.attributes["id"].data)])

    scene.frame_set(1)
    live = [snapshot(f) for f in range(2, 13)]
    with bpy.context.temp_override(point_cache=group.point_cache):
        assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
    for f in (12, 3, 10):
        np.testing.assert_array_equal(snapshot(f), live[f - 2])
    return live


reference = limited_shot('CPU')
for device in (('AUTO', 'CUDA') if sys.argv[-1] == 'CUDA' else ('AUTO',)):
    np.testing.assert_array_equal(limited_shot(device), reference)
