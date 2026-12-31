# SPDX-License-Identifier: GPL-2.0-or-later
"""Run with factory startup in background and a foreground 3D viewport."""
import bpy
import numpy as np
from bl_operators import material_eval as ev, material_mapping as mapping, material_anchors


def check():
    ctx, ops = bpy.context, bpy.ops.material
    stack = ctx.object.active_material.paint_stack
    stack.resolution = 64
    ops.paint_stack_setup(editable=True)
    ops.paint_effect(kind='FILL')
    layer = stack.active
    layer.fill = True
    e = layer.effects[0]
    e.mapping = 'UV'
    inputs = ev._Inputs(stack, ctx.object, 1001)
    data = np.array([[[0.], [1.]]], np.float32)
    coords = np.array([[-.25, 0], [0, 0], [.75, 0], [1.25, 0]])
    for mode, expected in [('CLAMP', [0, 0, 1, 1]), ('REPEAT', [1, .5, 1, 0]), ('MIRROR', [0, 0, 1, 1])]:
        np.testing.assert_allclose(mapping.sample(data, coords, mode).ravel(), expected)
    tex = bpy.data.images.new("Projection", 2, 1, float_buffer=True, alpha=True)
    tex.pixels[:] = [1, 0, 0, 1, 0, 0, 1, 1]
    tex.update()
    e.texture = tex
    e.target = 'LAYER'
    e.address = 'CLAMP'
    rgb = lambda: ev.evaluate(stack, 'color')[0]
    assert rgb()[0, 0, 0] == 1
    e.tiling[0] = -1
    assert rgb()[0, 0, 2] == 1
    e.uv_map = "Missing"
    try:
        mapping.project(inputs, e)
        raise AssertionError("Missing UV accepted")
    except ValueError:
        pass
    mesh = ctx.object.data
    original = mesh.uv_layers.active
    other = mesh.uv_layers.new(name="Stacked")
    mesh.uv_layers.active = original
    for loop in other.uv:
        loop.vector = (.25, .75)
    e.uv_map = other.name
    assert rgb()[..., 2].max() == 1 and not rgb()[..., 0].any()
    e.mapping = 'OBJECT'
    e.size = 4
    a = rgb()
    ctx.object.scale = (-2, 1, 1)
    ctx.view_layer.update()
    b = rgb()
    assert np.abs(a-b).max() > .1
    ctx.object.scale = (2, 1, 1)
    ctx.view_layer.update()
    np.testing.assert_allclose(rgb(), b, atol=1e-6)
    e.mapping = 'TRIPLANAR'
    e.gizmo = True
    assert mapping.active_effect(ctx) == e
    assert np.isfinite(rgb()).all()
    # Make the output UV islands coincide. Last-triangle resolution must be reproducible.
    for i, loop in enumerate(original.uv):
        loop.vector = ((0, 0), (1, 0), (1, 1), (0, 1))[i % 4]
    mesh.update()
    projected = mapping.project(inputs, e)
    np.testing.assert_array_equal(projected, mapping.project(inputs, e))
    assert np.isfinite(projected).all() and projected.max() > 0
    material_anchors.flush()
    print("PASS addressing, seams, explicit UVs, mirrored transforms, triplanar and stacked UVs")


def finish():
    try:
        ctx = bpy.context
        e = mapping.active_effect(ctx)
        before = e.offset[:]
        e.offset[0] += .35
        e.angle += .25
        assert e.offset[:] != before
        material_anchors.flush()
        print("PASS foreground projection controls")
    finally:
        bpy.ops.wm.quit_blender()


def live():
    import traceback
    try:
        for value in ('PRESS', 'RELEASE'):
            bpy.context.window.event_simulate(type='ESC', value=value)
        bpy.context.preferences.view.ui_scale = 1.25
        check()
        bpy.app.timers.register(finish, first_interval=1.)
    except BaseException:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    if bpy.app.background:
        check()
    else:
        bpy.app.timers.register(live, first_interval=.55)
