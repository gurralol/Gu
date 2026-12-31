# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare two graph containers with the same deterministic noise adapter."""
import tempfile
from pathlib import Path
import bpy
import numpy as np
from bl_operators.material_nodes import Context


class PrototypeTree(bpy.types.NodeTree):
    bl_label = "Height Prototype"
    bl_icon = "NODETREE"
    bl_idname = "PrototypeTree"


class PrototypeNoise(bpy.types.Node):
    bl_label = "Noise"
    seed: bpy.props.IntProperty(default=32)

    @classmethod
    def poll(cls, tree):
        return tree.bl_idname == "PrototypeTree"

    def init(self, context):
        self.outputs.new("NodeSocketFloat", "Value")


class PrototypeHeight(bpy.types.Node):
    bl_label = "Height"

    @classmethod
    def poll(cls, tree):
        return tree.bl_idname == "PrototypeTree"

    def init(self, context):
        self.inputs.new("NodeSocketFloat", "Height")


def check():
    ctx = Context(127, 65)
    a, b = [bpy.data.node_groups[key] for key in ("Dedicated", "Restricted")]
    source = a.nodes["Height"].inputs[0].links[0].from_node
    adapter = b.nodes["Height"].inputs[0].links[0].from_node
    assert a.asset_data and b.asset_data and a.use_fake_user and b.use_fake_user
    assert adapter.node_tree.interface.items_tree[0].name == "Value"
    assert adapter["op"] == "Noise"
    u, v = ctx.uv().transpose(2, 0, 1)

    def noise(seed):
        return np.sin(u * seed + v * 3) * .5 + .5
    np.testing.assert_array_equal(noise(source.seed), noise(adapter["seed"]))


for cls in (PrototypeTree, PrototypeNoise, PrototypeHeight):
    bpy.utils.register_class(cls)
a = bpy.data.node_groups.new("Dedicated", "PrototypeTree")
b = bpy.data.node_groups.new("Restricted", "CompositorNodeTree")
n = a.nodes.new("PrototypeNoise")
out = a.nodes.new("PrototypeHeight")
out.name = "Height"
a.links.new(n.outputs[0], out.inputs[0])
b.interface.new_socket(name="Height", in_out='OUTPUT', socket_type="NodeSocketFloat")
out = b.nodes.new("NodeGroupOutput")
out.name = "Height"
group = b.nodes.new("CompositorNodeGroup")
group.node_tree = bpy.data.node_groups.new("Noise Adapter", "CompositorNodeTree")
group.node_tree.interface.new_socket(name="Value", in_out='OUTPUT', socket_type="NodeSocketFloat")
group["op"], group["seed"] = "Noise", 32
b.links.new(group.outputs[0], out.inputs[0])
for graph in (a, b):
    graph.asset_mark()
    graph.use_fake_user = True
check()
bpy.ops.ed.undo_push(message="Original")
n.seed = group["seed"] = 42
bpy.ops.ed.undo_push(message="Changed")
bpy.ops.ed.undo()
check()
assert bpy.data.node_groups["Dedicated"].nodes["Height"].inputs[0].links[0].from_node.seed == 32
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / 'ownership.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    check()
print("PASS graph prototypes")
