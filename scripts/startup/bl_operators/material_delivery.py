# SPDX-License-Identifier: GPL-2.0-or-later
"""User-editable per-material texture export templates. Each output owns its RGBA routes."""
from pathlib import Path
import re
import shutil
import struct
import tempfile

import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from .material_delivery_presets import MATERIAL_OT_export_preset

FORMATS = [('PNG8', "PNG · 8-bit", ""), ('PNG16', "PNG · 16-bit", ""),
           ('TGA', "TGA · 8-bit", "Uncompressed RGBA"), ('EXR', "EXR · 32-bit", "Float RGBA")]
SOURCES = [('constant', "Constant", ""), ('coverage', "Paint Coverage", ""),
           ('alpha', "Coverage × Opacity", ""), ('opacity', "Opacity", ""),
           ('roughness', "Roughness", ""), ('metallic', "Metallic", ""), ('ao', "Ambient Occlusion", ""),
           ('height', "Height", "Signed height"), ('bias', "Height 0–1", "Map −1 through +1 to 0 through 1"),
           ('user', "Custom Channel", "Enter the channel identifier")]
for _key, _title in [('color', "Base Color"), ('normal', "Normal"), ('emission', "Emission")]:
    SOURCES.extend((f"{_key}.{c}", f"{_title} · {c.upper()}", "") for c in 'rgb')


class MaterialExportRoute(bpy.types.PropertyGroup):
    source: EnumProperty(name="Source", items=SOURCES)
    custom: StringProperty(name="Channel", description="User channel key, e.g. user_wear")
    value: FloatProperty(name="Constant", default=1., soft_min=0., soft_max=1.)
    invert: BoolProperty(name="Invert", description="Use one minus the source value")


class MaterialExportMap(bpy.types.PropertyGroup):
    enabled: BoolProperty(name="Export", default=True)
    name: StringProperty(name="Map")
    format: EnumProperty(name="File Format", items=FORMATS, default='PNG16')
    encoding: EnumProperty(name="RGB Encoding", items=[
        ('LINEAR', "Linear / Data", "No transfer curve"), ('SRGB', "sRGB", "Apply the Rec. 709 sRGB curve to RGB")])
    alpha: EnumProperty(name="Alpha", items=[
        ('STRAIGHT', "Straight / Packed", "Independent RGB and alpha"),
        ('PREMUL', "Premultiplied", "Multiply linear RGB by the routed alpha"),
        ('OPAQUE', "Opaque", "Use an alpha of one")])
    routes: CollectionProperty(type=MaterialExportRoute)


class MaterialExportTemplate(bpy.types.PropertyGroup):
    source: EnumProperty(name="Source", items=[
        ('PAINT', "Paint Only", "Paint stack on transparent black"),
        ('MATERIAL', "Material Channels", "Composite over the original constant Principled colors and values"),
        ('BAKE', "Bake Shader", "Render the connected surface to an RGB image in an isolated Cycles scene")])
    pass_type: EnumProperty(name="Bake Pass", items=[
        ('COMBINED', "Combined", "Surface color under a neutral white environment"),
        ('EMIT', "Emission", "Unlit emission color")])
    pattern: StringProperty(name="File Name", default="{set}_{map}.{udim}",
                            description="Use {object}, {set}, {map} or {udim}. Extension is automatic")
    convention: EnumProperty(name="Normal Format", items=[
        ('OPENGL', "OpenGL (+Y)", ""), ('DIRECTX', "DirectX (−Y)", "")])
    padding: IntProperty(name="Edge Padding", min=0, max=64, subtype='PIXEL',
                         description="Extend RGB outside coverage and leave alpha intact")
    maps: CollectionProperty(type=MaterialExportMap)
    index: IntProperty(name="Output", min=0)


def add(template, name, sources=('color.r', 'color.g', 'color.b', 'alpha'), *, fmt='PNG16',
        encoding='LINEAR', alpha='STRAIGHT'):
    if len(sources) != 4:
        raise ValueError("Provide four RGBA routes")
    item = template.maps.add()
    item.name, item.format, item.encoding, item.alpha = name, fmt, encoding, alpha
    for value in sources:
        route = item.routes.add()
        if isinstance(value, str):
            route.invert = value.startswith('!')
            route.source = value.lstrip('!')
        else:
            route.value = value
    return item


def copy(template, target):
    if target == template:
        return
    target.pattern, target.convention, target.padding = template.pattern, template.convention, template.padding
    target.source, target.pass_type = template.source, template.pass_type
    target.maps.clear()
    target.index = template.index
    for item in template.maps:
        new = add(target, item.name, fmt=item.format, encoding=item.encoding, alpha=item.alpha)
        new.enabled = item.enabled
        for src, dst in zip(item.routes, new.routes):
            dst.source, dst.custom, dst.value, dst.invert = src.source, src.custom, src.value, src.invert


def filename(stack, item, tile):
    """Expand a closed token vocabulary. No path components or Python format field traversal."""
    pattern = stack.template.pattern.strip()
    values = {'set': stack.id_data.name, 'map': item.name, 'object': stack.source_object.name, 'udim': str(tile)}
    if not pattern or not item.name.strip() or '/' in pattern or '\\' in pattern or '..' in pattern:
        raise ValueError("Enter a map and a filename without directories")
    if any(v not in values for v in re.findall(r'{([^{}]*)}', pattern)) or re.search(
            r'[{}]', re.sub(r'{[^{}]*}', '', pattern)):
        raise ValueError("Use only {set}, {map}, {object} and {udim} in filenames")
    name = re.sub(r'{([^{}]*)}', lambda m: values[m.group(1)], pattern)
    name = re.sub(r'[^a-zA-Z0-9._-]+', '_', name).strip('._ ')
    if not name or len(name) > 180 or name.split('.')[0].upper() in {
            'NUL', 'CON', 'PRN', 'AUX', *(f"{s}{n}" for s in ('LPT', 'COM') for n in range(1, 10))}:
        raise ValueError("Choose a portable filename up to 180 characters")
    return name + "." + ('png' if item.format.startswith('PNG') else item.format.lower())


def inputs(stack, tile):
    from . import material_output
    from .paint_export import tangent_normal
    from .paint_maps import map_values
    from .material_bake import map_key
    from . import material_delivery_sources as sources
    if stack.template.source == 'BAKE':
        return sources.bake(bpy.context, stack, tile)
    fields = (sources.evaluated(stack, tile) if stack.template.source == 'MATERIAL'
              else material_output.evaluate_tile(stack, tile))
    channels = {}
    for key, (values, alpha) in fields.items():
        if key in {'color', 'roughness', 'metallic', 'height'}:
            values = np.divide(values, alpha, out=np.zeros_like(values), where=alpha > 0)
        channels[key] = values
    coverage = fields['color'][1]
    channels.setdefault('coverage', coverage)
    channels['alpha'] = coverage * channels.get('opacity', 1.)
    channels['bias'] = channels['height']*.5+.5
    if 'normal' not in channels:
        channels['normal'] = tangent_normal(fields['height'][0], stack.normal_convention, stack.normal_strength)
    if stack.normal_convention != stack.template.convention:
        channels['normal'] = channels['normal'].copy()
        channels['normal'][..., 1] = 1-channels['normal'][..., 1]
    if 'ao' not in channels and stack.maps.get(map_key('AO', tile)):
        ao = map_values(stack, 'AO', tile)
        channels['ao'] = 1+(ao[..., :1]-1)*ao[..., 3:]
    return channels


def routed(template, item, fields):
    from .material_bake_tiles import dilate
    cover = fields['coverage']
    rgba = np.ones((*cover.shape[:2], 4), np.float32)
    if len(item.routes) != 4:
        raise ValueError(f"{item.name}: restore all four channel routes")
    for i, route in enumerate(item.routes):
        if i == 3 and item.alpha == 'OPAQUE':
            continue
        key = route.custom if route.source == 'user' else route.source
        role, _, channel = key.partition('.')
        if role == 'constant':
            plane = route.value
        elif role in fields and channel in {'', 'r', 'g', 'b'}:
            index = 'rgb'.index(channel) if channel else 0
            if index >= fields[role].shape[-1]:
                raise ValueError(f"{item.name}: unavailable channel {key}")
            plane = fields[role][..., index]
        elif role in {'ao', 'opacity'}:
            plane = 1.
        elif role == 'emission':
            plane = 0.
        else:
            raise ValueError(f"{item.name}: missing channel {key}")
        rgba[..., i] = 1-plane if route.invert else plane
    if template.padding:
        alpha = rgba[..., 3].copy()
        rgba[..., 3] = cover[..., 0]
        rgba = dilate({1001: rgba}, 1001, template.padding)
        rgba[..., 3] = alpha
    if item.alpha == 'PREMUL':
        rgba[..., :3] *= rgba[..., 3:]
    if item.encoding == 'SRGB':
        rgb = rgba[..., :3]
        rgb[:] = np.where(rgb <= .0031308, 12.92*rgb, 1.055*np.maximum(rgb, 0.)**(1/2.4)-.055)
    if not np.isfinite(rgba).all():
        raise ValueError(f"{item.name}: invalid pixels")
    return rgba


def write(path, item, rgba):
    from .paint_export import save_exr, save_png
    warning = ""
    if path.exists():
        raise ValueError(f"{path.name}: file already exists")
    if item.format == 'EXR':
        save_exr(path, rgba[..., :3], rgba[..., 3:])
        return warning
    if np.min(rgba) < 0 or np.max(rgba) > 1:
        warning = f"{path.name}: values outside 0–1 clipped. Choose linear EXR to retain the range"
    if item.format == 'TGA':
        h, w = rgba.shape[:2]
        with path.open('xb') as file:
            file.write(struct.pack('<BBBHHBHHHHBB', 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 8))
            for row in rgba:
                file.write(np.rint(np.clip(row[:, [2, 1, 0, 3]], 0, 1)*255).astype('u1').tobytes())
    else:
        save_png(path, 'encoded', rgba[..., :3], rgba[..., 3:], bits=8 if item.format == 'PNG8' else 16,
                 srgb=item.encoding == 'SRGB')
    return warning


def export(stack, parent):
    from .material_output import validate_output
    from .paint_stack import tile_numbers
    from .material_delivery_sources import preflight
    validate_output(stack, bpy.context)
    preflight(stack)
    items = [m for m in stack.template.maps if m.enabled]
    if not items:
        raise ValueError("Add or enable at least one output")
    directory = Path(tempfile.mkdtemp(prefix="Textures_", dir=parent))
    warnings = []
    try:
        for tile in tile_numbers(stack):
            fields = inputs(stack, tile)
            for item in items:
                path = directory / filename(stack, item, tile)
                warning = write(path, item, routed(stack.template, item, fields))
                if warning:
                    warnings.append(warning)
        return directory, warnings
    except Exception:
        shutil.rmtree(directory)
        raise


class MATERIAL_OT_export_template(bpy.types.Operator):
    """Export the active set using its editable file and channel assignments"""
    bl_idname = "material.export_template"
    bl_label = "Export Textures"
    directory: StringProperty(name="Directory", subtype='DIR_PATH')

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, 'active_material', None)
        return bool(mat and mat.paint_stack.version == 2)

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            if not self.directory:
                return {'CANCELLED'}
            path, warnings = export(context.object.active_material.paint_stack, bpy.path.abspath(self.directory))
        except (ValueError, RuntimeError, OSError, MemoryError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        for warning in warnings:
            self.report({'WARNING'}, warning)
        self.report({'INFO'}, f"Exported textures to {path}")
        return {'FINISHED'}


class MATERIAL_OT_template_map(bpy.types.Operator):
    """Edit the list of files exported by this texture set"""
    bl_idname = "material.template_map"
    bl_label = "Edit Output Maps"
    bl_options = {'UNDO'}
    action: EnumProperty(items=[('ADD', "Add Output", ""), ('REMOVE', "Remove Output", "")])

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_export_template.poll(context)

    def execute(self, context):
        template = context.object.active_material.paint_stack.template
        if self.action == 'ADD':
            n = len(template.maps)+1
            while any(m.name == f"Map{n}" for m in template.maps):
                n += 1
            add(template, f"Map{n}", encoding='SRGB')
            template.index = len(template.maps)-1
        elif template.index < len(template.maps):
            template.maps.remove(template.index)
            template.index = max(0, template.index-1)
        else:
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_UL_export_maps(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, 'enabled', text="")
        layout.prop(item, 'name', text="", emboss=False, translate=False)
        layout.label(text=item.format, translate=False)


def draw(layout, stack):
    template = stack.template
    layout.prop(template, 'source')
    if template.source == 'BAKE':
        layout.prop(template, 'pass_type')
        layout.label(text="RGB only · use the Unlit preset", icon='INFO')
    layout.operator_menu_enum('material.export_preset', 'preset', text='Apply Preset', icon='PRESET')
    layout.prop(template, 'pattern')
    layout.label(text="{object}   {set}   {map}   {udim}", translate=False)
    row = layout.row()
    row.prop(template, 'padding')
    row.prop(template, 'convention', text="")
    row = layout.row()
    row.template_list("MATERIAL_UL_export_maps", "", template, "maps", template, "index", rows=3)
    col = row.column(align=True)
    col.operator("material.template_map", text="", icon='ADD').action = 'ADD'
    if template.index >= len(template.maps):
        layout.label(text="Add an output to route RGBA channels", icon='INFO')
        return
    col.operator("material.template_map", text="", icon='REMOVE').action = 'REMOVE'
    item = template.maps[template.index]
    row = layout.row(align=True)
    row.prop(item, 'format', text="")
    row.prop(item, 'encoding', text="")
    layout.prop(item, 'alpha')
    if item.format != 'EXR':
        layout.label(text="Values outside 0–1 will be clipped", icon='INFO')
    for name, route in zip("RGBA", item.routes):
        row = layout.row(align=True)
        row.enabled = name != 'A' or item.alpha != 'OPAQUE'
        row.prop(route, 'source', text=name)
        if route.source == 'constant':
            row.prop(route, 'value', text="")
        if route.source == 'user':
            row.prop(route, 'custom', text="")
        row.prop(route, 'invert', text="", icon='ARROW_LEFTRIGHT')


class MATERIAL_PT_export_template(bpy.types.Panel):
    bl_idname = "MATERIAL_PT_export_template"
    bl_label = "Output Template"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_ui_units_x = 20
    bl_options = {'INSTANCED'}

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_export_template.poll(context)

    def draw(self, context):
        stack = context.object.active_material.paint_stack
        draw(self.layout, stack)
        self.layout.operator('material.export_template', icon='EXPORT')


classes = (MaterialExportRoute, MaterialExportMap, MaterialExportTemplate, MATERIAL_OT_template_map,
           MATERIAL_OT_export_preset,
           MATERIAL_UL_export_maps, MATERIAL_PT_export_template, MATERIAL_OT_export_template)
