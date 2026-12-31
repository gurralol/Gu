# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in Blender with factory startup, in background or a foreground workspace."""
from pathlib import Path
import sys
import traceback
import bpy
import numpy as np
from bl_operators import material_eval as ev, material_anchors, paint_stack, material_effects


def check():
    ctx, ops = bpy.context, bpy.ops.material
    stack = ctx.object.active_material.paint_stack
    stack.resolution = 64
    assert ops.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    assert ops.paint_effect(kind='PAINT') == {'FINISHED'}
    effect = layer.effects[0]
    uid = effect.uid
    assert paint_stack.layer_canvas(layer) == effect.frozen
    image = effect.frozen
    pixels = np.zeros((64, 64, 4), np.float32)
    pixels[:32, :, 3] = 1
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    effect.mix = .5
    alpha = lambda: ev.evaluate(stack, 'color')[1].squeeze()
    np.testing.assert_allclose(alpha(), .5 + .5 * pixels[..., 3])
    effect.enabled = False
    np.testing.assert_allclose(alpha(), 1)
    edit = ops.paint_effect_edit
    assert edit(action='RESET', uid=uid) == {'FINISHED'}
    np.testing.assert_allclose(alpha(), pixels[..., 3])
    assert edit(action='UP', uid=uid) == {'CANCELLED'}
    assert edit(action='COPY', uid=uid) == {'FINISHED'}
    assert layer.effects[1].frozen != image
    assert edit(action='UP', uid=uid) == {'FINISHED'}
    assert layer.effects[1].uid == uid
    assert ops.paint_effect_remove(uid=layer.effects[0].uid) == {'FINISHED'}
    assert edit(action='PAINT', uid=uid) == {'FINISHED'}
    assert paint_stack.layer_canvas(layer) == layer.coverage
    material_anchors.flush()
    print("PASS ordered paint, opacity, bypass, independent copy, reset and target")
    return stack


def more(stack):
    layer = stack.active
    ops = bpy.ops.material
    assert ops.paint_effect(kind='FILL') == {'FINISHED'}
    fill = layer.effects[-1]
    fill.value = .25
    fill.operation = 'ADD'
    alpha = ev.effective_mask(stack, layer)
    assert alpha.min() == .25 and alpha.max() == 1
    uid = fill.uid
    ops.paint_effect_edit(uid=uid, action='DOWN')
    alpha = ev.effective_mask(stack, layer)
    assert alpha.min() == 0 and alpha.max() == .25
    ops.paint_effect_edit(uid=uid, action='UP')
    fill = layer.effects[-1]
    fill.target = 'LAYER'
    fill.tint = (.21, .22, .23)
    material_anchors.flush()
    np.testing.assert_allclose(ev.evaluate(stack, 'color')[0][0, 0], fill.tint, atol=1e-6)
    texture = next(n for n in stack.id_data.node_tree.nodes if n.get("paint_role") == "filtered_color")
    np.testing.assert_allclose(texture.image.pixels[:3], fill.tint, atol=1e-6)
    fill.channel = 'roughness'
    np.testing.assert_allclose(ev.evaluate(stack, 'roughness')[0][0, 0], .25)
    ops.paint_effect_remove(uid=uid)
    assert not any(n.get("paint_role", "").startswith("filtered_") for n in stack.id_data.node_tree.nodes)
    print("PASS mask and layer fill, live texture, reordering and restoration")

    assert ops.paint_generator(generator='WEAR') == {'FINISHED'}
    assert stack.maps.get("CURVATURE")
    e = layer.effects[-1]
    e.threshold = .82
    edit = ops.paint_effect_edit
    assert edit(action='RESET', uid=e.uid) == {'FINISHED'}
    assert abs(e.threshold - .56) < 1e-6
    ops.paint_effect_remove(uid=e.uid)
    print("PASS mesh generator binding and reset")

    ops.paint_effect(kind='LEVELS')
    e = layer.effects[-1]
    e.black = e.white = .5
    np.testing.assert_array_equal(ev.effective_mask(stack, layer), np.indices((64,64))[0] < 32)
    e.target = 'LAYER'
    layer.color = (.25, .75, .5)
    np.testing.assert_array_equal(ev.evaluate(stack, 'color')[0][0, 0], [0, 1, 1])
    e.black, e.white, e.gamma = 0, 1, 2
    np.testing.assert_allclose(ev.evaluate(stack, 'color')[0][0, 0], np.sqrt(layer.color[:]), atol=1e-5)
    ops.paint_effect_remove(uid=e.uid)
    print("PASS Levels")

    ops.paint_effect(kind='CURVE')
    e = layer.effects[-1]
    uid = e.uid
    curve = material_effects.curve_node(e).mapping
    curve.curves[0].points.new(.5, .15)
    curve.update()
    e.target = 'LAYER'
    assert abs(ev.evaluate(stack, 'color')[0][0, 0, 2] - .15) < .005
    edit(action='COPY', uid=uid)
    assert layer.effects[-2].curve_tree != layer.effects[-1].curve_tree
    ops.paint_effect_remove(uid=layer.effects[-1].uid)
    edit(action='RESET', uid=uid)
    assert abs(ev.evaluate(stack, 'color')[0][0, 0, 2] - .5) < .005
    ops.paint_effect_remove(uid=uid)
    print("PASS Curves")

    ops.paint_effect(kind='BLUR')
    e = layer.effects[-1]
    e.radius = 1
    alpha = ev.effective_mask(stack, layer)
    np.testing.assert_allclose(alpha[[0,31,32,63], 0], [1, 2/3, 1/3, 0])
    e.wrap = True
    np.testing.assert_allclose(ev.effective_mask(stack, layer)[[0,63], 0], [2/3, 1/3])
    ops.paint_effect_remove(uid=e.uid)
    print("PASS Blur")

    ops.paint_effect(kind='BLUR')
    layer.effects[-1].radius = 1
    ops.paint_effect(kind='SHARPEN')
    # A three-sample kernel cannot distinguish the center of this linear ramp.
    layer.effects[-1].radius = 2
    alpha = ev.effective_mask(stack, layer)
    assert alpha[31, 0] > 2/3 and alpha[32, 0] < 1/3 and alpha.min() >= 0 and alpha.max() <= 1
    ops.paint_effect_remove(uid=layer.effects[-1].uid)
    ops.paint_effect_remove(uid=layer.effects[-1].uid)
    print("PASS Sharpen")

    ops.paint_effect(kind='COLOR')
    e = layer.effects[-1]
    e.saturation, e.exposure = 0, 1
    rgb = ev.evaluate(stack, 'color')[0][0, 0]
    np.testing.assert_allclose(rgb, 2 * np.dot(layer.color[:], (.2126, .7152, .0722)), atol=1e-6)
    ops.paint_effect_remove(uid=e.uid)
    print("PASS Color Correction")
    layer.color_settings.pattern = 'STRIPES'
    layer.color_settings.use_pattern_as_mask = False
    original = ev.evaluate(stack, 'color')[0].copy()
    assert np.ptp(original[0, :, 0]) > .05
    assert ops.paint_effect(kind='COLOR') == {'FINISHED'}
    layer.effects[-1].exposure = -1
    np.testing.assert_allclose(ev.evaluate(stack, 'color')[0], original * .5, atol=1e-6)
    ops.paint_effect_remove(uid=layer.effects[-1].uid)
    np.testing.assert_allclose(ev.evaluate(stack, 'color')[0], original, atol=1e-6)
    layer.color_settings.pattern = 'NONE'
    print("PASS channel motif before color correction and restoration")

    layer.fill = False
    layer.lock_height = False
    layer.height = 1.
    layer.name = "Thread"
    ops.paint_effect_remove(uid=layer.effects[0].uid)
    pixels = np.zeros((64, 64, 4), np.float32)
    pixels[28:34, 4:61, 3] = (np.arange(57) % 8 < 6)
    layer.coverage.pixels.foreach_set(pixels.ravel())
    layer.coverage.update()
    assert ops.paint_anchor(name='Raised seam') == {'FINISHED'}
    seam = layer.uid
    for name, radius in (('Contact shadow', 3), ('Highlight', 0), ('Dirt', 1)):
        ops.paint_layer_add()
        layer = stack.active
        layer.name, layer.fill = name, True
        assert ops.paint_reference(source=seam, channel='height', name=name) == {'FINISHED'}
        layer.effects[0].edge_width = radius
    source = stack.layers[0]
    assert len(material_anchors.consumers(stack, seam)) == 3
    shadow, light, dirt = [ev.effective_mask(stack, l) for l in list(stack.layers)[1:]]
    np.testing.assert_array_equal(light, pixels[..., 3])
    assert np.all(dirt <= shadow) and shadow.sum() > dirt.sum() > 0 and not (dirt * light).any()
    assert ops.paint_reference(source=stack.layers[2].uid, channel='coverage') == {'FINISHED'}
    stack.active.effects[-1].operation = 'MAX'
    np.testing.assert_array_equal(ev.effective_mask(stack, stack.active), np.maximum(dirt, light))
    uid = stack.active.uid
    assert ops.paint_follow(uid=seam, channel='height') == {'FINISHED'}
    assert stack.solo == seam and stack.inspection == 'height' and stack.active.uid == seam
    assert ops.paint_follow() == {'FINISHED'} and stack.active.uid == uid and not stack.solo
    assert ops.paint_follow(uid=seam) == {'FINISHED'}
    assert ops.paint_follow(uid="missing") == {'CANCELLED'}
    assert ops.paint_follow(uid=uid) == {'FINISHED'}
    assert ops.paint_anchor(name='Raised seam') == {'CANCELLED'}
    source.coverage.pixels.foreach_set(np.zeros_like(pixels).ravel())
    source.coverage.update()
    for consumer, _ in material_anchors.consumers(stack, seam):
        assert not ev.effective_mask(stack, consumer).any()
    print("PASS stitched seam, source inspection and multiple references")
    ops.paint_effect(kind='PAINT')


def mask_stack():
    import tempfile
    from bl_operators import material_bake, material_view, paint_maps
    bpy.ops.wm.read_factory_settings()
    ctx, ops = bpy.context, bpy.ops.material
    stack = ctx.object.active_material.paint_stack
    stack.resolution = 64
    assert ops.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    assert ops.paint_mask_source(role='CAVITY') == {'CANCELLED'}
    options = ctx.scene.material_bake
    for role in material_bake.MAPS:
        setattr(options, material_bake.switch(role), role == 'CAVITY')
    material_bake.bake(ctx)
    image = stack.maps['CAVITY'].image
    data = np.ones((64, 64, 4), np.float32)
    data[..., :3] = np.linspace(0, 1, 64, dtype=np.float32)[None, :, None]
    image.pixels.foreach_set(data.ravel())
    image.update()
    raw = paint_maps.map_values(stack, 'CAVITY')
    ramp = raw[..., 0]
    assert ops.paint_mask_source(role='CAVITY') == {'FINISHED'}
    assert len(stack.layers) == 1 and len(layer.effects) == 1 and not layer.mask
    source = layer.selected_effect
    mask = lambda: ev.effective_mask(stack, layer)
    np.testing.assert_array_equal(mask(), ramp)
    for channel in ('color', 'height', 'roughness', 'metallic'):
        np.testing.assert_allclose(ev.evaluate(stack, channel)[1].squeeze(), ramp, atol=1e-6)
    assert ops.paint_effect(kind='PAINT') == {'FINISHED'}
    first = layer.edit_effect
    a = paint_stack.layer_canvas(layer)
    data[:32, :, 3] = 0
    a.pixels.foreach_set(data.ravel())
    a.update()
    a.pack()
    assert ops.paint_effect(kind='PAINT') == {'FINISHED'}
    second = layer.edit_effect
    b = paint_stack.layer_canvas(layer)
    assert a != b and second != first
    data[..., 3] = 1
    data[:, :32, 3] = 0
    b.pixels.foreach_set(data.ravel())
    b.update()
    b.pack()
    expected = ramp.copy()
    expected[:32, :] = expected[:, :32] = 0
    np.testing.assert_array_equal(mask(), expected)
    edit = ops.paint_effect_edit
    assert edit(action='SELECT', uid=first) == {'FINISHED'}
    assert paint_stack.layer_canvas(layer) == a
    assert ops.paint_mask_source(role='FOLDER') == {'FINISHED'}
    folder = layer.selected_effect
    assert edit(action='IN', uid=second) == {'FINISHED'}
    assert ops.paint_generator(generator='NOISE') == {'FINISHED'}
    group = next(e for e in layer.effects if e.uid == folder)
    assert len(material_effects.members(layer, group)) == 3
    group.expanded = False
    combined = mask()
    assert np.any(combined < expected) and np.all(combined <= expected)
    group.enabled = False
    np.testing.assert_array_equal(mask(), ramp)
    group.enabled = True
    group.mix = .5
    np.testing.assert_allclose(mask(), (ramp + combined)/2, atol=1e-6)
    group.mix = 1
    assert edit(action='DOWN', uid=folder) == {'FINISHED'}
    assert layer.effects[-1].uid == source
    assert edit(action='UP', uid=folder) == {'FINISHED'}
    np.testing.assert_array_equal(material_view.preview(stack, 'effect:' + source, 1001)[..., 0], ramp)
    np.testing.assert_array_equal(material_view.preview(stack, 'MASK', 1001)[..., 0], combined)
    np.testing.assert_array_equal(paint_maps.map_values(stack, 'CAVITY'), raw)
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "masks.blend")
        image.pack()
        material_anchors.flush()
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        stack = bpy.context.object.active_material.paint_stack
        layer = stack.active
        np.testing.assert_allclose(mask(), combined, atol=1e-6)
        assert edit(action='OUT', uid=second) == {'FINISHED'}
        assert ops.paint_effect_remove(uid=folder) == {'FINISHED'}
        assert len(layer.effects) == 4 and not any(e.mask_group for e in layer.effects)
        np.testing.assert_allclose(mask(), combined, atol=1e-6)
    print("PASS direct grayscale, independent painted masks, folders, movement, preview and reopen")


def live():
    try:
        stack = check()
        more(stack)
        bpy.context.preferences.view.ui_scale = 1.25
        bpy.app.timers.register(finish, first_interval=.65)
    except BaseException:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()


def finish():
    try:
        stack = bpy.context.object.active_material.paint_stack
        uid = stack.active.effects[-1].uid
        if stack.active.edit_effect != uid:
            bpy.ops.material.paint_effect_edit(uid=uid, action='PAINT')
        bpy.ops.paint.texture_paint_toggle()
        bpy.context.view_layer.update()
        bpy.ops.material.paint_stack_select()
        mat = stack.id_data
        assert mat.texture_paint_images[mat.paint_active_slot] == stack.active.effects[-1].frozen
        print("PASS foreground brush slot selection")
    finally:
        bpy.ops.wm.quit_blender()


def open_workspace():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    bpy.app.timers.register(live, first_interval=.9)


if __name__ == "__main__":
    if bpy.app.background:
        more(check())
        mask_stack()
    else:
        bpy.app.timers.register(open_workspace, first_interval=.55)
