# SPDX-License-Identifier: GPL-2.0-or-later
"""Full precision material exchange with and without the source library."""
import json
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_exchange as exchange, material_publish
from bl_operators.material_graph import pixels


def example():
    tree = md.new('Opal stone')
    tree.size = 2.
    tree.seed = 7
    source = md.add(tree, 'SHAPE', x=-480, y=0, Shape='STAR')
    smooth = md.add(tree, 'GAUSSIAN_BLUR', x=-225, y=0, Radius=5)
    md.expose(smooth, 'Radius', name="Softness", minimum=1, maximum=9)
    normal = md.add(tree, 'HEIGHT_NORMAL', x=0, y=0, Format='DIRECTX')
    color = md.add(tree, 'COLOR', x=0, y=-300, R=.3, G=.5, B=1.6, A=.4)
    material = md.add(tree, 'BUNDLE', x=240, y=0, Metallic=.2, Roughness=.55)
    md.link(tree, source, 'Mask', smooth, 'Value')
    md.link(tree, smooth, 'Value', normal, 'Height')
    md.link(tree, smooth, 'Value', material, 'Height')
    md.link(tree, normal, 'Normal', material, 'Normal')
    md.link(tree, color, 'Color', material, 'Color')
    md.output(tree, material, 'Material', 'material')
    return tree


def assert_rejected(fn, text):
    try:
        fn()
    except ValueError as ex:
        assert text in str(ex), ex
    else:
        raise AssertionError(text)


def test(root):
    tree = example()
    value = md.parameters(tree)[0]
    options = dict(width=96, height=48, overrides={value.uid: 3})
    expected = md.evaluate(tree, **options)['material']
    path = exchange.publish(tree, root/'Published', normal='DIRECTX', **options)
    assert value.value == 5
    info = json.loads((path/'Frozen/images.json').read_text())
    assert info['meters'] == [2., 1.] and info['normal'] == 'DIRECTX'
    assert info['channels']['color']['encoding'] == 'SCENE_LINEAR'
    assert info['channels']['color']['alpha'] == 'STRAIGHT'
    assert info['channels']['height']['encoding'] == 'DATA'
    assert_rejected(lambda: exchange.bake(tree, path, width=8, height=8), 'empty')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mat = exchange.import_material(path)
    shader = mat.node_tree.nodes['Principled BSDF']
    assert shader.inputs['Alpha'].links[0].from_node.name == 'color'
    assert shader.inputs['Normal'].links[0].from_node.type == 'NORMAL_MAP'
    assert shader.inputs['Normal'].links[0].from_node.inputs['Color'].links[0].from_node.type == 'VECT_MATH'
    for role, value in expected.items():
        image = mat.node_tree.nodes[role].image
        assert image.packed_file
        np.testing.assert_allclose(pixels(image)[..., :value.shape[-1]], value, rtol=0, atol=1e-6)
    assert not bpy.data.libraries
    tree = material_publish.load(path/'Source', 'local-graph')
    actual = md.evaluate(tree, width=96, height=48)['material']
    for role in expected:
        np.testing.assert_allclose(actual[role], expected[role], rtol=0, atol=1e-6)
    (path/'Frozen/color.exr').write_bytes(b'changed')
    before = len(bpy.data.materials), len(bpy.data.images)
    assert_rejected(lambda: exchange.import_material(path), "changed")
    assert before == (len(bpy.data.materials), len(bpy.data.images))
    mesh = md.new("Mesh mask")
    source = md.add(mesh, 'MESH_MAP', Role='AO')
    md.output(mesh, source, 'Value', 'ao')
    destination = root/'Mesh'
    assert_rejected(lambda: exchange.bake(mesh, destination), 'AO')
    assert not destination.exists()
    exchange.bake(mesh, destination, width=16, height=8, maps={'AO': np.ones((8, 16, 4), np.float32)})
    assert json.loads((destination/'images.json').read_text())['required_maps'] == ['AO']
    source = md.add(mesh, 'CONSTANT')
    md.output(mesh, source, 'Value', '../invalid')
    assert_rejected(lambda: exchange.bake(mesh, root/'Invalid', width=8, height=8,
                                         maps={'AO': np.ones((8, 8, 4), np.float32)}), "Invalid ID")
    assert not (root/'Invalid').exists()
    print("PASS editable and frozen exchange, direct normal correction, clean Principled import and failures")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as work:
        test(Path(work))
