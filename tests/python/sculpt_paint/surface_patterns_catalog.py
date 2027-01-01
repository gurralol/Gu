# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the generator library through brush, sculpt and baked material paths."""
import bpy
import numpy as np
from bl_operators import surface_patterns as sp



def check(kind, label):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=64, y_subdivisions=64, size=2)
    obj = bpy.context.object
    mat = bpy.data.materials.new(label)
    obj.data.materials.append(mat)
    stack = mat.native_paint
    stack.initialize(resolution=128)
    source = bpy.context.scene.surface_pattern
    source.kind = kind
    source.size = .27
    source.seed = 13
    sp.thumbnail(source)
    assert max(sp._previews[kind].image_pixels_float[:][::4]) > .05, kind
    tex = sp.make_texture(source)
    expected = np.array([tex.evaluate(v.co)[3] for v in obj.data.vertices])
    assert np.isfinite(expected).all() and np.ptp(expected) > .05, kind
    source.seed += 1
    other = sp.make_texture(source)
    assert any(other.evaluate(v.co)[3] != expected[v.index] for v in obj.data.vertices)
    source.seed -= 1
    assert bpy.ops.paint.native_layer(action='PATTERN_LAYER', effect='SURFACE.' + kind) == {'FINISHED'}
    assert bpy.ops.paint.native_evaluate(channel='color', output='Catalog') == {'FINISHED'}
    pixels = np.array(bpy.data.images['Catalog'].pixels[:])[3::4]
    assert np.isfinite(pixels).all() and np.ptp(pixels) > .05, kind
    bpy.ops.object.mode_set(mode='SCULPT')
    index = next(i for i, item in enumerate(sp.KINDS) if item[0] == kind)
    args = dict(pattern_type=index, pattern_size=source.size, pattern_seed=source.seed, height_scale=.1)
    assert bpy.ops.sculpt.layer_edit(action='PATTERN', **args) == {'FINISHED'}
    actual = np.array([v.co.z for v in obj.data.vertices])
    np.testing.assert_allclose(actual, expected * .1, atol=2e-6, err_msg=kind)
    assert bpy.ops.sculpt.layer_edit(action='UPDATE_PATTERN', **args) == {'FINISHED'}
    np.testing.assert_array_equal(actual, [v.co.z for v in obj.data.vertices])
    print(label, float(pixels.min()), float(pixels.max()), flush=True)


for kind, label, _ in sp.KINDS:
    if kind not in {'IMAGE', 'NONE'}:
        check(kind, label)


def face_detail():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_monkey_add()
    obj = bpy.context.object
    settings = bpy.context.scene.surface_pattern
    for level in range(2):
        for kind in ('PORES', 'WRINKLE', 'GRAIN'):
            settings.kind = kind
            samples = []
            for size in (.17, .36):
                settings.size = size
                tex = sp.make_texture(settings)
                samples.append(np.array([tex.evaluate(v.co)[3] for v in obj.data.vertices]))
            assert not np.allclose(*samples)
        if level == 0:
            modifier = obj.modifiers.new("Detail", 'SUBSURF')
            bpy.ops.object.modifier_apply(modifier=modifier.name)


face_detail()


def scale_rows():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=64, y_subdivisions=64, size=2)
    bpy.ops.object.mode_set(mode="SCULPT")
    from bl_operators.surface_patterns import control_dab
    edit = bpy.ops.sculpt.layer_edit
    mesh = bpy.context.object.data
    edit(action='PATTERN', pattern_type=11, pattern_size=.22, height_scale=.1)
    def heights():
        return np.array([v.co.z for v in mesh.vertices])
    first = heights()
    edit(action='UPDATE_PATTERN', pattern_type=11, pattern_angle=1, pattern_size=.22, height_scale=.1)
    rotated = heights()
    assert not np.allclose(first, rotated)
    edit(action='CONTROL', control='SCALE', radius=.6, weight=-.5, stroke=[control_dab((0, 0, 0))])
    changed = np.abs(heights() - rotated)
    assert np.max(changed) > .005 and changed[0] == 0


scale_rows()

assert set.union(*sp.FAMILIES.values()) == {kind for kind, _, _ in sp.KINDS[1:]}
assert sum(map(len, sp.FAMILIES.values())) == len(sp.KINDS) - 1

for key in sp.STAMPS:
    assert bpy.ops.paint.pattern_choose(selection=key) == {'FINISHED'}
    stamp = bpy.context.scene.surface_pattern
    assert stamp.kind == 'IMAGE' and stamp.mode == 'STAMP' and stamp.image.packed_file
    samples = stamp.image.pixels[::4]
    assert min(samples) == 0 and max(samples) > .3
