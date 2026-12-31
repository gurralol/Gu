# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint v2 identity and compatibility. Each stack owns its own ID namespace."""
from typing import NamedTuple
from uuid import uuid4

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import PropertyGroup
from .paint_maps import CREASE_RADIUS

class Channel(NamedTuple):
    label: str
    components: int
    default: tuple
    encoding: str
    export_role: str
    precision: str = 'float32'
    blends: tuple = ('MIX', 'MULTIPLY', 'SCREEN', 'OVERLAY', 'ADD', 'SUBTRACT')


CHANNELS = {
    "color": Channel("Base Color", 3, (.8, .8, .8), 'SCENE_LINEAR', 'base_color'),
    "roughness": Channel("Roughness", 1, (.5,), 'DATA', 'roughness'),
    "metallic": Channel("Metallic", 1, (0.,), 'DATA', 'metallic'),
    "height": Channel("Height", 1, (0.,), 'SIGNED_DATA', 'height'),
}
ROLES = tuple(CHANNELS)


def update_effect(effect, _context):
    from .material_anchors import queue
    queue(effect.id_data, effect_uid=effect.uid)


def toggle_effect(effect, context):
    from .material_anchors import _geometry_updates
    from .material_generators import CREASE_GENERATORS
    if effect.enabled and effect.generator in CREASE_GENERATORS:
        _geometry_updates.add(effect.id_data.session_uid)
    update_effect(effect, context)


class MaterialPaintEffect(PropertyGroup):
    channel: EnumProperty(name="Channel", items=[(k, v.label, "") for k, v in CHANNELS.items()], update=update_effect)
    value: FloatProperty(name="Value", default=.5, min=0, max=1, update=update_effect)
    tint: FloatVectorProperty(name="Color", subtype='COLOR', default=(.5, .5, .5), min=0, soft_max=1,
                              update=update_effect)
    black: FloatProperty(name="Black Point", min=0, max=1, update=update_effect)
    white: FloatProperty(name="White Point", default=1, min=0, max=1, update=update_effect)
    gamma: FloatProperty(name="Gamma", default=1, min=.01, soft_max=4, update=update_effect)
    curve_tree: PointerProperty(type=bpy.types.NodeTree, options={'HIDDEN'})
    radius: IntProperty(name="Radius", min=1, max=512, default=2, subtype='PIXEL', update=update_effect)
    crease_radius: IntProperty(name="Radius", min=1, soft_max=64, max=4096, default=CREASE_RADIUS,
                               subtype='PIXEL', update=update_effect,
                               description="How far this mask reaches from a crease in texture pixels")
    use_baked_map: BoolProperty(name="Use Baked Map", default=True, update=update_effect,
                                description="Use the shared manual bake. Turn off to set a radius for this mask only")
    wrap: BoolProperty(name="Wrap", update=update_effect)
    amount: FloatProperty(name="Amount", default=1, min=0, max=8, update=update_effect)
    exposure: FloatProperty(name="Exposure", subtype='NONE', min=-16, max=16, default=0, update=update_effect)
    contrast: FloatProperty(name="Contrast", min=0, max=4, default=1, update=update_effect)
    saturation: FloatProperty(name="Saturation", min=0, max=4, default=1, update=update_effect)
    mapping: EnumProperty(name="Projection", items=[
        ('NONE', "Uniform", ""), ('UV', "UV", ""), ('OBJECT', "Object", "Project along local Z"),
        ('TRIPLANAR', "Triplanar", "Blend three local planes")], update=update_effect)
    address: EnumProperty(name="Extension", items=[(k, k.title(), "") for k in ('REPEAT', 'MIRROR', 'CLAMP')],
                          update=update_effect)
    uv_map: StringProperty(name="UV Map", update=update_effect)
    texture: PointerProperty(type=bpy.types.Image, update=update_effect)
    offset: FloatVectorProperty(name="Offset", size=3, update=update_effect)
    tiling: FloatVectorProperty(name="Tiling", size=2, default=(1., 1.), update=update_effect)
    sharpness: FloatProperty(name="Blend Sharpness", min=.1, max=16, default=3, update=update_effect)
    gizmo: BoolProperty(name="Projection Gizmo", options={'SKIP_SAVE'})
    expanded: BoolProperty(default=True)
    mask_group: StringProperty(options={"HIDDEN"})
    target: EnumProperty(name="Affect", items=[('MASK', "Mask", ""), ('LAYER', "Layer", "")], update=update_effect)
    operation: EnumProperty(name="Combine", items=[
        ('MULTIPLY', "Multiply", ""), ('REPLACE', "Replace", ""), ('ADD', "Add", ""),
        ('SUBTRACT', "Subtract", ""), ('MAX', "Lighten", "")], update=update_effect)
    mix: FloatProperty(name="Opacity", min=0, max=1, default=1, subtype='FACTOR', update=update_effect)
    kind: StringProperty(default="SOURCE", options={'HIDDEN'})
    generator: StringProperty(options={'HIDDEN'})
    size: FloatProperty(name="Feature Size", min=.00001, default=.1, subtype='DISTANCE', update=update_effect)
    direction: FloatVectorProperty(name="Direction", default=(0., 0., 1.), subtype='DIRECTION', update=update_effect)
    world: BoolProperty(name="World Space", default=True, update=update_effect)
    angle: FloatProperty(name="Rotation", subtype='ANGLE', update=update_effect)
    selection: IntProperty(name="ID", min=0, update=update_effect)
    uid: StringProperty(options={'HIDDEN'})
    version: IntProperty(default=1, options={'HIDDEN'})
    enabled: BoolProperty(name="Enable", default=True, update=toggle_effect)
    control: StringProperty()
    map_role: StringProperty()
    threshold: FloatProperty(name="Threshold", min=0, max=1, default=.5, update=update_effect)
    width: FloatProperty(name="Transition", min=0, max=1, default=.2, update=update_effect)
    invert: BoolProperty(name="Invert", update=update_effect)
    noise: FloatProperty(name="Breakup", min=0, max=1, update=update_effect)
    scale: FloatProperty(name="Scale", min=.01, soft_max=100, default=8, update=update_effect)
    seed: IntProperty(name="Seed", min=0, max=16777215, default=7, update=update_effect)
    strength: FloatProperty(name="Strength", min=0, max=1, default=1, update=update_effect)
    anchor_uid: StringProperty()
    anchor_channel: StringProperty(default="coverage")
    edge_width: IntProperty(name="Edge Width", min=0, max=32, subtype='PIXEL', update=update_effect)
    frozen: PointerProperty(type=bpy.types.Image)


def add_effect(layer, name, **settings):
    effect = layer.effects.add()
    effect.uid = uuid4().hex
    effect.name = name
    for key, value in settings.items():
        setattr(effect, key, value)
    return effect


def assign_group(layer):
    group = layer.id_data.paint_stack.groups.get(layer.group)
    if group and not group.uid:
        group.uid = uuid4().hex
    layer.group_uid = group.uid if group else ""


def identify(layer):
    if not layer.uid:
        layer.uid = uuid4().hex
    assign_group(layer)
    for role in ROLES:
        socket = getattr(layer, role + "_settings")
        if not socket.uid:
            socket.uid = uuid4().hex


def copy_effects(source, target):
    for effect in source.effects:
        result = add_effect(target, effect.name)
        from .material_effects import copy_settings
        copy_settings(effect, result)


def remap_copy(material):
    """Call only on a fresh material copy. References outside this namespace are invalid."""
    stack = material.paint_stack
    stack.uid = uuid4().hex
    items = list(stack.groups)
    for layer in stack.layers:
        items.extend((layer, *layer.effects))
        items.extend(getattr(layer, role + "_settings") for role in ROLES)
    replacements = {item.uid: uuid4().hex for item in items if item.uid}
    for item in items:
        item.uid = replacements.get(item.uid) or uuid4().hex
    for group in stack.groups:
        group.parent_uid = replacements.get(group.parent_uid, group.parent_uid)
    stack.solo = replacements.get(stack.solo, "")
    for layer in stack.layers:
        assign_group(layer)
        layer.edit_effect = replacements.get(layer.edit_effect, "")
        for effect in layer.effects:
            if effect.anchor_uid in replacements:
                effect.anchor_uid = replacements[effect.anchor_uid]
    for node in material.node_tree.nodes:
        if node.get("paint_uid") in replacements:
            node["paint_uid"] = replacements[node["paint_uid"]]
    return replacements


class MaterialTile(PropertyGroup):
    number: IntProperty(min=1001)
    size: IntProperty(min=1)


def tile_ids(stack):
    if stack.tiles:
        return tuple(t.number for t in stack.tiles)
    if stack.tile_list.strip():
        try:
            numbers = tuple(sorted(int(v.strip()) for v in stack.tile_list.split(',')))
        except ValueError:
            raise ValueError("Use comma-separated UDIM numbers, e.g. 1001, 1002, 1011") from None
        if numbers[0] < 1001 or numbers[-1] > 2000 or len(set(numbers)) != len(numbers) or len(numbers) > 100:
            raise ValueError("Choose up to 100 distinct UDIMs from 1001 through 2000")
        return numbers
    return tuple(range(1001, 1001 + stack.tile_count))


def bind(stack, obj):
    if not obj or obj.type != 'MESH' or not obj.data.uv_layers.active:
        raise ValueError("Select a mesh with an active UV map")
    numbers = tile_ids(stack)
    stack.tile_count = len(numbers)
    stack.source_object = obj
    stack.uv_map = obj.data.uv_layers.active.name
    stack.tiles.clear()
    for number in numbers:
        tile = stack.tiles.add()
        tile.number, tile.size = number, stack.resolution


def binding_error(stack, obj):
    if not obj or obj.type != 'MESH' or obj.active_material != stack.id_data:
        return "Select the mesh and material for this texture set"
    if stack.source_object != obj:
        return "Paint maps belong to another object" if stack.source_object else "Missing source object"
    uv = obj.data.uv_layers.active
    if not uv or uv.name != stack.uv_map:
        return "Restore the active UV map: " + stack.uv_map
    numbers = [t.number for t in stack.tiles]
    if (len(numbers) != stack.tile_count or numbers != sorted(set(numbers)) or not numbers or numbers[-1] > 2000 or
            any(t.size != stack.resolution for t in stack.tiles)):
        return "Tile settings differ from the bound images"
    return ""


def assign_material(obj, mat):
    # Avoid changing a shared mesh's other users or a linked mesh.
    if not obj.is_editable:
        raise ValueError("Make the object local before assigning a material")
    if obj.material_slots:
        slot = obj.material_slots[obj.active_material_index]
        if obj.data.users > 1 or not obj.data.is_editable:
            slot.link = 'OBJECT'
        slot.material = mat
    elif obj.data.users == 1 and obj.data.is_editable:
        obj.data.materials.append(mat)
    else:
        raise ValueError("Make the mesh single-user before adding a material slot")


def local_copy(context, material):
    obj = context.object
    if not obj.is_editable or not obj.data.uv_layers.active:
        raise ValueError("Select an editable mesh with an active UV map")
    reason = conversion_error(material)
    if reason:
        raise ValueError(reason)
    result = material.copy()
    try:
        stack = result.paint_stack
        if stack.version == 1:
            stack.original = material
            stack.version = 2
        ids = remap_copy(result)
        copy_paint_images(result)
        copy_surface_controls(result, obj.data, ids)
        if material.paint_stack.version == 2 and (stack.source_object != obj or stack.uv_map != obj.data.uv_layers.active.name):
            for entry in (*stack.maps, *stack.sculpt_maps):
                entry.stale = True
        bind(stack, obj)
        assign_material(obj, result)
    except Exception:
        bpy.data.materials.remove(result)
        raise
    context.view_layer.update()
    return result


class MATERIAL_OT_paint_local_copy(bpy.types.Operator):
    """Bind a separate material to this object and mark incompatible maps for rebaking"""
    bl_idname = "material.paint_local_copy"
    bl_label = "Make Local Paint Copy"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.object
        return bool(obj and obj.type == 'MESH' and obj.is_editable and obj.active_material and
                    obj.active_material.paint_stack.version == 2 and obj.data.uv_layers.active)

    def execute(self, context):
        try:
            local_copy(context, context.object.active_material)
        except (ValueError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def conversion_error(material):
    from .paint_stack import principled, tile_numbers, tile_buffer
    stack = material.paint_stack
    if stack.version not in {1, 2} or not stack.active:
        return "Select a supported material with paint layers"
    if stack.inspection != 'MATERIAL' or not principled(material):
        return "Return to Material and connect the original Principled shader"
    if len({layer.uid for layer in stack.layers if layer.uid}) != len(stack.layers):
        return "Repair missing or duplicate layer IDs before copying"
    for layer in stack.layers:
        if layer.pattern.kind == 'NONE' and not layer.coverage:
            return f"{layer.name}: restore the coverage image"
        for image in (layer.coverage, layer.mask, layer.pigment, layer.baked_mask):
            if not image:
                continue
            if image.source not in {'FILE', 'GENERATED', 'TILED'}:
                return f"{layer.name}: use a still image for {image.name}"
            for number in tile_numbers(stack):
                try:
                    if tile_buffer(image, number).size[:] != (stack.resolution,)*2:
                        return f"{layer.name}: check the size of {image.name}"
                except ValueError as ex:
                    return f"{layer.name}: {ex}"
    return ""


def copy_paint_images(material):
    """Do not share writable paint data or lose edits still in the source buffer."""
    import numpy as np
    from .paint_stack import tile_numbers, tile_buffer, new_canvas
    stack = material.paint_stack
    replacements = {}

    def duplicate(item, key):
        image = getattr(item, key)
        if not image:
            return
        if image not in replacements:
            if image.source == 'TILED':
                new = new_canvas(stack, image.name, floating=image.is_float)
                numbers = tile_numbers(stack)
            else:
                new = bpy.data.images.new(image.name, *image.size, alpha=True, float_buffer=image.is_float)
                numbers = (1001,)
            new.colorspace_settings.name = image.colorspace_settings.name
            new.alpha_mode = image.alpha_mode
            for number in numbers:
                source = tile_buffer(image, number)
                buffer = np.empty(len(source.pixels), np.float32)
                source.pixels.foreach_get(buffer)
                tile_buffer(new, number).pixels.foreach_set(buffer)
            new.update()
            new.pack()
            if "_gu_history" in image:
                # The locked original can be shared. Edits to the journal cannot.
                new["_gu_history"] = image["_gu_history"].to_dict()
            replacements[image] = new
        # The shader graph is already wired. Avoid callbacks that rebuild nodes.
        item[key] = replacements[image]

    for layer in stack.layers:
        for key in ('coverage', 'mask', 'baked_mask', 'pigment', 'preview'):
            duplicate(layer, key)
        for item in layer.canvases:
            duplicate(item, "image")
        for role in ROLES:
            duplicate(getattr(layer, role + "_settings"), "baked")
        for effect in layer.effects:
            duplicate(effect, "frozen")
            if effect.curve_tree:
                effect.curve_tree = effect.curve_tree.copy()
        if layer.locked:
            from .material_layers import lock
            lock(layer, None)
    for entry in (*stack.maps, *stack.sculpt_maps):
        duplicate(entry, "image")
    for node in material.node_tree.nodes:
        if node.type == 'TEX_IMAGE' and node.image in replacements:
            node.image = replacements[node.image]


class MATERIAL_OT_paint_convert_copy(bpy.types.Operator):
    """Keep the original material and shader intact and edit independent paint images"""
    bl_idname = "material.paint_convert_copy"
    bl_label = "Convert a Copy to Editable Stack"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.object
        return bool(obj and obj.type == 'MESH' and obj.is_editable and obj.active_material and
                    obj.active_material.paint_stack.version == 1)

    def execute(self, context):
        try:
            local_copy(context, context.object.active_material)
        except (ValueError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def copy_surface_controls(material, mesh, ids):
    """Mesh-local pattern fields use layer IDs in both the shader and the paint operator."""
    import numpy as np
    names = {}
    controls = []
    for layer in material.paint_stack.layers:
        if layer.pattern.kind != 'NONE' or any(getattr(layer, key + "_settings").pattern != 'NONE'
                                               for key in ROLES):
            controls.append(layer.uid)
    for old, new in ids.items():
        if new not in controls:
            continue
        for role in ("mask", "scale", "density", "flow"):
            prefix = "gu_" + role + "_"
            names[prefix + old] = prefix + new
    for original, name in names.items():
        if original not in mesh.attributes:
            continue
        if not mesh.is_editable:
            raise ValueError("Make the mesh local before copying surface controls")
        field, count = ('vector', 3) if name.startswith('gu_flow_') else ('value', 1)
        data = np.empty(len(mesh.vertices)*count, np.float32)
        mesh.attributes[original].data.foreach_get(field, data)
        attr = mesh.attributes.new(name, mesh.attributes[original].data_type, 'POINT')
        attr.data.foreach_set(field, data)
    for node in material.node_tree.nodes:
        if node.type == 'ATTRIBUTE' and node.attribute_name in names:
            node.attribute_name = names[node.attribute_name]
        if node.type == 'GROUP' and node.node_tree and node.node_tree.get("pattern_uid") in ids:
            tree = node.node_tree.copy()
            node.node_tree = tree
            tree["pattern_uid"] = ids[tree["pattern_uid"]]
            for inner in tree.nodes:
                if inner.type == 'ATTRIBUTE' and inner.attribute_name in names:
                    inner.attribute_name = names[inner.attribute_name]


def issues(stack):
    """Report unresolved data without removing links or touching the last published output."""
    from .paint_stack import PATTERN_SOURCES, pattern_chain, image_issues
    if stack.version != 2:
        yield "Unsupported paint stack version"
        return
    if not stack.active or not stack.uid:
        yield "Restore the active paint layer and texture set"
    yield from image_issues(stack)
    ids = set()
    below = set()
    tree = stack.id_data.node_tree
    if not tree:
        yield "Restore the material node tree"
        return
    nodes = {(n.get("paint_uid"), n.get("paint_role")): n for n in tree.nodes if n.get("paint_uid")}
    for node in tree.nodes:
        if node.get("material_output_version", 1) != 1:
            yield f"{node.name}: newer material output, open with a compatible build"
    for layer in stack.layers:
        if layer.group and (layer.group not in stack.groups or stack.groups[layer.group].uid != layer.group_uid):
            yield f"{layer.name}: reassign the missing layer group"
        for item in (layer, *layer.effects, *(getattr(layer, r + "_settings") for r in ROLES)):
            if not item.uid or item.uid in ids:
                yield f"{layer.name}: missing or duplicate identity"
            ids.add(item.uid)
        for key, role in (('coverage', 'canvas'), ('mask', 'mask'), ('pigment', 'pigment')):
            image = getattr(layer, key)
            node = nodes.get((layer.uid, role))
            required = key == 'coverage' and layer.pattern.kind == 'NONE'
            if (image or node or required) and (not image or not node or not node.image or image.is_missing or
                                               (node.image != image and node.image != layer.preview)):
                yield f"{layer.name}: restore the {key} image and connection"
        for item in layer.canvases:
            node = nodes.get((layer.uid, "channel_" + item.name))
            if not node or not item.image or node.image != item.image:
                yield f"{layer.name}: restore the {item.name} canvas"
        if layer.pattern.kind == 'IMAGE' and not layer.pattern.image:
            yield f"{layer.name}: relink the surface image"
        for role in ROLES:
            socket = getattr(layer, role + "_settings")
            source = socket.get("pattern_source", 0)
            if not 0 <= source < len(PATTERN_SOURCES):
                yield f"{layer.name}: invalid {role} pattern link"
            elif source and role in pattern_chain(layer, PATTERN_SOURCES[source][0]):
                yield f"{layer.name}: unlink the cyclic {role} pattern"
            if socket.pattern == 'IMAGE' and not (socket.image or socket.baked):
                yield f"{layer.name}: relink the {role} image"
        for effect in layer.effects:
            if effect.version != 1:
                yield f"{layer.name}: unsupported version of {effect.name}"
            if effect.anchor_uid and (effect.anchor_uid not in below or
                                      effect.anchor_channel not in ('coverage', *ROLES)):
                yield f"{layer.name}: relink {effect.name} to a layer below"
            if effect.map_role and effect.enabled:
                from .material_bake import map_key
                for tile in tile_ids(stack):
                    entry = stack.maps.get(map_key(effect.map_role, tile))
                    if not entry or not entry.image or entry.stale:
                        yield f"{layer.name}: rebake {effect.map_role} on {tile}"

            if (effect.kind == 'FILL' and effect.mapping == 'UV' and effect.uv_map and stack.source_object and
                    effect.uv_map not in stack.source_object.data.uv_layers):
                yield f"{layer.name}: select an existing UV map"
            if effect.kind == 'PAINT' and (not effect.frozen or effect.frozen.is_missing):
                yield f"{layer.name}: restore the paint image"
            if effect.kind == 'GENERATOR':
                from .material_generators import issues as generator_issues
                if effect.enabled:
                    yield from generator_issues(stack, effect)
            elif effect.kind == 'SOURCE' and not (effect.map_role or effect.anchor_uid or effect.frozen):
                yield f"{layer.name}: restore the source of {effect.name}"
        below.add(layer.uid)


def validate(stack, obj):
    error = binding_error(stack, obj) or next(issues(stack), '')
    if error:
        raise ValueError(error)


load_issues = {}


@bpy.app.handlers.persistent
def check_loaded(_file):
    _generations.clear()
    load_issues.clear()
    for mat in bpy.data.materials:
        if mat.paint_stack.version >= 2:
            errors = tuple(issues(mat.paint_stack))
            if errors:
                load_issues[mat.session_uid] = errors
                print(f"Material Paint: {mat.name}: {errors[0]}")


# Only scalar identities cross an evaluation boundary. Never hold RNA wrappers
# across undo, file loads or object removal.
class Request(NamedTuple):
    material_id: int
    set_id: str
    object_id: int
    channel: str
    tile: int
    mip: int
    rect: tuple | None
    quality: str
    generation: int


class Result(NamedTuple):
    request: Request
    channels: dict
    warnings: tuple
    dependencies: tuple


_generations = {}
_serial = 0


def request(stack, channel='ALL', *, tile=1001, mip=0, rect=None, quality='FINAL'):
    global _serial
    if quality not in {'PREVIEW', 'FINAL'} or (quality == 'FINAL' and mip):
        raise ValueError("Final output requires full resolution")
    if channel not in (*ROLES, 'ALL') or not stack.source_object:
        raise ValueError("Choose a valid channel and source object")
    _serial += 1
    uid = stack.id_data.session_uid
    _generations[uid] = _serial
    return Request(uid, stack.uid, stack.source_object.session_uid, channel, tile, mip,
                   None if rect is None else tuple(rect), quality, _serial)


def current(job):
    if _generations.get(job.material_id) != job.generation:
        return None
    mat = next((m for m in bpy.data.materials if m.session_uid == job.material_id), None)
    if mat and mat.paint_stack.uid == job.set_id:
        obj = mat.paint_stack.source_object
        if obj and obj.session_uid == job.object_id and obj.active_material == mat:
            return mat
    return None


def snapshot(job, *, bases=None, cache=None):
    """Synchronous CPU snapshot of requested channels. None denotes cancellation."""
    from . import material_eval
    mat = current(job)
    if not mat:
        return None
    stack = mat.paint_stack
    obj = stack.source_object
    validate(stack, obj)
    kwargs = dict(obj=obj, tile=job.tile, mip=job.mip, rect=job.rect, cache=cache,
                  quality=job.quality, backend='AUTO')
    if job.channel == 'ALL':
        channels = material_eval.evaluate_all(stack, bases=bases, **kwargs)
    else:
        base = (bases or {}).get(job.channel)
        channels = {job.channel: material_eval.evaluate(stack, job.channel, base=base, **kwargs)}
    if not current(job):
        return None
    deps = [stack.uid, obj.session_uid, obj.data.session_uid]
    deps.extend(g.uid for g in stack.groups)
    for layer in stack.layers:
        deps.append(layer.uid)
        deps.extend(e.uid for e in layer.effects)
        deps.extend(getattr(layer, role + "_settings").uid for role in ROLES)
        deps.extend(item.image.session_uid for item in layer.canvases if item.image)
        deps.extend(img.session_uid for img in (layer.coverage, layer.mask, layer.pigment, layer.baked_mask) if img)
    deps.extend(m.image.session_uid for m in stack.maps if m.image)
    warnings = tuple(f"{m.name} needs a rebake" for m in stack.maps if m.stale)
    for values, alpha in channels.values():
        values.flags.writeable = alpha.flags.writeable = False
    return Result(job, channels, warnings, tuple(deps))
