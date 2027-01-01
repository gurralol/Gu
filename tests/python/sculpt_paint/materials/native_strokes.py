# SPDX-License-Identifier: GPL-2.0-or-later
"""Change, re-aim and delete recorded strokes, fills and paths with the panel commands."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_reach import scene
from native_surface import at, color, layers, options, stack, value
from bl_operators import paint_strokes, paint_surface as tools


def change(action, index, **settings):
    return bpy.ops.paint.recorded_stroke('EXEC_DEFAULT', True, action=action, index=index, **settings)


def rows():
    return [(index, paint_strokes.describe(record, path), round(record[3], 3), bool(record[5]))
            for index, record, path in paint_strokes.records(paint_strokes.active_image(stack()))]


def dab(x, rgb):
    bpy.ops.paint.native_record(action='DRAW', color=rgb, stroke=[
        dict(name="Dab", mouse=(x, .5), mouse_event=(0, 0), size=6, pressure=1, location=(0, 0, 0),
             is_start=True, x_tilt=0, y_tilt=0, time=0)])


def shortcuts():
    """Recording must take the brush drag first, in every keymap that Gu ships."""
    root = Path(bpy.utils.system_resource('SCRIPTS')) / "presets" / "keyconfig"
    sys.path.insert(0, str(root))
    from keymap_data import blender_default, industry_compatible_data
    for module in (blender_default, industry_compatible_data):
        keymap = module.km_image_paint(module.Params() if hasattr(module, "Params") else None)
        names = [item[0] for item in keymap[2]["items"]]
        assert names.index("paint.native_record_draw") < names.index("paint.image_paint"), module.__name__
        assert names.count("paint.native_record_draw") == 2
    print("PASS recording shortcuts", flush=True)


def strokes():
    """Three separate dabs: every change leaves the other two alone."""
    scene()
    clean = evaluate('color').copy()
    for x, rgb in ((.125, (1, 0, 0)), (.5, (0, 1, 0)), (.875, (0, 0, 1))):
        dab(x, rgb)
    full = evaluate('color').copy()
    assert rows() == [(2, "Stroke", 1, True), (1, "Stroke", 1, True), (0, "Stroke", 1, True)]
    images = len(bpy.data.images)
    assert change('EDIT', 1, strength=.5, scale=2) == {'FINISHED'}
    assert abs(value('color', .5)[3]-.5) < .01 and value('color', .5+8/64)[3] > .3 > value('color', .25)[3]
    np.testing.assert_allclose(value('color', .125), (1, 0, 0, 1), atol=.005)
    assert change('EDIT', 1, strength=1, scale=1) == {'FINISHED'}
    np.testing.assert_allclose(evaluate('color'), full, atol=1e-6)
    assert change('TOGGLE', 0) == {'FINISHED'} and value('color', .125)[3] == 0
    assert change('TOGGLE', 0) == {'FINISHED'}
    np.testing.assert_allclose(evaluate('color'), full, atol=1e-6)

    bpy.ops.ed.undo_push(message="Before")
    assert change('DELETE', 1) == {'FINISHED'}
    assert value('color', .5)[3] == 0 and [r[0] for r in rows()] == [1, 0]
    np.testing.assert_allclose(value('color', .875), (0, 0, 1, 1), atol=.005)
    assert bpy.ops.ed.undo() == {'FINISHED'}
    np.testing.assert_allclose(evaluate('color'), full, atol=1e-6)
    assert bpy.ops.ed.redo() == {'FINISHED'} and len(rows()) == 2
    # The remaining strokes still change independently under their new numbers.
    assert change('EDIT', 1, strength=.25, scale=1) == {'FINISHED'}
    assert abs(value('color', .875)[3]-.25) < .01 and value('color', .125)[3] > .99
    assert change('DELETE', 5) == {'CANCELLED'} and len(rows()) == 2
    for _ in range(2):
        assert change('DELETE', 0) == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), clean)
    assert '_gu_native_dabs' not in paint_strokes.active_image(stack()) and not rows()
    dab(.5, (1, 1, 1))
    assert len(rows()) == 1 and len(bpy.data.images) <= images+1, (rows(), len(bpy.data.images), images, [i.name for i in bpy.data.images])
    print("PASS strength, size, visibility, delete, undo and redo of strokes", flush=True)


def paths():
    """A path lives in several channels, and its handles stay with it when an older stroke is deleted."""
    scene()
    channels = bpy.context.tool_settings.image_paint.channels
    channels.use_channels = True
    for role, amount in (('roughness', .3), ('metallic', .9), ('height', .4)):
        setattr(channels, "use_" + role, True)
        setattr(channels, role, amount)
    options(width=.3, smooth=False, region='FACE')
    color((1, 0, 0))
    tools.place(bpy.context, 'RIBBON', [at(.5), at(1.5)])
    layer = tools.paint_layer(stack()).uid
    options(smooth=False)
    # A second and third path on the same layer.
    opt = bpy.context.scene.paint_surface
    for x in (2.2, 3.2):
        tools.record(bpy.context, action='DRAW', path_tool='RIBBON', region_face=int(x),
                     **tools.path_settings(opt, 'RIBBON'), stroke=tools.handle_strokes([at(x), at(x+.5)]))
    assert [r[1] for r in rows()] == ["Ribbon"]*3 and tools.paint_layer(stack()).uid == layer
    assert len(tools.path_targets(stack(), 2)) == 4
    third = tools.saved_mark(stack(), 2)[1]
    assert change('TOGGLE', 1) == {'FINISHED'}
    for role in ('color', 'roughness', 'metallic', 'height'):
        assert value(role, 2.45/4)[3] == 0 and value(role, 3.45/4)[3] > .9, role
    assert change('DELETE', 0) == {'FINISHED'}
    for role in ('color', 'roughness', 'metallic', 'height'):
        assert value(role, 1/4)[3] == 0 and value(role, 3.45/4)[3] > .9, role
    assert tools.saved_mark(stack(), 1)[1] == third and not rows()[1][3]
    # Re-aim the last path.
    tool, points, _, key = tools.saved_mark(stack(), 1)
    points = [tools.Surface(bpy.context).restore(bpy.context, p) for p in points]
    for point in points:
        point['point'][1] = .2
    tools.place(bpy.context, tool, points, key)
    for role in ('color', 'roughness', 'metallic', 'height'):
        assert value(role, 3.45/4)[3] == 0 and value(role, 3.45/4, .2)[3] > .9, role
    assert change('EDIT', 1, strength=.5) == {'FINISHED'}
    for role in ('color', 'roughness'):
        assert abs(value(role, 3.45/4, .2)[3]-.5) < .01, role
    print("PASS paths across channels: hide, delete, re-aim and strength", flush=True)


def reopen():
    """Deleted strokes stay deleted in a saved file, and painted canvases refuse instead of losing paint."""
    scene()
    options(region='FACE', coverage='ADD')
    for x, rgb in ((.5, (1, 0, 0)), (1.5, (0, 1, 0)), (2.5, (0, 0, 1))):
        color(rgb)
        tools.fill_region(bpy.context, at(x))
    assert [r[1] for r in rows()] == ["Fill"]*3
    assert change('DELETE', 0) == {'FINISHED'}
    before = evaluate('color').copy()
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "strokes.blend")
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), before)
    assert change('DELETE', 0) == {'FINISHED'}
    assert value('color', 1.5/4)[3] == 0 and value('color', 2.5/4)[3] == 1
    image = paint_strokes.active_image(stack())
    pixels = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(pixels)
    pixels[:4] = 1
    image.pixels.foreach_set(pixels)
    image.update()
    assert change('DELETE', 0) == {'CANCELLED'} and len(rows()) == 1
    layer = tools.paint_layer(stack())
    layer.locked = True
    assert change('TOGGLE', 0) == {'CANCELLED'}
    print("PASS saved history, hand-painted and locked canvases", flush=True)


if __name__ == '__main__':
    chosen = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else ()
    for check in (shortcuts, strokes, paths, reopen):
        if not chosen or check.__name__ in chosen:
            check()
