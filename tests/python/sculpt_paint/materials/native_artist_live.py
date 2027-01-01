# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground artist workflow with factory settings and --enable-event-simulate.

Pass -- followed by a fresh temporary directory to create artist.blend.
Start another process opening that file, then run this script with the same
directory to verify the stored state and continue painting.
"""
from pathlib import Path
import sys
import traceback

import bpy
import numpy as np
from bl_operators.material_workspace import area_of, current_target


def stroke(ctx, area, *, offset=0, erase=False):
    region = next(r for r in area.regions if r.type == 'WINDOW')
    x, y = region.x + region.width // 2 + offset, region.y + region.height // 2
    event = ctx.window.event_simulate
    event(type='MOUSEMOVE', value='NOTHING', ctrl=erase, x=x, y=y)
    yield .2
    event(type='LEFTMOUSE', value='PRESS', ctrl=erase, x=x, y=y)
    yield .1
    for i in range(1, 8):
        event(type='MOUSEMOVE', value='NOTHING', ctrl=erase, x=x + i * 4, y=y + i)
        yield .04
    event(type='LEFTMOUSE', value='RELEASE', ctrl=erase, x=x + 28, y=y + 7)
    yield .5


def snapshot():
    data = {}
    for mat in bpy.context.object.data.materials:
        stack = mat.native_paint
        assert stack.is_valid
        data[mat.name] = np.array([(e.uid, e.parent_uid, e.kind, e.name, e.role, str(e.hidden),
                                   str(e.locked), str(e.opacity), str(e.blend), str(tuple(e.value)))
                                  for e in stack.entries])
        for item in stack.entries:
            if item.image:
                data[item.uid] = np.array(item.image.pixels[:])
    return data


def resume(folder):
    ctx = bpy.context
    yield 1
    assert ctx.image_paint_object
    with np.load(folder / 'before.npz') as expected:
        data = snapshot()
        assert set(data) == set(expected.files)
        for key, value in data.items():
            np.testing.assert_array_equal(value, expected[key])
    mat, canvas, _ = current_target(ctx)
    stack = mat.native_paint
    item = next(e for e in stack.entries if e.name == 'Scratches')
    assert item.hidden
    assert bpy.ops.paint.native_layer(action='HIDE', uid=item.uid) == {'FINISHED'}
    assert not item.hidden
    image = area_of(ctx.screen, 'IMAGE_EDITOR')
    assert image.spaces.active.image == canvas
    before = np.array(canvas.pixels[:])
    yield from stroke(ctx, image, offset=-45)
    after = np.array(canvas.pixels[:])
    assert np.any(before != after)
    region = next(r for r in image.regions if r.type == 'WINDOW')
    with ctx.temp_override(area=image, region=region):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .5
    np.testing.assert_array_equal(current_target(ctx)[1].pixels[:], before)
    with ctx.temp_override(area=image, region=region):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .5
    np.testing.assert_array_equal(current_target(ctx)[1].pixels[:], after)
    sys.path.insert(0, str(Path(__file__).parent))
    from native_export import export, verify
    export(folder / 'continued')
    verify(folder / 'continued')
    print("PASS exact foreground reopen, reveal, paint, undo, redo and five EXRs", flush=True)


def targets(ctx, mat, view, image):
    """Select layers in the list, pick brush targets and try to brush a fill."""
    stack = mat.native_paint
    settings = ctx.tool_settings.image_paint
    owner = settings.unified_paint_settings if settings.brush.use_unified_color else settings.brush
    index = stack.active_index
    layer = stack.entries[index]
    assert layer.kind == 'LAYER'
    canvas = current_target(ctx)[1]
    picked = tuple(owner.color)
    assert bpy.ops.material.native_target(uid=layer.uid, channel='roughness') == {'FINISHED'}
    yield .3
    assert current_target(ctx)[2].endswith("Roughness") and stack.active_index == index
    mat.paint_value = .25
    yield from stroke(ctx, view)
    values = np.array(current_target(ctx)[1].pixels[:]).reshape(-1, 4)
    np.testing.assert_allclose(values[values[:, 3] > .999][:, 0], .25, atol=.01)
    assert bpy.ops.material.native_target(uid=layer.uid, channel='color') == {'FINISHED'}
    yield .3
    assert current_target(ctx)[1] == canvas and tuple(owner.color) == picked
    print("PASS brush target row, exact roughness value and restored brush color", flush=True)
    assert bpy.ops.paint.native_layer(action='FILL', name="Cover") == {'FINISHED'}
    yield .5
    fill = stack.entries[stack.active_index]
    assert fill.name == "Cover" and fill.fill
    rough = next(e for e in stack.entries if e.parent_uid == fill.uid and e.role == 'roughness')
    assert rough.locked and rough.factor == .5
    assert bpy.ops.material.native_use_channel(uid=rough.uid) == {'FINISHED'} and not rough.locked
    color = next(e for e in stack.entries if e.parent_uid == fill.uid and e.role == 'color')
    color.color = (.6, .2, .1)
    np.testing.assert_allclose(color.value[:], (.6, .2, .1, 1), atol=1e-6)
    assert image.spaces.active.image == canvas and image.spaces.active.mode == 'PAINT'
    before = np.array(canvas.pixels[:])
    for area in (image, view):
        yield from stroke(ctx, area)
        np.testing.assert_array_equal(before, canvas.pixels[:])
        assert not any(e.kind == 'MASK' and e.parent_uid == fill.uid for e in stack.entries)
        for value in ('PRESS', 'RELEASE'):
            ctx.window.event_simulate(type='ESC', value=value)
        yield .3
    stack.active_index = index
    yield .3
    assert current_target(ctx)[1] == canvas
    fill.name = "Base"
    assert fill.name == "Base"
    assert bpy.ops.paint.native_layer(action='DELETE', uid=fill.uid) == {'FINISHED'}
    print("PASS list selection, fill controls and protected canvases on a fill", flush=True)


def exercise(folder):
    ctx = bpy.context
    assert not ctx.preferences.view.show_developer_ui
    obj = ctx.object
    count = len(bpy.data.workspaces)
    obj.data.materials.clear()
    assert bpy.ops.material.new_paint_material() == {'FINISHED'}
    assert obj.active_material
    obj.data.uv_layers.remove(obj.data.uv_layers.active)
    assert bpy.ops.material.paint_unwrap() == {'FINISHED'}
    assert obj.data.uv_layers.active
    workspace, layout = ctx.workspace, [(a.type, a.x, a.width) for a in ctx.screen.areas]
    assert bpy.ops.material.native_start(resolution=256) == {'FINISHED'}
    yield 2
    assert ctx.workspace == workspace and len(bpy.data.workspaces) == count
    assert [(a.type, a.x, a.width) for a in ctx.screen.areas] == layout
    assert ctx.image_paint_object
    print("PASS painting starts in place without changing the workspace", flush=True)
    mat, canvas, _ = current_target(ctx)
    assert mat.get("_gu_native_live_v1") and canvas
    assert ctx.tool_settings.image_paint.brush
    view = area_of(ctx.screen, 'VIEW_3D')
    # An artist can still open a 2D view. It follows the active canvas.
    with ctx.temp_override(area=view):
        bpy.ops.screen.area_split(direction='VERTICAL', factor=.4)
    image = ctx.screen.areas[-1]
    image.type = 'IMAGE_EDITOR'
    image.spaces.active.mode = 'PAINT'
    mat.native_paint.select(mat.native_paint.active_uid)
    yield .5
    view = area_of(ctx.screen, 'VIEW_3D')
    assert image.spaces.active.image == canvas
    assert view.spaces.active.shading.type == 'MATERIAL'
    live = next(n.image for n in mat.node_tree.nodes if n.get('_gu_native_output_v1') == 1)
    for area in (view, image):
        before = np.array(canvas.pixels[:])
        yield from stroke(ctx, area)
        assert np.any(before != canvas.pixels[:]), area.type
        np.testing.assert_allclose(canvas.pixels[:][3::4], live.pixels[:][3::4], atol=1e-6)
        print("PASS first stroke and live preview", area.type, flush=True)
    stack = mat.native_paint
    original = stack.active_uid
    layer = stack.entries[stack.entries[original].parent_uid].parent_uid
    space = image.spaces.active
    space.use_image_pin = True
    assert bpy.ops.paint.native_layer(action='MASK', uid=layer) == {'FINISHED'}
    yield .3
    assert space.image == canvas
    mask = stack.active_uid
    space.use_image_pin = False
    assert bpy.ops.paint.native_layer(action='SELECT', uid=mask) == {'FINISHED'}
    yield .3
    assert current_target(ctx)[1] == space.image == stack.entries[mask].image
    assert current_target(ctx)[2].endswith("Mask")
    before = np.array(space.image.pixels[:])
    yield from stroke(ctx, image, erase=True)
    assert np.any(before[3::4] > space.image.pixels[:][3::4])
    assert bpy.ops.paint.native_layer(action='SELECT', uid=original) == {'FINISHED'}
    yield .3
    assert space.image == canvas
    print("PASS mask painting, pin and color reselection", flush=True)
    yield from targets(ctx, mat, view, image)
    assert bpy.ops.paint.native_layer(action='SELECT', uid=original) == {'FINISHED'}
    yield .3
    if folder:
        assert bpy.ops.material.native_name(uid=layer, name="Scratches") == {'FINISHED'}
        assert bpy.ops.paint.native_layer(action='HIDE', uid=layer) == {'FINISHED'}
        obj.data.materials.append(bpy.data.materials.new("Trim"))
        obj.active_material_index = 1
        assert bpy.ops.material.native_start(resolution=128) == {'FINISHED'}
        yield .4
        assert current_target(ctx)[1] == space.image != canvas
        assert bpy.ops.paint.native_layer(action='FILL', name="Trim base") == {'FINISHED'}
        obj.active_material_index = 0
        yield .6
        assert current_target(ctx)[1] == space.image == canvas
        np.savez(folder / 'before.npz', **snapshot())
        assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'artist.blend')) == {'FINISHED'}
        print("PASS two materials and hidden layer saved", flush=True)


def poll():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.context.preferences.view.show_splash = False
folder = Path(sys.argv[-1]) if '--' in sys.argv else None
test = resume(folder) if folder and bpy.data.filepath else exercise(folder)
bpy.app.timers.register(poll, first_interval=1)
