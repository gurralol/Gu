# SPDX-License-Identifier: GPL-2.0-or-later
"""Group extraction preserves shared inputs, public IDs, presets and output values across reload."""
import tempfile
from pathlib import Path
import bpy
import numpy as np
from bl_operators import material_designer as md, material_groups

t = md.new("Joint")
md.activate(bpy.context, t)
src = md.add(t, "NOISE", Scale=5)
a = md.add(t, "REMAP", ToMax=.6)
b = md.add(t, "MATH", Operation='MULTIPLY')
dst = md.add(t, "CLAMP")
p = md.expose(a, 'ToMax', name='Mortar', minimum=0., maximum=1.)
key = p.uid
md.link(t, src, 0, a, 0)
md.link(t, src, 0, b, 0)
md.link(t, a, 0, b, 1)
md.link(t, b, 0, dst, 0)
md.output(t, dst, 0, "roughness")
md.output(t, a, 0, "height")
saved = md.evaluate(t, 113, 69)
assert bpy.ops.material.designer_preset(name="Mortared", action='SAVE') == {'FINISHED'}
try:
    md.extract(t, [a, dst])
    raise AssertionError("Discontinuous selection creates a cycle")
except ValueError:
    pass
node = md.extract(t, [a, b], "Mix")
assert len(node.inputs) == 1 and len(node.outputs) == 2
assert md.parameters(t)[0].uid == key
after = md.evaluate(t, 113, 69)
for name in saved:
    np.testing.assert_array_equal(saved[name], after[name])
md.set_overrides(t, {key: .2})
assert np.max(np.abs(saved["height"] - md.evaluate(t, 113, 69)["height"])) > .05
assert bpy.ops.material.designer_preset(name="Mortared", action='APPLY') == {'FINISHED'}
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / 'nested.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    t = bpy.data.node_groups["Joint"]
    assert t.presets[0].name == "Mortared"
    after = md.evaluate(t, 113, 69)
    for name in saved:
        np.testing.assert_array_equal(saved[name], after[name])
    assert material_groups.contains(t, bpy.data.node_groups["Mix"])
    assert md.parameters(t)[0].uid == key
print("PASS material group roundtrip")
