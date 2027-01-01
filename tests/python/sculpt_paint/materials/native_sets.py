# SPDX-License-Identifier: GPL-2.0-or-later
"""The texture set list of an object: status, selection, and a lock that protects every kind of paint."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from bpy_extras.view3d_utils import location_3d_to_region_2d
from native_channels import editor, equip, paint, samples, view
from native_strokes import dab
from native_tiles import SIZE, canvases, same, strip
from bl_operators import paint_sets, paint_surface


def scene():
    """Two faces, each with its own painted material, and a third slot that was never started."""
    obj = strip([(0, 0), (0, 0)])
    obj.data.materials.append(bpy.data.materials.new("Second"))
    obj.data.polygons[1].material_index = 1
    for slot in obj.material_slots:
        slot.material.paint_resolution = SIZE
    assert bpy.ops.material.set_batch() == {'FINISHED'}
    obj.data.materials.append(bpy.data.materials.new("Third"))
    return obj


def state(mat):
    stack = mat.native_paint
    return (stack.active_uid, [(e.uid, e.parent_uid, e.name, e.opacity, e.hidden, e.locked, tuple(e.value), e.image)
                               for e in stack.entries])


def refused(call, *args, **settings):
    """Commands refuse with an error, which scripts receive as an exception."""
    try:
        result = call(*args, **settings)
    except (RuntimeError, AttributeError) as error:
        assert "locked" in str(error) or "read-only" in str(error), error
        return
    assert result == {'CANCELLED'}, (call, settings, result)


def status():
    obj = scene()
    first, second, third = (slot.material for slot in obj.material_slots)
    assert paint_sets.materials(obj) == [(first, 0), (second, 1), (third, 2)]
    assert paint_sets.status(first) == (f"{SIZE} px", False) and paint_sets.status(third) == ("Not started", False)
    bpy.ops.paint.native_tiles(tiles="1002 1003")
    assert paint_sets.status(first) == (f"{SIZE} px, 3 tiles", False)
    bpy.context.object.active_material_index = 1
    # The same material in another slot is one set.
    obj.data.materials.append(first)
    assert len(paint_sets.materials(obj)) == 3
    bpy.ops.paint.native_publish(disconnect=True)
    assert paint_sets.status(second)[1], paint_sets.status(second)
    print("PASS list, status and selection of texture sets", flush=True)


def lock():
    obj = scene()
    mat = obj.active_material
    stack = mat.native_paint
    dab(.5, (1, 0, 0))
    layer = next(e for e in stack.entries if e.kind == 'LAYER')
    stack.locked = True
    before, pixels = state(mat), canvases()
    native = bpy.ops.paint.native_layer
    for action in ('PAINT', 'FILL', 'GROUP', 'MASK', 'DUPLICATE', 'DELETE', 'HIDE', 'LOCK', 'RENAME', 'UP'):
        refused(native, 'EXEC_DEFAULT', False, action=action, uid=layer.uid, name="Changed")
    refused(dab, .2, (0, 1, 0))
    refused(bpy.ops.paint.native_record, action='DELETE', index=0)
    refused(bpy.ops.paint.native_tiles, tiles="1002")
    refused(paint_surface.fill_region, bpy.context, dict(face=0, point=[.5, .5, 0], uv=[.5, .5]))
    refused(stack.add, 'LAYER', name="Changed")
    refused(stack.remove, layer)
    for name, value in (('opacity', .2), ('hidden', True), ('name', "Changed"), ('value', (0, 0, 0, 0))):
        refused(setattr, layer, name, value)
    assert state(mat) == before
    same(pixels, canvases())
    # Selecting, exporting settings and copies are still possible. A copy can be edited.
    assert native(action='SELECT', uid=layer.uid) == {'FINISHED'}
    assert native(action='SNAPSHOT', name="Copy") == {'FINISHED'}
    assert not bpy.data.materials["Copy"].native_paint.locked and stack.locked
    # The other set is unaffected, and unlocking brings everything back.
    bpy.context.object.active_material_index = 1
    dab(.5, (0, 0, 1))
    bpy.context.object.active_material_index = 0
    stack.locked = False
    dab(.2, (0, 1, 0))
    layer.opacity = .5
    assert state(mat) != before
    print("PASS a locked texture set refuses every change", flush=True)


def brush():
    """One stroke crosses both materials. It skips the locked one, whichever is active."""
    for locked in (None, 0, 1):
        for active in (0, 1):
            obj = strip([(0, 0), (0, 0)], size=1, inset=0, empty=False)
            obj.data.materials.append(bpy.data.materials.new("Second"))
            obj.data.polygons[1].material_index = 1
            obj.select_set(True)
            obj.active_material_index = active
            assert bpy.ops.material.start_all(resolution=256) == {'FINISHED'}
            assert obj.mode == 'TEXTURE_PAINT' and obj.active_material_index == active
            assert not paint_sets.waiting(obj)
            stacks = [slot.material.native_paint for slot in obj.material_slots]
            if locked is not None:
                stacks[locked].locked = True
            with bpy.context.temp_override(**view()):
                bpy.ops.view3d.view_axis(type='TOP')
                bpy.ops.view3d.view_selected()
            ctx = editor(True)
            region, view3d = ctx['region'], ctx['area'].spaces.active.region_3d
            view3d.update()
            start, end = (location_3d_to_region_2d(region, view3d, (x, .5, 0)) for x in (.2, 2.8))
            events = samples(lambda x, y: (0, 0), 'line', 96)
            for i, event in enumerate(events):
                event['mouse'] = event['mouse_event'] = tuple(start.lerp(end, i/(len(events)-1)))
            with bpy.context.temp_override(**ctx):
                equip(ctx)
                paint(ctx, events)
            painted = [np.array(s.entries[s.active_uid].image.pixels[:])[3::4].any() for s in stacks]
            assert painted == [locked != 0, locked != 1], (locked, active, painted)
    print("PASS brush strokes skip locked texture sets", flush=True)


def reopen():
    obj = scene()
    obj.active_material.native_paint.locked = True
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "sets.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
    stacks = [slot.material.native_paint for slot in bpy.data.objects["Strip"].material_slots]
    assert [s.locked for s in stacks] == [True, False, False]
    refused(dab, .5, (1, 0, 0))
    print("PASS lock after saving and reopening", flush=True)


if __name__ == "__main__":
    names = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    for check in (status, lock, brush, reopen):
        if not names or check.__name__ in names:
            check()
