# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint v2 identity and compatibility. Each stack owns its own ID namespace."""
from typing import NamedTuple
from uuid import uuid4

import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import PropertyGroup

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


class MaterialPaintEffect(PropertyGroup):
    uid: StringProperty(options={'HIDDEN'})
    version: IntProperty(default=1, options={'HIDDEN'})
    enabled: BoolProperty(name="Enable", default=True)
    map_role: StringProperty()
    threshold: FloatProperty(name="Threshold", min=0, max=1, default=.5)
    width: FloatProperty(name="Transition", min=0, max=1, default=.2)
    invert: BoolProperty(name="Invert")
    noise: FloatProperty(name="Breakup", min=0, max=1)
    scale: FloatProperty(name="Scale", min=.01, soft_max=100, default=8)
    seed: IntProperty(name="Seed", min=0, max=16777215, default=7)
    strength: FloatProperty(name="Strength", min=0, max=1, default=1)
    anchor_uid: StringProperty()
    anchor_channel: StringProperty(default="coverage")
    edge_width: IntProperty(name="Edge Width", min=0, max=32, subtype='PIXEL')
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
        for key in effect.keys():
            if key not in {"uid", "name"}:
                result[key] = effect[key]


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
    for layer in stack.layers:
        assign_group(layer)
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


def bind(stack, obj):
    if not obj or obj.type != 'MESH' or not obj.data.uv_layers.active:
        raise ValueError("Select a mesh with an active UV map")
    stack.source_object = obj
    stack.uv_map = obj.data.uv_layers.active.name
    stack.tiles.clear()
    for number in range(1001, 1001 + stack.tile_count):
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
    if [(t.number, t.size) for t in stack.tiles] != [
            (1001 + i, stack.resolution) for i in range(stack.tile_count)]:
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
    result = material.copy()
    try:
        remap_copy(result)
        stack = result.paint_stack
        if stack.source_object != obj or stack.uv_map != obj.data.uv_layers.active.name:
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
