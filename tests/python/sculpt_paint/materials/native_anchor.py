# SPDX-License-Identifier: GPL-2.0-or-later
"""Cross-block anchor masks must agree with the independent CPU reference."""
from pathlib import Path
import sys
import bpy
import numpy as np
from bl_operators import material_stack_v2 as v2

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from backend_corpus import maps
from native_eval import evaluate
import native_import

obj = bpy.context.object
mat = obj.active_material
mat.use_fake_user = True
stack = mat.paint_stack
stack.resolution = 512
assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
bottom = stack.active
data = np.zeros((512, 512, 4), dtype=np.float32)
data[255:265, 253:257, 3] = 1
data[:7, :4, 3] = .7
bottom.coverage.pixels.foreach_set(data.ravel())
bottom.coverage.update()
bottom.coverage.pack()
bottom.opacity = .85
assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
top = stack.active
top.fill = True
top.color = (1, 0, 0)
anchor = v2.add_effect(top, 'Edge', anchor_uid=bottom.uid)
for width, radius, inverse in ((0, 0, False), (.35, 3, False), (.5, 2, True)):
    anchor.width = width
    anchor.edge_width = radius
    anchor.invert = inverse
    anchor.strength = .62
    expected = dict(maps(mat))
    copy = native_import.convert_copy(mat)
    obj.active_material = copy
    native = copy.native_paint
    for role, value in expected.items():
        full = evaluate(role)
        np.testing.assert_array_equal(evaluate(role, 127), full)
        if value.shape[-1] == 2:
            full = full[..., (0, 3)]
        np.testing.assert_allclose(full, value, atol=1e-5, rtol=0)
    before = [e.uid for e in native.entries]
    try:
        bpy.ops.paint.native_layer(action='DOWN', uid=top.uid)
    except RuntimeError as error:
        assert 'lower layer' in str(error) or 'earlier source' in str(error)
    else:
        raise AssertionError("Moved an anchor before its source")
    assert before == [e.uid for e in native.entries]
    native.entries[anchor.uid].hidden = True
    assert np.all(evaluate('color')[..., 0] == 1)
    obj.active_material = mat
print("PASS coverage anchor edges, inversion, hard thresholds, disable and reorder protection")
