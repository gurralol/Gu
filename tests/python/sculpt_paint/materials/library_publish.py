# SPDX-License-Identifier: GPL-2.0-or-later
"""Validate a native publication for each authoring action and exercise non-graph payloads."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_pack as pack, material_publish as library
from bl_operators import material_recipe as recipe, material_shelf as shelf, material_templates as templates

sys.path.insert(0, str(Path(__file__).parent))
from shelf import reference


def test(root):
    ctx = bpy.context
    mat = recipe.apply_steel(ctx, resolution=64)
    stack = mat.paint_stack
    stack.active_index = next(i for i, layer in enumerate(stack.layers) if layer.effects)
    stack.export_format = 'PNG'
    stack.export_preset = 'ORM'
    stack.normal_convention = 'DIRECTX'
    bpy.ops.paint.texture_paint_toggle()
    brush = ctx.tool_settings.image_paint.brush
    stamp = bpy.data.images.new("Dab", 64, 64, alpha=True)
    pixels = np.ones((64, 64, 4), dtype=np.float32)
    pixels[:32, :, :3] = 0.
    stamp.pixels.foreach_set(pixels.ravel())
    stamp.update()
    world = bpy.data.worlds.new("Sun patch")
    env = world.node_tree.nodes.new('ShaderNodeTexEnvironment')
    env.image = stamp
    world.node_tree.links.new(env.outputs[0], world.node_tree.nodes['Background'].inputs[0])
    items = dict(smart=mat, mask=mat, template=mat, brush=brush, stamp=stamp, environment=world)
    tree = md.new('Linen')
    color = md.add(tree, 'COLOR', R=.33, G=.12, B=.065)
    md.output(tree, color, 'Color', 'color')
    items['procedural'] = tree
    assert library.validate(tree, kind='filter')['errors']
    effect = items['filter'] = md.new('Source')
    md.output(effect, md.add(effect, 'SOURCE'), 'Color', 'color')
    original = set(bpy.data.user_map())
    entries = {}
    for kind, asset in items.items():
        name = asset.name
        options = dict(kind=kind, uid='new-'+kind, version=2, title=name, tags=('test',),
                       description='Demonstration', author='Studio', record='Authoring test')
        report = library.validate(asset, **options)
        assert not report['errors'] and report['outputs'], (kind, report)
        assert set(bpy.data.user_map()) == original
        item = entries[kind] = library.write(root, asset, **options)
        assert item['title'] == asset.name == name and item['version'] == 2, kind
        assert item['preview']['sha256'] and item['source']['record'] == 'Authoring test'
        print('Checked', kind, name, flush=True)
        assert set(bpy.data.user_map()) == original
    assert stamp.is_dirty and not stamp.packed_file
    assert library.validate(mat, kind='brush')['errors']
    assert library.validate(stamp, uid='../bad', kind='stamp')['errors']
    assert library.validate(stamp, catalog='../out', kind='stamp')['errors']
    assert library.validate(stamp, kind='stamp', tags=('same', 'same'))['errors']
    try:
        library.publish(root, stamp, kind='stamp')
    except ValueError:
        pass
    else:
        raise AssertionError("Replaced a nonempty directory")
    pack.build_pack(root, 'author-kit')
    lib = shelf.register_library(ctx, root)
    stack.export_format = 'EXR'
    stack.export_preset = 'UNLIT'
    stack.normal_convention = 'OPENGL'
    assert bpy.ops.material.paint_asset(**reference(lib, entries['template'])) == {'FINISHED'}
    assert stack.export_format == 'PNG' and stack.export_preset == 'ORM' and stack.normal_convention == 'DIRECTX'
    assert bpy.ops.material.publish_asset(kind='stamp', source=stamp.name, title='Author Stamp',
                                         uid='stamp-test', version=3, directory=str(root.parent),
                                         register_pack=False) == {'FINISHED'}
    assert pack.validate_pack(root.parent/'stamp-test-v3')['items'][0]['title'] == 'Author Stamp'
    print('PASS publication actions, previews, validation, cleanup and reusable export template')
    assert bpy.ops.material.paint_asset(**reference(lib, entries['brush'])) == {'FINISHED'}
    assert ctx.tool_settings.image_paint.brush.image_brush_type == 'DRAW'
    assert library.graph_type(templates.create('FILTER')) == 'filter'
    for key, mode in (('GENERATOR', 'mask_graph'), ('BRUSH', 'brush_graph')):
        graph = templates.create(key)
        assert library.graph_type(graph) == mode
        uid = key.lower() + '-template'
        assert bpy.ops.material.publish_asset(kind=mode, source=graph.name, title=graph.name,
                                             uid=uid, directory=str(root.parent),
                                             register_pack=False) == {'FINISHED'}
        folder = root.parent/(uid+'-v1')
        item, = pack.validate_pack(folder)['items']
        assert item['type'] == 'NODETREE' and item['kind'] == library.GRAPH_TYPES[mode]
        registered = shelf.register_library(ctx, folder)
        material = ctx.object.active_material
        count = len(bpy.data.node_groups)
        assert bpy.ops.material.paint_asset(**reference(registered, item)) == {'FINISHED'}
        if key == 'GENERATOR':
            active = ctx.object.active_material.paint_stack.active
            effect = next(e for e in active.effects if e.get('graph_kind') == 'mask')
            assert effect['graph_source'] != graph and effect.frozen
        else:
            assert ctx.object.active_material == material and len(bpy.data.node_groups) == count
            tip = ctx.tool_settings.image_paint.brush.mask_texture.image
            assert tip.packed_file and np.ptp(np.array(tip.pixels[:])[::4]) > .1
    print('PASS native brush activation, template publication, mask effect and generated brush alpha')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as work:
        test(Path(work)/'Studio')
