# SPDX-License-Identifier: GPL-2.0-or-later
"""Right-click paint menu: target, recent and saved colors, favorites and every drawn state."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stylized'))
from strokes import paint, samples, setup
from bl_operators import paint_palette
from bl_operators.paint_palette import brush_target

MENU = 'VIEW3D_PT_paint_texture_context_menu'


def settings():
    return bpy.context.tool_settings.image_paint


def recent():
    return [tuple(c.color) for c in settings().recent_colors]


def set_color(color):
    brush = settings().brush
    owner = settings().unified_paint_settings if brush.use_unified_color else brush
    owner.color = color


def recent_colors(projected):
    ctx, image, transform = setup(128, False, projected)
    colors = [(i/16, .25, .5) for i in range(1, 15)]
    with bpy.context.temp_override(**ctx):
        assert recent() == []
        for color in colors:
            set_color(color)
            paint(ctx, samples(transform, 'line', count=5))
        np.testing.assert_allclose(recent(), colors[:1:-1], atol=1e-6)
        set_color(colors[5])
        paint(ctx, samples(transform, 'line', count=5))
        order = [colors[5]] + [c for c in colors[:1:-1] if c != colors[5]]
        np.testing.assert_allclose(recent(), order, atol=1e-6)
        # An image undo takes the paint back, not the list of colors.
        bpy.ops.ed.undo()
        np.testing.assert_allclose(recent(), order, atol=1e-6)
    # Values and masks are stored in data images and never become colors.
    bpy.data.images['Canvas'].colorspace_settings.name = 'Non-Color'
    if not projected:
        with bpy.context.temp_override(**ctx):
            set_color((.9, .9, .9))
            paint(ctx, samples(transform, 'line', count=5))
            np.testing.assert_allclose(recent(), order, atol=1e-6)
    print("PASS recent colors", "3D" if projected else "2D", flush=True)
    return order


def saved_colors(order):
    paint_settings = settings()
    assert not paint_settings.palette
    for color in ((.1, .2, .3), (.4, .5, .6), (.1, .2, .3)):
        set_color(color)
        assert bpy.ops.paint.save_color() == {'FINISHED'}
    palette = paint_settings.palette
    assert len(palette.colors) == 2
    np.testing.assert_allclose(palette.colors.active.color, (.1, .2, .3), atol=1e-6)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'palette.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.wm.open_mainfile(filepath=path)
    np.testing.assert_allclose(recent(), order, atol=1e-6)
    np.testing.assert_allclose([c.color for c in settings().palette.colors], [(.1, .2, .3), (.4, .5, .6)], atol=1e-6)
    print("PASS saved colors and recent colors after reopening", flush=True)


def favorites():
    from unittest.mock import patch
    assert bpy.ops.brush.asset_activate(
        asset_library_type='ESSENTIALS',
        relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Airbrush') == {'FINISHED'}
    items = paint_palette.favorites()
    assert items == list(paint_palette.DEFAULTS)
    for kind, _, path in items:
        folder, _, name = path.partition('/Brush/')
        assert kind == 'ESSENTIALS'
        with bpy.data.libraries.load(str(Path(bpy.utils.system_resource('DATAFILES')) / 'assets' / folder)) as (data, _):
            assert name in data.brushes, path
    with tempfile.TemporaryDirectory() as folder, \
            patch.object(paint_palette, '_config', lambda create=False: Path(folder) / 'favorites.json'), \
            patch.object(paint_palette, 'bpy') as fake:
        fake.app.factory_startup = False
        active = paint_palette.active_brush(bpy.context)
        assert active and active not in items, active
        items.pop()
        assert bpy.ops.paint.favorite_brush() == {'FINISHED'} and items[-1] == active
        paint_palette._favorites = None
        assert paint_palette.favorites() == items
        assert bpy.ops.paint.favorite_brush() == {'FINISHED'} and active not in paint_palette.favorites()
        (Path(folder) / 'favorites.json').write_text("broken")
        paint_palette._favorites = None
        assert paint_palette.favorites() == list(paint_palette.DEFAULTS)
        # A full menu keeps what the artist chose.
        assert bpy.ops.paint.favorite_brush() == {'CANCELLED'}
        assert paint_palette.favorites() == list(paint_palette.DEFAULTS)
    print("PASS favorite brushes", flush=True)


def targets():
    """Each canvas decides which controls the menu shows."""
    bpy.ops.wm.read_factory_settings()
    assert bpy.ops.material.native_start(resolution=32) == {'FINISHED'}
    obj = bpy.context.object
    mat = obj.active_material
    stack = mat.native_paint
    layer = next(e for e in stack.entries if e.kind == 'LAYER')
    from modules.test_helpers import set_view3d_context_override
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    with bpy.context.temp_override(**ctx):
        assert brush_target(bpy.context) == ('COLOR', layer.name + " · Color")
        for channel, kind in (('roughness', 'VALUE'), ('metallic', 'VALUE'), ('height', 'HEIGHT'), ('mask', 'MASK')):
            assert bpy.ops.material.native_target(uid=layer.uid, channel=channel) == {'FINISHED'}
            assert brush_target(bpy.context) == (kind, f"{layer.name} · {channel.title()}"), channel
        assert bpy.ops.material.native_target(uid=layer.uid, channel='roughness') == {'FINISHED'}
        assert bpy.ops.paint.pick_value(value=.25) == {'FINISHED'} and mat.paint_value == .25
        assert bpy.ops.paint.native_layer(action='FILL', name="Fill") == {'FINISHED'}
        assert brush_target(bpy.context)[0] == 'NONE'
        # The Image Editor follows the image it shows.
        area = bpy.context.area
        area.type = 'IMAGE_EDITOR'
        space = area.spaces.active
        space.image = next(e.image for e in stack.entries if e.kind == 'MASK')
        assert brush_target(bpy.context)[0] == 'MASK'
        space.image = bpy.data.images.new("Other", 8, 8)
        assert brush_target(bpy.context) == ('COLOR', "")
    print("PASS brush target in both editors", flush=True)


if __name__ == '__main__':
    recent_colors(False)
    saved_colors(recent_colors(True))
    favorites()
    targets()
