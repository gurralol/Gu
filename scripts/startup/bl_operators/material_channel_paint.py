# SPDX-License-Identifier: GPL-2.0-or-later
"""Independent image targets for material paint layers."""
import bpy
from bpy.props import FloatProperty, PointerProperty, StringProperty
from bpy.types import Operator, PropertyGroup

from . import material_stack_v2 as v2


def brush_owner():
    paint = bpy.context.tool_settings.image_paint
    brush = paint.brush
    return paint.unified_paint_settings if brush and brush.use_unified_color else brush


def brush_value(item):
    owner = brush_owner()
    value = owner.color[0] if owner else 0.
    return 2*value - 1 if item.name == 'height' else value


def set_brush_value(item, value):
    owner = brush_owner()
    if owner:
        owner.color = ((value+1)*.5 if item.name == 'height' else value,)*3


class MaterialChannelCanvas(PropertyGroup):
    image: PointerProperty(type=bpy.types.Image)
    value: FloatProperty(name="Brush Value", min=0, max=1, get=brush_value, set=set_brush_value)
    height: FloatProperty(name="Brush Height", min=-1, max=1, get=brush_value, set=set_brush_value)


def canvas(layer, role):
    item = layer.canvases.get(role)
    return item.image if item else None


def label(layer, role):
    return v2.CHANNELS[role].label if role in v2.CHANNELS else layer.material_outputs[role].label


def connect(tree, socket, source):
    if source is None:
        if socket.is_linked:
            tree.links.remove(socket.links[0])
    elif not socket.is_linked or socket.links[0].from_socket != source:
        tree.links.new(source, socket)


def incoming(socket):
    return socket.links[0].from_socket if socket.is_linked else None


def sync_weights(layer):
    """Reuse the mask, clipping and effect signals, excluding the Base Color alpha."""
    if not layer.canvases or not layer.id_data.node_tree:
        return
    from .paint_stack import effective_opacity
    tree = layer.id_data.node_tree
    nodes = {n.get('paint_role'): n for n in tree.nodes if n.get('paint_uid') == layer.uid}
    if 'gate_opacity' not in nodes:
        return
    nodes['gate_opacity'].inputs[0].default_value = effective_opacity(layer)
    for key, source in (
            ('gate_opacity', incoming(nodes['clip'].inputs[1])),
            ('gate_mask', nodes['invert'].outputs[0] if 'invert' in nodes else None),
            ('gate_effects', incoming(nodes['effect_weight'].inputs[1]) if 'effect_weight' in nodes else None)):
        socket = nodes[key].inputs[1]
        connect(tree, socket, source)
        if source is None:
            socket.default_value = 1.


def add_canvas(layer, role, original=None):
    from .paint_stack import new_canvas, layer_node, copy_pixels, sync_layer
    from .material_layers import lock
    from .material_channels import definition
    mat = layer.id_data
    stack, tree = mat.paint_stack, mat.node_tree
    desc = v2.CHANNELS[role] if role in v2.CHANNELS else definition(layer.material_outputs[role])
    title = layer.name + " " + desc.label
    image = new_canvas(stack, title, color=desc.encoding == 'SCENE_LINEAR')
    if original:
        copy_pixels(stack, original, image)
    image.pack()
    item = layer.canvases.add()
    item.name, item.image = role, image
    x, y = next(n.location for n in tree.nodes if n.get('paint_uid') == layer.uid and
                n.get('paint_role') == 'canvas')

    def make(kind, key, dx, dy):
        node = layer_node(tree, layer, kind, key, (x + dx, y + dy))
        node.hide = True
        node.select = False
        return node

    gate = next((n for n in tree.nodes if n.get('paint_uid') == layer.uid and
                 n.get('paint_role') == 'gate_effects'), None)
    if not gate:
        for i, key in enumerate(('gate_opacity', 'gate_mask', 'gate_effects')):
            node = make('ShaderNodeMath', key, i*175, -1020)
            node.operation = 'MULTIPLY'
            if gate:
                tree.links.new(gate.outputs[0], node.inputs[0])
            gate = node
    dy = -1060 - 165*len(layer.canvases)
    texture = make('ShaderNodeTexImage', 'channel_' + role, -220, dy)
    texture.image, texture.label = image, title
    weight = make('ShaderNodeMath', 'weight_' + role, 200, dy)
    weight.operation = 'MULTIPLY'
    tree.links.new(texture.outputs['Alpha'], weight.inputs[0])
    tree.links.new(gate.outputs[0], weight.inputs[1])
    if desc.components == 1:
        red = make('ShaderNodeSeparateColor', 'red_' + role, 0, dy-60)
        tree.links.new(texture.outputs['Color'], red.inputs[0])
        if role == 'height':
            signed = make('ShaderNodeMath', 'signed_paint', 180, dy-60)
            signed.operation = 'MULTIPLY_ADD'
            signed.inputs[1].default_value = 2.
            signed.inputs[2].default_value = -1.
            tree.links.new(red.outputs[0], signed.inputs[0])
    lock(layer, None)
    sync_layer(layer, None)
    return item


def sync_core(tree, layer, nodes, role):
    mix = nodes[role]
    weight = nodes['weight_' + role]
    pattern = nodes.get('uv_' + role + '_weight')
    if pattern:
        connect(tree, pattern.inputs[0], weight.outputs[0])
    source = (pattern or weight).outputs[0] if not getattr(layer, 'lock_' + role) else None
    connect(tree, mix.inputs[0], source)
    mix.inputs[0].default_value = 0.
    target = nodes.get('uv_' + role + '_range', mix)
    value = nodes['signed_paint' if role == 'height' else 'red_' + role]
    connect(tree, target.inputs[7 if target.data_type == 'RGBA' else 3], value.outputs[0])


def draw_target(row, layer, role):
    active = not layer.edit_mask and not layer.edit_effect and layer.paint_target == role
    row.operator("material.paint_channel_select", text="", icon='BRUSH_DATA', depress=active).role = role


def is_scalar(layer, role):
    from .material_channels import definition
    return definition(layer.material_outputs[role]).components == 1


def draw_value(row, context, layer, role):
    item = layer.canvases.get(role)
    if layer.paint_target != role or layer.edit_mask or layer.edit_effect or context.mode != 'PAINT_TEXTURE':
        row.label(text="Painted")
    elif item and (role in v2.CHANNELS or is_scalar(layer, role)):
        row.prop(item, 'height' if role == 'height' else 'value', text="", slider=True)
    elif brush_owner():
        row.prop(brush_owner(), "color", text="")


def switch_target(layer, role, context):
    """Keep the color brush and each data channel's last brush value separate."""
    previous = layer.paint_target
    owner = brush_owner() if context.mode == 'PAINT_TEXTURE' else None
    if owner and previous != role:
        if not layer.edit_mask and not layer.edit_effect:
            layer["brush_" + previous] = tuple(owner.color)
        saved = layer.get("brush_" + role)
        if saved is not None:
            owner.color = tuple(saved)
        elif role in {'roughness', 'metallic', 'height'}:
            set_brush_value(layer.canvases[role], getattr(layer, role))
        elif role not in v2.CHANNELS:
            item = layer.material_outputs[role]
            if is_scalar(layer, role):
                owner.color = (min(1., item.scalar / item.range_max),)*3
            elif role in {'normal', 'coat_normal'}:
                owner.color = (.5, .5, 1.)
            else:
                owner.color = item.color
    layer.paint_target = role
    layer.edit_effect = ""
    if layer.edit_mask:
        layer.edit_mask = False


class MATERIAL_OT_paint_channel_select(Operator):
    """Select an independent, initially transparent paint canvas for this channel and unlock it"""
    bl_idname = "material.paint_channel_select"
    bl_label = "Paint Channel"
    bl_options = {'UNDO'}
    role: StringProperty()

    def execute(self, context):
        from .paint_stack import select_canvas, MATERIAL_OT_paint_layer_add
        if not MATERIAL_OT_paint_layer_add.poll(context):
            return {'CANCELLED'}
        mat = context.object.active_material
        layer = mat.paint_stack.active
        role = self.role
        if not layer or not layer.paint_rgb or layer.locked or mat.paint_stack.delivery.locked:
            return {'CANCELLED'}
        if role not in v2.CHANNELS and role not in layer.material_outputs:
            return {'CANCELLED'}
        if role != 'color' and role not in layer.canvases:
            add_canvas(layer, role)
        if role in v2.CHANNELS:
            setattr(layer, 'lock_' + role, False)
        else:
            item = layer.material_outputs[role]
            item.enabled = True
            sync_outputs(mat)
        switch_target(layer, role, context)
        context.view_layer.update()
        if not select_canvas(mat):
            self.report({'WARNING'}, "Restore the channel image node")
            return {'CANCELLED'}
        return {'FINISHED'}


def output_socket(shader, name):
    socket = shader.inputs.get(name)
    if name == 'Normal' and socket.is_linked and socket.links[0].from_node.get('paint_role') == 'bump':
        return socket.links[0].from_node.inputs['Normal']
    return socket


def detach_outputs(mat):
    """Restore the incoming links before removing or moving a managed layer."""
    from .paint_stack import principled
    from .material_channels import SOCKETS
    shader = principled(mat)
    if not shader:
        return
    tree = mat.node_tree
    for role, name in SOCKETS.items():
        dest = output_socket(shader, name)
        if not dest:
            continue
        source = incoming(dest)
        while source and source.node.get('paint_role') == 'output_' + role:
            source = incoming(source.node.inputs[6 if source.node.data_type == 'RGBA' else 2])
        if source and source.node.get("paint_role") == 'geometry_' + role:
            source = None
        connect(tree, dest, source)


def sync_outputs(mat):
    """Chain optional Principled inputs in stack order. Leave external shader links intact."""
    from .paint_stack import layer_node, principled
    from .material_channels import SOCKETS, definition
    shader = principled(mat)
    if not shader or shader.get("material_preview"):
        return
    if not any(item.live for layer in mat.paint_stack.layers for item in layer.material_outputs):
        return
    tree = mat.node_tree
    active = tree.nodes.active
    detach_outputs(mat)
    nodes = {(n.get('paint_uid'), n.get('paint_role')): n for n in tree.nodes if n.get('paint_uid')}
    for layer in mat.paint_stack.layers:
        uid = layer.uid
        coverage = nodes.get((uid, 'coverage'))
        if not coverage:
            continue
        for i, item in enumerate(layer.material_outputs):
            role = item.name
            if not item.live or role not in SOCKETS:
                continue
            dest = output_socket(shader, SOCKETS[role])
            if not dest:
                continue
            desc = definition(item)
            rgb = desc.components == 3
            x, y = coverage.location
            y -= 2200 + 240*i

            def node(kind, prefix, dx):
                key = prefix + role
                result = nodes.get((uid, key))
                if not result:
                    result = layer_node(tree, layer, kind, key, (x + dx, y))
                    result.hide = True
                    result.select = False
                return result

            mix = node('ShaderNodeMix', 'output_', 400)
            mix.data_type = 'RGBA' if rgb else 'FLOAT'
            base, value = mix.inputs[6:8] if rgb else mix.inputs[2:4]
            connect(tree, base, incoming(dest))
            if not base.is_linked:
                if dest.type == 'VECTOR':
                    if role in {'normal', 'coat_normal'}:
                        connect(tree, base, node('ShaderNodeNewGeometry', 'geometry_', -500).outputs['Normal'])
                    else:
                        base.default_value = (*dest.default_value, 1)
                else:
                    base.default_value = float(dest.default_value) if not rgb else dest.default_value
            weight = node('ShaderNodeMath', 'amount_', 180)
            weight.operation = 'MULTIPLY'
            painted = role in layer.canvases
            factor = nodes[uid, 'weight_' + role] if painted else coverage
            connect(tree, weight.inputs[0], factor.outputs[0])
            weight.inputs[1].default_value = item.amount if item.enabled else 0
            connect(tree, mix.inputs[0], weight.outputs[0])
            source = None
            if painted:
                source = nodes[uid, ('channel_' if rgb else 'red_') + role].outputs[0]
            elif item.source == 'IMAGE' and item.image:
                tex = node('ShaderNodeTexImage', 'source_', -420)
                tex.image = item.image
                source = tex.outputs[0]
                if not rgb:
                    red = node('ShaderNodeSeparateColor', 'component_', -210)
                    connect(tree, red.inputs[0], source)
                    source = red.outputs[0]
            if role in {'normal', 'coat_normal'}:
                normal = node('ShaderNodeNormalMap', 'direction_', -120)
                connect(tree, normal.inputs['Color'], source)
                normal.inputs['Color'].default_value = (*((v+1)*.5 for v in item.vector), 1)
                source = normal.outputs[0]
            elif rgb:
                value.default_value = (*item.color, 1)
                if role == 'emission':
                    scale = node('ShaderNodeVectorMath', 'energy_', -100)
                    scale.operation = 'SCALE'
                    connect(tree, scale.inputs[0], source)
                    scale.inputs[0].default_value = item.color
                    scale.inputs['Scale'].default_value = item.energy
                    source = scale.outputs[0]
            else:
                value.default_value = item.scalar
                if painted and item.range_max != 1:
                    scale = node('ShaderNodeMath', 'scale_', -100)
                    scale.operation = 'MULTIPLY'
                    connect(tree, scale.inputs[0], source)
                    scale.inputs[1].default_value = item.range_max
                    source = scale.outputs[0]
            connect(tree, value, source)
            connect(tree, dest, mix.outputs[2 if rgb else 0])
    if active:
        tree.nodes.active = active


def remove_output(layer, role):
    mat = layer.id_data
    detach_outputs(mat)
    if layer.paint_target == role:
        switch_target(layer, 'color', bpy.context)
    if "brush_" + role in layer:
        del layer["brush_" + role]
    if role in layer.canvases:
        layer.canvases.remove(layer.canvases.find(role))
    prefixes = ('output_', 'amount_', 'source_', 'component_', 'geometry_', 'direction_', 'energy_',
                'scale_', 'channel_', 'red_', 'weight_')
    keys = {prefix + role for prefix in prefixes}
    for node in list(mat.node_tree.nodes):
        if node.get('paint_uid') == layer.uid and node.get('paint_role') in keys:
            mat.node_tree.nodes.remove(node)
    layer.material_outputs.remove(layer.material_outputs.find(role))
    sync_outputs(mat)
