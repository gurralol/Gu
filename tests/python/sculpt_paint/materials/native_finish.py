# SPDX-License-Identifier: GPL-2.0-or-later
"""Finish two materials using the same commands as the native painting panel."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_export import export, verify
from native_publish import render, verify as verify_live
from bl_operators.material_workspace import current_target

ctx = bpy.context
obj = ctx.object
first = obj.active_material
second = bpy.data.materials.new("Trim")
obj.data.materials.append(second)
obj.data.polygons[0].material_index = 1
assert bpy.ops.material.native_start(resolution=64) == {'FINISHED'}
stack = first.native_paint
color = stack.active_uid
layer = stack.entries[stack.entries[color].parent_uid].parent_uid
for key in ('roughness', 'metallic', 'height'):
    assert bpy.ops.material.native_canvas(uid=layer, channel=key) == {'FINISHED'}
    assert stack.entries[stack.entries[stack.active_uid].parent_uid].role == key
assert bpy.ops.paint.native_layer(action='FILL', name="Undercoat", color=(.6, .2, .1, 1)) == {'FINISHED'}
assert bpy.ops.paint.native_layer(action='FILTER', uid=stack.active_uid, effect='LEVELS') == {'FINISHED'}
assert bpy.ops.material.apply_steel() == {'FINISHED'}
assert any(e.role == 'STEEL' for e in stack.entries)
assert bpy.ops.paint.native_layer(action='SELECT', uid=color) == {'FINISHED'}
obj.active_material_index = 1
assert bpy.ops.material.native_start(resolution=32) == {'FINISHED'}
assert current_target(ctx)[0] == second
obj.active_material_index = 0
assert current_target(ctx)[:2] == (first, stack.entries[color].image)
verify_live(height=True)
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    export(path / 'textures')
    verify(path / 'textures')
    assert np.isfinite(render(path, 'CYCLES', 'material')).all()
print("PASS two materials, four channels, fill, filter, steel, live outputs, render and EXR readback")
