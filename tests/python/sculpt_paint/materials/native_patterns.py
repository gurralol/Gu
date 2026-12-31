# SPDX-License-Identifier: GPL-2.0-or-later
"""Native editable pattern links and adjustments match the legacy reference."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from backend_corpus import maps
from native_eval import compare, evaluate
import native_import

obj = bpy.context.object
mat = obj.active_material
mat.use_fake_user = True
mat.paint_stack.resolution = 64
assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
layer = mat.paint_stack.active
layer.fill = True
layer.color = (.4, .25, .6)
layer.low_color = (.1, .05, .01)
layer.exposure = .35
layer.saturation = .7
layer.roughness_offset = .14
layer.opacity = .76
layer.lock_roughness = False
layer.lock_height = False
layer.height = -.2
layer.low_height = .3
layer.roughness = .33
layer.low_roughness = .04
for kind in ('STRIPES', 'WEAVE', 'DOTS', 'CHECKER'):
    layer.color_settings.pattern = kind
    layer.color_settings.scale = 5.3
    layer.color_settings.strength = .62
    layer.color_settings.use_pattern_as_mask = False
    layer.roughness_settings.pattern_source = 'color'
    layer.roughness_settings.invert_pattern = True
    layer.roughness_settings.strength = .42
    layer.roughness_settings.use_pattern_as_mask = True
    layer.height_settings.pattern_source = 'roughness'
    layer.height_settings.use_pattern_as_mask = False
    layer.height_settings.strength = .8
    expected = dict(maps(mat))
    copy = native_import.convert_copy(mat)
    obj.active_material = copy
    for role, value in expected.items():
        compare(role, value)
    stack = copy.native_paint
    pattern = next(item for item in stack.entries if item.role == kind)
    before = {role: evaluate(role) for role in ('color', 'roughness', 'height')}
    pattern.value[0] = 2.4
    for role, previous in before.items():
        assert np.any(previous != evaluate(role)), role
    pattern.hidden = True
    for role in before:
        assert np.ptp(evaluate(role)[..., 0]) == 0
    pattern.hidden = False
    obj.active_material = mat

obj.active_material = copy
expected = {role: evaluate(role) for role in before}
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "patterns.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for role, value in expected.items():
        compare(role, value)
print("PASS native stripes, dots, weave, checker, linked channels, masks and adjustment parity")
