# SPDX-License-Identifier: GPL-2.0-or-later
"""Check a clean install has no node-stack runtime or legacy registration."""
from importlib.util import find_spec
import bpy

assert not hasattr(bpy.types.Material, 'paint_stack')
for module in ('paint_stack', 'material_eval', 'material_stack_v2', 'material_eval_masks',
               'material_legacy_import', 'material_runtime', 'material_channel_paint'):
    assert find_spec('bl_operators.' + module) is None, module
for operator in ('paint_stack_setup', 'paint_layer_add', 'paint_stack_select', 'paint_convert_copy',
                 'paint_stack_merge', 'paint_sculpt_transfer', 'pattern_layer', 'pattern_bake'):
    assert operator not in dir(bpy.ops.material), operator
assert 'pattern_field' not in dir(bpy.ops.paint)
assert 'native_start' in dir(bpy.ops.material)
assert 'native_layer' in dir(bpy.ops.paint)
mat = bpy.context.object.active_material
tree = mat.node_tree
artist = tree.nodes.new('ShaderNodeRGB')
socket = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs['Base Color']
tree.links.new(artist.outputs[0], socket)
nodes = set(tree.nodes)
assert bpy.ops.material.native_start(resolution=64) == {'FINISHED'}
for action in ('PAINT', 'FILL', 'GROUP'):
    assert bpy.ops.paint.native_layer(action=action) == {'FINISHED'}
assert set(tree.nodes) == nodes and socket.links[0].from_node == artist
assert mat.native_paint.is_valid
print('PASS native-only runtime and custom links')
