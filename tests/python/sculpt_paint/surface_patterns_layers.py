# SPDX-License-Identifier: GPL-2.0-or-later
"""Procedural layers regenerate from rest without affecting manual layers."""
from pathlib import Path
import sys
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import native_sculpt as sculpt


def relief():
    mesh, basis, _, ctx = sculpt.clay_compare.setup('Clay', 'sphere', 129)
    mesh.uv_layers.remove(mesh.uv_layers.active)
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='ADD', name="Wrinkles") == {'FINISHED'}
    sculpt.line(sculpt.activate('Wrinkle'), ctx)
    manual = sculpt.positions(mesh)
    assert np.any(manual != basis.reshape(-1, 3))
    params = dict(pattern_type=1, pattern_size=.15, pattern_seed=17, height_scale=-.02)
    assert edit(action='PATTERN', **params) == {'FINISHED'}
    pores = sculpt.positions(mesh)
    assert np.max(np.abs(pores - manual)) > .005
    edit(action='UPDATE_PATTERN', pattern_seed=32, height_scale=-.02)
    assert not np.allclose(pores, sculpt.positions(mesh))
    edit(action='UPDATE_PATTERN', **params)
    np.testing.assert_allclose(sculpt.positions(mesh), pores, atol=1e-6)
    edit(action='DOWN')
    edit(action='VISIBILITY')
    np.testing.assert_allclose(sculpt.positions(mesh), manual, atol=1e-6)
    edit(action='VISIBILITY')
    edit(action='MASK')
    np.testing.assert_allclose(sculpt.positions(mesh), manual, atol=1e-6)
    edit(action='UNMASK')
    np.testing.assert_allclose(sculpt.positions(mesh), pores, atol=1e-6)
    bpy.ops.sculpt.pattern_settings()
    assert bpy.context.scene.surface_pattern.seed == 17


relief()


bpy.ops.object.mode_set(mode='OBJECT')

def reopen():
    import tempfile
    from time import perf_counter

    mesh = bpy.context.object.data
    original = sculpt.positions(mesh)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "pore-study.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        obj = bpy.context.object
        mesh = obj.data
        mat = obj.active_material
        assert not mesh.uv_layers
        np.testing.assert_array_equal(sculpt.positions(mesh), original)
        bpy.ops.object.mode_set(mode='SCULPT')
        start = perf_counter()
        edit = bpy.ops.sculpt.layer_edit
        assert edit(action='UPDATE_PATTERN', pattern_seed=23, height_scale=-.02) == {'FINISHED'}
        bpy.context.view_layer.update()
        print("Sculpt regeneration ms", (perf_counter() - start) * 1000)
        assert not np.allclose(sculpt.positions(mesh), original)
        edit(action='UPDATE_PATTERN', pattern_seed=17, pattern_size=.15, height_scale=-.02)
        np.testing.assert_allclose(sculpt.positions(mesh), original, atol=1e-6)


reopen()


def mapping():
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='PATTERN', pattern_mapping=2, pattern_uv="Absent") == {'CANCELLED'}
    mesh, basis, _, ctx = sculpt.clay_compare.setup('Clay', 'cylinder', 81)
    image = bpy.data.images.new("Gray", 8, 8, float_buffer=True)
    image.pixels[:] = [.6, .6, .6, 1] * 64
    image.update()
    uv = mesh.uv_layers.active.name
    args = dict(pattern_type=3, pattern_uv=uv, pattern_image=image.name, height_scale=.1)
    assert edit(action='PATTERN', pattern_mapping=2, **args) == {'FINISHED'}
    first = sculpt.positions(mesh)
    assert edit(action='UPDATE_PATTERN', pattern_mapping=1, **args) == {'FINISHED'}
    np.testing.assert_allclose(sculpt.positions(mesh), first, atol=1e-6)
    np.testing.assert_allclose(np.linalg.norm(first - basis.reshape(-1, 3), axis=1), .06, atol=1e-6)
    bpy.ops.object.mode_set(mode='OBJECT')


mapping()


def controls():
    obj = bpy.context.object
    mesh = obj.data
    center = len(mesh.vertices) // 2
    hidden = mesh.attributes.new(".hide_vert", 'BOOLEAN', 'POINT')
    hidden.data[center+1].value = True
    from bl_operators.surface_patterns import control_dab
    args = dict(stroke=[control_dab(mesh.vertices[center].co[:])], radius=.3)
    bpy.ops.object.mode_set(mode='SCULPT')
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='CONTROL', **args) == {'FINISHED'}
    assert mesh['_bp_sculpt_layers']['layer_1']['mask'][center] < .01


controls()


def comb():
    from bl_operators.surface_patterns import control_dab
    edit = bpy.ops.sculpt.layer_edit
    mesh = bpy.context.object.data
    args = dict(pattern_type=4, pattern_size=.32, height_scale=.05)
    assert edit(action='PATTERN', **args) == {'FINISHED'}
    first = sculpt.positions(mesh)
    stroke = [control_dab((0, y, 0)) for y in (-.3, 0, .3)]
    assert edit(action='CONTROL', control='FLOW', stroke=stroke, radius=.6) == {'FINISHED'}
    layer = mesh['_bp_sculpt_layers']['layer_2']
    flow = np.array(layer["flow"]).reshape(-1, 3)
    assert flow[len(flow)//2, 1] > .9
    assert np.max(abs(first - sculpt.positions(mesh))) > .0001
    edit(action='UPDATE_PATTERN', pattern_seed=22, **args)
    np.testing.assert_array_equal(np.array(layer['flow']).reshape(-1, 3), flow)
    bpy.ops.object.mode_set(mode='OBJECT')


comb()


def population():
    from bl_operators.surface_patterns import control_dab
    mesh, basis, _, ctx = sculpt.clay_compare.setup('Clay', 'flat', 193)
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='PATTERN', pattern_type=4, pattern_size=.3, height_scale=.1) == {'FINISHED'}
    first = sculpt.positions(mesh)[:, 2]
    args = dict(stroke=[control_dab((0, 0, 0))], radius=1000)
    assert edit(action='CONTROL', control='DENSITY', weight=.35, **args) == {'FINISHED'}
    dense = sculpt.positions(mesh)[:, 2]
    assert np.count_nonzero(dense) > np.count_nonzero(first)
    np.testing.assert_array_equal(first[first > 0], dense[first > 0])
    edit(action='CONTROL', control='SCALE', weight=-.4, **args)
    smaller = sculpt.positions(mesh)[:, 2]
    assert np.count_nonzero(smaller) < np.count_nonzero(dense)
    assert np.all(smaller <= dense)
    layer = mesh['_bp_sculpt_layers']['layer_1']
    assert min(layer['density']) > .34 and max(layer['scale']) < -.39


population()


def bake_relief():
    from bl_operators.surface_patterns import control_dab
    mesh, basis, _, ctx = sculpt.clay_compare.setup('Clay', 'flat', 129)
    mesh.uv_layers.remove(mesh.uv_layers.active)
    edit = bpy.ops.sculpt.layer_edit
    edit('EXEC_DEFAULT', True, action='PATTERN', pattern_type=2, height_scale=.04)
    edit('EXEC_DEFAULT', True, action='CONTROL', stroke=[control_dab((0, 0, 0))], radius=.5)
    before = sculpt.positions(mesh)
    assert edit('EXEC_DEFAULT', True, action='BAKE_PATTERN') == {'FINISHED'}
    np.testing.assert_allclose(sculpt.positions(mesh), before, atol=1e-6)
    assert 'pattern' not in mesh['_bp_sculpt_layers']['layer_1']
    sculpt.line(sculpt.activate('Soft Clay'), ctx)
    assert not np.allclose(before, sculpt.positions(mesh))
    with bpy.context.temp_override(**ctx):
        bpy.ops.ed.undo()
        mesh = bpy.context.object.data
        np.testing.assert_allclose(sculpt.positions(mesh), before, atol=1e-6)
        bpy.ops.ed.undo()
        mesh = bpy.context.object.data
        assert mesh['_bp_sculpt_layers']['layer_1']['pattern'] == 2


bake_relief()


def remesh():
    from bl_operators.surface_patterns import control_dab
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24)
    obj = bpy.context.object
    mesh = obj.data
    dabs = [control_dab((x, 0, .98)) for x in (-.1, 0, .1)]
    args = dict(radius=.55, stroke=dabs)
    bpy.ops.object.mode_set(mode='SCULPT')
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='PATTERN', pattern_type=4, pattern_size=.35, height_scale=.05) == {'FINISHED'}
    for control in ('FLOW', 'SCALE', 'DENSITY', 'MASK'):
        assert edit(action='CONTROL', control=control, weight=.2, **args) == {'FINISHED'}
    original = sculpt.positions(mesh)
    mesh.remesh_voxel_size = .12
    for action, name in [('VOXEL', 'Remeshed Layers'), ('UNIFORM', 'Triangle Layers'), ('ADAPTIVE', 'Refined Layers')]:
        assert edit(action=action) == {'FINISHED'}
        dest = bpy.data.objects[name].data
        layer = dest['_bp_sculpt_layers']['layer_1']
        count = len(dest.vertices)
        assert len(layer['flow']) == 3 * count and max(layer['flow']) > .05
        assert min(layer['mask']) < .95
        for key in ('density', 'scale'):
            assert len(layer[key]) == count and max(layer[key]) > .05
        np.testing.assert_array_equal(original, sculpt.positions(mesh))


remesh()


def seams():
    obj = bpy.context.object
    mesh = obj.data
    edit = bpy.ops.sculpt.layer_edit
    uv = mesh.uv_layers.active.name
    assert edit(action='PATTERN', pattern_mapping=2, pattern_uv=uv, height_scale=.01) == {'FINISHED'}
    assert edit(action='VOXEL') == {'FINISHED'}
    target = bpy.data.objects['Remeshed Layers.001']
    stack = target.data['_bp_sculpt_layers']
    assert uv in stack['uv_risk'].splitlines()
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.objects.active = target
    target.select_set(True)
    bpy.ops.object.mode_set(mode='SCULPT')
    assert edit(action='KEEP_UV') == {'FINISHED'}
    assert stack['layer_2']['mapping'] == 2
    assert edit(action='TRIPLANAR') == {'FINISHED'}
    assert stack['layer_2']['mapping'] == 1
    assert mesh['_bp_sculpt_layers']['layer_2']['mapping'] == 2


seams()


def topology():
    mesh, basis, _, ctx = sculpt.clay_compare.setup('Clay', 'flat', 65)
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='PATTERN', height_scale=.1) == {'FINISHED'}
    snapshot = sculpt.positions(mesh)
    try:
        bpy.ops.sculpt.dynamic_topology_toggle()
    except RuntimeError as err:
        assert 'Bake sculpt layers' in str(err)
    assert not bpy.context.object.use_dynamic_topology_sculpting
    np.testing.assert_array_equal(snapshot, sculpt.positions(mesh))
    bpy.ops.object.mode_set(mode='OBJECT')
    ob = bpy.context.object
    bend = ob.modifiers.new("Bend", 'SIMPLE_DEFORM')
    bend.deform_method = 'BEND'
    bend.angle = .5
    ob.update_tag()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    assert not np.allclose(sculpt.positions(ob.evaluated_get(depsgraph).data), snapshot)
    np.testing.assert_array_equal(sculpt.positions(mesh), snapshot)
    mesh, basis, _, ctx = sculpt.clay_compare.setup('Clay', 'flat', 33)
    sculpt.subdivide_clay_fixture()
    assert edit(action='ADD') == {'FINISHED'}
    stack = mesh['_bp_sculpt_layers']
    assert stack['grid_area']
    try:
        edit(action='PATTERN')
    except RuntimeError as err:
        assert 'regular mesh' in str(err)
    assert list(stack['order']) == [1] and 'pattern' not in stack['layer_1']


topology()
