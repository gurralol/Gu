# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the artist-facing first canvas command and batch setup without developer preferences."""
from types import SimpleNamespace
import bpy
from bl_operators.material_workspace import current_target
from bl_ui.properties_material import MATERIAL_PT_paint_stack


class Layout:
    def __init__(self):
        self.commands = {}

    def operator(self, name, **kwargs):
        self.commands[name] = op = SimpleNamespace()
        return op

    def split(self, **kwargs):
        return self

    def prop(self, *args, **kwargs):
        pass


ctx = bpy.context
ctx.preferences.view.show_developer_ui = False
obj = ctx.object
mat = obj.active_material
mat.paint_stack.resolution = 64
for clear in (False, True):
    if clear:
        mat.node_tree.nodes.clear()
    layout = Layout()
    MATERIAL_PT_paint_stack.draw(SimpleNamespace(layout=layout), SimpleNamespace(material=mat, object=obj, scene=ctx.scene))
    assert 'material.paint_stack_setup' not in layout.commands
    command = layout.commands['material.native_start']
    assert command.resolution == 64
assert bpy.ops.material.native_start(**vars(command)) == {'FINISHED'}
assert not mat.node_tree.nodes
assert obj.mode == 'TEXTURE_PAINT'
bpy.ops.paint.texture_paint_toggle()
native = mat.native_paint
target = native.entries[native.active_uid]
assert current_target(ctx)[:2] == (mat, target.image)
assert target.image and not mat.paint_stack.version
for size in (32, 128):
    other = bpy.data.materials.new(str(size))
    other.paint_stack.resolution = size
    obj.data.materials.append(other)
ctx.view_layer.update()
assert bpy.ops.material.set_batch(action='SETUP') == {'FINISHED'}
assert [m.native_paint.resolution for m in obj.data.materials] == [64, 32, 128]
assert all(m.native_paint.is_valid and not m.paint_stack.version for m in obj.data.materials)
assert obj.active_material == mat and native.active_uid == target.uid
print('PASS native default setup, active canvas and checked sets')
