# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Designer. Blender owns the graph, nodes, links and undo history."""
import re
import bpy
from bpy.props import (
    BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty,
)
from .material_graph import connection, outputs, validate, evaluate, snapshot, required_maps
from .material_nodes import OPERATIONS, COMPONENTS
from . import material_designer_space as workspace, material_templates
from . import material_groups
from .material_groups import extract
from . import material_graph_paint, material_parameters as controls
from .material_graph_paint import apply
from .material_parameters import expose, parameters, migrate, set_local, set_overrides
from . import material_sources, material_filters_nodes  # Register CPU operations.

TREE = 'MaterialDesignerTree'
OUTPUT = 'MaterialDesignerOutput'
SOCKETS = {
    'SCALAR': (.57, .57, .57),
    'HEIGHT': (.53, .32, .16),
    'MASK': (.91, .91, .91),
    'COLOR': (.91, .72, .19),
    'VECTOR': (.32, .39, .87),
    'NORMAL': (.48, .71, .98),
    'ID': (.92, .37, .32),
    'MATERIAL': (.30, .71, .36),
    'ANY': (.56, .63, .67),
}


def label(key):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key)


def node_id(key):
    return "MaterialOp" + key.title().replace("_", "")


def socket_id(kind):
    return "MaterialSocket" + kind.title()


def new(name="Material Graph"):
    tree = bpy.data.node_groups.new(name, TREE)
    tree.use_fake_user = True
    return tree


def active(context):
    space = context.space_data
    if space and space.type == 'NODE_EDITOR' and space.tree_type == TREE:
        return space.edit_tree or space.node_tree
    if context.screen:
        for area in context.screen.areas:
            if area.type == 'NODE_EDITOR' and area.ui_type == TREE:
                return area.spaces.active.edit_tree or area.spaces.active.node_tree
    return context.scene.material_designer


def activate(context, tree):
    if tree and tree.bl_idname != TREE:
        raise ValueError("Choose a Material Designer graph")
    context.scene.material_designer = tree
    if context.screen:
        for area in context.screen.areas:
            if area.type == 'NODE_EDITOR' and area.ui_type == TREE and (
                    area == context.area or not area.spaces.active.pin):
                area.spaces.active.node_tree = tree
                area.tag_redraw()


def set_param(node, key, value):
    if key in OPERATIONS[node.op].params:
        setattr(node, "p_" + key, value)
    elif key == 'image' and node.op == 'IMAGE':
        node.image = value
    else:
        socket = node.inputs[key]
        socket.default_value = value
        socket.has_default = True


def add(tree, key, *, x=0, y=0, **params):
    node = tree.nodes.new(node_id(key))
    node.location = (x, y)
    try:
        for name, value in params.items():
            set_param(node, name, value)
    except Exception:
        tree.nodes.remove(node)
        raise
    return node


def link(tree, src, output, dst, input):
    return tree.links.new(src.outputs[output], dst.inputs[input])


def output(tree, node, socket, name, *, x=None, y=None):
    dst = tree.nodes.new(OUTPUT)
    dst.channel = name.lower()
    dst.location = (node.location.x+245 if x is None else x, node.location.y if y is None else y)
    link(tree, node, socket, dst, 0)
    return dst


class MaterialDesignerTree(bpy.types.NodeTree):
    """Author reusable texture graphs for Material Paint"""
    bl_label = "Material Designer"
    bl_icon = 'NODETREE'
    pinned: BoolProperty(name="Pin 2D Output")
    inspect: StringProperty()
    preview_shape: EnumProperty(name="Preview Mesh", items=[
        (k, k.title() if k != 'SELECTED' else "Selected Mesh", "")
        for k in ('SPHERE', 'PLANE', 'CYLINDER', 'CUBE', 'SELECTED')])
    preview_size: EnumProperty(name="Preview", default='256',
                               items=[(s, s + " px", "") for s in ('128', '256', '512', '1024')])
    repeats: IntProperty(name="Preview Repeats", min=1, max=16, default=1,
                         description="Repeat the pattern on the preview mesh only")
    presets: CollectionProperty(type=controls.MaterialGraphPreset)
    seed: IntProperty(name="Seed", min=0, description="Seed offset inherited by nested graphs")
    size: FloatProperty(name="Tile Width", subtype='DISTANCE', min=.00001, default=1.)
    wrap: BoolProperty(name="Repeat Edges", default=True)
    sizing: EnumProperty(name="Resolution", items=[
        ('RELATIVE', "Relative to Parent", "Scale the requested dimensions"),
        ('ABSOLUTE', "Absolute", "Generate at a fixed size and resample to the parent")])
    scale: IntProperty(name="Resolution Steps", default=0, min=-8, max=4,
                       description="Each positive step doubles both dimensions")
    width_px: IntProperty(name="Width", min=1, max=8192, default=512)
    height_px: IntProperty(name="Height", min=1, max=8192, default=512)
    budget_mib: IntProperty(name="Working Memory (MiB)", default=512, min=8, max=32768)


def _socket_class(kind, rgb):
    def draw(self, context, layout, node, text):
        if not self.is_output and self.name == "B":
            op = getattr(node, "op", "")
            if ((op == 'MATH' and node.p_Operation in material_sources._UNARY) or
                    (op == 'VECTOR_MATH' and node.p_Operation in {'NORMALIZE', 'LENGTH'})):
                layout.active = False
        if not self.is_output and self.is_linked:
            try:
                connection(self)
            except ValueError:
                layout.alert = True
                layout.label(text=f"{text} needs {kind.title()}", icon='ERROR')
                return
        if self.is_output or self.is_linked or not self.has_default:
            layout.label(text=text)
        else:
            layout.prop(self, "default_value", text=text)

    props = {'has_default': BoolProperty()}
    count = COMPONENTS.get(kind, 0)
    if count == 1:
        props["default_value"] = FloatProperty(name="Value")
    elif count:
        props["default_value"] = FloatVectorProperty(name="Value", size=count,
                                                     subtype='COLOR' if kind == 'COLOR' else 'NONE')
    return type(socket_id(kind), (bpy.types.NodeSocket,), {
        '__module__': __name__, 'bl_label': kind.title(), 'kind': kind,
        'draw': draw, 'draw_color_simple': classmethod(lambda cls: (*rgb, 1.)), '__annotations__': props,
    })


class _Node:
    def copy(self, node):
        if hasattr(self, "controls"):
            controls.copy_controls(self)

    @classmethod
    def poll(cls, tree):
        return tree.bl_idname == TREE


class MaterialDesignerOutput(_Node, bpy.types.Node):
    """Name an output channel for 2D inspection, painting or publishing"""
    bl_label = "Material Output"
    bl_width_default = 165
    channel: StringProperty(name="Channel", default="color")

    def init(self, context):
        self.inputs.new(socket_id("ANY"), "Result")

    def draw_buttons(self, context, layout):
        layout.prop(self, "channel", text="")


class MaterialDesignerGroup(_Node, bpy.types.Node):
    """Use the outputs of a nested material graph"""
    bl_label = "Material Group"
    controls: CollectionProperty(type=controls.MaterialGraphControl)
    child: PointerProperty(type=bpy.types.NodeTree, poll=lambda self, tree: tree.bl_idname == TREE)

    def draw_buttons(self, context, layout):
        if not self.child:
            layout.label(text="Missing graph", icon='ERROR')
            return
        layout.operator("material.graph_group", text=self.child.name, icon='NODETREE').node = self.name
        for p in parameters(self.child):
            if p.uid in self and controls.visible(self.child, p, self):
                layout.prop(self, '["' + p.uid + '"]', text=p.name)


def group(tree, child, *, x=0, y=0):
    fields = outputs(child)
    node = tree.nodes.new("MaterialDesignerGroup")
    node.location = (x, y)
    node.child = child
    for port in child.nodes:
        if port.bl_idname == "MaterialDesignerInput":
            node.inputs.new(socket_id(port.outputs[0].kind), port.port)
    for p in parameters(child):
        set_local(node, p.uid, p.value)
    for name, kind in fields.items():
        node.outputs.new(socket_id(kind), name)
    return node


def _property(key, spec):
    args = dict(name=label(key), description=spec.description, default=spec.default)
    if spec.choices:
        return EnumProperty(**args, items=[(k, k.replace("_", " ").title(), "") for k in spec.choices])
    if isinstance(spec.default, bool):
        return BoolProperty(**args)
    if isinstance(spec.default, int):
        return IntProperty(**args, min=int(spec.minimum), max=int(spec.maximum))
    if isinstance(spec.default, str):
        return StringProperty(**args)
    return FloatProperty(**args, min=spec.minimum, max=spec.maximum)


def _show_parameter(node, key):
    """Retain settings when switching modes and show controls for the active mode."""
    if node.op == 'SHAPE':
        if key == 'Radius':
            return node.p_Shape == 'RECTANGLE'
        if key == 'Sides':
            return node.p_Shape in {'POLYGON', 'STAR'}
        if key == 'Inner':
            return node.p_Shape == 'STAR'
    if node.op == 'COMPARE' and key == 'Tolerance':
        return node.p_Operation in {'EQUAL', 'NOT_EQUAL'}
    return True


class _Operation(_Node):
    def init(self, context):
        spec = OPERATIONS[self.op]
        for key, (kind, default) in spec.inputs.items():
            s = self.inputs.new(socket_id(kind), key)
            if default is not None:
                s.default_value = default
                s.has_default = True
        for key, kind in spec.outputs.items():
            self.outputs.new(socket_id(kind), key)

    def draw_buttons(self, context, layout):
        if self.op == 'IMAGE':
            layout.template_ID(self, 'image', open="image.open")
        for key, spec in OPERATIONS[self.op].params.items():
            if not _show_parameter(self, key):
                continue
            if spec.choices and key in {'Mode', 'Operation'}:
                # Match Blender's Math nodes with a full-width operation selector.
                layout.prop(self, "p_" + key, text="")
            elif spec.choices and len(label(key)) > 6:
                layout.label(text=label(key))
                layout.prop(self, "p_" + key, text="")
            else:
                layout.prop(self, "p_" + key)


def _node_class(spec):
    props = {"p_" + k: _property(k, v) for k, v in spec.params.items()}
    props['controls'] = CollectionProperty(type=controls.MaterialGraphControl)
    if spec.key == 'IMAGE':
        props["image"] = PointerProperty(type=bpy.types.Image)
    return type(node_id(spec.key), (_Operation, bpy.types.Node), {
        '__module__': __name__, 'bl_label': spec.label, 'op': spec.key,
        'bl_description': spec.description, 'bl_width_default': 185, '__annotations__': props,
    })


def _category_menu(index, category):
    def draw(self, context):
        from bl_ui.node_add_menu import AddNodeMenu
        self.layout.operator_context = 'INVOKE_REGION_WIN'
        for op in OPERATIONS.values():
            if op.category == category:
                AddNodeMenu.node_operator(self.layout, node_id(op.key))
    return type("NODE_MT_material_ops_" + str(index), (bpy.types.Menu,), {
        '__module__': __name__, 'bl_label': category, 'draw': draw,
    })


_menus = tuple(_category_menu(i, key) for i, key in enumerate(dict.fromkeys(o.category for o in OPERATIONS.values())))


def draw_add(menu):
    for category in _menus:
        menu.layout.menu(category.__name__)
    menu.layout.separator()
    menu.layout.menu("NODE_MT_material_group")
    menu.node_operator(menu.layout, OUTPUT)
    menu.node_operator(menu.layout, 'NodeFrame')
    menu.node_operator(menu.layout, 'NodeReroute')


class MATERIAL_OT_designer_new(bpy.types.Operator):
    """Create an independent material graph"""
    bl_idname = "material.designer_new"
    bl_label = "New Material Graph"
    bl_options = {'UNDO'}

    def execute(self, context):
        activate(context, new())
        return {'FINISHED'}


def register(enable):
    workspace.listen(enable)
    if enable:
        bpy.types.Scene.material_designer = PointerProperty(
            type=bpy.types.NodeTree, poll=lambda self, tree: tree.bl_idname == TREE)
    else:
        del bpy.types.Scene.material_designer


classes = (
    *material_groups.classes, *workspace.classes, *material_templates.classes, *controls.classes, *material_graph_paint.classes,
    MaterialDesignerTree,
    *(_socket_class(k, rgb) for k, rgb in SOCKETS.items()),
    MaterialDesignerOutput, MaterialDesignerGroup,
    *(_node_class(op) for op in OPERATIONS.values()),
    *_menus,
    MATERIAL_OT_designer_new,
)
