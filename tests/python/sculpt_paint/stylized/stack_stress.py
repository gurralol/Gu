# SPDX-License-Identifier: GPL-2.0-or-later
"""Run with blender -b --factory-startup --python-exit-code 1 -P stack_stress.py [-- cycles size]."""
import hashlib
from pathlib import Path
import statistics
import sys
import tempfile
import time

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from strokes import paint, samples, set_view3d_context_override
from assets_test import activate


def sources(layer):
    yield 'color', layer.coverage
    yield 'mask', layer.mask
    for target in layer.canvases:
        yield target.name, target.image


def snapshot(stack):
    result = {}
    seen = set()
    for layer in stack.layers:
        for role, image in sources(layer):
            assert image and image not in seen, (layer.name, role)
            seen.add(image)
            data = np.empty(stack.resolution**2 * 4, np.float32)
            image.pixels.foreach_get(data)
            result[layer.uid, role] = (image.colorspace_settings.name, hashlib.sha256(data).hexdigest())
    return result


def metadata(stack):
    return stack.active_index, [(layer.uid, layer.name, layer.opacity, layer.visible,
                                 layer.paint_target, layer.use_mask) for layer in stack.layers]


def brush_cycles(folder, size):
    saves = []
    bpy.ops.wm.read_factory_settings()
    ops = bpy.ops.material
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = size
    assert ops.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    assert ops.paint_output_add(role='coat_tint') == {'FINISHED'}
    assert ops.paint_layer_mask() == {'FINISHED'}
    path = str(Path(folder) / 'brush.blend')
    for role in ('color', 'roughness', 'metallic', 'height', 'coat_tint') * 2:
        ctx = bpy.context.copy()
        set_view3d_context_override(ctx)
        with bpy.context.temp_override(**ctx):
            bpy.ops.view3d.view_axis(type='FRONT')
            bpy.ops.view3d.view_selected()
        if bpy.context.object.mode != 'TEXTURE_PAINT':
            bpy.ops.paint.texture_paint_toggle()
        assert ops.paint_channel_select(role=role) == {'FINISHED'}
        ctx = bpy.context.copy()
        set_view3d_context_override(ctx)
        brush = activate(ctx, 'Gouache')
        brush.use_alpha = True
        region = ctx['region']
        bpy.ops.ed.undo_push(message="Channel")
        before = snapshot(stack)
        paint(ctx, samples(lambda x, y: (region.width*x, region.height*y), 'curve', 64))
        after = snapshot(stack)
        changed = [key for key in after if after[key] != before[key]]
        assert changed == [(stack.active.uid, role)], (role, changed)
        assert bpy.ops.ed.undo() == {'FINISHED'}
        assert snapshot(bpy.context.object.active_material.paint_stack) == before, role
        assert bpy.ops.ed.redo() == {'FINISHED'}
        assert snapshot(bpy.context.object.active_material.paint_stack) == after, role
        start = time.perf_counter()
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        saves.append((time.perf_counter() - start) * 1000)
        assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
        stack = bpy.context.object.active_material.paint_stack
        assert snapshot(stack) == after, role
    print(f"PASS 10 native paint strokes, channel isolation, undo, redo and reload, "
          f"{size}px median save {statistics.median(saves):.1f} ms")


def run(cycles=12, size=256):
    rng = np.random.default_rng(42)
    ops = bpy.ops.material
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = size
    assert ops.paint_stack_setup(editable=True, paint_rgb=True) == {'FINISHED'}
    for role in ('roughness', 'metallic', 'height'):
        assert ops.paint_channel_select(role=role) == {'FINISHED'}
    assert ops.paint_output_add(role='coat_tint') == {'FINISHED'}
    assert ops.paint_layer_mask() == {'FINISHED'}
    saves, loads = [], []
    with tempfile.TemporaryDirectory() as folder:
        for i in range(cycles):
            if i in (1, 3, 5):
                before = snapshot(stack)
                assert ops.paint_layer_edit(action='COPY') == {'FINISHED'}
                after = snapshot(stack)
                for key, value in before.items():
                    assert after[key] == value
                for role, _ in sources(stack.active):
                    assert after[stack.active.uid, role] == before[stack.layers[-2].uid, role], role
            layer = stack.active
            layer.opacity = .25 + .125 * (i % 6)
            layer.visible = i % 3 != 2
            for role, image in sources(layer):
                # Include transparent RGB, partial alpha and binary mask edges.
                data = rng.integers(0, 256, size**2 * 4, dtype=np.uint8).astype(np.float32) / 255
                data[3::16] = 0
                data[7::16] = 1
                image.pixels.foreach_set(data)
                image.update()
            expected = snapshot(stack)
            state = metadata(stack)
            path = str(Path(folder) / f"paint-{i // 3}.blend")
            start = time.perf_counter()
            if i % 3 == 0:
                result = bpy.ops.wm.save_as_mainfile(filepath=path, compress=bool(i % 2))
            else:
                result = bpy.ops.wm.save_mainfile()
            assert result == {'FINISHED'}
            saved = time.perf_counter()
            assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
            saves.append((saved - start) * 1000)
            loads.append((time.perf_counter() - saved) * 1000)
            stack = bpy.context.object.active_material.paint_stack
            assert metadata(stack) == state, i
            actual = snapshot(stack)
            assert actual == expected, (i, [key for key in expected if actual.get(key) != expected[key]])
            assert all(image.packed_file for layer in stack.layers for _, image in sources(layer))
        print(f"PASS {cycles} paint cycles, {size}px, {len(expected)} final images, "
              f"median save/open {statistics.median(saves):.1f}/{statistics.median(loads):.1f} ms")

    with tempfile.TemporaryDirectory() as folder:
        brush_cycles(folder, size)


if __name__ == '__main__':
    run(*(map(int, sys.argv[sys.argv.index('--') + 1:]) if '--' in sys.argv else ()))
