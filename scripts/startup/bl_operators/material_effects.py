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


def masks(inputs, layer, items=None):
    from . import material_generators
    result = None
    if items is None:
        items = (e for e in layer.effects if not e.mask_group or e.kind == 'FOLDER')
    live = live_paint(layer) if getattr(inputs, 'live_shader_layer', None) == layer.uid else set()
    for effect in items:
        if effect.uid in live:
            continue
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
        if effect.kind == 'FOLDER':
            value = masks(inputs, layer, members(layer, effect))
            if value is None:
                continue
        elif effect.kind == 'MAP':
            from .paint_maps import map_values
            data = map_values(inputs.stack, effect.map_role, inputs.tile)
            if inputs.pad_creases:
                inputs.crease_coverage = data[..., 3] > 0
            gray = data[..., 0].clip(0, 1)
            value = data[..., 3] * (1 - gray if effect.invert else gray)
        elif effect.kind == 'GENERATOR':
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


def live_paint(layer):
    """Simple products can use the brush texture in the shader on every dab."""
    if layer.id_data.paint_stack.tile_count != 1:
        return set()
    live = set()
    for e in layer.effects:
        if not e.enabled or e.target != 'MASK':
            continue
        if e.mask_group or e.kind in FILTERS or e.operation != 'MULTIPLY':
            return set()
        if e.kind == 'PAINT' and e.mix == 1 and e.frozen:
            live.add(e.uid)
    return live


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
    live = live_paint(layer)
    signal = nodes["effect_texture"].outputs["Alpha"]
    for i, effect in enumerate(ordered):
        x, y = weight.location
        image = nodes.get(f"stroke_image_{i}") or layer_node(
            tree, layer, "ShaderNodeTexImage", f"stroke_image_{i}", (x-680, y+800+i*420))
        slot = nodes.get(f"stroke_slot_{i}") or layer_node(
            tree, layer, "ShaderNodeMath", f"stroke_slot_{i}", (x-350, y+800+i*420))
        if image.image != effect.frozen:
            image.image = effect.frozen
        if image.label != effect.name:
            image.label = effect.name
        operation = 'MULTIPLY' if effect.uid in live else 'MULTIPLY_ADD'
        if slot.operation != operation:
            slot.operation = operation
        index = 1 if operation == 'MULTIPLY' else 2
        unused = 3 - index
        if slot.inputs[unused].is_linked:
            tree.links.remove(slot.inputs[unused].links[0])
        if unused == 1 and slot.inputs[1].default_value:
            slot.inputs[1].default_value = 0
        if not slot.inputs[0].is_linked:
            tree.links.new(image.outputs['Alpha'], slot.inputs[0])
        if not slot.inputs[index].is_linked or slot.inputs[index].links[0].from_socket != signal:
            tree.links.new(signal, slot.inputs[index])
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


def selected(layer):
    return next((e for e in layer.effects if e.uid == layer.selected_effect), None)


def members(layer, folder):
    return [e for e in layer.effects if e.kind != 'FOLDER' and e.mask_group == folder.mask_group]


def siblings(layer, effect):
    if effect.kind != 'FOLDER' and effect.mask_group:
        return members(layer, effect)
    return [e for e in layer.effects if not e.mask_group or e.kind == 'FOLDER']


def move_block(layer, effect, delta):
    """Keep children directly below their folder in the displayed top-first stack."""
    peers = siblings(layer, effect)
    index = peers.index(effect)
    if not 0 <= index + delta < len(peers):
        return False
    peers.insert(index + delta, peers.pop(index))
    order = []
    for peer in peers:
        if peer.kind == 'FOLDER':
            order.extend(child.uid for child in members(layer, peer))
        order.append(peer.uid)
    effects = layer.effects
    start = min(i for i, e in enumerate(effects) if e.uid in order)
    for dest, uid in enumerate(order, start):
        src = next(i for i, e in enumerate(effects) if e.uid == uid)
        if src != dest:
            effects.move(src, dest)
    return True


def insert(layer, effect):
    """Place a newly appended item above the selection or inside the selected folder."""
    effects = layer.effects
    current = selected(layer)
    uid = effect.uid
    if current and current.uid != uid:
        index = list(effects).index(current)
        if effect.kind == 'FOLDER':
            if current.target == 'MASK' and not current.mask_group:
                current.mask_group = effect.mask_group
            elif current.mask_group:
                index = next(i for i, e in enumerate(effects)
                             if e.kind == 'FOLDER' and e.mask_group == current.mask_group)
        elif current.mask_group:
            folder = next(e for e in effects if e.kind == 'FOLDER' and e.mask_group == current.mask_group)
            if effect.target == 'MASK':
                effect.mask_group = folder.mask_group
                folder.expanded = True
                if current.kind == 'FOLDER':
                    index -= 1
            else:
                index = list(effects).index(folder)
        effects.move(len(effects)-1, index+1)
    layer.selected_effect = uid


MAP_ROLES = {'CAVITY', 'CURVATURE', 'AO', 'THICKNESS', 'SCULPT_MASK', 'COVERAGE', 'HEIGHT', 'DISPLACEMENT'}


class MATERIAL_OT_add_mask_source(bpy.types.Operator):
    """Use the original baked grayscale values on this layer, or group the selected mask"""
    bl_idname = "material.paint_mask_source"
    bl_label = "Add Layer Mask"
    bl_options = {'UNDO'}

    role: StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return editable(context)

    def execute(self, context):
        from .material_bake import MAPS
        from uuid import uuid4
        stack = context.object.active_material.paint_stack
        layer = stack.active
        count = len(layer.effects)
        prior = layer.selected_effect
        try:
            v2.validate(stack, context.object)
            if self.role == 'FOLDER':
                item = v2.add_effect(layer, "Folder", kind='FOLDER', mask_group=uuid4().hex)
            else:
                entry = stack.maps.get(self.role)
                if self.role not in MAP_ROLES or not entry or not entry.image or entry.stale:
                    raise ValueError("Choose a current grayscale mesh map")
                item = v2.add_effect(layer, MAPS[self.role], kind='MAP', map_role=self.role)
            uid = item.uid
            insert(layer, item)
            finish(context, layer)
        except (ValueError, RuntimeError, MemoryError) as ex:
            if len(layer.effects) > count:
                remove(layer, uid)
                layer.selected_effect = prior
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}


def remove(layer, uid):
    effects = layer.effects
    index = next(i for i, e in enumerate(effects) if e.uid == uid)
    if effects[index].kind == 'FOLDER':
        for child in members(layer, effects[index]):
            child.mask_group = ""
    if layer.edit_effect == uid:
        layer.edit_effect = ""
    effects.remove(index)
    if layer.selected_effect == uid:
        layer.selected_effect = effects[min(index, len(effects)-1)].uid if effects else ""


class MATERIAL_OT_inspect_mask(bpy.types.Operator):
    """Inspect this mask or the combined layer mask in both editors"""
    bl_idname = "material.inspect_mask"
    bl_label = "Preview Mask"
    bl_options = {'INTERNAL'}
    uid: StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        from .material_view import toggle_map
        return toggle_map(context, 'effect:' + self.uid if self.uid else 'MASK')


class MATERIAL_MT_mask_pattern(bpy.types.Menu):
    bl_label = "Pattern"

    def draw(self, context):
        for key, spec in material_generators.GENERATORS.items():
            if not spec.maps:
                self.layout.operator("material.paint_generator", text=spec.label).generator = key


def thumbnail(image):
    if image and not bpy.app.background:
        preview = image.preview_ensure()
        if preview and preview.icon_id:
            return dict(icon_value=preview.icon_id)
    return dict(icon='IMAGE_DATA')


class MATERIAL_MT_add_mask(bpy.types.Menu):
    bl_label = "Add Layer Mask"

    def draw(self, context):
        from .material_bake import MAPS
        layout = self.layout
        stack = context.object.active_material.paint_stack
        layout.operator("material.paint_effect", text="Painted Mask", icon='BRUSH_DATA').kind = 'PAINT'
        layout.operator_menu_enum("material.paint_generator", "generator", text="Generator")
        layout.menu("MATERIAL_MT_mask_pattern", icon='TEXTURE')
        layout.operator("material.paint_mask_source", text="Mask Folder", icon='NEWFOLDER').role = 'FOLDER'
        entries = [e for e in stack.maps if e.name in MAP_ROLES and e.image and not e.stale]
        if entries:
            layout.separator()
            layout.label(text="Mesh Maps")
            for entry in entries:
                layout.operator("material.paint_mask_source", text=MAPS[entry.name],
                                **thumbnail(entry.image)).role = entry.name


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
            effect = material_generators.attach(layer, self.generator)
            uid = effect.uid
            insert(layer, effect)
            finish(context, layer)
        except (RuntimeError, ValueError, MemoryError) as ex:
            if len(layer.effects) > count:
                remove(layer, uid)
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
            uid = effect.uid
            if self.kind == 'COLOR':
                effect.target = 'LAYER'
            if self.kind == 'CURVE':
                new_curve(effect)
            if self.kind == 'PAINT':
                names = {e.name for e in layer.effects}
                n = 1
                while f"Mask {n}" in names:
                    n += 1
                effect.name = f"Mask {n}"
                effect.frozen = new_canvas(stack, layer.name + " · " + effect.name, white=True)
                effect.frozen.pack()
                layer.edit_effect = effect.uid
            insert(layer, effect)
            finish(context, layer)
        except (RuntimeError, ValueError, MemoryError) as ex:
            if len(layer.effects) > count:
                remove(layer, uid)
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
        ('SELECT', "Select", "Show settings for this mask"),
        ('OUT', "Move Out", "Move above this folder"),
        ('IN', "Move Into Folder", "Move into the nearest mask folder"),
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
            if self.action == 'SELECT':
                layer.selected_effect = effect.uid
                if effect.kind == 'PAINT':
                    layer.edit_effect = effect.uid
                else:
                    layer.edit_effect = ""
                from .paint_stack import select_canvas
                select_canvas(layer.id_data)
                return {'FINISHED'}
            if self.action in {'UP', 'DOWN'}:
                if not move_block(layer, effect, 1 if self.action == 'UP' else -1):
                    return {'CANCELLED'}
            elif self.action in {'IN', 'OUT'}:
                if effect.target != 'MASK' or effect.kind == 'FOLDER':
                    return {'CANCELLED'}
                folders = [i for i, e in enumerate(effects) if e.kind == 'FOLDER' and
                           (not effect.mask_group or e.mask_group == effect.mask_group)]
                if not folders or bool(effect.mask_group) != (self.action == 'OUT'):
                    return {'CANCELLED'}
                dest = min(folders, key=lambda i: abs(index-i))
                folder = effects[dest]
                folder.expanded = True
                effect.mask_group = folder.mask_group if self.action == 'IN' else ""
                effects.move(index, dest - int(index < dest) + int(self.action == 'OUT'))
            elif self.action == 'COPY':
                if effect.kind == 'FOLDER':
                    return {'CANCELLED'}
                result = v2.add_effect(layer, effect.name + " Copy")
                copy_settings(effects[index], result)
                result.control = ""
                layer.selected_effect = result.uid
                effects.move(len(effects)-1, index+1)
            elif self.action == 'RESET':
                for key in tuple(effect.keys()):
                    if key not in effect.bl_rna.properties:
                        continue
                    if key not in {'uid', 'name', 'kind', 'version', 'generator', 'target', 'channel', 'control',
                                   'mask_group', 'map_role', 'anchor_uid', 'anchor_channel', 'frozen'}:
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
    from .material_view import crease_view
    area, current = crease_view(bpy.context)
    active = selected(layer) or (layer.effects[-1] if layer.effects else None)
    folders = {e.mask_group: e for e in layer.effects if e.kind == 'FOLDER'}
    if active and active.mask_group in folders and not folders[active.mask_group].expanded:
        active = folders[active.mask_group]
    for index in reversed(range(len(layer.effects))):
        e = layer.effects[index]
        child = e.kind != 'FOLDER' and e.mask_group in folders
        if child and not folders[e.mask_group].expanded:
            continue
        if child:
            indent = layout.row(align=True)
            spacer = indent.row()
            spacer.ui_units_x = .55
            spacer.label(text="", icon='BLANK1')
            box = indent.box()
        else:
            box = layout.box()
        header = box.row(align=True)
        if e.kind == 'FOLDER':
            header.prop(e, "expanded", text="", icon='TRIA_DOWN' if e.expanded else 'TRIA_RIGHT')
        header.prop(e, "enabled", text="")
        entry = stack.maps.get(e.map_role) if e.map_role else None
        image = entry.image if entry else e.frozen
        icon = thumbnail(image) if image else dict(icon='FILE_FOLDER' if e.kind == 'FOLDER' else 'MOD_MASK')
        op = header.operator("material.paint_effect_edit", text=e.name, depress=e == active, **icon)
        op.uid, op.action = e.uid, 'SELECT'
        if area and e.target == 'MASK' and e.kind not in FILTERS:
            header.operator("material.inspect_mask", text="", icon='HIDE_OFF',
                            depress=current == 'effect:' + e.uid).uid = e.uid
        opacity = header.row(align=True)
        opacity.ui_units_x = 2.4
        opacity.prop(e, "mix", text="", slider=True)
        header.operator("material.paint_effect_remove", icon='X', text="").uid = e.uid
        if e != active:
            continue

        def button(row, action, icon, text="", enabled=True, depress=False):
            cell = row.row(align=True)
            cell.enabled = enabled
            op = cell.operator("material.paint_effect_edit", text=text, icon=icon, depress=depress)
            op.uid, op.action = e.uid, action

        row = box.row(align=True)
        if e.kind != 'FOLDER':
            row.prop(e, "expanded", text="", icon='TRIA_DOWN' if e.expanded else 'TRIA_RIGHT')
        row.prop(e, "name", text="")
        peers = siblings(layer, e)
        pos = peers.index(e)
        if len(peers) > 1:
            button(row, 'UP', 'TRIA_UP', enabled=pos < len(peers)-1)
            button(row, 'DOWN', 'TRIA_DOWN', enabled=pos > 0)
        if e.kind != 'FOLDER':
            if folders and e.target == 'MASK':
                button(row, 'OUT' if child else 'IN', 'FILE_PARENT' if child else 'FILE_FOLDER')
            button(row, 'COPY', 'DUPLICATE')
        button(row, 'RESET', 'LOOP_BACK')
        if not e.expanded:
            continue
        def combine():
            row = box.row(align=True)
            row.label(text="Combine")
            row.prop(e, "operation", text="")

        if e.kind == 'FOLDER':
            combine()
            continue
        if e.kind == 'MAP':
            if pos:
                combine()
            box.prop(e, "invert")
            continue
        if e.kind in FILTERS:
            if not child:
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
            if not child:
                box.row(align=True).prop(e, "target", expand=True)
            if e.target == 'LAYER':
                box.prop(e, "channel")
                material_mapping.draw(box, bpy.context, e)
                if e.mapping == 'NONE':
                    box.prop(e, "tint" if e.channel == 'color' else "value")
                continue
        if any(peer.target == 'MASK' for peer in peers[:pos]):
            combine()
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
            button(box, 'PAINT', 'BRUSH_DATA', "Paint This Mask", depress=layer.edit_effect == e.uid)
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


classes = (material_mapping.MATERIAL_GGT_projection, MATERIAL_OT_add_generator, MATERIAL_OT_add_effect,
           MATERIAL_OT_edit_effect, MATERIAL_OT_add_mask_source, MATERIAL_OT_inspect_mask,
           MATERIAL_MT_mask_pattern, MATERIAL_MT_add_mask)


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
