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

nodes = {n.get('paint_role'): n for n in mat.node_tree.nodes if n.get('paint_uid') == layer.uid}


def reject_edit():
    count = len(bpy.data.materials), len(bpy.data.images)
    try:
        native_import.convert_copy(mat)
    except ValueError as error:
        assert 'edited' in str(error), error
    else:
        raise AssertionError("Converted an edited signal")
    assert count == (len(bpy.data.materials), len(bpy.data.images))


for socket in (nodes['uv_color_2'].inputs[1], nodes['uv_roughness_strength'].inputs[2],
               nodes['uv_height_range'].inputs[3], nodes['metallic'].inputs[3]):
    old = socket.default_value
    socket.default_value = .174
    reject_edit()
    socket.default_value = old
low = nodes['uv_color_range'].inputs[6]
old = tuple(low.default_value)
low.default_value[2] = .9
reject_edit()
low.default_value = old
nodes['uv_color_3'].operation = 'COSINE'
reject_edit()
nodes['uv_color_3'].operation = 'SINE'
target = nodes['uv_height_strength'].inputs[0]
signal = target.links[0].from_socket
mat.node_tree.links.new(nodes['coverage'].outputs[0], target)
reject_edit()
mat.node_tree.links.new(signal, target)
assert not tuple(native_import.issues(mat))
print("PASS refused seven edited pattern operations, links and constants without allocations")

obj.active_material = copy
expected = {role: evaluate(role) for role in before}
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "patterns.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for role, value in expected.items():
        compare(role, value)
print("PASS native stripes, dots, weave, checker, linked channels, masks and adjustment parity")
