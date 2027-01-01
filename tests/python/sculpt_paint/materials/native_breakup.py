# SPDX-License-Identifier: GPL-2.0-or-later
"""Arbitrary seeded mask breakup against the legacy NumPy stream."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators.material_eval_masks import _breakup

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_incremental import check

mat = bpy.context.object.active_material
mat.node_tree.nodes.clear()
stack = mat.native_paint
size = 129
stack.initialize(resolution=size)
op = bpy.ops.paint.native_layer
assert op(action='FILL') == {'FINISHED'}
bottom = stack.entries[stack.active_uid]
bottom.opacity = .5
assert op(action='FILL') == {'FINISHED'}
top = stack.entries[stack.active_uid]
assert op(action='ANCHOR', uid=top.uid, channel='coverage', source_uid=bottom.uid) == {'FINISHED'}
anchor = next(e for e in stack.entries if e.kind == 'REFERENCE')
anchor.value = (.5, 1, 0, 1)
assert op(action='BREAKUP', uid=anchor.uid) == {'FINISHED'}
settings = next(e for e in stack.entries if e.role == 'BREAKUP')
for owner in (anchor, bottom):
    try:
        op(action='BREAKUP', uid=owner.uid)
    except RuntimeError as err:
        assert ('Duplicate mask breakup' if owner == anchor else 'Select an effect') in str(err)
    else:
        raise AssertionError("Invalid noise attachment accepted")
assert stack.active_uid == top.uid
for seed, scale in ((0, .01), (7, 8), (42, 65.33), (1234567, 123.25), (16777215, 4096)):
    settings.value = (scale, seed, 0, 0)
    settings.opacity = .9
    for tile in (1001, 1012, 1099):
        noise = _breakup(size, tile, settings.value[0], seed)
        t = np.clip(.5 + settings.opacity * noise, 0, 1)
        expected = .5 + .5 * t*t*(3 - 2*t)
        actual = evaluate('color', 17, tile=tile)
        np.testing.assert_allclose(actual[..., 3], expected, atol=1e-6, rtol=0)
    check()
settings.hidden = True
quiet = evaluate('color')
np.testing.assert_allclose(quiet[..., 3], .75, atol=1e-6)
settings.hidden = False
settings.value[1] = -1
try:
    evaluate('color')
except RuntimeError as err:
    assert 'seed' in str(err)
else:
    raise AssertionError("Invalid seed accepted")
settings.value[1] = 123
before = evaluate('color')
uid = anchor.uid
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "noise.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), before)
    assert op(action='REMOVE_EFFECT', uid=uid) == {'FINISHED'}
    stack = bpy.context.object.active_material.native_paint
    assert stack.is_valid and not any(e.role == 'BREAKUP' for e in stack.entries)
print("PASS native seeded breakup on 15 seed/tile combinations, bounds, cache and reload")
