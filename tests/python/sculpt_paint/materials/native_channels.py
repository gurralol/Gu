# SPDX-License-Identifier: GPL-2.0-or-later
"""One stroke paints color, roughness, metallic and height with identical coverage."""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_brush import view, samples, activate, paint, pixels
from native_scalar import editor, stack

ROLES = ('color', 'roughness', 'metallic', 'height')
COLOR = (.2, .5, .8)
VALUES = dict(roughness=.3, metallic=.9, height=.7)


def rgba(image):
    return pixels(image).reshape(-1, 4)


def canvases(mat=None):
    native = mat.native_paint if mat else stack()
    owners = {e.uid: e.role for e in native.entries if e.kind == 'CHANNEL'}
    return {owners[e.parent_uid]: e.image for e in native.entries if e.kind == 'TARGET' and e.parent_uid in owners}


def choose(*roles):
    channels = bpy.context.tool_settings.image_paint.channels
    channels.use_channels = True
    for role in ROLES:
        setattr(channels, "use_" + role, role in roles)
    for role, value in VALUES.items():
        setattr(channels, role, value)


def equip(ctx, name='Gouache'):
    """Switching to the screen of the other editor resets its brush, so call this inside the override."""
    active = activate(ctx, name)
    active.use_pressure_size = False
    active.use_unified_color = False
    active.color = COLOR
    bpy.context.tool_settings.image_paint.unified_paint_settings.size = 80
    active.size = 80


def begin(projected, size=256):
    bpy.ops.wm.read_factory_settings()
    bpy.context.preferences.experimental.use_3d_texture_paint = False
    assert bpy.ops.material.native_start(resolution=size) == {'FINISHED'}
    if projected:
        with bpy.context.temp_override(**view()):
            bpy.ops.view3d.view_axis(type='FRONT')
            bpy.ops.view3d.view_selected()
    ctx = editor(projected)
    region = ctx['region']

    def transform(x, y):
        return (x*region.width, y*region.height) if projected else region.view2d.view_to_region(x, y, clip=False)

    return ctx, samples(transform, 'line', 96)


def gesture(projected, brush):
    ctx, events = begin(projected)
    name = bpy.context.object.active_material.name
    active = stack().active_uid
    # Entering or leaving a screen adds a mode change undo step, so stay in this one.
    # A full copied context would keep stale pointers across the undo.
    with bpy.context.temp_override(screen=ctx['screen']):
        equip(ctx, brush)
        choose(*ROLES)
        assert set(canvases()) == {'color'}
        paint(ctx, events)
        assert set(canvases()) == set(ROLES) and stack().active_uid == active
        data = {role: rgba(image).copy() for role, image in canvases().items()}
        coverage = data['color'][..., 3]
        assert np.count_nonzero(coverage) > 50, [(r, np.count_nonzero(d[..., 3])) for r, d in data.items()]
        for role in ROLES:
            np.testing.assert_allclose(data[role][..., 3], coverage, atol=1/255, err_msg=role)
        for role, expected in (('roughness', .3), ('metallic', .9), ('height', .4)):
            result = evaluate(role)
            np.testing.assert_allclose(result[..., 0], result[..., 3]*expected, atol=.006, err_msg=role)
        result = evaluate('color')
        solid = result[..., 3] > .5*result[..., 3].max()
        assert solid.any()
        np.testing.assert_allclose(result[solid][:, :3]/result[solid][:, 3:], np.broadcast_to(COLOR, (solid.sum(), 3)), atol=.01)

        # One undo step takes the stroke out of every channel.
        for event in events:
            x, y = event['mouse']
            event['mouse'] = event['mouse_event'] = (x, y+40)
        bpy.ops.ed.undo_push(message="First")
        paint(ctx, events)
        second = {role: rgba(image).copy() for role, image in canvases().items()}
        assert all(np.any(second[role] != data[role]) for role in ROLES)
        assert bpy.ops.ed.undo() == {'FINISHED'}
        for role, image in canvases(bpy.data.materials[name]).items():
            np.testing.assert_array_equal(rgba(image), data[role], err_msg=role)
    print("PASS", "3D" if projected else "2D", brush, "paints and undoes four channels", flush=True)


def selection(projected):
    """Switched off channels, locked channels and masks stay untouched."""
    ctx, events = begin(projected)
    layer = next(e.uid for e in stack().entries if e.kind == 'LAYER')
    with bpy.context.temp_override(**ctx):
        equip(ctx)
        for role in ROLES[1:]:
            assert bpy.ops.material.native_canvas(uid=layer, channel=role) == {'FINISHED'}
        assert bpy.ops.material.native_target(uid=layer, channel='color') == {'FINISHED'}
        if not projected:
            ctx['area'].spaces.active.image = canvases()['color']
        choose('roughness', 'height')
        before = {role: rgba(image).copy() for role, image in canvases().items()}
        paint(ctx, events)
        after = {role: rgba(image).copy() for role, image in canvases().items()}
        assert {role for role in ROLES if np.any(before[role] != after[role])} == {'roughness', 'height'}

        # Ctrl erases the same channels.
        assert bpy.ops.paint.image_paint(stroke=events, mode='INVERT') == {'FINISHED'}
        erased = {role: rgba(image) for role, image in canvases().items()}
        for role in ('roughness', 'height'):
            assert erased[role][..., 3].sum() < after[role][..., 3].sum()*.2, role
        np.testing.assert_array_equal(erased['color'], before['color'])

        choose()
        try:
            bpy.ops.paint.image_paint(stroke=events)
        except RuntimeError as error:
            assert "at least one channel" in str(error)
        for role, image in canvases().items():
            np.testing.assert_array_equal(rgba(image), erased[role])

        choose(*ROLES)
        assert bpy.ops.material.native_target(uid=layer, channel='mask') == {'FINISHED'}
        mask = next(e.image for e in stack().entries if e.kind == 'MASK')
        if not projected:
            ctx['area'].spaces.active.image = mask
        blank = pixels(mask).copy()
        assert bpy.ops.paint.image_paint(stroke=events, mode='INVERT') == {'FINISHED'}
        assert np.any(pixels(mask) != blank)
        for role, image in canvases().items():
            np.testing.assert_array_equal(rgba(image), erased[role])
    print("PASS", "3D" if projected else "2D", "channel choice, erase and mask", flush=True)


def fill(projected):
    ctx, events = begin(projected)
    with bpy.context.temp_override(**ctx):
        assert bpy.ops.brush.asset_activate(
            asset_library_type='ESSENTIALS',
            relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Fill') == {'FINISHED'}
        brush = bpy.context.tool_settings.image_paint.brush
        brush.use_unified_color = False
        brush.color = COLOR
        choose(*ROLES)
        paint(ctx, events[:2])
        for role, expected in (('roughness', .3), ('metallic', .9), ('height', .4)):
            result = evaluate(role)
            painted = result[..., 3] > .99
            assert painted.sum() > 100, role
            np.testing.assert_allclose(result[painted][:, 0], expected, atol=.006, err_msg=role)
    print("PASS", "3D" if projected else "2D", "fill brush", flush=True)


def recording():
    """A record belongs to one canvas, so strokes on several channels are painted normally."""
    ctx, _ = begin(True)
    with bpy.context.temp_override(**ctx):
        equip(ctx)
        mat = bpy.context.object.active_material
        assert bpy.ops.paint.native_record(action='ARM', material=mat.name) == {'FINISHED'}
        channels = bpy.context.tool_settings.image_paint.channels
        channels.use_channels = False
        assert bpy.ops.paint.native_record_draw.poll()
        choose(*ROLES)
        assert not bpy.ops.paint.native_record_draw.poll()
    print("PASS recording leaves strokes on several channels alone", flush=True)


def value_color():
    """Turning the option on brings back the color picked before painting values."""
    from bl_operators import material_workspace
    equip(begin(True)[0])
    mat = bpy.context.object.active_material
    layer = next(e.uid for e in stack().entries if e.kind == 'LAYER')
    assert bpy.ops.material.native_target(uid=layer, channel='roughness') == {'FINISHED'}
    mat.paint_value = .25
    brush = bpy.context.tool_settings.image_paint.brush
    np.testing.assert_allclose(brush.color, .25)
    choose(*ROLES)
    material_workspace.sync()
    np.testing.assert_allclose(brush.color, COLOR, atol=1e-6)
    assert bpy.ops.paint.channel_preset(preset='BRASS') == {'FINISHED'}
    channels = bpy.context.tool_settings.image_paint.channels
    np.testing.assert_allclose((*brush.color, channels.roughness, channels.metallic, channels.height),
                               (.87, .55, .19, .32, 1, .56), atol=1e-6)
    print("PASS color and values stay separate, presets", flush=True)


if __name__ == '__main__':
    for flat in (True, False):
        for name in ('Gouache', 'Dry Brush'):
            gesture(flat, name)
        selection(flat)
        fill(flat)
    recording()
    value_color()
