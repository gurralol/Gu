# SPDX-License-Identifier: GPL-2.0-or-later
"""Stable controls for one graph definition and its local instances."""
import math
from struct import Struct
from uuid import uuid4

import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, StringProperty
from .material_nodes import OPERATIONS


_rna_float = Struct('f')


def single(value):
    return _rna_float.unpack(_rna_float.pack(value))[0]


def parameters(tree):
    return sorted((p for node in tree.nodes for p in getattr(node, 'controls', ())), key=lambda p: p.order)


def _node(control):
    return next(node for node in control.id_data.nodes if control in getattr(node, "controls", ())[:])


def number(spec, value):
    if spec.choices:
        return spec.choices.index(value)
    return float(value)


def checked(control, value):
    if control.kind == 'ENUM' and isinstance(value, str):
        value = control.choices.split('|').index(value)
    value = float(value)
    # Compare bounds at RNA precision but preserve the exact value in saved overrides.
    compare = single(value) if control.kind == 'FLOAT' else value
    if not math.isfinite(compare) or not control.minimum <= compare <= control.maximum:
        raise ValueError(f"{control.name} must be between {control.minimum:g} and {control.maximum:g}")
    if control.kind in {'INT', 'BOOL', 'ENUM'}:
        return int(round(value))
    return value


def decode(control, value):
    value = checked(control, value)
    if control.kind == 'ENUM':
        return control.choices.split('|')[value]
    if control.kind == 'BOOL':
        return bool(value)
    return value


class MaterialGraphPreset(bpy.types.PropertyGroup):
    values_json: StringProperty(default="{}")


class MaterialGraphControl(bpy.types.PropertyGroup):
    key: StringProperty()
    uid: StringProperty()
    order: IntProperty()
    kind: StringProperty()
    unit: StringProperty(name="Unit")
    choices: StringProperty()
    group: StringProperty(name="Group")
    description: StringProperty(name="Description")
    minimum: FloatProperty(name="Minimum")
    maximum: FloatProperty(name="Maximum")
    default: FloatProperty(name="Default")
    condition: StringProperty(name="Visible When")
    equals: FloatProperty(name="Equals")

    @property
    def value(self):
        node = _node(self)
        if hasattr(node, 'child'):
            return node.get(self.key, self.default)
        return number(OPERATIONS[node.op].params[self.key], getattr(node, "p_" + self.key))

    @value.setter
    def value(self, value):
        node = _node(self)
        if hasattr(node, 'child'):
            set_local(node, self.key, checked(self, value))
        else:
            setattr(node, "p_" + self.key, decode(self, value))


def expose(node, key, *, name=None, minimum=None, maximum=None, group="", description="", unit="",
           condition=None, equals=1., default=None):
    if hasattr(node, 'child'):
        child = next((p for p in parameters(node.child) if p.uid == key), None)
        if not child:
            raise ValueError("Select an exposed child parameter")
        lo, hi, kind, choices = child.minimum, child.maximum, child.kind, child.choices
        value = node.get(key, child.value)
        name = name or child.name
    else:
        spec = OPERATIONS[node.op].params[key]
        lo, hi = spec.minimum, spec.maximum
        kind = 'ENUM' if spec.choices else {bool: 'BOOL', int: 'INT', float: 'FLOAT'}[type(spec.default)]
        choices = "|".join(spec.choices)
        value = number(spec, getattr(node, "p_" + key))
        description, unit = description or spec.description, unit or spec.unit
    name = (name or key).strip()
    if not name or any(p.key == key for p in node.controls):
        raise ValueError("Name the control and expose it only once")
    low = lo if minimum is None else max(lo, minimum)
    high = hi if maximum is None else min(hi, maximum)
    default = value if default is None else default
    if kind == 'FLOAT':
        low, high, value, default = (single(x) for x in (low, high, value, default))
    if not low <= value <= high or not low <= default <= high:
        raise ValueError("Include the current value and default in the control range")
    order = max((p.order for p in parameters(node.id_data)), default=-1)+1
    item = node.controls.add()
    item.key, item.uid, item.name, item.order = key, uuid4().hex, name, order
    item.minimum, item.maximum, item.default = low, high, default
    item.unit, item.description, item.group = unit, description, group
    item.kind, item.choices = kind, choices
    item.condition, item.equals = getattr(condition, 'uid', condition) or "", equals
    return item


def visible(tree, control, overrides=None):
    if not control.condition:
        return True
    driver = next((p for p in parameters(tree) if p.uid == control.condition), None)
    return driver is not None and (overrides or {}).get(driver.uid, driver.value) == control.equals


def migrate(tree, overrides):
    """Match only by stable ID. Keep removed values in the caller's saved instance for rollback."""
    controls = {p.uid: p for p in parameters(tree)}
    valid = {uid: checked(controls[uid], value) for uid, value in overrides.items() if uid in controls}
    return valid, set(overrides) - valid.keys()


def set_overrides(tree, overrides):
    values, removed = migrate(tree, overrides)
    if removed:
        raise ValueError("Unresolved controls " + ", ".join(sorted(removed)))
    for p in parameters(tree):
        if p.uid in values:
            p.value = values[p.uid]


def set_local(node, uid, value):
    child = next((p for p in parameters(node.child) if p.uid == uid), None)
    if not child:
        raise ValueError("This parameter was removed from the child graph")
    node[uid] = float(checked(child, value))
    node.id_properties_ui(uid).update(min=child.minimum, max=child.maximum,
                                      description=child.description, default=child.default)


def node_settings(node, overrides):
    params = {name: getattr(node, 'p_' + name) for name in OPERATIONS[node.op].params}
    for control in node.controls:
        params[control.key] = decode(control, overrides.get(control.uid, control.value))
    return params


def local_settings(node, overrides):
    values = {p.uid: node[p.uid] for p in parameters(node.child) if p.uid in node}
    for p in node.controls:
        values[p.key] = checked(p, overrides.get(p.uid, p.value))
    return values


def copy_controls(node):
    # ID copies retain stable publication IDs. A pasted node in the same graph needs new ones.
    seen = {p.uid for other in node.id_data.nodes if other != node for p in getattr(other, 'controls', ())}
    for p in node.controls:
        if p.uid in seen:
            p.uid = uuid4().hex


class MATERIAL_OT_expose_input(bpy.types.Operator):
    """Make this setting editable on instances of this material"""
    bl_idname = "material.expose_input"
    bl_label = "Expose Parameter"
    bl_options = {'UNDO'}
    key: StringProperty(options={'HIDDEN'})
    name: StringProperty(name="Name")
    group: StringProperty(name="Group")
    minimum: FloatProperty(name="Minimum")
    maximum: FloatProperty(name="Maximum")
    unit: StringProperty(name="Unit")
    description: StringProperty(name="Description")
    conditional: BoolProperty(name="Conditional Visibility")
    driver: StringProperty(name="When")
    equals: FloatProperty(name="Equals", default=1.)

    def invoke(self, context, event):
        from .material_designer import active
        node = active(context).nodes.active
        spec = OPERATIONS[node.op].params[self.key]
        self.name = node.bl_label + " " + self.key
        self.minimum, self.maximum = spec.minimum, spec.maximum
        self.unit, self.description = spec.unit, spec.description
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        for name in ("name", "group", "minimum", "maximum", "unit", "description", "conditional"):
            self.layout.prop(self, name)
        if self.conditional:
            self.layout.prop(self, 'driver', text="Control Name")
            self.layout.prop(self, 'equals')

    def execute(self, context):
        from .material_designer import active
        tree = active(context)
        try:
            driver = None
            if self.conditional:
                matches = [p for p in parameters(tree) if p.name == self.driver]
                if len(matches) != 1:
                    raise ValueError("Choose one existing control by name")
                driver = matches[0]
            expose(tree.nodes.active, self.key, name=self.name, group=self.group,
                   minimum=self.minimum, maximum=self.maximum, unit=self.unit, description=self.description,
                   condition=driver, equals=self.equals)
        except (KeyError, ValueError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_control_action(bpy.types.Operator):
    """Remove a published control, restore its default or move it in the controls list"""
    bl_idname = "material.control_action"
    bl_label = "Edit Graph Control"
    bl_options = {'UNDO'}
    uid: StringProperty()
    action: StringProperty()

    def execute(self, context):
        from .material_designer import active
        tree = active(context)
        items = parameters(tree)
        for i, p in enumerate(items):
            if p.uid == self.uid:
                if self.action == 'REMOVE':
                    collection = _node(p).controls
                    collection.remove(collection[:].index(p))
                elif self.action == 'RESET':
                    p.value = p.default
                else:
                    j = i + (1 if self.action == 'DOWN' else -1)
                    if 0 <= j < len(items):
                        items[j].order, p.order = p.order, items[j].order
                return {'FINISHED'}
        return {'CANCELLED'}


class NODE_PT_material_controls(bpy.types.Panel):
    bl_label = "Parameters"
    bl_space_type = 'NODE_EDITOR'
    bl_region_type = 'UI'
    bl_category = "Designer"

    @classmethod
    def poll(cls, context):
        space = context.space_data
        return space.tree_type == 'MaterialDesignerTree' and space.edit_tree

    def draw(self, context):
        from .material_groups import draw_presets
        from .material_designer import active, _show_parameter
        layout = self.layout
        tree = active(context)
        node = tree.nodes.active
        if node and hasattr(node, 'op'):
            layout.label(text=node.label or node.name, icon='NODE')
            for key in OPERATIONS[node.op].params:
                if not _show_parameter(node, key):
                    continue
                row = layout.row(align=True)
                row.prop(node, 'p_' + key)
                if any(p.key == key for p in node.controls):
                    row.label(text="", icon='CHECKMARK')
                else:
                    row.operator("material.expose_input", text="", icon='ADD').key = key
        elif node and getattr(node, 'child', None):
            layout.label(text=node.child.name, icon='NODETREE')
            for control in parameters(node.child):
                if control.uid in node and visible(node.child, control, node):
                    row = layout.row(align=True)
                    row.prop(node, '["' + control.uid + '"]', text=control.name)
                    if not any(p.key == control.uid for p in node.controls):
                        op = row.operator("material.expose_group_parameter", text="", icon='ADD')
                        op.uid = control.uid
        else:
            layout.label(text="Select a node to expose settings", icon='INFO')
        draw_presets(layout, tree)
        previous = None
        for control in parameters(tree):
            if control.group != previous:
                layout.label(text=control.group or "Exposed", icon='OPTIONS')
                previous = control.group
            box = layout.box()
            row = box.row(align=True)
            row.prop(control, "name", text="")
            for key, icon in (('UP', 'TRIA_UP'), ('DOWN', 'TRIA_DOWN'), ('RESET', 'LOOP_BACK'), ('REMOVE', 'X')):
                op = row.operator("material.control_action", text="", icon=icon)
                op.uid, op.action = control.uid, key
            if visible(tree, control):
                owner = _node(control)
                if hasattr(owner, 'op'):
                    box.prop(owner, 'p_' + control.key, text=control.unit or 'Value')
                elif control.key in owner:
                    box.prop(owner, '["' + control.key + '"]', text=control.unit or 'Value')
            else:
                box.label(text="Hidden by condition", icon='HIDE_ON')


classes = (MaterialGraphControl, MaterialGraphPreset, MATERIAL_OT_expose_input, MATERIAL_OT_control_action,
           NODE_PT_material_controls)
