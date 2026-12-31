# SPDX-License-Identifier: GPL-2.0-or-later
"""Author in one factory process. Install and regenerate in a fresh offline profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_eval as ev
from bl_operators import material_publish as library, material_pack as pack, material_shelf as shelf

sys.path.insert(0, str(Path(__file__).parent))
from shelf import reference


def author(root):
    graph = md.new('Lacquer')
    child = md.new('Dye')
    picture = bpy.data.images.new("Dye Sample", 32, 32, alpha=True)
    pixels = np.full((32, 32, 4), (.071, .35, .29, 1.), np.float32)
    pixels[:, :16, :3] *= .5
    picture.pixels.foreach_set(pixels.ravel())
    picture.update()
    md.output(child, md.add(child, 'IMAGE', image=picture), 'Color', 'color')
    md.output(graph, md.group(graph, child), 'color', 'color')
    roughness = md.add(graph, 'CONSTANT', Value=.22)
    param = md.expose(roughness, 'Value', name='Haze', minimum=.12, maximum=.97)
    md.output(graph, roughness, 'Value', 'roughness')
    report = library.publish(root, graph, uid='lacquer', title='Glazed Lacquer', version=4,
                             tags=['ceramic'], presets={'Matte': {param.uid: .78}})
    item, = report['items']
    assert item['preview']['sha256'] and item['preview']['detail']
    assert item['inputs']['haze']['max'] > .96 and item['version'] == 4


def reopen(root):
    ctx = bpy.context
    assert not bpy.data.filepath and not any(g.bl_idname == md.TREE for g in bpy.data.node_groups)
    lib = shelf.register_library(ctx, root)
    item, = pack.validate_pack(root)['items']
    ctx.object.active_material.paint_stack.resolution = 96
    bpy.ops.paint.texture_paint_toggle()
    assert bpy.ops.material.paint_asset(**reference(lib, item)) == {'FINISHED'}
    layer = ctx.object.active_material.paint_stack.active
    graph = layer['graph_source']
    assert graph['publication_version'] == 4 and not graph.library and not graph.asset_data
    resources = json.loads(graph['publication_dependencies'])
    assert len(resources['graphs']) == len(resources['images']) == 1
    assert resources['images'][0]['sha256'] == item['images'][0]['sha256']
    assert [preset.name for preset in graph.presets] == ['Matte']
    root.rename(root.with_name('offline'))
    roughness = md.parameters(graph)[0]
    stack = layer.id_data.paint_stack
    np.testing.assert_allclose(ev.evaluate(stack, 'roughness')[0], .22, atol=1e-5)
    layer[roughness.uid] = .83
    assert bpy.ops.material.refresh_graph() == {'FINISHED'}
    np.testing.assert_allclose(ev.evaluate(stack, 'roughness')[0], .83, atol=1e-5)
    roughness.value = .51
    updated = md.evaluate(graph, width=128, height=128)
    np.testing.assert_allclose(updated['roughness'], .51, atol=1e-6)
    assert np.ptp(updated['color'][..., 0]) > .02
    print("PASS fresh profile shelf insert, version, presets, embedded resources and offline regeneration")


if '--' in sys.argv:
    reopen(Path(sys.argv[-1]))
else:
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        root = folder/'Export'
        author(root)
        subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode', '--disable-autoexec',
                        '-t', '4', '-noaudio', '--python-exit-code', '1', '-P', __file__, '--', str(root)],
                       env=dict(os.environ, BLENDER_USER_CONFIG=str(folder/'Other Profile')), check=True, timeout=120)
