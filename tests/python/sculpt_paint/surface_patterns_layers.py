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


def material():
    bpy.ops.object.mode_set(mode='OBJECT')
    obj = bpy.context.object
    assert not obj.data.uv_layers
    mat = bpy.data.materials.new("Surface")
    obj.data.materials.append(mat)
    tree = mat.node_tree
    normal = tree.nodes.new("ShaderNodeNormalMap")
    shader = tree.nodes['Principled BSDF']
    tree.links.new(normal.outputs[0], shader.inputs['Normal'])
    bpy.context.scene.surface_pattern.kind = 'PORES'
    assert bpy.ops.material.pattern_layer() == {'FINISHED'}
    layer = mat.paint_stack.active
    assert not layer.coverage and layer.pattern.kind == 'PORES'
    bump = shader.inputs['Normal'].links[0].from_node
    assert bump.inputs['Normal'].links[0].from_node == normal
    group = next(n.node_tree for n in tree.nodes if n.get("paint_role") == 'pattern')
    layer.pattern.seed = 123
    assert group.nodes['Seed'].outputs[0].default_value == 123
    assert shader.inputs['Base Color'].is_linked and bump.inputs['Height'].is_linked


material()


def channels():
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    layer = stack.active
    nodes = {n.get('paint_role'): n for n in mat.node_tree.nodes if n.get('paint_uid') == layer.uid}
    for key in ('color', 'roughness', 'metallic', 'height'):
        setattr(layer, 'lock_' + key, True)
        assert not nodes[key].inputs[0].is_linked
        setattr(layer, 'lock_' + key, False)
        assert nodes[key].inputs[0].links[0].from_node == nodes['weight_' + key]
    layer.invert_roughness = True
    layer.amount_roughness = .25
    layer.opacity = .5
    assert nodes['coverage'].inputs[1].default_value == .5
    assert nodes['response_roughness'].inputs[1].default_value == -.25
    assert nodes['response_roughness'].inputs[2].default_value == .25
    assert nodes['response_height'].inputs[1].default_value == 1
    assert nodes['response_metallic'].inputs[2].default_value == 0
    assert bpy.ops.material.paint_layer_edit(action='COPY') == {'FINISHED'}
    stack.active.pattern.seed = 89
    stack.active.clip = True
    assert stack.layers[0].pattern.seed == 123 and stack.active.invert_roughness
    assert bpy.ops.material.paint_layer_edit(action='DOWN') == {'FINISHED'}
    assert stack.layers[0].pattern.seed == 89


channels()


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
        paint = mat.paint_stack.active.pattern
        start = perf_counter()
        paint.seed = 13
        bpy.context.view_layer.update()
        print("Material dependency update ms", (perf_counter() - start) * 1000)
        np.testing.assert_array_equal(sculpt.positions(mesh), original)
        bpy.ops.object.mode_set(mode='SCULPT')
        start = perf_counter()
        edit = bpy.ops.sculpt.layer_edit
        assert edit(action='UPDATE_PATTERN', pattern_seed=23, height_scale=-.02) == {'FINISHED'}
        bpy.context.view_layer.update()
        print("Sculpt regeneration ms", (perf_counter() - start) * 1000)
        assert not np.allclose(sculpt.positions(mesh), original)
        assert paint.seed == 13
        edit(action='UPDATE_PATTERN', pattern_seed=17, pattern_size=.15, height_scale=-.02)
        np.testing.assert_allclose(sculpt.positions(mesh), original, atol=1e-6)


reopen()
