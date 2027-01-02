# SPDX-License-Identifier: GPL-2.0-or-later
"""Ready-made painting styles, and turning their result into normal paint."""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_eval import evaluate
from bl_operators import paint_smart, paint_styles
from bl_operators.material_workspace import stack_tiles

SIZE = 128
OP = bpy.ops.material


def setup(size=SIZE, tiles="", painted=True):
    """A canvas with color and values from dark to light, and an empty border."""
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    assert bpy.ops.paint.native_layer(action='START', resolution=size, tiles=tiles) == {'FINISHED'}
    stack = mat.native_paint
    if painted:
        image = stack.entries[stack.active_uid].image
        y, x = np.mgrid[:size, :size]/size
        data = np.stack((x, y, .5+.5*np.sin(x*9)*np.cos(y*7), np.ones_like(x)), axis=2).astype(np.float32)
        data[:size//8] = 0
        for tile in image.tiles:
            tile.pixels.foreach_set(data.ravel())
        image.update()
        image.pack()
    return stack


def layer(stack):
    return paint_smart.selected(stack)


def styles():
    """Each style is one layer with its own look, and can be changed later."""
    stack = setup()
    before = evaluate('color')
    looks = {}
    for key, (name, _, _) in paint_styles.STYLES.items():
        assert OP.paint_style(style=key) == {'FINISHED'}
        found = paint_styles.controls(stack, layer(stack))
        assert sum(e.role == 'STYLE' for e in stack.entries) == 1 and layer(stack).name == name
        assert paint_styles.current(stack, found) == key
        looks[key] = evaluate('color')
        np.testing.assert_array_equal(looks[key][..., 3], before[..., 3])
    for a in looks:
        assert abs(looks[a]-before).mean() > .005, a
        for b in looks:
            assert a == b or abs(looks[a]-looks[b]).mean() > .005, (a, b)
    # Cel shading is flat, and ink is blue.
    light = looks['CEL'][32:, :, :3] @ (.2126, .7152, .0722)
    assert len(np.unique(light.round(3))) < 200
    assert (looks['INK'][32:, :, 2] >= looks['INK'][32:, :, 0] - 1e-3).all()
    # A style is the same after going through the others. The seed of the artist stays.
    found = paint_styles.controls(stack, layer(stack))
    assert OP.paint_style(style='GOUACHE') == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), looks['GOUACHE'])
    found['STYLE_BRUSH'].value[1] = 99
    found['STYLE'].value[0] = 2
    assert paint_styles.current(stack, found) is None
    bpy.ops.paint.native_layer(action='RENAME', uid=layer(stack).uid, name="Mine")
    assert OP.paint_style(style='OIL') == {'FINISHED'}
    assert found['STYLE_BRUSH'].value[1] == 99 and layer(stack).name == "Mine"
    layer(stack).locked = True
    assert OP.paint_style(style='CEL') == {'CANCELLED'} and not OP.paint_style_convert.poll()


def empty():
    """Without paint below the layer is still added."""
    stack = setup(painted=False)
    assert OP.paint_style(style='OIL') == {'FINISHED'}
    assert not evaluate('color')[..., 3].any()
    assert bpy.ops.paint.native_layer(action='SELECT', uid=stack.entries[0].uid) == {'FINISHED'}
    for size, width in ((512, 10), (4096, 76)):
        assert paint_styles.wanted('OIL', size)['STYLE_BRUSH'][0][0] == width


def convert():
    """The result looks the same with masks, opacity and layers above, and can be painted on."""
    stack = setup()
    assert OP.paint_style(style='PASTEL') == {'FINISHED'}
    uid = layer(stack).uid
    assert OP.native_target(uid=uid, channel='mask') == {'FINISHED'}
    mask = next(e for e in stack.entries if e.kind == 'MASK' and e.parent_uid == uid)
    image = mask.image or next(e.image for e in stack.entries if e.parent_uid == mask.uid and e.image)
    ramp = np.ones((SIZE, SIZE, 4), np.float32)
    ramp[..., :3] = (np.mgrid[:SIZE, :SIZE][1]/SIZE)[..., None]
    image.pixels.foreach_set(ramp.ravel())
    image.update()
    image.pack()
    stack.entries[uid].opacity = .7
    assert bpy.ops.paint.native_layer(action='FILL', name="Top", color=(.9, .1, .1, 1)) == {'FINISHED'}
    top = layer(stack)
    top.opacity = .2
    assert bpy.ops.paint.native_layer(action='SELECT', uid=uid) == {'FINISHED'}
    before = evaluate('color')
    images = len(bpy.data.images)
    bpy.ops.ed.undo_push(message="Before")
    assert OP.paint_style_convert() == {'FINISHED'}
    bpy.ops.ed.undo_push(message="After")
    entry = stack.entries[uid]
    assert entry.opacity == np.float32(.7) and not entry.fill and not mask.hidden and top.opacity == np.float32(.2)
    assert len(bpy.data.images) == images+1 and not paint_styles.controls(stack, entry)
    np.testing.assert_allclose(evaluate('color'), before, atol=.006)
    # It does not follow the layers below anymore.
    stack.entries[0].hidden = True
    assert evaluate('color')[64, 100, 3] > .5
    stack.entries[0].hidden = False
    canvas = next(e for e in stack.entries if e.image and stack.entries.get(e.parent_uid) and
                  stack.entries[e.parent_uid].parent_uid == uid and e.kind == 'TARGET')
    assert bpy.ops.paint.native_layer(action='SELECT', uid=canvas.uid) == {'FINISHED'}
    assert bpy.ops.paint.native_record(region_face=0, color=(0, 1, 0)) == {'FINISHED'}
    assert abs(evaluate('color')-before).max() > .1
    bpy.ops.ed.undo()
    stack = bpy.context.object.active_material.native_paint
    assert paint_styles.controls(stack, stack.entries[uid])
    np.testing.assert_allclose(evaluate('color'), before, atol=1e-6)


def tiles():
    """Every UDIM tile is converted."""
    stack = setup(64, "1001 1002")
    assert stack_tiles(stack) == [1001, 1002]
    assert OP.paint_style(style='CEL') == {'FINISHED'}
    mat = bpy.context.object.active_material
    before = [paint_styles.evaluated(mat, tile) for tile in (1001, 1002)]
    assert OP.paint_style_convert() == {'FINISHED'}
    for tile, values in zip((1001, 1002), before):
        assert values[:, 3].any()
        # Canvases hold colors up to white. Brighter ones look the same in a render.
        np.testing.assert_allclose(paint_styles.evaluated(mat, tile), np.clip(values, 0, 1), atol=.006)


tests = dict(styles=styles, empty=empty, convert=convert, tiles=tiles)
for name in (sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else tests):
    tests[name]()
    print("PASS", name)
