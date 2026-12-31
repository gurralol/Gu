# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise real native swatches and actions in factory Blender, without a full pack render."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_eval as ev, material_pack as pack, material_shelf as shelf
from bl_operators import material_shelf_core as core

sys.path.insert(0, str(Path(__file__).parent))
from shelf import reference


def build(root):
    entries = {}
    mat = bpy.data.materials.new('Core finish')
    mat.metallic = .72
    for role in ('color', 'roughness', 'height'):
        node = mat.node_tree.nodes.new('ShaderNodeTexImage')
        node.label = role
        image = bpy.data.images.new(role, width=64, height=64, alpha=True, float_buffer=True)
        pixels = np.full((64, 64, 4), (.28, .17, .11, 1.), dtype=np.float32)
        pixels[:32, :, :3] *= 2
        image.pixels.foreach_set(pixels.ravel())
        image.update()
        image.pack()
        node.image = image
    for kind, i in [('base', 1), ('pattern', 15), ('filter', 2), ('smart', 2), ('mask', 1), ('generator', 4)]:
        uid = f'offline-{kind}-{i:03d}'
        entries[kind] = pack.write_asset(root, uid, kind, mat, 'Core Tests', features=[core.FEATURE])
    entries['decal'] = pack.write_asset(root, 'offline-decal-001', 'decal', image, 'Decals')
    pack.build_pack(root, uid='test-core')
    return entries


def test(root):
    entries = build(root)
    ctx = bpy.context
    library = shelf.register_library(ctx, root)
    ctx.object.active_material.paint_stack.resolution = 128
    bpy.ops.paint.texture_paint_toggle()

    def apply(kind):
        result = bpy.ops.material.paint_asset('EXEC_DEFAULT', True, **reference(library, entries[kind]))
        assert result == {'FINISHED'}, (kind, result)
        return ctx.object.active_material.paint_stack

    stack = apply('base')
    for role in ('color', 'roughness', 'height'):
        pixels, _alpha = ev.evaluate(stack, role)
        assert np.isfinite(pixels).all() and pixels.std() > .001, role
    assert abs(stack.active.metallic-.72) < .001
    filtered = apply('filter')
    assert filtered.active.pigment and filtered.active.lock_roughness
    assert apply('pattern').active.color_settings.pattern == 'STRIPES'
    assert apply('mask').active.effects[-1].generator == 'WEAR'
    assert apply('generator').active.effects[-1].generator == 'ELEVATION'
    assert apply('smart').groups[-1].recipe == 'offline-smart-002'
    brush = ctx.tool_settings.image_paint.brush.name
    bpy.ops.ed.undo_push(message='Before decal')
    apply('decal')
    assert ctx.tool_settings.image_paint.brush.texture.image.packed_file
    assert ctx.tool_settings.image_paint.brush.stroke_method == 'ANCHORED'
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert ctx.tool_settings.image_paint.brush.name == brush
    assert bpy.ops.ed.redo() == {'FINISHED'}
    assert ctx.tool_settings.image_paint.brush.texture.image.packed_file
    print("PASS native material, filter result, pattern, mask, generator, smart preset and decal undo")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as work:
        test(Path(work))
