# SPDX-License-Identifier: GPL-2.0-or-later
"""Live shader outputs, source isolation, metadata and undo including sparse tile saves."""
from pathlib import Path
import tempfile
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_publish import publish, edit, verify, material, outputs, tag, render
from native_eval import evaluate
from native_brush import view, samples, activate, paint, pixels


def stack():
    return material().native_paint


def other_materials():
    original = material()
    source = stack().entries[stack().active_uid].image
    for name in ('Shared', 'Unrelated'):
        mat = bpy.context.object.active_material = bpy.data.materials.new(name)
        mat.use_fake_user = True
        data = mat.native_paint
        data.initialize(resolution=256)
        layer = data.add('LAYER')
        layer.paint_rgb = True
        ch = data.add('CHANNEL', role='color', parent_uid=layer.uid)
        if name == 'Unrelated':
            source = bpy.data.images.new("Independent", 256, 256, alpha=True)
        data.add('TARGET', image=source, parent_uid=ch.uid)
        assert publish(live=True) == {'FINISHED'}
    bpy.context.object.active_material = original


def check_other_materials():
    def output(name):
        return next(n.image for n in bpy.data.materials[name].node_tree.nodes
                    if n.type == 'TEX_IMAGE' and n.get(tag) == 1)
    np.testing.assert_array_equal(pixels(output("Shared")), pixels(outputs()[1]))
    assert pixels(output("Unrelated"))[0] == 0


def test(folder):
    assert edit(action='START', resolution=256) == {'FINISHED'}
    layer = stack().entries[stack().entries[stack().active_uid].parent_uid].parent_uid
    for ch in stack().entries:
        if ch.role in ('roughness', 'metallic'):
            ch.locked = False
            ch.value = (.33, .33, .33, 1)
    assert publish(live=True) == {'FINISHED'}
    other_materials()
    initial = outputs()
    verify()
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    stack().select(stack().active_uid)
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'line', 96)
    bpy.ops.ed.undo_push(message="Live paint")
    # A pending independent edit must not be published by another material's stroke.
    image = bpy.data.images['Independent']
    image.pixels[:4] = (1, 0, 0, 1)
    image.update()
    paint(ctx, events)
    assert np.count_nonzero(pixels(initial[1])[3::4]) > 40 and initial == outputs()
    verify()
    check_other_materials()
    assert bpy.ops.ed.undo() == {'FINISHED'}
    verify()
    check_other_materials()
    assert bpy.ops.ed.redo() == {'FINISHED'}
    verify()
    check_other_materials()
    bpy.ops.paint.texture_paint_toggle()
    stack().entries[layer].opacity = .43
    verify()
    assert edit(action='HIDE', uid=layer) == {'FINISHED'}
    verify()
    assert edit(action='HIDE', uid=layer) == {'FINISHED'}
    verify()
    path = str(folder / 'live.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    verify()
    stack().entries[layer].opacity = .7
    verify()
    assert edit(action='FILL', color=(1, 0, 0, 1)) == {'FINISHED'}
    verify()
    engines = ['CYCLES', 'BLENDER_EEVEE'] if '--eevee' in sys.argv else ['CYCLES']
    red = {engine: render(folder, engine, engine + '-red') for engine in engines}
    stack().entries[stack().active_uid].hidden = True
    verify()
    for engine in engines:
        assert np.any(abs(render(folder, engine, engine + '-hidden') - red[engine]) > .005)
    output = outputs()[1]
    output.pixels[0] = .125
    output.update()
    before = pixels(output)
    stack().entries[layer].opacity = .2
    np.testing.assert_array_equal(pixels(output), before)
    for node in list(material().node_tree.nodes):
        if node.get(tag):
            material().node_tree.nodes.remove(node)
    assert edit(action='HIDE', uid=layer) == {'FINISHED'}
    assert bpy.ops.wm.save_mainfile() == {'FINISHED'}
    print("PASS live projection, undo, redo, metadata, Cycles, reload, edited image and adapter deletion")


def sparse(folder):
    mat = bpy.context.object.active_material = bpy.data.materials.new('Live tiles')
    data = mat.native_paint
    data.initialize(resolution=32)
    layer = data.add('LAYER')
    layer.paint_rgb = True
    image = bpy.data.images.new("Tiles", 32, 32, tiled=True, alpha=True)
    image.filepath_raw = "//Tiles.<UDIM>.png"
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.tile_add(number=1011, width=32, height=32, fill=True, alpha=True)
    for i, tile in enumerate(image.tiles):
        tile.pixels.foreach_set(np.random.default_rng(i).random(32 * 32 * 4, dtype=np.float32))
    image.update()
    image.pack()
    ch = data.add('CHANNEL', role='color', parent_uid=layer.uid)
    data.add('TARGET', image=image, parent_uid=ch.uid)
    assert publish(live=True) == {'FINISHED'}
    layer.opacity = .22
    image.tiles[1].pixels.foreach_set(np.random.default_rng(42).random(32 * 32 * 4, dtype=np.float32))
    path = str(folder / 'tiles.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for tile in outputs()[1].tiles:
        np.testing.assert_allclose(tile.pixels[:], evaluate('color', tile=tile.number).ravel(), atol=1e-6)
    assert publish(disconnect=True) == {'FINISHED'}
    print("PASS live multi-tile metadata, source edit and cold read")


with tempfile.TemporaryDirectory() as folder:
    test(Path(folder))
    sparse(Path(folder))
