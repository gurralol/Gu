# SPDX-License-Identifier: GPL-2.0-or-later
"""Painted masks and frozen coverage remain independent, editable and ordered."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators.material_stack_v2 import add_effect
from bl_operators.paint_stack import new_canvas

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from backend_corpus import maps
from native_eval import evaluate
from native_incremental import check
import native_import

obj = bpy.context.object
mat = obj.active_material
mat.use_fake_user = True
stack = mat.paint_stack
stack.resolution = 128
assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
layer = stack.active
layer.fill = True
layer.color = (.4, .8, .15)
layer.lock_height = layer.lock_roughness = layer.lock_metallic = False
layer.height = -.45
layer.metallic = .82
rng = np.random.default_rng(42)


def source(name, floating):
    image = new_canvas(stack, name, floating=floating)
    image.pixels.foreach_set(rng.random(128 * 128 * 4, dtype=np.float32))
    image.update()
    image.pack()
    return image


paint = source("Paint", False)
frozen = source("Frozen", True)
frozen.alpha_mode = 'PREMUL'
base = add_effect(layer, "Paint", kind='PAINT', frozen=paint, mix=.48)
reference = add_effect(layer, "Frozen", kind='SOURCE', frozen=frozen, strength=.85, threshold=.45,
                       width=.18, mix=.73, noise=.39, scale=12.3, seed=103, operation='SUBTRACT', invert=True, edge_width=5)
layer.edit_effect = base.uid
expected = dict(maps(mat))
copy = native_import.convert_copy(mat)
obj.active_material = copy
native = copy.native_paint
target = native.entries[native.active_uid]
assert target.parent_uid == base.uid and target.image != paint
locked = next(t for t in native.entries if t.parent_uid == reference.uid)
assert locked.locked and locked.image != frozen
for role, data in expected.items():
    result = evaluate(role)
    np.testing.assert_array_equal(result, evaluate(role, 23))
    if data.shape[-1] == 2:
        result = result[..., (0, 3)]
    np.testing.assert_allclose(result, data, atol=1e-5, rtol=0, err_msg=role)
before = np.array(paint.pixels[:])
check()
target.image.pixels[3] = 0
target.image.update()
check()
np.testing.assert_array_equal(before, paint.pixels[:])
assert np.any(expected['color'] != evaluate('color'))
native.entries[reference.uid].hidden = True
check()
native.entries[reference.uid].hidden = False
check()
original = evaluate('color')
op = bpy.ops.paint.native_layer
assert op(action='PAINT_MASK', uid=layer.uid) == {'FINISHED'}
item = native.entries[native.active_uid]
assert item.image.packed_file and np.all(np.array(item.image.pixels[3::4]) == 1)
np.testing.assert_array_equal(evaluate('color'), original)
dab = dict(name="Mask", mouse=(.5, .5), mouse_event=(.5, .5), is_start=True,
           location=(0, 0, 0), x_tilt=0, y_tilt=0, time=0, size=15, pressure=1)
assert bpy.ops.paint.native_record(stroke=[dab], erase=True) == {'FINISHED'}
assert evaluate('color')[64, 64, 3] == 0
assert bpy.ops.paint.native_record(action='TOGGLE') == {'FINISHED'}
np.testing.assert_array_equal(evaluate('color'), original)
effect = item.parent_uid
assert op(action='REMOVE_EFFECT', uid=effect) == {'FINISHED'}
assert native.entries.get(effect) is None and native.active_uid == layer.uid
np.testing.assert_array_equal(evaluate('color'), original)
assert op(action='SELECT', uid=target.uid) == {'FINISHED'}
uid = native.active_uid
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "sources.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    assert bpy.context.object.active_material.native_paint.active_uid == uid
    np.testing.assert_array_equal(evaluate('color'), original)
print("PASS frozen and painted masks, source isolation, cache, create/remove and reload")
