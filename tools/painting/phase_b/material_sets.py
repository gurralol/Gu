# SPDX-License-Identifier: GPL-2.0-or-later
"""Texture sets are existing paint materials bound to objects. A repeated slot is one set."""
from contextlib import contextmanager

import bpy
import numpy as np
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, IntProperty, PointerProperty


def sets(context, scope='OBJECT', *, checked=False, include_empty=False):
    """Enumerate in deterministic slot order with the active object first."""
    obj = context.object
    objects = [obj]
    if scope == 'SELECTED':
        objects.extend(sorted((o for o in context.selected_objects if o != obj), key=lambda o: o.name))
    seen = set()
    for owner in objects:
        if not owner or owner.type != 'MESH':
            continue
        indices = [owner.active_material_index] if scope == 'ACTIVE' else range(len(owner.material_slots))
        for index in indices:
            if index >= len(owner.material_slots):
                continue
            mat = owner.material_slots[index].material
            if not mat or mat in seen:
                continue
            stack = mat.paint_stack
            if not include_empty and stack.version != 2:
                continue
            if checked and not stack.delivery.enabled:
                continue
            seen.add(mat)
            yield owner, index, stack


@contextmanager
def activate(context, owner, index):
    old = owner.active_material_index
    try:
        owner.active_material_index = index
        with context.temp_override(object=owner, active_object=owner):
            yield owner.active_material.paint_stack
    finally:
        owner.active_material_index = old


def lock(options, context):
    from .material_layers import lock as update
    for layer in options.id_data.paint_stack.layers:
        update(layer, context)


ROLES = [('color', "Base Color", ""), ('metallic', "Metallic", ""), ('roughness', "Roughness", ""),
         ('height', "Height", ""), ('normal', "Normal", ""), ('opacity', "Opacity", ""),
         ('ao', "Ambient Occlusion", ""), ('emission', "Emission", "")]


class MaterialSetOverride(bpy.types.PropertyGroup):
    role: EnumProperty(name="Channel", items=ROLES)
    image: PointerProperty(name="Override", type=bpy.types.Image)
    enabled: BoolProperty(name="Use Override", default=True)


class MaterialSetOptions(bpy.types.PropertyGroup):
    enabled: BoolProperty(name="Include in Batch", default=True)
    locked: BoolProperty(name="Lock Set Painting", description="Protect the paint canvases of this set", update=lock)
    overrides: CollectionProperty(type=MaterialSetOverride)


def apply_overrides(stack, tile, fields):
    """Local overrides replace the finished channel, without touching painting or mesh bakes."""
    from .material_channels import normalize, read_texture
    if not stack.delivery.overrides:
        return fields
    full = np.ones((stack.resolution, stack.resolution, 1), np.float32)
    used = set()
    for item in stack.delivery.overrides:
        if not item.enabled:
            continue
        role = item.role
        if role in used:
            raise ValueError(f"{stack.id_data.name}: remove duplicate {role} overrides")
        used.add(role)
        if not item.image or item.image.is_missing:
            raise ValueError(f"{stack.id_data.name}: select an image for the {role} override")
        if role not in {'color', 'emission'} and not item.image.colorspace_settings.is_data:
            raise ValueError(f"{item.image.name}: choose Non-Color for {role}")
        pixels = read_texture(item.image, stack.resolution, tile)
        if role == 'color':
            alpha = pixels[..., 3:]
            rgb = pixels[..., :3]
            if item.image.alpha_mode != 'PREMUL':
                rgb = rgb*alpha
            fields[role] = rgb, alpha
        elif role == 'normal':
            # Interpret incoming normals in the set's chosen export convention.
            fields[role] = normalize(pixels[..., :3]*2-1)*.5+.5, full
        else:
            fields[role] = pixels[..., :3 if role == 'emission' else 1], full
    return fields


def status(stack, obj):
    from .material_stack_v2 import issues
    native = stack.id_data.native_paint
    if native.version:
        return "Native Paint (Beta)" if native.is_valid else "Check native paint data"
    if not stack.version:
        return "Set up painting"
    if stack.version != 2:
        return "Convert classic stack"
    if stack.source_object != obj:
        return "Make a local paint copy"
    if not obj.data.uv_layers.active or obj.data.uv_layers.active.name != stack.uv_map:
        return "Restore UV map " + stack.uv_map
    reason = next(issues(stack), None)
    if reason:
        return reason
    if any(entry.stale for entry in stack.maps):
        return "Check mesh maps"
    for item in stack.delivery.overrides:
        if item.enabled and not item.image:
            return f"Missing {item.role} override"
    return "Paint locked" if stack.delivery.locked else "Ready"


class MATERIAL_OT_set_batch(bpy.types.Operator):
    """Apply settings only to checked material sets on this object"""
    bl_idname = "material.set_batch"
    bl_label = "Edit Texture Sets"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[('SETUP', "Initialize Checked Sets", "Create native single-tile paint canvases"),
                                ('LEGACY', "Initialize Legacy Sets", "Create editable shader stacks"),
                                ('COPY', "Copy Output Settings", "Copy format, preset and normal options from active"),
                                ('LOCK', "Lock Paint", ""), ('UNLOCK', "Unlock Paint", "")])

    @classmethod
    def poll(cls, context):
        return bool(context.object and context.object.type == 'MESH')

    def execute(self, context):
        from .paint_stack import principled
        from .material_stack_v2 import tile_ids
        setup = self.action in {'SETUP', 'LEGACY'}
        jobs = list(sets(context, checked=True, include_empty=setup))
        if setup:
            jobs = [job for job in jobs if not job[2].version and not job[2].id_data.native_paint.version]
        if not jobs:
            self.report({'WARNING'}, "Check at least one eligible set")
            return {'CANCELLED'}
        source = getattr(context.object.active_material, 'paint_stack', None)
        if self.action == 'COPY' and (not source or source.version != 2):
            self.report({'WARNING'}, "Activate an editable paint stack to copy settings")
            return {'CANCELLED'}
        try:
            for obj, index, stack in jobs:
                mat = stack.id_data
                if not mat.is_editable:
                    raise ValueError(f"{mat.name}: make a local copy first")
                if self.action == 'SETUP':
                    if stack.layers or mat.override_library or not obj.is_editable or not obj.data.uv_layers.active:
                        raise ValueError(f"{mat.name}: use a new local material and active UVs")
                    if stack.custom_tiles or stack.tile_count != 1:
                        raise ValueError(f"{mat.name}: native setup requires a single tile")
                elif self.action == 'LEGACY':
                    if stack.layers or not principled(mat) or not obj.data.uv_layers.active:
                        raise ValueError(f"{mat.name}: check the Principled shader and active UVs")
                    tile_ids(stack)
            for obj, index, stack in jobs:
                if setup:
                    with activate(context, obj, index):
                        if self.action == 'SETUP':
                            result = bpy.ops.paint.native_layer(action='START', resolution=stack.resolution)
                        else:
                            result = bpy.ops.material.paint_stack_setup(editable=True)
                        if result != {'FINISHED'}:
                            raise ValueError(f"{stack.id_data.name}: setup failed")
                elif self.action == 'COPY':
                    from .material_delivery import copy
                    copy(source.template, stack.template)
                    for key in ('export_format', 'export_preset', 'normal_strength', 'normal_convention'):
                        setattr(stack, key, getattr(source, key))
                else:
                    stack.delivery.locked = self.action == 'LOCK'
        except (ValueError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Updated {len(jobs)} texture sets")
        return {'FINISHED'}


class MATERIAL_OT_set_override(bpy.types.Operator):
    """Override a preview and export channel with an image, keeping the paint intact"""
    bl_idname = "material.set_override"
    bl_label = "Override Output"
    bl_options = {'UNDO'}
    role: EnumProperty(name="Channel", items=ROLES)
    remove: IntProperty(default=-1, options={'SKIP_SAVE'})

    def execute(self, context):
        stack = context.object.active_material.paint_stack
        entries = stack.delivery.overrides
        if self.remove >= 0:
            if self.remove >= len(entries):
                return {'CANCELLED'}
            entries.remove(self.remove)
        else:
            if any(item.role == self.role for item in entries):
                self.report({'WARNING'}, "This channel already has an override")
                return {'CANCELLED'}
            entries.add().role = self.role
        return {'FINISHED'}


def draw_sets(layout, context):
    obj = context.object
    options = dict(include_empty=True)
    if not obj or not obj.active_material:
        return
    active = obj.active_material.paint_stack
    for _, index, stack in sets(context, **options):
        mat = stack.id_data
        row = layout.row(align=True)
        row.prop(stack.delivery, 'enabled', text="")
        op = row.operator('wm.context_set_int', text=mat.name, translate=False, depress=active == stack)
        op.data_path, op.value = 'object.active_material_index', index
        if mat.native_paint.version:
            row.label(text=f"{mat.native_paint.resolution} px")
        elif stack.version:
            row.label(text=f"{stack.resolution} px · {stack.tile_count} tile" + ("s" if stack.tile_count > 1 else ""))
            row.prop(stack.delivery, 'locked', text="", icon='LOCKED' if stack.delivery.locked else 'UNLOCKED')
        else:
            row.prop(stack, 'resolution', text="")
        row.label(text=status(stack, obj), translate=False)
    if any(not s.version and not s.id_data.native_paint.version for _, _, s in sets(context, **options)):
        layout.operator("material.set_batch", text="Set Up Checked Sets (Beta)").action = 'SETUP'
    if any(s.version == 2 for _, _, s in sets(context, **options)):
        row = layout.row(align=True)
        row.operator("material.set_batch", text="Lock", icon='LOCKED').action = 'LOCK'
        row.operator("material.set_batch", text="Unlock", icon='UNLOCKED').action = 'UNLOCK'
        row.operator("material.set_batch", text="Copy Output Settings", icon='COPYDOWN').action = 'COPY'
        layout.operator("material.paint_all_slots", text="Use Active Layers for Projection", icon='TPAINT_HLT')
    if active.version == 2:
        layout.separator()
        layout.label(text=f"{obj.active_material.name} · Preview and Export Overrides", translate=False)
        draw_overrides(layout, active)


def draw_overrides(layout, active):
    for i, item in enumerate(active.delivery.overrides):
        row = layout.row(align=True)
        row.prop(item, 'enabled', text="")
        row.label(text=dict((k, v) for k, v, _ in ROLES)[item.role])
        row.prop(item, 'image', text="")
        row.operator('material.set_override', text="", icon='X').remove = i
    layout.operator_menu_enum("material.set_override", "role", text="Add Map Override", icon='ADD')


class MATERIAL_PT_texture_sets(bpy.types.Panel):
    bl_idname = "MATERIAL_PT_texture_sets"
    bl_label = "Texture Sets"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_ui_units_x = 25
    bl_options = {'INSTANCED'}

    def draw(self, context):
        draw_sets(self.layout, context)


classes = (MaterialSetOverride, MaterialSetOptions, MATERIAL_OT_set_batch, MATERIAL_OT_set_override,
           MATERIAL_PT_texture_sets)
