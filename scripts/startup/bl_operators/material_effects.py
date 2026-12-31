# SPDX-License-Identifier: GPL-2.0-or-later
"""Effects are stored bottom first. Each mask source has a blend and opacity."""
import bpy
import numpy as np
from bpy.props import EnumProperty, StringProperty

from . import material_stack_v2 as v2


KINDS = [
    ('PAINT', "Paint", "Paint a separate mask image using Draw and Erase Alpha"),
]


def masks(inputs, layer):
    from . import material_generators
    result = None
    for effect in layer.effects:
        if not effect.enabled or effect.target != 'MASK' or not effect.mix:
            continue
        if effect.version != 1:
            raise ValueError(f"{effect.name}: unsupported effect version")
        if effect.kind == 'GENERATOR':
            value = material_generators.evaluate(inputs, effect)
        elif effect.kind == 'PAINT':
            if not effect.frozen:
                raise ValueError(f"{effect.name}: restore the paint image")
            value = inputs.image(effect.frozen)[..., 0]
        elif effect.kind == 'SOURCE':
            value = inputs.signal(layer, effect)
        else:
            raise ValueError(f"Unknown mask effect {effect.kind}")
        if result is None:
            result = 1 - effect.mix + effect.mix * value
        else:
            if effect.operation == 'MULTIPLY':
                value = result * value
            elif effect.operation == 'ADD':
                value = np.minimum(result + value, 1)
            elif effect.operation == 'SUBTRACT':
                value = np.maximum(result - value, 0)
            elif effect.operation == 'MAX':
                value = np.maximum(result, value)
            result = result + effect.mix * (value - result)
    return result


def sync_paint(layer, nodes):
    """Keep paint images in Blender's texture slot list without mixing raw strokes twice."""
    from .paint_stack import layer_node
    tree = layer.id_data.node_tree
    weight = nodes.get("effect_weight")
    ordered = [e for e in layer.effects if e.kind == 'PAINT']
    for role, node in nodes.items():
        if role and role.startswith(("stroke_image_", "stroke_slot_")):
            if int(role.rsplit('_', 1)[1]) >= len(ordered):
                tree.nodes.remove(node)
    if not weight:
        return
    signal = nodes["effect_texture"].outputs["Alpha"]
    for i, effect in enumerate(ordered):
        x, y = weight.location
        image = nodes.get(f"stroke_image_{i}") or layer_node(
            tree, layer, "ShaderNodeTexImage", f"stroke_image_{i}", (x-680, y+800+i*420))
        slot = nodes.get(f"stroke_slot_{i}") or layer_node(
            tree, layer, "ShaderNodeMath", f"stroke_slot_{i}", (x-350, y+800+i*420))
        image.image = effect.frozen
        image.label = effect.name
        slot.operation = 'MULTIPLY_ADD'
        slot.inputs[1].default_value = 0
        if not slot.inputs[0].is_linked:
            tree.links.new(image.outputs['Alpha'], slot.inputs[0])
            tree.links.new(signal, slot.inputs[2])
        signal = slot.outputs[0]
    if not weight.inputs[1].is_linked or weight.inputs[1].links[0].from_socket != signal:
        tree.links.new(signal, weight.inputs[1])


def copy_settings(src, dst):
    for key in src.keys():
        if key not in {"uid", "name"}:
            dst[key] = src[key]
    if src.kind == 'PAINT' and src.frozen:
        from .paint_stack import new_canvas, copy_pixels
        stack = dst.id_data.paint_stack
        dst.frozen = new_canvas(stack, src.frozen.name)
        copy_pixels(stack, src.frozen, dst.frozen)
        dst.frozen.pack()


def finish(context, layer):
    from . import paint_stack as paint, material_recipe, material_anchors
    material_recipe.sync_effects(layer)
    material_anchors.queue(layer.id_data)
    context.view_layer.update()
    paint.select_canvas(layer.id_data)


def editable(context):
    from .paint_stack import MATERIAL_OT_paint_layer_edit
    if not MATERIAL_OT_paint_layer_edit.poll(context):
        return False
    stack = context.object.active_material.paint_stack
    return stack.version == 2 and stack.tile_count == 1 and not stack.active.locked


class MATERIAL_OT_add_effect(bpy.types.Operator):
    """Insert above the existing effects, evaluated from bottom to top"""
    bl_idname = "material.paint_effect"
    bl_label = "Add Effect"
    bl_options = {'UNDO'}

    kind: EnumProperty(items=KINDS, name="Effect", options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return editable(context)

    def execute(self, context):
        from .paint_stack import new_canvas
        stack = context.object.active_material.paint_stack
        layer = stack.active
        count = len(layer.effects)
        previous = layer.edit_effect
        try:
            v2.validate(stack, context.object)
            label = next(name for kind, name, _ in KINDS if self.kind == kind)
            effect = v2.add_effect(layer, label, kind=self.kind)
            if self.kind == 'PAINT':
                effect.frozen = new_canvas(stack, layer.name + " · Paint Mask", white=True)
                effect.frozen.pack()
                layer.edit_effect = effect.uid
            finish(context, layer)
        except (RuntimeError, ValueError, MemoryError) as ex:
            if len(layer.effects) > count:
                layer.effects.remove(count)
                layer.edit_effect = previous
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_edit_effect(bpy.types.Operator):
    """Edit the selected effect without changing the layer underneath"""
    bl_idname = "material.paint_effect_edit"
    bl_label = "Edit Effect"
    bl_options = {'UNDO'}

    uid: StringProperty()
    action: EnumProperty(items=[
        ('UP', "Move Up", "Evaluate later"), ('DOWN', "Move Down", "Evaluate earlier"),
        ('COPY', "Duplicate", "Make an independent copy above this effect"),
        ('RESET', "Reset", "Restore controls and keep paint and source links"),
        ('PAINT', "Paint Here", "Toggle between this mask and the previous canvas")])

    @classmethod
    def poll(cls, context):
        return editable(context)

    def execute(self, context):
        layer = context.object.active_material.paint_stack.active
        effects = layer.effects
        for index, effect in enumerate(effects):
            if effect.uid != self.uid:
                continue
            if self.action in {'UP', 'DOWN'}:
                to = index + (1 if self.action == 'UP' else -1)
                if not 0 <= to < len(effects):
                    return {'CANCELLED'}
                effects.move(index, to)
            elif self.action == 'COPY':
                result = v2.add_effect(layer, effect.name + " Copy")
                copy_settings(effects[index], result)
                result.control = ""
                effects.move(len(effects)-1, index+1)
            elif self.action == 'RESET':
                for key in tuple(effect.keys()):
                    if key not in {'uid', 'name', 'kind', 'version', 'generator', 'target', 'channel', 'control',
                                   'map_role', 'anchor_uid', 'anchor_channel', 'frozen'}:
                        effect.property_unset(key)
            elif self.action == 'PAINT':
                if effect.kind != 'PAINT':
                    return {'CANCELLED'}
                layer.edit_effect = "" if layer.edit_effect == effect.uid else effect.uid
            finish(context, layer)
            return {'FINISHED'}
        return {'CANCELLED'}


def draw(layout, stack):
    layer = stack.active
    row = layout.row(align=True)
    row.operator_menu_enum("material.paint_effect", "kind", text="Add Effect", icon='ADD')
    row.operator("material.paint_reference", text="Reference", icon='LINKED')
    for index in reversed(range(len(layer.effects))):
        e = layer.effects[index]
        box = layout.box()
        header = box.row(align=True)
        header.prop(e, "expanded", text="", emboss=False, icon='TRIA_DOWN' if e.expanded else 'TRIA_RIGHT')
        header.prop(e, "enabled", text="")
        header.prop(e, "name", text="")

        def button(row, action, icon, text="", enabled=True, depress=False):
            cell = row.row(align=True)
            cell.enabled = enabled
            op = cell.operator("material.paint_effect_edit", text=text, icon=icon, depress=depress)
            op.uid, op.action = e.uid, action

        button(header, 'UP', 'TRIA_UP', enabled=index < len(layer.effects)-1)
        button(header, 'DOWN', 'TRIA_DOWN', enabled=index > 0)
        header.operator("material.paint_effect_remove", icon='X', text="").uid = e.uid
        if not e.expanded:
            continue
        row = box.row(align=True)
        row.prop(e, "mix", slider=True)
        button(row, 'COPY', 'DUPLICATE')
        button(row, 'RESET', 'LOOP_BACK')
        if index:
            box.prop(e, "operation")
        if e.kind == 'PAINT':
            button(box, 'PAINT', 'BRUSH_DATA', "Paint Mask", depress=layer.edit_effect == e.uid)
            if layer.edit_effect == e.uid:
                box.label(text="Erase Alpha hides · Draw reveals")
            continue
        if e.anchor_uid:
            name = next((l.name for l in stack.layers if l.uid == e.anchor_uid), "Missing layer")
            role = v2.CHANNELS.get(e.anchor_channel)
            box.label(text=f"{name} · {role.label if role else 'Coverage'}", icon='LINKED', translate=False)
            box.prop(e, "edge_width")
        elif e.frozen:
            box.label(text=e.frozen.name, icon='IMAGE_DATA', translate=False)
        elif e.map_role:
            box.label(text=e.map_role, icon='MESH_DATA')
        for prop in ("threshold", "width", "invert", "noise", "strength"):
            box.prop(e, prop)
        if e.noise:
            box.prop(e, "scale")
            box.prop(e, "seed")


classes = (MATERIAL_OT_add_effect, MATERIAL_OT_edit_effect)
