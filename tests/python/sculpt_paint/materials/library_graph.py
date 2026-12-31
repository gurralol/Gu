# SPDX-License-Identifier: GPL-2.0-or-later
"""Portable assets keep their external role contract, without freezing mesh data into author copies."""
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_publish as library
from bl_operators import material_publish_graph as graphs


def exercise(root):
    tree = md.new('Wear')
    child = md.new('Relief')
    node = md.add(child, 'MESH_MAP', Role='CURVATURE')
    md.output(child, node, 'Value', 'height')
    group = md.group(tree, child)
    md.output(tree, group, 'height', 'height')
    rough = md.add(tree, 'CONSTANT', Value=.4)
    md.output(tree, rough, 'Value', 'roughness')
    p = md.expose(rough, 'Value', name='Roughness', minimum=.1, maximum=.9)
    image = bpy.data.images.new("Dye", 32, 32, alpha=True)
    pixels = np.full((32, 32, 4), (.42, .34, .27, 1.), np.float32)
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    image.filepath_raw = str(root.parent/'private.png')
    picture = md.add(tree, 'IMAGE', image=image)
    md.output(tree, picture, 'Color', 'color')
    uid = 'local-wear'
    params = dict(uid=uid, controls={p.uid: .27}, presets={'Smooth': {p.uid: .14}}, size=.36, seed=3)
    report = library.validate(tree, **params)
    assert not report['errors'] and len(report['probes']) == 8, report
    assert report['required_maps'] == ['CURVATURE'] and len(report['images']) == 1
    assert not library.validate(tree, controls={p.uid: .18}, preview=False)['errors']
    assert library.validate(tree, presets={'Invalid': {'missing-key': 0}})['errors']
    assert library.validate(tree, seed=-1)['errors'] and library.validate(tree, size=0)['errors']
    result = library.publish(root, tree, **params)
    item, = result['items']
    assert (root/item['path']).with_name('example.png').is_file()
    assert item['preview']['camera'] == 'Reference geometry'
    assert abs(item['inputs']['roughness']['default']-.27) < 1e-5
    assert image.is_dirty and not image.packed_file and image.filepath_raw.endswith('private.png')
    assert abs(p.value-.4) < 1e-6 and not tree.presets
    bpy.ops.wm.read_factory_settings(use_empty=True)
    copy = library.load(root, uid)
    assert md.required_maps(copy) == {'CURVATURE'}
    try:
        md.evaluate(copy, width=64, height=64)
    except ValueError as ex:
        assert 'CURVATURE' in str(ex)
    else:
        raise AssertionError("A reference geometry swatch was bound as actual mesh data")
    assert len(graphs.check_controls(copy)) == 8
    inputs, _ = graphs.fixture(80, {'CURVATURE'})
    values = md.evaluate(copy, width=80, height=80, maps=inputs)
    np.testing.assert_allclose(values['height'], inputs['CURVATURE'][..., :1], atol=1e-6)
    np.testing.assert_allclose(values['roughness'], .27, atol=1e-6)
    np.testing.assert_allclose(values['color'][0, 0], (.42, .34, .27, 1.), atol=.004)
    source = next(n.image for n in copy.nodes if getattr(n, 'image', None))
    assert source.packed_file and 'private' not in source.filepath
    assert all(not block.library for block in bpy.data.user_map())
    print('PASS portable images, nested map roles, defaults, extreme values, random overrides and presets')


with tempfile.TemporaryDirectory() as parent:
    exercise(Path(parent)/'Published')
