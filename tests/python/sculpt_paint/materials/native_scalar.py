# SPDX-License-Identifier: GPL-2.0-or-later
"""Check calibrated red input and pressure erase in both image paint editors."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_brush import view, samples, activate, paint, pixels
from strokes import set_image_editor_context_override


def stack():
    return bpy.context.object.active_material.native_paint


def current():
    return pixels(stack().entries[stack().active_uid].image)


def editor(projected):
    if projected:
        return view()
    ctx = bpy.context.copy()
    ctx['screen'] = bpy.data.screens["Texture Paint"]
    set_image_editor_context_override(ctx)
    space = ctx['area'].spaces.active
    space.mode = 'PAINT'
    space.image = stack().entries[stack().active_uid].image
    return {k: ctx[k] for k in ('screen', 'area', 'region')}


def run(projected, role, folder):
    bpy.ops.wm.read_factory_settings()
    bpy.context.preferences.experimental.use_3d_texture_paint = False
    edit = bpy.ops.paint.native_layer
    assert edit(action='START', resolution=256) == {'FINISHED'}
    layer = stack().entries[stack().entries[stack().active_uid].parent_uid].parent_uid
    assert edit(action='CANVAS', uid=layer, channel=role, name=role) == {'FINISHED'}
    if projected:
        with bpy.context.temp_override(**view()):
            bpy.ops.view3d.view_axis(type='FRONT')
            bpy.ops.view3d.view_selected()
        bpy.ops.paint.texture_paint_toggle()
    stack().select(stack().active_uid)
    ctx = editor(projected)
    # Keep one workspace active across the gesture and undo. A full copied context
    # would pin stale ID pointers across global mode-change undo steps.
    with bpy.context.temp_override(screen=ctx["screen"]):
        brush = activate(ctx, 'Gouache')
        brush.use_alpha = True
        brush.use_pressure_size = False
        brush.use_unified_color = False
        brush.color = (.2, .5, .8)
        bpy.context.tool_settings.image_paint.unified_paint_settings.color = brush.color
        settings = brush.texture_paint_settings
        settings.use_deposition = True
        settings.use_opacity_pressure = True
        settings.use_flow_pressure = False
        settings.flow = settings.opacity = 1
        region = ctx['region']
        events = samples(lambda x, y: ((x * region.width, y * region.height) if projected else
                                       region.view2d.view_to_region(x, y, clip=False)), 'line', 96)
        bpy.ops.ed.undo_push(message="Calibrated")
        paint(ctx, events)
        original = current()
        expected = -.6 if role == 'height' else .2
        painted = evaluate(role)
        assert np.count_nonzero(painted[..., 3]) > 40
        np.testing.assert_allclose(painted[..., 0], painted[..., 3] * expected, atol=.005)
        erased = []
        for pressure in (.2, .9):
            for event in events:
                event['pressure'] = pressure
            with bpy.context.temp_override(**editor(projected)):
                assert bpy.ops.paint.image_paint(stroke=events, mode='INVERT') == {'FINISHED'}
            result = evaluate(role)
            assert np.all(result[..., 3] <= painted[..., 3])
            np.testing.assert_allclose(result[..., 0], result[..., 3] * expected, atol=.005)
            erased.append((painted[..., 3] - result[..., 3]).sum())
            assert bpy.ops.ed.undo() == {'FINISHED'}
            np.testing.assert_array_equal(current(), original)
        assert 0 < erased[0] < erased[1], erased
        assert bpy.ops.ed.redo() == {'FINISHED'}
    before = current()
    path = str(folder / f'{projected}-{role}.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_array_equal(current(), before)
    np.testing.assert_array_equal(evaluate(role), result)
    print("PASS calibrated paint, pressure erase, undo and reload", projected, role, erased)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        for projected in (True, False):
            for role in ('height', 'roughness'):
                run(projected, role, Path(folder))
