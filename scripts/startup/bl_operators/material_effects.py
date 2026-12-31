# SPDX-License-Identifier: GPL-2.0-or-later
"""Effects are stored bottom first. Each mask source has a blend and opacity."""
import bpy
import numpy as np
from bpy.props import EnumProperty, StringProperty

from . import material_stack_v2 as v2, material_generators, material_mapping


KINDS = [
    ('PAINT', "Paint", "Paint a separate mask image using Draw and Erase Alpha"),
    ('FILL', "Fill", "Supply a uniform value or color"),
    ('LEVELS', "Levels", "Adjust the accumulated mask or a layer channel"),
    ('CURVE', "Curves", "Adjust the accumulated mask or a layer channel"),
    ('BLUR', "Blur", "Adjust the accumulated mask or a layer channel"),
    ('SHARPEN', "Sharpen", "Adjust the accumulated mask or a layer channel"),
    ('COLOR', "Color Correction", "Adjust the accumulated mask or a layer channel"),
]


FILTERS = {
    'COLOR': ("exposure", "contrast", "saturation"),
    'SHARPEN': ("radius", "amount", "wrap"),
    'BLUR': ("radius", "wrap"),
    'CURVE': (),
    'LEVELS': ("black", "white", "gamma"),
}


def curve_node(effect):
    if not effect.curve_tree or not effect.curve_tree.nodes.get("Response"):
        raise ValueError(f"{effect.name}: reset the missing curve")
    return effect.curve_tree.nodes["Response"]


def new_curve(effect):
    effect.curve_tree = bpy.data.node_groups.new("Paint · Response Curve", "ShaderNodeTree")
    node = effect.curve_tree.nodes.new('ShaderNodeFloatCurve')
    node.name = "Response"
    node.mapping.initialize()


def filter_image(effect, pixels):
    from . import material_filters
    if effect.kind == 'LEVELS':
        span = effect.white - effect.black
        if abs(span) < 1e-7:
            return (pixels >= effect.black).astype(np.float32)
        return np.clip((pixels - effect.black) / span, 0, 1) ** (1 / effect.gamma)
    if effect.kind == 'CURVE':
        node = curve_node(effect)
        curve = node.mapping
        curve.initialize()
        axis = np.linspace(0, 1, 1025)
        lut = [curve.evaluate(curve.curves[0], float(x)) for x in axis]
        return np.interp(pixels, axis, lut).clip(0, 1).astype(np.float32)
    if effect.kind == 'BLUR':
        radius = effect.radius
        op = material_filters.Op(lambda block: material_filters.box_blur(block, radius), radius)
        return material_filters.apply(pixels, [op], wrap=effect.wrap)
    if effect.kind == 'SHARPEN':
        radius = effect.radius
        op = material_filters.Op(lambda block: material_filters.box_blur(block, radius), radius)
        low = material_filters.apply(pixels, [op], wrap=effect.wrap)
        sharpened = pixels + effect.amount * (pixels - low)
        if effect.target == 'LAYER' and effect.channel == 'height':
            return sharpened
        return np.clip(sharpened, 0, 1)
    if effect.kind == 'COLOR':
        value = (pixels * 2 ** effect.exposure - .5) * effect.contrast + .5
        if value.ndim == 3 and value.shape[-1] == 3:
            gray = value @ np.array((.2126, .7152, .0722), np.float32)
            return np.maximum(gray[..., None] + effect.saturation * (value - gray[..., None]), 0)
        return value if effect.target == 'LAYER' and effect.channel == 'height' else np.clip(value, 0, 1)
    raise ValueError("Unsupported filter")


def masks(inputs, layer):
    from . import material_generators
    result = None
    for effect in layer.effects:
        if not effect.enabled or effect.target != 'MASK' or not effect.mix:
            continue
        if effect.version != 1:
            raise ValueError(f"{effect.name}: unsupported effect version")
        if effect.kind in FILTERS:
            if result is None:
                result = np.ones((inputs.size, inputs.size), np.float32)
            value = filter_image(effect, result)
            result += effect.mix * (value - result)
            continue
        if effect.kind == 'GENERATOR':
            value = material_generators.evaluate(inputs, effect)
        elif effect.kind == 'FILL':
            value = (material_mapping.project(inputs, effect)[..., 0] if effect.mapping != 'NONE'
                     else np.full((inputs.size, inputs.size), effect.value, np.float32))
        elif effect.kind in {'PAINT', 'GRAPH'}:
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
    for key in ("smart_base", "recipe_instance"):
        if key in dst:
            del dst[key]
    if src.kind == 'CURVE' and src.curve_tree:
        dst.curve_tree = src.curve_tree.copy()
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


class MATERIAL_OT_add_generator(bpy.types.Operator):
    """Add a live mask and bind its required mesh maps to this surface"""
    bl_idname = "material.paint_generator"
    bl_label = "Add Generator"
    bl_options = {'UNDO'}

    generator: EnumProperty(name="Generator", items=[
        (key, spec.label, "Uses " + ", ".join(spec.maps) if spec.maps else "No baked maps required")
        for key, spec in material_generators.GENERATORS.items()])

    @classmethod
    def poll(cls, context):
        return editable(context)

    def execute(self, context):
        stack = context.object.active_material.paint_stack
        layer = stack.active
        count = len(layer.effects)
        try:
            material_generators.bind(context, stack, material_generators.GENERATORS[self.generator].maps)
            v2.validate(stack, context.object)
            material_generators.attach(layer, self.generator)
            finish(context, layer)
        except (RuntimeError, ValueError, MemoryError) as ex:
            if len(layer.effects) > count:
                layer.effects.remove(count)
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}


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
            if self.kind == 'COLOR':
                effect.target = 'LAYER'
            if self.kind == 'CURVE':
                new_curve(effect)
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

    @classmethod
    def description(cls, _context, properties):
        values = bpy.ops.material.paint_effect_edit.get_rna_type().properties["action"].enum_items
        return values[properties.action].description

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
                    if key not in effect.bl_rna.properties:
                        continue
                    if key not in {'uid', 'name', 'kind', 'version', 'generator', 'target', 'channel', 'control',
                                   'map_role', 'anchor_uid', 'anchor_channel', 'frozen'}:
                        effect.property_unset(key)
                if effect.kind == 'CURVE':
                    new_curve(effect)
                if effect.kind == 'GENERATOR':
                    spec = material_generators.GENERATORS[effect.generator]
                    effect.threshold, effect.width, effect.noise = spec.threshold, spec.width, spec.noise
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
    row.operator_menu_enum("material.paint_generator", "generator", text="Generator")
    row = layout.row(align=True)
    row.operator("material.paint_reference", text="Add Reference", icon='LINKED')
    from .material_anchors import draw_links
    draw_links(layout, stack)
    if any(e.target == 'MASK' for e in layer.effects):
        layout.operator("material.paint_create_smart", text="Create Smart Mask", icon='ASSET_MANAGER').kind = 'mask'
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

        if len(layer.effects) > 1:
            button(header, 'UP', 'TRIA_UP', enabled=index < len(layer.effects)-1)
            button(header, 'DOWN', 'TRIA_DOWN', enabled=index > 0)
        header.operator("material.paint_effect_remove", icon='X', text="").uid = e.uid
        if not e.expanded:
            continue
        row = box.row(align=True)
        row.prop(e, "mix", slider=True)
        button(row, 'COPY', 'DUPLICATE')
        button(row, 'RESET', 'LOOP_BACK')
        if e.kind in FILTERS:
            box.row(align=True).prop(e, "target", expand=True)
            if e.target == 'LAYER':
                box.prop(e, "channel")
            if e.kind == 'CURVE' and e.curve_tree and e.curve_tree.nodes.get("Response"):
                box.template_curve_mapping(curve_node(e), "mapping", type='NONE')
            for prop in FILTERS[e.kind]:
                if prop != "saturation" or (e.target == 'LAYER' and e.channel == 'color'):
                    box.prop(e, prop)
            continue
        if e.kind == 'FILL':
            box.row(align=True).prop(e, "target", expand=True)
            if e.target == 'LAYER':
                box.prop(e, "channel")
                material_mapping.draw(box, bpy.context, e)
                if e.mapping == 'NONE':
                    box.prop(e, "tint" if e.channel == 'color' else "value")
                continue
        if any(layer.effects[i].target == 'MASK' for i in range(index)):
            box.prop(e, "operation")
        if e.kind == 'FILL':
            material_mapping.draw(box, bpy.context, e)
            if e.mapping == 'NONE':
                box.prop(e, "value")
            continue
        if e.kind == 'GRAPH':
            from .material_graph_paint import draw_instance
            draw_instance(box, e, e.uid)
            continue
        if e.kind == 'PAINT':
            button(box, 'PAINT', 'BRUSH_DATA', "Paint This Effect", depress=layer.edit_effect == e.uid)
            if layer.edit_effect == e.uid:
                box.label(text="Erase Alpha hides · Draw reveals")
            continue
        if e.kind == 'GENERATOR':
            spec = material_generators.GENERATORS.get(e.generator)
            if not spec:
                box.label(text="Unavailable generator", icon='ERROR')
                continue
            if e.generator in material_generators.CREASE_GENERATORS:
                from .material_view import crease_view
                role, = spec.maps
                entry = stack.maps.get(role)
                baked = material_generators.manual_map(entry) and not entry.stale
                if material_generators.manual_map(entry) and entry.stale:
                    box.label(text="Map out of date · Using mesh", icon='INFO')
                row = box.row(align=True)
                if baked:
                    row.prop(e, "use_baked_map", text="Use Baked " + role.title())
                    if not e.use_baked_map:
                        row = box.row(align=True)
                if not baked or not e.use_baked_map:
                    row.prop(e, "crease_radius")
                area, current = crease_view(bpy.context)
                if area:
                    row.operator("material.inspect_crease", text="", icon='HIDE_OFF',
                                 depress=current == 'crease:' + e.uid).uid = e.uid
            elif spec.maps:
                box.label(text=", ".join(k.replace('_', ' ').title() for k in spec.maps), icon='MESH_DATA')
            if e.generator == 'MATERIAL_ID':
                box.prop(e, "selection")
            if 'NORMAL' in spec.maps or 'POSITION' in spec.maps:
                box.prop(e, "world")
                box.prop(e, "direction")
            if e.generator in {'WEAVE', 'WOOD', 'RIDGES', 'SEAM', 'VEINS', 'PORES', 'SKIN'}:
                box.prop(e, "angle")
            if (e.generator not in material_generators.CREASE_GENERATORS and
                    e.generator not in {'SLOPE', 'ELEVATION', 'THICKNESS', 'MATERIAL_ID'}):
                box.prop(e, "size")
                box.prop(e, "seed")
        if e.anchor_uid:
            name = next((l.anchor_name or l.name for l in stack.layers if l.uid == e.anchor_uid), "Missing layer")
            role = v2.CHANNELS.get(e.anchor_channel)
            box.label(text=f"{name} · {role.label if role else 'Coverage'}", icon='LINKED', translate=False)
            row = box.row(align=True)
            row.operator("material.paint_follow", text="Go to Source").uid = e.anchor_uid
            op = row.operator("material.paint_follow", text="Inspect", icon='HIDE_OFF')
            op.uid, op.channel = e.anchor_uid, e.anchor_channel
            box.prop(e, "edge_width")
        elif e.frozen:
            box.label(text=e.frozen.name, icon='IMAGE_DATA', translate=False)
        elif e.map_role:
            box.label(text=e.map_role, icon='MESH_DATA')
        for prop in ("threshold", "width", "invert", "noise", "strength"):
            box.prop(e, prop)
        if e.noise:
            box.prop(e, "size" if e.generator == 'EDGE_BREAK' else "scale")
            if e.kind != 'GENERATOR' or e.generator in material_generators.CREASE_GENERATORS:
                box.prop(e, "seed")


classes = (material_mapping.MATERIAL_GGT_projection, MATERIAL_OT_add_generator, MATERIAL_OT_add_effect, MATERIAL_OT_edit_effect)


def channels(inputs, layer, channel, images, stride):
    """Filter the resolved channel before layer blending. Mask response remains separate."""
    from . import paint_stack as paint
    uid = layer.uid
    settings = getattr(layer, channel + "_settings")
    if getattr(layer, 'raster', False):
        from . import material_flatten
        material_flatten.channels(inputs, layer, channel, images, stride)
    operations = [e for e in layer.effects if e.enabled and e.target == 'LAYER' and
                  e.channel == channel and e.mix]
    if not operations:
        return False
    size = (inputs.size + stride - 1) // stride
    value = images.get((uid, "pigment"))
    if value is None:
        value = np.broadcast_to(np.asarray(paint.adjusted_value(layer, channel), np.float32),
                                (size, size, v2.CHANNELS[channel].components))
    source = getattr(layer, paint.pattern_owner(layer, channel) + "_settings")
    if source.pattern != 'NONE' and not settings.use_pattern_as_mask:
        signal = images.pop((uid, "pattern"), None)
        if signal is None:
            if source.pattern in paint.SURFACE_KINDS:
                # A locked channel skips source evaluation and does not contribute to the stack.
                signal = np.zeros((size, size, 1), np.float32)
            else:
                signal = paint.pattern_pixels(source, np.s_[0:size, 0:size], inputs.size, stride, inputs.tile)
        scale, offset = paint.pattern_response(settings)
        low = np.asarray(paint.adjusted_value(layer, channel, low=True), np.float32)
        value = low + (offset + scale * signal) * (value - low)
    for effect in operations:
        if effect.kind in FILTERS:
            high = filter_image(effect, value)
        elif effect.kind == 'FILL':
            if effect.mapping != 'NONE':
                high = material_mapping.project(inputs, effect, rgb=channel == 'color')[::stride, ::stride]
            else:
                high = np.asarray(effect.tint if channel == 'color' else effect.value, np.float32)
        else:
            raise ValueError(f"{effect.name}: select a mask target")
        value = value + effect.mix * (high - value)
    images[uid, "pigment"] = value
    return not settings.use_pattern_as_mask


def sync_channels(layer, nodes):
    """Publish derived fields in the live shader, preserving incoming pigment and ramp links."""
    from . import material_eval as ev, paint_stack as paint
    stack = layer.id_data.paint_stack
    tree = layer.id_data.node_tree
    wanted = {e.channel for e in layer.effects if e.enabled and e.target == 'LAYER' and e.mix}
    if wanted:
        inputs = ev._Inputs(stack, stack.source_object, 1001)
    for role in v2.ROLES:
        mix = nodes.get(role)
        if not mix:
            continue
        texture = nodes.get("filtered_" + role)
        gate = nodes.get("filter_gate_" + role)
        socket = mix.inputs[7 if mix.data_type == 'RGBA' else 3]
        if role not in wanted:
            if gate:
                if socket.is_linked and socket.links[0].from_node == gate and gate.inputs[6].is_linked:
                    tree.links.new(gate.inputs[6].links[0].from_socket, socket)
                tree.nodes.remove(gate)
            if texture:
                image = texture.image
                tree.nodes.remove(texture)
                if image and not image.users and image.get("material_derived"):
                    bpy.data.images.remove(image)
            continue
        _, images = ev._extract(inputs, role, 1, [layer])
        field = images[layer.uid, "pigment"]
        if not texture:
            x, y = mix.location
            texture = paint.layer_node(tree, layer, "ShaderNodeTexImage", "filtered_" + role, (x-680, y-1950))
            gate = paint.layer_node(tree, layer, "ShaderNodeMix", "filter_gate_" + role, (x-330, y-1950))
            gate.data_type = 'RGBA'
            gate.inputs[0].default_value = 1
            tree.links.new(texture.outputs[0], gate.inputs[7])
        if not socket.is_linked or socket.links[0].from_node != gate:
            if socket.is_linked:
                tree.links.new(socket.links[0].from_socket, gate.inputs[6])
            tree.links.new(gate.outputs[2], socket)
        image = texture.image
        size = stack.resolution
        if not image or image.users > 1 or tuple(image.size) != (size, size):
            image = bpy.data.images.new(layer.name + " · " + role, size, size, alpha=True, float_buffer=True)
            image.colorspace_settings.name = 'Non-Color'
            image["material_derived"] = True
            texture.image = image
        data = np.ones((size, size, 4), np.float32)
        data[..., :3] = field
        image.pixels.foreach_set(data.ravel())
        image.update()
        image.pack()
