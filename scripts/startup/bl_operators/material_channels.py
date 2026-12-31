# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional per-layer material outputs. Paint coverage and surface transparency are separate."""
import re

import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty
from bpy.props import PointerProperty, StringProperty
from bpy.types import Operator, PropertyGroup

from . import material_stack_v2 as v2

BUILTIN = {
    'opacity': v2.Channel("Material Opacity", 1, (1.,), 'DATA', 'opacity', blends=('MIX',)),
    'emission': v2.Channel("Emission", 3, (0., 0., 0.), 'SCENE_LINEAR', 'emission', blends=('MIX',)),
    'normal': v2.Channel("Tangent Normal", 3, (.5, .5, 1.), 'DATA', 'normal', blends=('MIX',)),
    'ao': v2.Channel("Ambient Occlusion", 1, (1.,), 'DATA', 'ao', blends=('MIX',)),
}


class MaterialLayerOutput(PropertyGroup):
    enabled: BoolProperty(name="Enable Output", default=True)
    label: StringProperty(name="Label")
    source: EnumProperty(name="Source", items=[
        ('VALUE', "Value", "Use a constant on this layer"),
        ('IMAGE', "Image", "Read the RGB or red channel of a matching UV image")])
    image: PointerProperty(name="Image", type=bpy.types.Image)
    scalar: FloatProperty(name="Value", min=0, max=1)
    color: FloatVectorProperty(name="Emission", subtype='COLOR', size=3, min=0, soft_max=1,
                               default=(1., 1., 1.))
    energy: FloatProperty(name="Strength", min=0, soft_max=10, default=1)
    vector: FloatVectorProperty(name="Direction", size=3, min=-1, max=1, default=(0., 0., 1.))
    convention: EnumProperty(name="Input Format", items=[
        ('OPENGL', "OpenGL (+Y)", "Green points up"), ('DIRECTX', "DirectX (−Y)", "Green points down")])
    amount: FloatProperty(name="Mix", min=0, max=1, default=1, subtype='FACTOR')


def definition(item):
    if item.name in BUILTIN:
        return BUILTIN[item.name]
    if not re.fullmatch(r'user_[a-z0-9_]{1,36}', item.name):
        raise ValueError(f"{item.label}: restore a valid user channel name")
    return v2.Channel("Custom · " + item.label, 1, (0.,), 'DATA', item.name, blends=('MIX',))


def descriptors(stack):
    result = {}
    if stack.version == 2 and hasattr(stack.active, "material_outputs"):
        for layer in stack.layers:
            for item in layer.material_outputs:
                if item.enabled:
                    result[item.name] = definition(item)
    return result


def add_output(layer, role, label=""):
    if role == 'user':
        slug = re.sub(r'[^a-z0-9]+', '_', label.lower()).strip('_')
        if not slug or len(slug) > 36:
            raise ValueError("Choose a short channel name containing letters or numbers")
        role = 'user_' + slug
    elif role not in BUILTIN:
        raise ValueError("Unknown paint output")
    if role in layer.material_outputs:
        raise ValueError("This layer already supplies that output")
    item = layer.material_outputs.add()
    item.name = role
    item.label = BUILTIN[role].label if role in BUILTIN else label.strip()
    item.scalar = 1 if role in {'ao', 'opacity'} else 0
    return item


def copy_outputs(source, target):
    """Image sources are read-only inputs. Copy overrides, never the active paint target."""
    for original in source.material_outputs:
        item = target.material_outputs.add()
        item.name = original.name
        for key in MaterialLayerOutput.__annotations__:
            setattr(item, key, getattr(original, key))


def normalize(vectors):
    norm = np.linalg.norm(vectors, axis=-1, keepdims=True)
    if np.any(norm < 1e-8):
        raise ValueError("Tangent normals need a nonzero direction")
    return vectors / norm


def combine_normal(authored, height, convention, strength):
    """Apply reoriented height detail to normalized OpenGL tangent vectors, then encode once."""
    from .paint_export import tangent_normal
    detail = tangent_normal(height, 'OPENGL', strength)*2 - 1
    # Shortest rotation from +Z to the painted normal. Use a half-turn at the pole.
    axis = normalize(authored)
    t = axis.copy()
    t[..., 2] += 1
    u = detail.copy()
    u[..., :2] *= -1
    combined = t * (np.sum(t*u, axis=-1, keepdims=True) / np.maximum(t[..., 2:], 1e-7)) - u
    pole = t[..., 2] < 1e-7
    if np.any(pole):
        combined[pole] = detail[pole] * (1., -1., -1.)
    combined = normalize(combined)
    if convention == 'DIRECTX':
        combined[..., 1] *= -1
    return combined*.5+.5


def _source(item, stack, tile):
    if item.source == 'IMAGE':
        from .paint_stack import tile_buffer
        from .material_sources import sample
        if not item.image or item.image.is_missing:
            raise ValueError(f"{item.label}: select a matching image")
        if item.name != 'emission' and not item.image.colorspace_settings.is_data:
            raise ValueError(f"{item.label}: use Non-Color for the image")
        # A regular texture repeats for each tile. A UDIM source must provide the actual tile.
        src = tile_buffer(item.image, tile if item.image.source == 'TILED' else 1001)
        w, h = src.size
        if not w or not h or src.channels != 4:
            raise ValueError(f"{item.label}: restore RGBA pixels on {item.image.name}")
        data = np.empty((h, w, 4), dtype=np.float32)
        src.pixels.foreach_get(data.ravel())
        if not np.isfinite(data).all():
            raise ValueError(f"{item.image.name}: nonfinite image samples")
        size = stack.resolution
        if (w, h) != (size, size):
            # Bound bilinear scratch storage even on large rectangular source maps.
            result = np.empty((size, size, 4), np.float32)
            xy = (np.arange(size, dtype=np.float32)+.5)/size
            for row in range(0, size, 64):
                coords = np.stack(np.meshgrid(xy, xy[row:row+64]), axis=-1)
                result[row:row+64] = sample(data, coords, wrap=False)
            data = result
        if item.name == 'normal':
            values = data[..., :3]*2-1
            if item.convention == 'DIRECTX':
                values[..., 1] *= -1
            return normalize(values)
        if item.name == 'emission':
            return data[..., :3] * item.energy
        return np.clip(data[..., :1], 0, 1)
    if item.name == 'normal':
        return normalize(np.asarray(item.vector, np.float32))
    if item.name == 'emission':
        return np.asarray(item.color, np.float32) * item.energy
    return item.scalar


def evaluate(stack, tile, channels, *, combine_height=True, role_filter=None):
    """Add opted-in roles to the evaluated tile, preserving ordinary channel alpha."""
    from .material_eval import _Inputs
    from .paint_maps import map_values
    extra = descriptors(stack)
    if not extra:
        return channels
    inputs = _Inputs(stack, stack.source_object, tile)
    shape = stack.resolution, stack.resolution
    full = np.ones((*shape, 1), np.float32)
    for role, descriptor in extra.items():
        if role_filter is not None and role_filter != role:
            continue
        field = np.empty((*shape, descriptor.components), np.float32)
        field[:] = descriptor.default
        if role == 'normal':
            field[:] = (0, 0, 1)
        if role == 'ao' and stack.maps.get('AO' if tile == 1001 else f'AO.{tile}'):
            baked = map_values(stack, 'AO', tile)
            field[:] = 1 + (baked[..., :1]-1)*baked[..., 3:]
        for layer in stack.layers:
            item = layer.material_outputs.get(role)
            if not item or not item.enabled or not item.amount:
                continue
            weight = inputs.reference(layer, 'coverage')[..., None] * item.amount
            data = _source(item, stack, tile)
            field *= 1 - weight
            field += weight * data
            if role == 'normal':
                field = normalize(field)
        if role == 'normal':
            if combine_height:
                field = combine_normal(field, channels['height'][0], stack.normal_convention, stack.normal_strength)
            else:
                field = field*.5 + .5
        channels[role] = field, full
    return channels


def active_layer(context):
    mat = getattr(context.object, "active_material", None)
    if not mat or not mat.is_editable or mat.paint_stack.version != 2:
        return None
    if v2.binding_error(mat.paint_stack, context.object):
        return None
    return mat.paint_stack.active


class MATERIAL_OT_add_output(Operator):
    """Add a material output controlled by this layer's coverage, masks and opacity"""
    bl_idname = "material.paint_output_add"
    bl_label = "Add Output Channel"
    bl_options = {'UNDO'}
    role: EnumProperty(name="Channel", items=[
        *((key, descriptor.label, "") for key, descriptor in BUILTIN.items()),
        ('user', "Custom Scalar", "Export an additional named data map")], options={'SKIP_SAVE'})
    label: StringProperty(name="Name", options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return bool(active_layer(context))

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "role")
        if self.role == 'user':
            self.layout.prop(self, "label")
        self.layout.label(text="Affects Preview Export and exported maps", icon='INFO')

    def execute(self, context):
        try:
            add_output(active_layer(context), self.role, self.label)
        except ValueError as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_remove_output(Operator):
    """Remove only this layer's contribution. Keep its input image"""
    bl_idname = "material.paint_output_remove"
    bl_label = "Remove Output Channel"
    bl_options = {'UNDO'}
    role: StringProperty()

    def execute(self, context):
        layer = active_layer(context)
        if not layer or self.role not in layer.material_outputs:
            return {'CANCELLED'}
        layer.material_outputs.remove(layer.material_outputs.find(self.role))
        return {'FINISHED'}


class MATERIAL_OT_inspect_output(Operator):
    """Inspect this evaluated material output, leaving the brush target unchanged"""
    bl_idname = "material.paint_output_inspect"
    bl_label = "Preview Output"
    bl_options = {'UNDO'}
    role: StringProperty()

    def execute(self, context):
        from .material_output import show_preview
        layer = active_layer(context)
        if not layer or self.role not in descriptors(layer.id_data.paint_stack):
            return {'CANCELLED'}
        try:
            show_preview(layer.id_data.paint_stack, self.role)
        except (ValueError, RuntimeError, MemoryError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_channels(layout, context, stack):
    layer = stack.active
    if stack.version != 2 or not layer:
        return
    for item in layer.material_outputs:
        box = layout.box()
        header = box.row(align=True)
        header.prop(item, "enabled", text=item.label)
        inspect = header.row(align=True)
        inspect.enabled = item.enabled
        inspect.operator("material.paint_output_inspect", icon='HIDE_OFF', text="").role = item.name
        header.operator("material.paint_output_remove", icon='X', text="").role = item.name
        if not item.enabled:
            continue
        row = box.column()
        row.prop(item, "source", expand=True)
        if item.source == 'IMAGE':
            row.template_ID(item, "image", open="image.open")
            if item.name == 'normal':
                row.prop(item, "convention")
        elif item.name == 'normal':
            row.prop(item, "vector")
        elif item.name == 'emission':
            row.prop(item, "color")
        else:
            row.prop(item, "scalar", text=item.label)
        if item.name == 'emission':
            row.prop(item, "energy")
        if item.name == 'normal':
            row.label(text="Combined with height at export", icon='INFO')
        if item.name == 'opacity':
            row.label(text="Controls surface transparency", icon='INFO')
        row.prop(item, "amount")
    layout.operator("material.paint_output_add", icon='ADD')
    if layer.material_outputs:
        layout.operator("material.paint_proof", text="Preview Export", icon='SHADING_RENDERED').channel = 'MATERIAL'


classes = (MaterialLayerOutput, MATERIAL_OT_add_output, MATERIAL_OT_remove_output, MATERIAL_OT_inspect_output)


def register(enable):
    from .paint_stack import MaterialPaintLayer
    if enable:
        MaterialPaintLayer.material_outputs = CollectionProperty(type=MaterialLayerOutput)
    else:
        del MaterialPaintLayer.material_outputs
