# SPDX-License-Identifier: GPL-2.0-or-later
"""Reopen a nested graph with saved overrides and migrate a removed parameter."""
import bpy
import tempfile
from pathlib import Path
import numpy as np
from bl_operators import material_designer as md

tree = md.new("Wet Stone")
source = md.add(tree, "CONSTANT", Value=.4)
control = md.expose(source, 'Value', name='Wetness', minimum=0., maximum=1.)
key = control.uid
md.output(tree, source, 0, 'roughness')
parent = md.new("Paving")
node = md.group(parent, tree)
md.set_local(node, key, .26)
md.output(parent, node, 0, 'roughness')
control.name = "Finish"
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / "Paving.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    parent = bpy.data.node_groups["Paving"]
    node = next(n for n in parent.nodes if getattr(n, 'child', None))
    control, = md.parameters(node.child)
    assert control.name == 'Finish' and control.uid == key
    np.testing.assert_allclose(md.evaluate(parent, 5, 3)['roughness'], .26)
    next(n for n in node.child.nodes if hasattr(n, "op")).controls.remove(0)
    assert md.migrate(node.child, {key: node[key]})[1] == {key}
    np.testing.assert_allclose(md.evaluate(parent, 5, 3)['roughness'], .4)
print("PASS graph control reload")
