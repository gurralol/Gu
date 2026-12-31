# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint v2 identity and compatibility. Each stack owns its own ID namespace."""
from uuid import uuid4

import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import PropertyGroup

ROLES = ("color", "roughness", "metallic", "height")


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
