# SPDX-License-Identifier: GPL-2.0-or-later
"""Run blender -b --factory-startup --python-exit-code 1 -P surface_patterns_study.py -- OUTPUT_DIR."""
from pathlib import Path
import sys
from time import perf_counter

import bpy
from mathutils import Vector
from bl_operators.surface_patterns import control_dab


def finish(result):
    assert result == {'FINISHED'}, result


def material(name, color, roughness):
    mat = bpy.data.materials.new(name)
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (*color, 1)
    bsdf.inputs['Roughness'].default_value = roughness
    return mat


def oval(name, mat, center, radii, segments=64):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=segments // 2, location=center)
    obj = bpy.context.object
    obj.name = name
    for v in obj.data.vertices:
        v.co = [a * b for a, b in zip(v.co, radii)]
    obj.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    return obj


def select(obj):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)


def point(obj):
    obj.rotation_euler = (Vector((0, 0, .17)) - obj.location).to_track_quat('-Z', 'Y').to_euler()


out = Path(sys.argv[-1])
out.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
start = perf_counter()
skin = material('Lagoon', (.006, .038, .067), .52)
head = oval('Live', skin, (0, 0, 0), (1.17, .99, .94), 512)
mesh = head.data
mesh.uv_layers.remove(mesh.uv_layers.active)
skin.paint_stack.resolution = 1024
source = scene.surface_pattern
source.kind, source.mapping, source.size = 'REPTILE', 'TRIPLANAR', .105
finish(bpy.ops.material.pattern_layer())
layer = skin.paint_stack.active
layer.color, layer.roughness, layer.height = (.026, .43, .32), .28, .065
layer.lock_roughness = layer.lock_height = False
args = dict(radius=.55, stroke=[control_dab((x, -.76, z)) for x, z in
                               [(-.32, .5), (0, .58), (.32, .5)]])
finish(bpy.ops.paint.pattern_field(uid=layer.uid, control='FLOW', **args))
edit = bpy.ops.sculpt.layer_edit
mode = bpy.ops.object.mode_set
mode(mode='SCULPT')
finish(edit(action='PATTERN', pattern_type=12, pattern_size=.105, pattern_mapping=1,
            height_scale=.013, name='Plates'))
finish(edit(action='CONTROL', control='FLOW', **args))
finish(edit(action='PATTERN', pattern_type=1, pattern_size=.055, height_scale=-.009, name='Pores'))
finish(edit(action='CONTROL', control='DENSITY', weight=-.8, **args))
mesh.remesh_voxel_size = .014
t = perf_counter()
finish(edit(action='VOXEL'))
print('Remesh seconds', perf_counter() - t, flush=True)
mode(mode='OBJECT')
copy = bpy.data.objects['Remeshed Layers']
copy.name = 'Baked'
select(copy)
mode(mode='SCULPT')
for index in (1, 2):
    finish(edit(action='BAKE_PATTERN', layer=index))
mode(mode='OBJECT')
mode(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
finish(bpy.ops.uv.smart_project(island_margin=.003))
mode(mode='OBJECT')
t = perf_counter()
finish(bpy.ops.material.pattern_bake())
print('Bake seconds', perf_counter() - t, flush=True)
copy.hide_render = True
copy.hide_set(True)
gold = material('Honey', (.92, .36, .045), .23)
black = material('Ink', (.003, .005, .012), .13)
ivory = material('Cream', (.96, .67, .34), .38)
for s in (-1, 1):
    oval('Eye rim', black, (.53*s, -.78, .16), (.322, .28, .322))
    oval('Amber', gold, (.53*s, -.846, .16), (.288, .26, .288))
    oval('Pupil', black, (.53*s, -1.02, .16), (.105, .121, .222))
    oval('Nostril', black, (.128*s, -.96, -.18), (.047, .029, .061))
    horn = oval('Horn', ivory, (.61*s, .04, .84), (.226, .22, .48))
    for v in horn.data.vertices:
        u = (v.co.z + .48) / .96
        v.co.x = v.co.x * (1.3 - u) + s * .23 * u
        v.co.y = v.co.y * (1.3 - u) + .36 * u*u

bpy.ops.object.camera_add(location=(2.25, -7, 1.65))
scene.camera = bpy.context.object
scene.camera.data.type = 'ORTHO'
scene.camera.data.ortho_scale = 3.55
point(scene.camera)
for pos, color, power, size in [
        ((-3, -4, 5), (1, .87, .7), 580, 3),
        ((4, -2, 1), (.46, .74, 1), 245, 3),
        ((1, 3, 3), (1, .56, .26), 800, 2)]:
    bpy.ops.object.light_add(type='AREA', location=pos)
    light = bpy.context.object
    light.data.color, light.data.energy, light.data.size = color, power, size
    point(light)
scene.world = bpy.data.worlds.new('Night')
scene.world.node_tree.nodes['Background'].inputs[0].default_value = (.008, .016, .045, 1)
scene.render.engine = 'CYCLES'
scene.cycles.samples = 24
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 960, 800
scene.render.filepath = str(out / 'Hatchling.png')
select(head)
for area in bpy.context.screen.areas:
    if area.type == 'VIEW_3D':
        area.spaces.active.region_3d.view_perspective = 'CAMERA'
        area.spaces.active.overlay.show_overlays = False
path = str(out / 'Hatchling.blend')
finish(bpy.ops.wm.save_as_mainfile(filepath=path, compress=True))
finish(bpy.ops.wm.open_mainfile(filepath=path))
head, copy = (bpy.data.objects[name] for name in ('Live', 'Baked'))
assert not head.data.uv_layers and copy.data.uv_layers
live = head.active_material.paint_stack.active
baked = copy.active_material.paint_stack.active
assert baked.coverage.packed_file and baked.baked_mask.packed_file
assert live.pattern.kind == 'REPTILE' and baked.pattern.kind == 'NONE'
assert 'density' in head.data['_bp_sculpt_layers']['layer_2']
assert 'pattern' not in copy.data['_bp_sculpt_layers']['layer_1']
initial = baked.roughness
live.roughness = .71
assert baked.roughness == initial
live.roughness = .28
mode(mode='SCULPT')
finish(edit(action='CONTROL', control='DENSITY', weight=.2, **args))
mode(mode='OBJECT')
finish(bpy.ops.wm.open_mainfile(filepath=path))
finish(bpy.ops.render.render(write_still=True))
print('PASS hatchling workflow seconds', perf_counter() - start)
