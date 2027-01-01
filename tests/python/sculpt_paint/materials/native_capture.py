# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground, --enable-event-simulate. Exercise the Image Paint keymap and native recording."""
import sys
import traceback

import bpy
import numpy as np


def canvas():
    stack = bpy.context.object.active_material.native_paint
    return stack.entries[stack.active_uid].image


def exercise():
    ctx = bpy.context
    window = ctx.window
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    mat = ctx.object.active_material
    mat.node_tree.nodes.clear()
    assert bpy.ops.paint.native_layer(action='START', resolution=128) == {'FINISHED'}
    assert bpy.ops.paint.native_record(action='ARM') == {'FINISHED'}
    ctx.preferences.experimental.use_3d_texture_paint = False
    project = '--3d' in sys.argv
    line = '--line' in sys.argv
    stamp = '--stamp' in sys.argv
    layer_clone = '--layer-clone' in sys.argv
    clone = '--clone' in sys.argv or layer_clone
    colored = '--color-tip' in sys.argv
    if layer_clone:
        assert project
        mesh = ctx.object.data
        uv = mesh.uv_layers.new(name="Clone UV")
        for loop in uv.uv:
            loop.vector = (.25, .75)
        mesh.uv_layer_clone = uv
        assert mesh.uv_layers.active != uv
    if project:
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with ctx.temp_override(area=area, region=region):
            bpy.ops.view3d.view_axis(type='FRONT')
            bpy.ops.view3d.view_selected()
        bpy.ops.paint.texture_paint_toggle()
    else:
        area.type = 'IMAGE_EDITOR'
        area.spaces.active.image = canvas()
        area.spaces.active.mode = 'PAINT'
    yield .6
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.brush.asset_activate(
            asset_library_type='ESSENTIALS',
            relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Paint Hard'
        ) == {'FINISHED'}
        assert bpy.ops.paint.native_record_draw.poll()
        if clone:
            assert bpy.ops.brush.asset_activate(
                asset_library_type='ESSENTIALS',
                relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Clone'
            ) == {'FINISHED'}
            source = canvas() if project and not layer_clone else bpy.data.images.new("Clone", width=128, height=128)
            values = np.ones((128, 128, 4), dtype=np.float32)
            values[..., 0] = 0
            if project:
                values[..., 1] = np.arange(128)[None, :] / 127
                values[..., 2] = np.arange(128)[:, None] / 127
            if layer_clone:
                values[..., :3] = (1, 0, 0)
                values[90:102, 26:38, :3] = (0, 1, 0)
                ctx.tool_settings.image_paint.use_clone_layer = True
                ctx.tool_settings.image_paint.clone_image = source
            source.pixels.foreach_set(values.ravel())
            source.update()
            if project:
                source.pack()
                ctx.scene.cursor.location = (.25, 0, 0)
            else:
                ctx.tool_settings.image_paint.clone_image = source
        if line:
            ctx.tool_settings.image_paint.brush.stroke_method = 'LINE'
        if stamp:
            from bl_operators.material_shelf_io import equip_image
            pattern = bpy.data.images.new("Stamp", width=64, height=64)
            values = np.ones((64, 64, 4), dtype=np.float32)
            values[:, :32, :3] = 0
            pattern.pixels.foreach_set(values.ravel())
            pattern.update()
            equip_image(ctx, pattern, dict(kind='stamp', title="Recorded Stamp"))
            assert ctx.tool_settings.image_paint.brush.stroke_method == 'ANCHORED'
        if colored:
            from bl_operators.material_shelf_io import equip_image
            pattern = bpy.data.images.new("Color stamp", width=64, height=64, alpha=True)
            values = np.zeros((64, 64, 4), dtype=np.float32)
            values[:, :32, 0] = 1
            values[:, 32:, 1] = 1
            values[..., 3] = 1
            pattern.pixels.foreach_set(values.ravel())
            pattern.update()
            equip_image(ctx, pattern, dict(kind='decal', title="Colored tip"))
            tip = ctx.tool_settings.image_paint.brush.texture
            assert tip.image == pattern
        ctx.tool_settings.image_paint.unified_paint_settings.color = (.8, .3, .1)
        bpy.ops.ed.undo_push(message="Before recording")

    def send(kind, value='NOTHING', dx=0, ctrl=False, dy=0):
        window.event_simulate(type=kind, value=value, x=region.x + region.width // 2 + dx,
                              y=region.y + region.height // 2 + dy, ctrl=ctrl)

    def gesture(*, cancel=False, erase=False, ordinary=False, detour=False, change=None):
        send('MOUSEMOVE', dx=-25)
        yield .2
        send('LEFTMOUSE', 'PRESS', -25, erase)
        yield .2
        name = 'PAINT_OT_image_paint' if ordinary else 'PAINT_OT_native_record_draw'
        operators = [op.bl_idname for op in window.modal_operators]
        assert name in operators, operators
        for dx in range(-20, 26, 5):
            send('MOUSEMOVE', dx=dx, ctrl=erase, dy=70 if detour and abs(dx) < 15 else 0)
        yield .3
        if change:
            change()
        if cancel:
            send('ESC', 'PRESS')
            send('ESC', 'RELEASE')
            yield .2
        send('LEFTMOUSE', 'RELEASE', 25, erase)
        yield .45
        assert not any(op.bl_idname == name for op in window.modal_operators)

    aligned = '--aligned' in sys.argv
    if aligned:
        canvas().pixels[:] = (.8, .2, .4, 1) * (128 * 128)
        canvas().update()
        canvas().pack()
        bpy.ops.ed.undo_push(message="Clone source")
    before = np.array(canvas().pixels[:])
    mark = aligned or '--material-stamp' in sys.argv
    if mark or set(sys.argv) & {'--region', '--ribbon', '--stitches', '--trails', '--decal', '--projector'}:
        path = '--region' not in sys.argv
        if path:
            ctx.scene.material_surface.native_tool = 'RIBBON' if '--ribbon' in sys.argv else 'STITCHES'
            if '--decal' in sys.argv or '--projector' in sys.argv:
                ctx.scene.material_surface.native_tool = 'PROJECTION' if '--projector' in sys.argv else 'DECAL'
                im = bpy.data.images.new("Decal", 16, 8, alpha=True)
                im.pixels[:] = [v for i in range(128) for v in ((i % 16) / 16, .2, .4, .75)]
                im.update()
                im.pack()
                ctx.scene.material_surface.image = im
            if '--trails' in sys.argv:
                ctx.scene.material_surface.native_tool = 'TRAILS'
                ctx.scene.material_surface.trail = 'IMPACT'
                ctx.scene.material_surface.travel = .24
            if mark:
                ctx.scene.material_surface.native_tool = 'CLONE' if aligned else 'STAMP'
            ctx.scene.material_surface.width = .24
            ctx.scene.material_surface.spacing = .26
        with ctx.temp_override(area=area, region=region):
            ctx.scene.material_surface.native_mode = 'FACE'
            assert bpy.ops.material.surface_draw('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        yield .2
        send('ESC', 'PRESS')
        send('ESC', 'RELEASE')
        yield .3
        np.testing.assert_array_equal(canvas().pixels[:], before)
        with ctx.temp_override(area=area, region=region):
            assert bpy.ops.material.surface_draw('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        yield .2
        send('MOUSEMOVE', dx=-12, dy=12)
        send('LEFTMOUSE', 'PRESS', dx=-12, dy=12)
        send('LEFTMOUSE', 'RELEASE', dx=-12, dy=12)
        if path:
            yield .2
            send('MOUSEMOVE', dx=-25, dy=12)
            send('LEFTMOUSE', 'PRESS', dx=-25, dy=12)
            send('LEFTMOUSE', 'RELEASE', dx=-25, dy=12)
            yield .2
            send('RET', 'PRESS')
            send('RET', 'RELEASE')
        yield .6
        painted = np.array(canvas().pixels[:])
        assert np.any(painted != before)
        if mark:
            assert ('_gu_native_clone' if aligned else '_gu_native_stamp') in canvas()
        else:
            assert canvas()['_gu_native_dabs']['count'] == 1
        assert bpy.ops.ed.undo() == {'FINISHED'}
        yield .4
        np.testing.assert_array_equal(canvas().pixels[:], before)
        assert bpy.ops.ed.redo() == {'FINISHED'}
        yield .4
        np.testing.assert_array_equal(canvas().pixels[:], painted)
        if path:
            prior = canvas()
            with ctx.temp_override(area=area, region=region):
                assert bpy.ops.material.surface_draw('INVOKE_DEFAULT', derive=mark, path_index=-1 if mark else 0) == {'RUNNING_MODAL'}
            yield .3
            send('BACK_SPACE', 'PRESS')
            send('BACK_SPACE', 'RELEASE')
            send('MOUSEMOVE', dx=-12, dy=27)
            send('LEFTMOUSE', 'PRESS', dx=-12, dy=27)
            send('LEFTMOUSE', 'RELEASE', dx=-12, dy=27)
            yield .3
            send('RET', 'PRESS')
            send('RET', 'RELEASE')
            yield .6
            assert np.any(painted != canvas().pixels[:])
            if mark:
                assert prior != canvas()
                np.testing.assert_array_equal(prior.pixels[:], painted)
            else:
                assert canvas()['_gu_native_dabs']['count'] == 1
            assert bpy.ops.ed.undo() == {'FINISHED'}
            yield .4
            np.testing.assert_array_equal(canvas().pixels[:], painted)
        print("PASS native surface pick, cancel and joint undo", ctx.scene.material_surface.native_tool, project, flush=True)
        return
    if clone and not project and '--change' in sys.argv:
        settings = ctx.tool_settings.image_paint
        yield from gesture(change=lambda: setattr(settings, 'clone_image', None))
        np.testing.assert_array_equal(canvas().pixels[:], before)
        assert '_gu_native_dabs' not in canvas()
        settings.clone_image = source
        print("PASS cancelled changed clone source", flush=True)
    if colored and '--change' in sys.argv:
        brush = ctx.tool_settings.image_paint.brush
        yield from gesture(change=lambda: setattr(brush, 'texture', None))
        np.testing.assert_array_equal(canvas().pixels[:], before)
        assert '_gu_native_dabs' not in canvas()
        brush.texture = tip
        replacement = bpy.data.images.new("Replacement", 64, 64, alpha=True)
        replacement.pixels[:] = (1., 1., 1., 1.) * 4096
        replacement.update()
        yield from gesture(change=lambda: setattr(tip, 'image', replacement))
        np.testing.assert_array_equal(canvas().pixels[:], before)
        assert '_gu_native_dabs' not in canvas()
        tip.image = pattern
        print("PASS cancelled changed texture and image during capture", project, flush=True)
    if '--curve' in sys.argv:
        with ctx.temp_override(area=area, region=region):
            brush = ctx.tool_settings.image_paint.brush
            brush.stroke_method = 'CURVE'
            assert bpy.ops.paintcurve.new() == {'FINISHED'}
            for x, y in ((-32, -10), (0, 25), (32, -10)):
                location = (region.width // 2 + x, region.height // 2 + y)
                assert bpy.ops.paintcurve.add_point(location=location) == {'FINISHED'}
            np.testing.assert_array_equal(canvas().pixels[:], before)
            assert '_gu_native_dabs' not in canvas()
            bpy.ops.ed.undo_push(message="Path ready")
        send('MOUSEMOVE')
        yield .2
        send('RET', 'PRESS')
        send('RET', 'RELEASE')
        yield .6
        first = np.array(canvas().pixels[:])
        assert np.any(first != before)
        assert canvas()['_gu_native_dabs']['count'] == 1
        assert bpy.ops.ed.undo() == {'FINISHED'}
        yield .4
        np.testing.assert_array_equal(canvas().pixels[:], before)
        assert bpy.ops.ed.redo() == {'FINISHED'}
        yield .4
        np.testing.assert_array_equal(canvas().pixels[:], first)
        ctx.tool_settings.image_paint.brush.stroke_method = 'SPACE'
        ctx.tool_settings.image_paint.unified_paint_settings.size = 17
        assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
        np.testing.assert_array_equal(canvas().pixels[:], before)
        assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
        np.testing.assert_array_equal(canvas().pixels[:], first)
        print("PASS Paint Curve recording, undo, redo and independent replay", flush=True)
        return
    yield from gesture(cancel=True, detour=line or stamp)
    np.testing.assert_array_equal(canvas().pixels[:], before)
    assert '_gu_native_dabs' not in canvas()
    yield from gesture()
    first = np.array(canvas().pixels[:])
    assert np.any(first != before)
    assert canvas()['_gu_native_dabs']['count'] == 1
    if colored:
        assert canvas()['_gu_native_dabs']['0'][6] == -1
        assert first[0::4].max() > .1 and first[1::4].max() > .1 and not np.any(first[2::4])
        ctx.tool_settings.image_paint.brush.texture = None
        bpy.data.textures.remove(tip)
        bpy.data.images.remove(pattern)
        assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
        np.testing.assert_array_equal(canvas().pixels[:], before)
        assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
        np.testing.assert_array_equal(canvas().pixels[:], first)
        print("PASS recorded color stamp and replay after deleting the texture", flush=True)
        return
    if line or stamp:
        assert bpy.ops.ed.undo() == {'FINISHED'}
        yield .45
        np.testing.assert_array_equal(canvas().pixels[:], before)
        yield from gesture(detour=True)
        np.testing.assert_array_equal(canvas().pixels[:], first)
        assert canvas()['_gu_native_dabs']['count'] == 1
        print("PASS recorded", "stamp" if stamp else "line", "ignores cursor detour", flush=True)
    if not project:
        assert area.spaces.active.image == canvas()
    elif not clone:
        assert canvas()['_gu_native_dabs']['0'][6] == 0
    if clone:
        assert canvas()['_gu_native_dabs']['0'][6] == -1
        assert np.any(first[1::4] > .9) and not np.any(first[0::4])
        assert bpy.ops.ed.undo() == {'FINISHED'}
        yield .45
        np.testing.assert_array_equal(canvas().pixels[:], before)
        assert project or area.spaces.active.image == canvas()
        assert bpy.ops.ed.redo() == {'FINISHED'}
        yield .45
        np.testing.assert_array_equal(canvas().pixels[:], first)
        assert project or area.spaces.active.image == canvas()
        if layer_clone:
            assert not np.any(first[2::4])
            settings = ctx.tool_settings.image_paint
            ctx.object.data.uv_layer_clone = ctx.object.data.uv_layers.active
            old = settings.clone_image
            settings.clone_image = None
            bpy.data.images.remove(old)
            print("PASS projected layer clone sampled separate UV map", flush=True)
        if project:
            ctx.scene.cursor.location = (10, 4, 3)
            ctx.object.rotation_euler.z += .5
            assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
            np.testing.assert_array_equal(canvas().pixels[:], before)
            assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
            np.testing.assert_array_equal(canvas().pixels[:], first)
        print("PASS clone cancel, recording, undo and redo", project, flush=True)
        return
    yield from gesture(erase=True)
    erased = np.array(canvas().pixels[:])
    assert np.any(erased[3::4] < first[3::4])
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .45
    np.testing.assert_array_equal(canvas().pixels[:], first)
    assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .45
    np.testing.assert_array_equal(canvas().pixels[:], erased)
    settings = ctx.tool_settings.image_paint.unified_paint_settings
    if stamp:
        ctx.tool_settings.image_paint.brush.mask_texture = None
    if line or stamp:
        ctx.tool_settings.image_paint.brush.stroke_method = 'SPACE'
    settings.color = (0, 0, 1)
    settings.size = 31
    if project:
        with ctx.temp_override(area=area, region=region):
            bpy.ops.view3d.view_axis(type='RIGHT')
        ctx.object.rotation_euler.z += .2
        yield .5
    assert bpy.ops.paint.native_record(action='TOGGLE', index=1) == {'FINISHED'}
    np.testing.assert_array_equal(canvas().pixels[:], first)
    assert bpy.ops.paint.native_record(action='ARM') == {'FINISHED'}
    yield .4
    yield from gesture(ordinary=True)
    assert np.any(np.array(canvas().pixels[:]) != first)
    assert canvas()['_gu_native_dabs']['count'] == 2
    print("PASS", "Projection" if project else "Image Editor",
          "recording, cancel, Ctrl erase, undo, redo, brush change and disarm", flush=True)


def step():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.context.preferences.view.show_splash = False
test = exercise()
bpy.app.timers.register(step, first_interval=1, persistent=True)
