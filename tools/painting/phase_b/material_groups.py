# SPDX-License-Identifier: GPL-2.0-or-later
"""Reusable graph fragments and named presets."""
import json
import bpy
from bpy.props import StringProperty
from . import material_parameters as controls


class MaterialDesignerInput(bpy.types.Node):
    """External input supplied by the containing graph"""
    bl_label = "Group Input"
    port: StringProperty()

    @classmethod
    def poll(cls, tree):
        return tree.bl_idname == "MaterialDesignerTree"

    def draw_label(self):
        return self.port or "Group Input"


def _copy_controls(src, dst):
    for p in src.controls:
        item = dst.controls.add()
        item.name = p.name
        for key in controls.MaterialGraphControl.__annotations__:
            setattr(item, key, getattr(p, key))


def contains(child, parent, visited=None):
    if visited is None:
        visited = set()
    if child == parent:
        return True
    if child in visited:
        return False
    visited.add(child)
    return any(contains(n.child, parent, visited) for n in child.nodes if getattr(n, 'child', None))


def extract(tree, selection, name="Material Group"):
    """Build the child first and validate its boundary before modifying parent links."""
    from . import material_designer as md
    picked = list(dict.fromkeys(selection))
    if not picked or any(n.id_data != tree or not hasattr(n, 'op') for n in picked):
        raise ValueError("Select operation nodes only, leaving output nodes outside the group")
    members = set(picked)
    outgoing = {}
    incoming = {}
    for link in tree.links:
        if link.from_node in members and link.to_node not in members:
            outgoing.setdefault(link.from_socket, []).append(link.to_socket)
        elif link.from_node not in members and link.to_node in members:
            incoming.setdefault(link.from_socket, []).append(link.to_socket)
    if not outgoing:
        raise ValueError("Connect the selection to an output or another node first")
    # Collapsing disjoint pieces of a chain would create a group that feeds itself.
    pending = [s.node for sockets in outgoing.values() for s in sockets]
    seen = set()
    while pending:
        node = pending.pop()
        if node in members:
            raise ValueError("Include the intervening nodes in your selection")
        if node not in seen:
            seen.add(node)
            pending.extend(link.to_node for port in node.outputs for link in port.links)
    left = min(n.location_absolute.x for n in picked)
    right = max(n.location_absolute.x for n in picked)
    top = max(n.location_absolute.y for n in picked)
    child = md.new(name)
    group = None
    try:
        clones = {}
        for src in picked:
            node = clones[src] = md.add(child, src.op, x=src.location_absolute.x-left,
                                       y=src.location_absolute.y-top)
            node.label, node.width = src.label, src.width
            for key in md.OPERATIONS[src.op].params:
                md.set_param(node, key, getattr(src, 'p_' + key))
            if src.op == 'IMAGE':
                node.image = src.image
            for old, new in zip(src.inputs, node.inputs):
                if old.has_default:
                    new.default_value = old.default_value
                    new.has_default = True
            _copy_controls(src, node)
        for link in tree.links:
            if link.from_node in members and link.to_node in members:
                md.link(child, clones[link.from_node], link.from_socket.name,
                        clones[link.to_node], link.to_socket.name)
        for i, (src, targets) in enumerate(incoming.items()):
            port = child.nodes.new('MaterialDesignerInput')
            port.location = (-225, -125*i)
            source = md.connection(targets[0])
            if not source:
                raise ValueError("Connect the incoming reroute first")
            port.port = f"{source.name} {i+1}"
            port.outputs.new(md.socket_id(source.kind), source.name)
            for dst in targets:
                md.link(child, port, 0, clones[dst.node], dst.name)
        for i, src in enumerate(outgoing):
            md.output(child, clones[src.node], src.name, f"{src.name.lower()} {i+1}", x=right-left+255, y=-180*i)
        md.validate(child)
        group = md.group(tree, child, x=left, y=top)
        for p in controls.parameters(child):
            # A control can move through a group without losing its public ID or saved presets.
            item = controls.expose(group, p.uid, group=p.group, unit=p.unit, description=p.description,
                                   default=p.default, condition=p.condition, equals=p.equals)
            item.uid, item.order = p.uid, p.order
        for index, src in enumerate(incoming):
            tree.links.new(src, group.inputs[index])
        for index, targets in enumerate(outgoing.values()):
            for dst in targets:
                tree.links.new(group.outputs[index], dst)
    except Exception:
        if group:
            tree.nodes.remove(group)
            for src, targets in outgoing.items():
                for dst in targets:
                    if not dst.is_linked:
                        tree.links.new(src, dst)
        bpy.data.node_groups.remove(child)
        raise
    for node in picked:
        tree.nodes.remove(node)
    for node in tree.nodes:
        node.select = node == group
    tree.nodes.active = group
    return group


class MATERIAL_OT_expose_group_parameter(bpy.types.Operator):
    """Expose this local value to instances of the parent graph"""
    bl_idname = "material.expose_group_parameter"
    bl_label = "Expose Group Parameter"
    bl_options = {'UNDO'}
    uid: StringProperty()

    def execute(self, context):
        from .material_designer import active
        node = active(context).nodes.active
        if not node or not getattr(node, 'child', None):
            return {'CANCELLED'}
        try:
            controls.expose(node, self.uid)
        except ValueError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_graph_extract(bpy.types.Operator):
    """Move selected operations into an editable, reusable graph"""
    bl_idname = "material.graph_extract"
    bl_label = "Make Material Group"
    bl_options = {'UNDO'}
    name: StringProperty(name="Name", default="Material Group")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        tree = context.space_data.edit_tree
        try:
            extract(tree, [n for n in tree.nodes if n.select], self.name)
        except (ValueError, KeyError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_graph_group(bpy.types.Operator):
    """Insert a reusable group at the cursor or enter its definition"""
    bl_idname = "material.graph_group"
    bl_label = "Material Group"
    bl_options = {'UNDO'}
    graph: StringProperty()
    node: StringProperty()

    def execute(self, context):
        from . import material_designer as md
        space = context.space_data
        tree = space.edit_tree
        if self.node:
            node = tree.nodes.get(self.node)
            if not node or not node.child or contains(node.child, tree):
                return {'CANCELLED'}
            space.path.append(node.child, node=node)
            return {'FINISHED'}
        child = bpy.data.node_groups.get(self.graph)
        if not child or child.bl_idname != md.TREE or contains(child, tree):
            self.report({'WARNING'}, "Choose a group outside this graph's parent chain")
            return {'CANCELLED'}
        try:
            x, y = space.cursor_location
            node = md.group(tree, child, x=x, y=y)
            for item in tree.nodes:
                item.select = item == node
            tree.nodes.active = node
        except ValueError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class NODE_MT_material_group(bpy.types.Menu):
    bl_label = "Material Group"

    def draw(self, context):
        from . import material_designer as md
        tree = context.space_data.edit_tree
        self.layout.operator('material.graph_extract', icon='NODETREE')
        for child in bpy.data.node_groups:
            if child.bl_idname == md.TREE and not contains(child, tree):
                self.layout.operator('material.graph_group', text=child.name, icon='ADD').graph = child.name


def add_preset(tree, name):
    name = name.strip()
    values = {p.uid: p.value for p in controls.parameters(tree)}
    if not name or tree.presets.get(name) or not values:
        raise ValueError("Expose controls and choose an unused preset name")
    values, _ = controls.migrate(tree, values)
    preset = tree.presets.add()
    preset.name = name
    preset.values_json = json.dumps(values, allow_nan=False)
    return preset


class MATERIAL_OT_designer_preset(bpy.types.Operator):
    """Save current exposed values, apply a preset or remove it"""
    bl_idname = "material.designer_preset"
    bl_label = "Material Preset"
    bl_options = {'UNDO'}
    name: StringProperty(name="Name")
    action: StringProperty(options={'HIDDEN'})

    def invoke(self, context, event):
        if self.action == 'SAVE':
            return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)

    def execute(self, context):
        from .material_designer import active
        tree = active(context)
        try:
            if self.action == 'SAVE':
                add_preset(tree, self.name)
            elif self.action == 'REMOVE':
                if self.name not in tree.presets:
                    return {'CANCELLED'}
                tree.presets.remove(tree.presets.find(self.name))
            else:
                preset = tree.presets[self.name]
                values, removed = controls.migrate(tree, json.loads(preset.values_json))
                controls.set_overrides(tree, values)
                if removed:
                    self.report({'WARNING'}, f"{len(removed)} controls no longer exist")
        except (KeyError, ValueError, TypeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_presets(layout, tree):
    if not tree.presets and not controls.parameters(tree):
        return
    row = layout.row()
    row.label(text="Presets")
    row.operator("material.designer_preset", text="Save", icon='ADD').action = 'SAVE'
    for preset in tree.presets:
        row = layout.row(align=True)
        op = row.operator("material.designer_preset", text=preset.name, icon='PRESET')
        op.name, op.action = preset.name, 'APPLY'
        op = row.operator("material.designer_preset", text="", icon='X')
        op.name, op.action = preset.name, 'REMOVE'


classes = (MaterialDesignerInput, MATERIAL_OT_expose_group_parameter, MATERIAL_OT_graph_extract, MATERIAL_OT_graph_group, NODE_MT_material_group,
           MATERIAL_OT_designer_preset)
