# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint image operations on a reversible, independent material copy."""
from dataclasses import replace

import bpy
import numpy as np
from bpy.props import EnumProperty

from . import material_channels, material_eval as ev, material_stack_v2 as v2

ACTIONS = {
    'APPLY': ("Apply Mask Effects", "Replace mask effects with an editable mask on a copy"),
    'RASTER': ("Rasterize Layer", "Freeze the active layer's inputs as packed images on a copy"),
    'MERGE': ("Merge Visible", "Combine visible layers and keep the sources hidden on a copy"),
    'FLATTEN': ("Flatten to Copy", "Keep only the visible composite on a new material"),
}


def stored(layer):
    return {n.get('paint_role')[7:]: n.image for n in layer.id_data.node_tree.nodes
            if n.get('paint_uid') == layer.uid and n.get('paint_role', '').startswith('raster_') and
            n.type == 'TEX_IMAGE'}


def channels(inputs, layer, channel, images, stride):
    """Provide straight pixel values and each channel's own baked coverage."""
    sources = stored(layer)
    image = sources.get(channel)
    if getattr(inputs, 'orm', False):
        image = sources.get('orm_' + channel, image)
    signal = sources.get('signal')
    if not image or image.is_missing or not signal or signal.is_missing:
        raise ValueError(f"{layer.name}: restore the rasterized {channel} image")
    pixels = ev._read(image, inputs.size, inputs.tile)[::stride, ::stride]
    images[layer.uid, 'raster_alpha'] = pixels[..., 3:]
    images[layer.uid, 'raster_signal'] = inputs.image(signal)[::stride, ::stride]
    if channel != 'signal':
        images[layer.uid, 'pigment'] = pixels[..., :v2.CHANNELS[channel].components]


def connect(layer, images):
    """Feed the packed fields into the same owned shader chain as paint layers."""
    from .paint_stack import layer_node, sync_layer
    tree = layer.id_data.node_tree
    owned = {n.get('paint_role'): n for n in tree.nodes if n.get('paint_uid') == layer.uid}
    layer.raster = True
    x, y = owned['coverage'].location
    for i, (role, image) in enumerate(images.items()):
        node = layer_node(tree, layer, "ShaderNodeTexImage", "raster_" + role, (x-320, y-900-i*310))
        node.image = image
        if role.startswith('orm_'):
            continue
        name = "pattern_alpha" if role == 'signal' else "weight_" + role
        gate = layer_node(tree, layer, "ShaderNodeMath", name, (x, y-900-i*310))
        gate.operation = 'MULTIPLY'
        tree.links.new(owned['coverage'].outputs[0], gate.inputs[0])
        tree.links.new(node.outputs['Alpha'], gate.inputs[1])
        if role == 'signal':
            continue
        mix = owned[role]
        tree.links.new(gate.outputs[0], mix.inputs[0])
        tree.links.new(node.outputs['Color'], mix.inputs[7 if mix.data_type == 'RGBA' else 3])
    sync_layer(layer, None)


def single(inputs, layer, role):
    """Bake the layer before its blend, group, clipping chain and visibility."""
    channel = 'height' if role == 'signal' else role
    size = inputs.size
    shape = size, size, v2.CHANNELS[channel].components
    layers, images = ev._extract(inputs, channel, 1, [layer], coverage_only=role == 'signal')
    samples = {key: pixels[np.s_[0:size, 0:size]] for key, pixels in images.items()}
    plain = replace(layers[0], opacity=1., clip=False, isolated="", group_opacity=1.,
                    locked=role == 'signal', blend='MIX')
    ev._sample_motifs([plain], samples, np.s_[0:size, 0:size], size, 1, inputs.tile)
    if role == 'signal':
        values = np.zeros(shape, np.float32)
        alpha = ev._blend([plain], samples, values, np.zeros(shape, np.float32), None)
        return values, alpha
    return ev._compose([plain], samples, shape, None)


def write(stack, image, tile, values, alpha, *, premultiplied):
    from .paint_stack import tile_buffer
    data = np.zeros((stack.resolution, stack.resolution, 4), np.float32)
    if premultiplied:
        values = np.divide(values, alpha, out=np.zeros_like(values), where=alpha > 0)
    data[..., :3] = values
    data[..., 3:] = alpha
    tile_buffer(image, tile).pixels.foreach_set(data.ravel())


def raster_images(stack, layer):
    from .paint_stack import new_canvas, tile_numbers
    extras = {} if layer else material_channels.descriptors(stack)
    # A non-linear blend over a partial alpha can have a different result with
    # the ORM export's opaque neutral backdrop. Preserve both composites.
    backdrops = {role: value for role, value in (('roughness', .5), ('metallic', 0.))
                 if not layer and any(getattr(src, role+'_settings').blend != 'MIX' or
                                      (src.raster and 'orm_'+role in stored(src)) for src in stack.layers)}
    images = {}
    for role in (*v2.ROLES, 'signal', *extras, *('orm_' + role for role in backdrops)):
        image = new_canvas(stack, "Raster · " + role.title(), floating=True)
        image.alpha_mode = 'CHANNEL_PACKED'
        images[role] = image
    for tile in tile_numbers(stack):
        if layer:
            inputs = ev._Inputs(stack, stack.source_object, tile)
            fields = {role: single(inputs, layer, role) for role in images}
        else:
            fields = ev.evaluate_all(stack, tile=tile)
            for role, base in backdrops.items():
                fields['orm_' + role] = ev.evaluate(stack, role, tile=tile, base=base)
            material_channels.evaluate(stack, tile, fields, combine_height=False)
            ones = np.ones((stack.resolution, stack.resolution, 1), np.float32)
            fields['signal'] = (ones, ones)
        for role, (values, alpha) in fields.items():
            write(stack, images[role], tile, values, alpha, premultiplied=role in v2.ROLES)
    for image in images.values():
        image.update()
        image.pack()
    return images, extras


def apply_mask(stack):
    from . import material_recipe, paint_stack
    layer = stack.active
    if not any(effect.target == 'MASK' and effect.enabled for effect in layer.effects):
        raise ValueError("Choose a layer with enabled mask effects")
    if layer.mask and not layer.use_mask:
        raise ValueError("Enable the existing layer mask before applying effects")
    image = paint_stack.new_canvas(stack, layer.name + " · Applied Mask", floating=True)
    for tile in paint_stack.tile_numbers(stack):
        alpha = ev.effective_mask(stack, layer, tile=tile)
        if layer.mask:
            original = paint_stack.coverage_alpha(layer.mask, stack.resolution, tile)
            alpha = alpha * (1-original if layer.invert_mask else original)
        write(stack, image, tile, 1., alpha[..., None], premultiplied=False)
    image.update()
    image.pack()
    layer.edit_effect = ''
    for i in reversed(range(len(layer.effects))):
        if layer.effects[i].target == 'MASK' and layer.effects[i].enabled:
            layer.effects.remove(i)
    material_recipe.sync_effects(layer)
    if not layer.mask:
        paint_stack.add_mask(layer)
    node = next(n for n in stack.id_data.node_tree.nodes if n.get('paint_uid') == layer.uid
                and n.get('paint_role') == 'mask')
    node.image = image
    layer.mask = image
    layer.invert_mask = False
    layer.use_mask = True
    layer.edit_mask = True


def rasterize(stack, action):
    from . import paint_stack
    mat = stack.id_data
    index = stack.active_index
    single_layer = action == 'RASTER'
    images, extras = raster_images(stack, stack.active if single_layer else None)
    paint_stack.append_layer(mat, paint_stack.principled(mat))
    result = stack.active
    # A fresh paint veil over the baked weights lets the artist erase and restore the result.
    white = np.ones((stack.resolution, stack.resolution, 4), np.float32)
    for tile in paint_stack.tile_numbers(stack):
        paint_stack.tile_buffer(result.coverage, tile).pixels.foreach_set(white.ravel())
    result.coverage.update()
    result.coverage.pack()
    if single_layer:
        original = stack.layers[index]
        result.name = original.name + " · Raster"
        result.group = original.group
        result.clip = original.clip
        result.visible = original.visible
        result.opacity = original.opacity
        result.locked = original.locked
        if stack.solo == original.uid:
            stack.solo = result.uid
        material_channels.copy_outputs(original, result)
        for role in v2.ROLES:
            getattr(result, role+'_settings').blend = getattr(original, role+'_settings').blend
            setattr(result, 'lock_'+role, getattr(original, 'lock_'+role))
        for consumer in stack.layers:
            for effect in consumer.effects:
                if effect.anchor_uid == original.uid:
                    effect.anchor_uid = result.uid
    else:
        result.name = "Merged Visible" if action == 'MERGE' else "Flattened"
        for role, descriptor in extras.items():
            item = result.material_outputs.add()
            item.name = role
            item.label = descriptor.label.removeprefix('Custom · ')
            item.source = 'IMAGE'
            item.image = images.pop(role)
    connect(result, images)

    def reorder(source, destination):
        if not paint_stack.reorder_layers(mat, source, destination):
            raise ValueError("Restore the managed paint links before rasterizing")

    if single_layer:
        reorder(index, None)
        if index != len(stack.layers)-1:
            reorder(len(stack.layers)-1, index)
        stack.active_index = index
    else:
        stack.solo = ''
        if action == 'MERGE':
            for layer in stack.layers[:-1]:
                layer.visible = False
        else:
            while len(stack.layers) > 1:
                reorder(0, None)
            stack.groups.clear()
        stack.active_index = len(stack.layers)-1


def losses(stack, action):
    """Name the inputs that will stop driving pixels on the new material."""
    selected = (stack.active,) if action in {'RASTER', 'APPLY'} else stack.layers
    for layer in selected:
        for effect in layer.effects:
            if action == 'APPLY' and (not effect.enabled or effect.target != 'MASK'):
                continue
            if effect.anchor_uid:
                source = next((s.name for s in stack.layers if s.uid == effect.anchor_uid), "Missing")
                yield f"{layer.name} · {effect.name} ← {source}"
            else:
                yield f"{layer.name} · {effect.name}"
        if action != 'APPLY' and (layer.pattern.kind != 'NONE' or any(
                getattr(layer, role+'_settings').pattern != 'NONE' for role in v2.ROLES)):
            yield f"{layer.name} · Live pattern"
    if action == 'FLATTEN':
        for group in stack.groups:
            yield f"Folder · {group.name}"


def convert(context, action):
    from . import material_output, paint_stack
    obj = context.object
    old = obj.active_material
    material_output.validate_output(old.paint_stack, context)
    if not paint_stack.MATERIAL_OT_paint_layer_edit.poll(context):
        raise ValueError("Return to the editable material before creating a copy")
    slot = obj.material_slots[obj.active_material_index]
    link = slot.link
    originals = {item.session_uid for collection in (bpy.data.node_groups, bpy.data.images) for item in collection}
    attrs = {a.name for a in obj.data.attributes}
    new = None
    try:
        new = v2.local_copy(context, old)
        stack = new.paint_stack
        stack.original = old
        if action == 'APPLY':
            apply_mask(stack)
        else:
            rasterize(stack, action)
        v2.validate(stack, obj)
        context.view_layer.update()
        paint_stack.select_canvas(new)
        return new
    except Exception:
        slot.link = link
        if slot.material != old:
            slot.material = old
        if new and not new.users:
            bpy.data.materials.remove(new)
        for attr in list(obj.data.attributes):
            if attr.name.startswith('gu_') and attr.name not in attrs:
                obj.data.attributes.remove(attr)
        raise
    finally:
        for collection in (bpy.data.node_groups, bpy.data.images):
            for item in list(collection):
                if item.session_uid not in originals and not item.users:
                    collection.remove(item)


class MATERIAL_OT_flatten_copy(bpy.types.Operator):
    """Create an independent material, retaining the original editable layers"""
    bl_idname = "material.paint_flatten_copy"
    bl_label = "Create Material Copy"
    bl_options = {'UNDO'}
    action: EnumProperty(items=[(key, name, tip) for key, (name, tip) in ACTIONS.items()])

    @classmethod
    def poll(cls, context):
        from .paint_stack import MATERIAL_OT_paint_layer_edit
        return MATERIAL_OT_paint_layer_edit.poll(context) and context.object.active_material.paint_stack.version == 2

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(self, title=ACTIONS[self.action][0], width=410,
                                                         confirm_text="Create Copy")

    def draw(self, context):
        stack = context.object.active_material.paint_stack
        self.layout.label(text=ACTIONS[self.action][1])
        self.layout.label(text=f"Original retained · {stack.id_data.name}", icon='DUPLICATE', translate=False)
        references = list(losses(stack, self.action))
        if references:
            self.layout.label(text="Frozen in the new result", icon='INFO')
            for label in references[:10]:
                self.layout.label(text=label, translate=False)
            if len(references) > 10:
                self.layout.label(text=f"Plus {len(references)-10} other inputs")

    def execute(self, context):
        try:
            convert(context, self.action)
        except (RuntimeError, ValueError, MemoryError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_flatten(layout, stack):
    for action, (title, _) in ACTIONS.items():
        row = layout.row()
        if action == 'APPLY':
            row.enabled = any(e.enabled and e.target == 'MASK' for e in stack.active.effects)
        row.operator("material.paint_flatten_copy", text=title, icon='DUPLICATE').action = action
    if stack.original:
        layout.label(text=f"Original · {stack.original.name}", icon='MATERIAL', translate=False)


classes = (MATERIAL_OT_flatten_copy,)
