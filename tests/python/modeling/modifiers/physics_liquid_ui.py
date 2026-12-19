# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Exercise the Liquid panels, presets and a complete tank bake from a fresh file."""

from pathlib import Path
from types import SimpleNamespace

import bmesh
import bpy
import numpy as np
from bl_ui import properties_physics_common as ui
from bl_ui.properties_scene import physics_group_members


class Layout:
    """Check panel bindings against real RNA in background mode."""
    active = enabled = use_property_decorate = True

    def __init__(self):
        self.labels = []

    def row(self, **kwargs):
        return self

    column = split = row

    def label(self, *, text, **kwargs):
        self.labels.append(text)

    popover = label

    def separator(self):
        pass

    def prop(self, owner, name, **kwargs):
        getattr(owner, name)


def draw(panel):
    proxy = SimpleNamespace(layout=Layout())
    proxy.settings = lambda context: ui.LiquidPanel.settings(proxy, context)
    panel.draw(proxy, bpy.context)
    return proxy.layout


def preset(name):
    path = next(p for d in bpy.utils.preset_paths("liquid") if (p := Path(d, name + ".py")).exists())
    assert bpy.ops.script.execute_preset(
        filepath=str(path), menu_idname="PHYSICS_PT_native_liquid_presets") == {'FINISHED'}


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
assert bpy.types.PHYSICS_PT_native_liquid is ui.PHYSICS_PT_native_liquid
assert bpy.types.PHYSICS_PT_liquid.__module__ == "bl_ui.properties_physics_fluid"
scene.frame_end = scene.physics_frame_end = 48
scene.physics_substeps = 5
group = scene.physics_groups[0]
# A rejected fill must leave the group editable for a retry.
bpy.ops.mesh.primitive_plane_add()
bpy.context.object.modifiers.new("Liquid", 'LIQUID')
with bpy.context.temp_override(point_cache=group.point_cache):
    try:
        bpy.ops.ptcache.bake(bake=True)
    except RuntimeError as err:
        assert "Liquid" in str(err), err
    else:
        raise AssertionError("Open source was baked")
assert not group.point_cache.is_baked
bpy.ops.object.delete()
bpy.ops.mesh.primitive_cube_add(size=0.6, location=(0, 0, 0.15))
water = bpy.context.object
water.scale.z = 0.5
assert bpy.ops.object.modifier_add(type='LIQUID') == {'FINISHED'}
md = ui.liquid_modifier(water)
md.spacing = 0.075
assert water in physics_group_members(scene, group)[1]
other = scene.physics_groups.new("Other")
other.assign(water)
assert ui.physics_group(scene, water) == other and other.effective_substeps == 5
other.override_substeps = True
other.effective_substeps = 3
group.assign(water)
assert ui.physics_group(scene, water) == group and group.effective_substeps == 5
assert "Water" in draw(ui.PHYSICS_PT_native_liquid).labels
preset("Oil")
assert abs(md.viscosity - 0.08) < 1e-6 and abs(md.surface_tension - 0.032) < 1e-6
preset("Syrup")
assert md.density == 1350 and md.viscosity == 6
md.surface_tension = 0
assert "Custom" in draw(ui.PHYSICS_PT_native_liquid).labels
preset("Seawater")
assert md.density == 1025 and "Seawater" in draw(ui.PHYSICS_PT_native_liquid).labels
md.density = 900
assert "Custom" in draw(ui.PHYSICS_PT_native_liquid).labels
preset("Water")
assert abs(md.viscosity - 0.001) < 1e-7 and abs(md.surface_tension - 0.072) < 1e-7
assert md.density == 1000 and abs(md.spacing - 0.075) < 1e-6 and md.iterations == 5
assert "256 particles" in draw(ui.PHYSICS_PT_native_liquid_shape).labels
draw(ui.PHYSICS_PT_native_liquid_object_collision)

# Open tank with an ordinary one-way collision mesh.
bpy.ops.mesh.primitive_cube_add(size=0.64, location=(0, 0, 0.32))
tank = bpy.context.object
bm = bmesh.new()
bm.from_mesh(tank.data)
bm.faces.remove(max(bm.faces, key=lambda face: face.calc_center_median().z))
bm.to_mesh(tank.data)
bm.free()
tank.modifiers.new("Collision", 'COLLISION')
bpy.ops.mesh.primitive_cube_add(size=0.3, location=(0, 0, 0.45))
box = bpy.context.object
bpy.ops.rigidbody.object_add()
box.rigid_body.collision_shape = 'BOX'
box.rigid_body.mass = 13.5
bpy.context.view_layer.objects.active = water


def snapshot(frame):
    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    source = water.evaluated_get(graph)
    mesh = source.data
    assert len(mesh.vertices) == 256
    return np.array([(source.matrix_world @ v.co)[:] for v in mesh.vertices] +
                    [box.evaluated_get(graph).matrix_world.translation[:]])


live = {frame: snapshot(frame) for frame in range(1, 49)}
assert 0.26 < live[48][-1, 2] < 0.35
assert min(sample[:-1, 2].min() for sample in live.values()) > 0.0
with bpy.context.temp_override(point_cache=group.point_cache):
    assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
assert group.point_cache.is_baked
assert not draw(ui.PHYSICS_PT_native_liquid).enabled
for panel in (ui.PHYSICS_PT_native_liquid_material, ui.PHYSICS_PT_native_liquid_shape,
              ui.PHYSICS_PT_native_liquid_object_collision, ui.PHYSICS_PT_native_liquid_advanced):
    assert not draw(panel).active
for frame in (48, 12, 27, 1):
    np.testing.assert_allclose(snapshot(frame), live[frame], atol=1e-5)
