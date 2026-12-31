# SPDX-License-Identifier: GPL-2.0-or-later
import tempfile
from pathlib import Path
import bpy
import numpy as np
from bl_operators import material_history as h, material_stack_v2 as v2


def stack():
    return bpy.context.object.active_material.paint_stack


def original():
    stack().resolution = 64
    stack().tile_list = "1001,1011"
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack().active
    layer.locked = True
    assert bpy.ops.material.paint_record() == {'CANCELLED'}
    layer.locked = False
    assert h.source(layer) == "Raster only"
    target = layer.coverage
    h.tile_buffer(target, 1011).pixels[7] = .7
    target.update()
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    base = target[h.KEY]['base']
    token = target[h.KEY]["start"]
    assert token == h.signature(base) and base["_gu_paint_lock"]
    h.tile_buffer(target, 1011).pixels[7] = 0.
    target.update()
    assert h.signature(target) != token and h.signature(base) == token
    target.pack()
    bpy.ops.material.paint_record()
    assert h.source(layer) == "Paused"
    assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
    layer.edit_mask = True
    assert h.source(layer) == "Raster only"
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    assert layer.mask[h.KEY]['base'] != base
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder)/"start.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    layer = stack().active
    assert h.source(layer) == "Recorded"
    assert h.signature(layer.coverage[h.KEY]['base']) == token
    copy = v2.local_copy(bpy.context, stack().id_data)
    copy.paint_stack.active.mask[h.KEY]["count"] = 3
    assert layer.mask[h.KEY]["count"] == 0


def chunks():
    from bl_operators import material_strokes as s
    bpy.ops.wm.read_factory_settings()
    stack().resolution = 64
    bpy.ops.material.paint_stack_setup(editable=True)
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_record()
    layer = stack().active
    journal = layer.coverage[h.KEY]
    tx = s.describe(bpy.context, stack(), layer, seed=47, erase=True)
    tx['samples'] = [s.sample((i, 125), i/5000, (.3, -.2), .7, i/120) for i in range(5000)]
    journal["test"] = s.encode(tx)
    assert len(journal['test']['chunks']) > 1 and tx['target']['set'] == stack().uid
    assert tx['erase'] and tx['seed'] == 47 and tx['tool'] == 'DRAW'
    bpy.context.tool_settings.image_paint.brush.spacing = 50
    assert s.decode(journal['test']) == tx
    del journal['test']['chunks']['1']
    try:
        s.decode(journal['test'])
    except ValueError:
        pass
    else:
        raise AssertionError("Incomplete transaction accepted")


def project():
    import sys
    from bl_operators import material_strokes as s
    sys.path.insert(0, str(Path(__file__).parent))
    from steel_test import view
    ctx = view()
    with bpy.context.temp_override(**ctx):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
        r = bpy.context.region
        tx = s.describe(bpy.context, stack(), stack().active, seed=7)
        tx["samples"] = [s.sample((-50, 0)), s.sample((r.width*.5, r.height*.5))]
        s.locate(bpy.context, tx)
    assert tx['hits'][0] is None
    assert abs(sum(tx["hits"][1]["weights"])-1) < 1e-5
    expected = s.decode(s.encode(tx))
    fragments = list(s.project(expected, 64, 1001))
    assert fragments and all(np.isfinite(p).all() for y, x, p, f in fragments)
    layer = stack().active
    image = layer.coverage
    image[h.KEY]['count'] = 0
    assert h.commit(stack(), layer, image, tx) == layer.coverage
    data = h.pixels(layer.coverage)
    assert np.count_nonzero(data[..., 3])
    np.testing.assert_array_equal(data, h.replay(layer.coverage[h.KEY], 1001))
    assert bpy.ops.material.stroke_edit(action='EDIT', index=0, diameter=tx['diameter']+1) == {'CANCELLED'}
    tx['target']['set'] = "other"
    assert not list(s.project(tx, 64, 1001))


def uv_draw():
    from bl_operators import material_strokes as s
    layer = stack().active
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_layer_add()
    layer = stack().active
    bpy.ops.material.paint_record()
    bpy.ops.paint.texture_paint_toggle()
    tx = s.describe(bpy.context, stack(), layer, seed=334)
    # Pad the gutter but stop at the adjacent island.
    signal = np.zeros((16, 16), dtype=np.float32)
    signal[7, 6] = 1
    s.pad(dict(projection=dict(seam_bleed=3), islands=[[(.5, 0), (1, .5), (.5, 1)]]), signal, 1001)
    assert signal[7, 7] == 1 and signal[7, 8] == 0
    tx.update(space='UV', origin=[0., 0.], scale=[1., 1.], diameter=18, pressure_size=True)
    tx['dynamics'].update(tip_flattening=.63, scatter_across=.3)
    tx['samples'] = [s.sample((i, 50), .2+i/140, (.2, .5), seconds=i*.02) for i in range(-10, 87)]
    before = h.commit(stack(), layer, layer.coverage, tx)
    drawn = h.pixels(before)
    assert drawn.max() > .5
    np.testing.assert_array_equal(drawn, h.replay(before[h.KEY], 1001))
    tx.update(erase=True, diameter=10)
    erased = h.commit(stack(), layer, before, tx)
    assert np.any(h.pixels(erased)[..., 3] < drawn[..., 3])
    np.testing.assert_array_equal(h.pixels(erased), h.replay(erased[h.KEY], 1001))


def revisions():
    layer = stack().active
    op = bpy.ops.material.stroke_edit
    assert op(action='TOGGLE', index=1) == {'FINISHED'}
    token = h.signature(layer.coverage)
    assert op(action='DELETE', index=1) == {'FINISHED'}
    assert h.signature(layer.coverage) == token
    assert op(action='EDIT', index=0, strength=.1, diameter=5) == {'FINISHED'}
    assert h.signature(layer.coverage) != token
    assert op(action='DELETE', index=5) == {'CANCELLED'}
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder)/"revised.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    layer = stack().active
    j = h.verify(layer.coverage)
    np.testing.assert_array_equal(h.pixels(layer.coverage), h.replay(j, 1001))


def external():
    image = stack().active.coverage
    image.pixels[3] = 1.
    image.update()
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    assert bpy.ops.material.paint_record() == {'CANCELLED'}
    assert h.source(stack().active) == 'Paused'
    assert bpy.ops.material.stroke_edit(action='DELETE', index=0) == {'CANCELLED'}
    assert bpy.ops.material.stroke_checkpoint() == {'FINISHED'}
    assert bpy.ops.material.stroke_checkpoint() == {'CANCELLED'}
    assert bpy.ops.material.stroke_edit(action='DELETE', index=0) == {'CANCELLED'}
    record = image[h.KEY][h.entry(1)]
    assert record["resolution"] == 64 and record['checkpoint'].packed_file
    np.testing.assert_array_equal(h.replay(h.verify(image), 1001), h.pixels(image))
    record["checkpoint"].pixels[3] = 0.
    try:
        h.replay(h.verify(image), 1001)
    except ValueError:
        pass
    else:
        raise AssertionError("Corrupt checkpoint accepted")


def compact():
    from unittest.mock import patch
    image = stack().active.coverage
    token = h.signature(image)
    original = image[h.KEY]['base']
    with patch.object(h, "MAX_CHECKPOINTS", 1):
        image.pixels[7] = .6
        image.update()
        assert bpy.ops.material.stroke_checkpoint() == {'CANCELLED'}
        assert image[h.KEY]["count"] == 2
    assert bpy.ops.material.stroke_compact() == {'FINISHED'}
    assert image[h.KEY]["base"] == original and image[h.KEY]["count"] == 1
    assert h.signature(image) != token and h.footprint(image[h.KEY]) == (1, 64*64*4)
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/'journal.blend'
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
        interrupted = path.with_suffix('.partial')
        interrupted.write_bytes(path.read_bytes()[:512])
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    image = stack().active.coverage
    np.testing.assert_array_equal(h.replay(h.verify(image), 1001), h.pixels(image))


if __name__ == "__main__":
    original()
    chunks()
    project()
    uv_draw()
    revisions()
    external()
    compact()
    print("PASS immutable source and independent histories")
