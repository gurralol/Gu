# SPDX-FileCopyrightText: 2009-2023 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

import bpy
from bpy.types import Menu, Panel, UIList
from bpy.app.translations import contexts as i18n_contexts, pgettext_iface as iface_
from rna_prop_ui import PropertyPanel
from bpy_extras.node_utils import find_node_input

from bl_ui.space_properties import PropertiesAnimationMixin


class MATERIAL_MT_context_menu(Menu):
    bl_label = "Material Specials"

    def draw(self, _context):
        layout = self.layout

        layout.operator("material.copy", icon='COPYDOWN')
        layout.operator("object.material_slot_copy")
        layout.operator("material.paste", icon='PASTEDOWN')
        layout.operator("object.material_slot_remove_unused")
        layout.operator("object.material_slot_remove_all")


class MATERIAL_UL_matslots(UIList):

    def draw_item(self, _context, layout, _data, item, icon, _active_data, _active_propname, _index):
        # assert(isinstance(item, bpy.types.MaterialSlot)
        # ob = data
        slot = item
        ma = slot.material

        layout.context_pointer_set("id", ma)
        layout.context_pointer_set("material_slot", slot)

        if ma:
            layout.prop(ma, "name", text="", emboss=False, icon_value=icon)
        else:
            layout.label(text="", icon_value=icon)


class MaterialButtonsPanel:
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "material"
    # COMPAT_ENGINES must be defined in each subclass, external engines can add themselves here

    @classmethod
    def poll(cls, context):
        mat = context.material
        return mat and (context.engine in cls.COMPAT_ENGINES) and not mat.grease_pencil


class MATERIAL_PT_preview(MaterialButtonsPanel, Panel):
    bl_label = "Preview"
    bl_options = {'DEFAULT_CLOSED'}
    COMPAT_ENGINES = {'BLENDER_EEVEE'}

    def draw(self, context):
        self.layout.template_preview(context.material)


class MATERIAL_PT_custom_props(MaterialButtonsPanel, PropertyPanel, Panel):
    COMPAT_ENGINES = {
        'BLENDER_RENDER',
        'BLENDER_EEVEE',
        'BLENDER_WORKBENCH',
    }
    _context_path = "material"
    _property_type = bpy.types.Material


class EEVEE_MATERIAL_PT_context_material(MaterialButtonsPanel, Panel):
    bl_label = ""
    bl_context = "material"
    bl_options = {'HIDE_HEADER'}
    COMPAT_ENGINES = {
        'BLENDER_EEVEE',
        'BLENDER_WORKBENCH',
    }

    @classmethod
    def poll(cls, context):
        ob = context.object
        mat = context.material

        if mat and mat.grease_pencil:
            return False
        if ob and ob.type == 'GREASEPENCIL':
            return False

        return (
            (ob or mat) and
            (context.engine in cls.COMPAT_ENGINES)
        )

    def draw(self, context):
        layout = self.layout

        mat = context.material
        ob = context.object
        slot = context.material_slot
        space = context.space_data

        if ob:
            is_sortable = len(ob.material_slots) > 1
            rows = 3
            if is_sortable:
                rows = 5

            row = layout.row()

            row.template_list("MATERIAL_UL_matslots", "", ob, "material_slots", ob, "active_material_index", rows=rows)

            col = row.column(align=True)
            col.operator("object.material_slot_add", icon='ADD', text="")
            col.operator("object.material_slot_remove", icon='REMOVE', text="")

            col.separator()

            col.menu("MATERIAL_MT_context_menu", icon='DOWNARROW_HLT', text="")

            if is_sortable:
                col.separator()

                col.operator("object.material_slot_move", icon='TRIA_UP', text="").direction = 'UP'
                col.operator("object.material_slot_move", icon='TRIA_DOWN', text="").direction = 'DOWN'

        row = layout.row()

        if ob:
            row.template_ID(ob, "active_material", new="material.new")

            if slot:
                row.prop(slot, "link", icon_only=True)

            if ob.mode == 'EDIT':
                row = layout.row(align=True)
                row.operator("object.material_slot_assign", text="Assign")
                if ob.type != 'FONT':
                    row.operator("object.material_slot_select", text="Select")
                    row.operator("object.material_slot_deselect", text="Deselect")

        elif mat:
            row.template_ID(space, "pin_id")


def panel_node_draw(layout, ntree, _output_type, input_name):
    node = ntree.get_output_node('EEVEE')

    if node:
        input = find_node_input(node, input_name)
        if input:
            layout.template_node_view(ntree, node, input)
        else:
            layout.label(text="Incompatible output node")
    else:
        layout.label(text="No output node")


class EEVEE_MATERIAL_PT_surface(MaterialButtonsPanel, Panel):
    bl_label = "Surface"
    bl_context = "material"
    COMPAT_ENGINES = {'BLENDER_EEVEE'}

    def draw(self, context):
        layout = self.layout

        mat = context.material

        layout.use_property_split = True
        panel_node_draw(layout, mat.node_tree, 'OUTPUT_MATERIAL', "Surface")


class EEVEE_MATERIAL_PT_volume(MaterialButtonsPanel, Panel):
    bl_label = "Volume"
    bl_translation_context = i18n_contexts.id_id
    bl_context = "material"
    bl_options = {'DEFAULT_CLOSED'}
    COMPAT_ENGINES = {'BLENDER_EEVEE'}

    @classmethod
    def poll(cls, context):
        engine = context.engine
        mat = context.material
        return mat and (engine in cls.COMPAT_ENGINES) and not mat.grease_pencil

    def draw(self, context):
        layout = self.layout

        layout.use_property_split = True

        mat = context.material

        panel_node_draw(layout, mat.node_tree, 'OUTPUT_MATERIAL', "Volume")


class EEVEE_MATERIAL_PT_displacement(MaterialButtonsPanel, Panel):
    bl_label = "Displacement"
    bl_context = "material"
    bl_options = {'DEFAULT_CLOSED'}
    COMPAT_ENGINES = {'BLENDER_EEVEE'}

    @classmethod
    def poll(cls, context):
        engine = context.engine
        mat = context.material
        return mat and (engine in cls.COMPAT_ENGINES) and not mat.grease_pencil

    def draw(self, context):
        layout = self.layout

        layout.use_property_split = True

        mat = context.material

        panel_node_draw(layout, mat.node_tree, 'OUTPUT_MATERIAL', "Displacement")


class EEVEE_MATERIAL_PT_thickness(MaterialButtonsPanel, Panel):
    bl_label = "Thickness"
    bl_translation_context = i18n_contexts.id_material
    bl_context = "material"
    bl_options = {'DEFAULT_CLOSED'}
    COMPAT_ENGINES = {'BLENDER_EEVEE'}

    @classmethod
    def poll(cls, context):
        engine = context.engine
        mat = context.material
        return mat and (engine in cls.COMPAT_ENGINES) and not mat.grease_pencil

    def draw(self, context):
        layout = self.layout

        layout.use_property_split = True

        mat = context.material

        panel_node_draw(layout, mat.node_tree, 'OUTPUT_MATERIAL', "Thickness")


def draw_material_surface_settings(layout, mat, is_eevee=True):
    col = layout.column(heading="Backface Culling")
    col.prop(mat, "use_backface_culling", text="Camera")
    col.prop(mat, "use_backface_culling_shadow", text="Shadow")
    col.prop(mat, "use_backface_culling_lightprobe_volume", text="Light Probe Volume")

    col = layout.column(align=True)

    if is_eevee:
        col.prop(mat, "displacement_method", text="Displacement")
        col = col.column(align=True)

    # NOTE: "max_vertex_displacement" also drives the max offset when using Shadow Ray-cast with a custom Position.
    col.enabled = mat.displacement_method != 'BUMP' or is_eevee

    # Clarify that this is for displacement if the displacement method setting is not above.
    max_diplacement_text = "Max Distance" if is_eevee else "Max Displacement"
    col.prop(mat, "max_vertex_displacement", text=max_diplacement_text)

    if mat.displacement_method == 'DISPLACEMENT':
        layout.label(text="Unsupported displacement method", icon='STATUS_ERROR')

    if is_eevee:
        layout.prop(mat, "use_transparent_shadow")

    col = layout.column()
    col.prop(mat, "surface_render_method", text="Render Method")
    if mat.surface_render_method == 'BLENDED':
        col.prop(mat, "use_transparency_overlap", text="Transparency Overlap")
    elif mat.surface_render_method == 'DITHERED':
        col.prop(mat, "use_raytrace_refraction", text="Raytraced Transmission")

    col = layout.column()
    col.prop(mat, "thickness_mode", text="Thickness")
    if mat.surface_render_method == 'DITHERED':
        col.prop(mat, "use_thickness_from_shadow", text="From Shadow")


def draw_material_volume_settings(layout, mat, is_eevee=True):
    layout.prop(mat, "volume_intersection_method", text="Intersection" if is_eevee else "Volume Intersection")


def draw_material_settings(self, context):
    layout = self.layout
    layout.use_property_split = True
    layout.use_property_decorate = False

    mat = context.material

    draw_material_surface_settings(layout, mat, False)
    draw_material_volume_settings(layout, mat, False)


class EEVEE_MATERIAL_PT_viewport_settings(MaterialButtonsPanel, Panel):
    bl_label = "Settings"
    bl_context = "material"
    bl_parent_id = "MATERIAL_PT_viewport"
    COMPAT_ENGINES = {'BLENDER_RENDER'}

    def draw(self, context):
        draw_material_settings(self, context)


class EEVEE_MATERIAL_PT_settings(MaterialButtonsPanel, Panel):
    bl_label = "Settings"
    bl_context = "material"
    COMPAT_ENGINES = {'BLENDER_EEVEE'}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False

        mat = context.material

        layout.prop(mat, "pass_index")


class EEVEE_MATERIAL_PT_settings_surface(MaterialButtonsPanel, Panel):
    bl_label = "Surface"
    bl_context = "material"
    bl_parent_id = "EEVEE_MATERIAL_PT_settings"
    COMPAT_ENGINES = {'BLENDER_EEVEE'}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False

        mat = context.material

        draw_material_surface_settings(layout, mat)


class EEVEE_MATERIAL_PT_settings_volume(MaterialButtonsPanel, Panel):
    bl_label = "Volume"
    bl_context = "material"
    bl_parent_id = "EEVEE_MATERIAL_PT_settings"
    COMPAT_ENGINES = {'BLENDER_EEVEE'}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False

        mat = context.material

        draw_material_volume_settings(layout, mat)


class MATERIAL_PT_viewport(MaterialButtonsPanel, Panel):
    bl_label = "Viewport Display"
    bl_context = "material"
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 10

    @classmethod
    def poll(cls, context):
        mat = context.material
        return mat and not mat.grease_pencil

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True

        mat = context.material

        col = layout.column()
        col.prop(mat, "diffuse_color", text="Color")
        col.prop(mat, "metallic")
        col.prop(mat, "roughness")


class MATERIAL_PT_lineart(MaterialButtonsPanel, Panel):
    bl_label = "Line Art"
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 10

    @classmethod
    def poll(cls, context):
        mat = context.material
        return mat and not mat.grease_pencil

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True

        mat = context.material
        lineart = mat.lineart

        layout.prop(lineart, "use_material_mask", text="Material Mask")

        col = layout.column(align=True)
        col.active = lineart.use_material_mask
        row = col.row(align=True, heading="Masks")
        for i in range(8):
            row.prop(lineart, "use_material_mask_bits", text=" ", index=i, toggle=True)
            if i == 3:
                row = col.row(align=True)

        row = layout.row(align=True, heading="Custom Occlusion")
        row.prop(lineart, "mat_occlusion", text="Levels")

        row = layout.row(heading="Intersection Priority")
        row.prop(lineart, "use_intersection_priority_override", text="")
        subrow = row.row()
        subrow.active = lineart.use_intersection_priority_override
        subrow.prop(lineart, "intersection_priority", text="")


class MATERIAL_PT_animation(MaterialButtonsPanel, Panel, PropertiesAnimationMixin):
    COMPAT_ENGINES = {
        'BLENDER_RENDER',
        'BLENDER_EEVEE',
        'BLENDER_WORKBENCH',
    }

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False

        # MaterialButtonsPanel.poll ensures this is not None.
        material = context.material

        col = layout.column(align=True)
        col.label(text="Material")
        self.draw_action_and_slot_selector(context, col, material)

        if node_tree := material.node_tree:
            col = layout.column(align=True)
            col.label(text="Shader Node Tree")
            self.draw_action_and_slot_selector(context, col, node_tree)


def native_selection(stack):
    selected = stack.entries.get(stack.active_uid)
    while selected and selected.kind not in {'LAYER', 'GROUP'}:
        selected = stack.entries.get(selected.parent_uid)
    return selected


_NATIVE_FILTERS = {
    'FILL': ("Value",), 'LEVELS': ("Black", "White", "Gamma"),
    'COLOR': ("Exposure", "Contrast", "Saturation"),
    'CURVE': (),
    'BLUR': ("Radius",), 'SHARPEN': ("Radius", "Amount"),
}


_NATIVE_GENERATORS = {
    'NOISE': "Noise", 'SCRATCH': "Scratches", 'SKIN': "Skin Variation", 'PORES': "Pores",
    'VEINS': "Veins", 'RIDGES': "Scale Ridges", 'WEAVE': "Fabric Weave", 'WOOD': "Wood Grain",
}


class MATERIAL_MT_native_generator(Menu):
    bl_label = "Add Procedural Mask"

    def draw(self, context):
        stack = context.object.active_material.native_paint
        layer = native_selection(stack)
        if not layer or layer.kind != 'LAYER':
            return
        for kind, label in _NATIVE_GENERATORS.items():
            op = self.layout.operator('paint.native_layer', text=label)
            op.action, op.uid, op.effect = 'GENERATOR', layer.uid, kind


class MATERIAL_MT_native_revision(Menu):
    bl_label = "Update Asset Settings"

    def draw(self, context):
        mat = context.object.active_material
        key = "_gu_native_asset_v1"
        current = mat.get(key)
        if not hasattr(current, 'get'):
            return
        revision = current.get("revision")
        if not isinstance(revision, int):
            return
        found = False
        for other in bpy.data.materials:
            base = other.get(key)
            if other == mat or not hasattr(base, 'get'):
                continue
            version = base.get("revision")
            if not isinstance(version, int) or version <= revision:
                continue
            first = base.get("0")
            local = current.get("0")
            if not hasattr(first, 'get') or not hasattr(local, 'get') or first.get("uid") != local.get("uid"):
                continue
            op = self.layout.operator('paint.native_layer', text=f"{other.name} · v{version}")
            op.action, op.asset_material_uid = 'UPDATE_ASSET', other.session_uid
            found = True
        if not found:
            self.layout.label(text="Append a newer asset revision first")


class MATERIAL_MT_native_pattern_layer(Menu):
    bl_label = "Add Pattern Layer"

    def draw(self, context):
        from bl_operators.surface_patterns import KINDS
        selected = native_selection(context.object.active_material.native_paint)
        parent = selected.uid if selected and selected.kind == 'GROUP' else ""
        for key, label, _ in KINDS:
            if key not in {'IMAGE', 'NONE'}:
                op = self.layout.operator('paint.native_layer', text=label)
                op.action, op.uid, op.name, op.effect = 'PATTERN_LAYER', parent, label, 'SURFACE.' + key


class MATERIAL_MT_native_output(Menu):
    bl_label = "Add Material Channel"

    def draw(self, context):
        from bl_operators.material_channels import BUILTIN, RANGES
        stack = context.object.active_material.native_paint
        layer = native_selection(stack)
        if not layer or layer.kind != 'LAYER':
            return
        existing = {e.role for e in stack.entries if e.parent_uid == layer.uid and e.kind == 'CHANNEL'}
        for key, desc in BUILTIN.items():
            role = 'tangent_normal' if key == 'normal' else key
            if role in existing:
                continue
            op = self.layout.operator('paint.native_layer', text=desc.label)
            op.action, op.uid, op.name = 'OUTPUT', layer.uid, desc.label
            op.channel, op.range_max = role, RANGES.get(key, 1.)


class MATERIAL_MT_native_pattern(Menu):
    bl_label = "Add Channel Pattern"

    def draw(self, context):
        from bl_operators.surface_patterns import UV_KINDS, KINDS, CHANNEL_LABELS
        stack = context.object.active_material.native_paint
        layer = native_selection(stack)
        channel = getattr(context, 'native_pattern_channel', None)
        if not layer or not channel or channel.parent_uid != layer.uid:
            return
        if any(e.kind == 'REFERENCE' and e.parent_uid == layer.uid and
               e.role in {channel.role, channel.role + '.mask'} for e in stack.entries):
            self.layout.label(text="Remove the current pattern link first")
            return
        choices = [(key, label) for key, label, _ in UV_KINDS]
        choices.extend(('SURFACE.' + key, label) for key, label, _ in KINDS if key not in {'IMAGE', 'NONE'})
        keys = {key for key, _ in choices} | {'BAKED_PATTERN'}
        sources = [e for e in stack.entries if e.parent_uid == layer.uid and e.kind == 'EFFECT'
                   and e.role in keys]
        row = self.layout.row()
        for mask in (False, True):
            col = row.column()
            col.label(text="Use as Mask" if mask else "Low to High")
            for source in sources:
                label = CHANNEL_LABELS.get(source.role.split('.')[-1], source.name)
                op = col.operator("paint.native_layer", text="Link " + label, icon='LINKED')
                op.action, op.uid, op.channel = 'PATTERN', layer.uid, channel.role
                op.pattern_mask, op.source_uid = mask, source.uid
            if sources:
                col.separator()
            for key, label in choices:
                op = col.operator("paint.native_layer", text=label)
                op.action, op.uid, op.channel = 'PATTERN', layer.uid, channel.role
                op.pattern_mask, op.effect = mask, key


class MATERIAL_MT_native_filter(Menu):
    bl_label = "Add Filter"

    def draw(self, context):
        stack = context.object.active_material.native_paint
        layer = native_selection(stack)
        if not layer or layer.kind != 'LAYER':
            return
        channels = [item.role for item in stack.entries
                    if item.kind == 'CHANNEL' and item.parent_uid == layer.uid]
        row = self.layout.row()
        for role in ['MASK', *channels]:
            col = row.column()
            col.label(text=role.title())
            for kind in _NATIVE_FILTERS:
                op = col.operator('paint.native_layer', text=kind.title())
                op.action, op.uid, op.channel, op.effect = 'FILTER', layer.uid, role, kind


class MATERIAL_MT_native_parent(Menu):
    bl_label = "Move to Group"

    def draw(self, context):
        stack = context.object.active_material.native_paint
        selected = native_selection(stack)
        if not selected:
            return
        for group in [None, *(item for item in stack.entries if item.kind == 'GROUP')]:
            uid = group.uid if group else ""
            if uid in {selected.uid, selected.parent_uid}:
                continue
            ancestor = group
            while ancestor and ancestor != selected:
                ancestor = stack.entries.get(ancestor.parent_uid)
            if not ancestor:
                op = self.layout.operator('paint.native_layer', text=group.name if group else "Top Level")
                op.action, op.uid, op.source_uid = 'REPARENT', selected.uid, uid


class MATERIAL_MT_native_anchor(Menu):
    bl_label = "Add Anchor"

    def draw(self, context):
        stack = context.object.active_material.native_paint
        layer = native_selection(stack)
        if not layer or layer.kind != 'LAYER':
            return
        any_source = False
        for source in stack.entries:
            if source == layer:
                break
            if source.kind != 'LAYER':
                continue
            any_source = True
            self.layout.label(text=source.name or "Layer", translate=False)
            channels = [item.role for item in stack.entries
                        if item.kind == 'CHANNEL' and item.parent_uid == source.uid]
            for role in ['coverage', *channels]:
                op = self.layout.operator('paint.native_layer', text=role.title())
                op.action, op.uid, op.source_uid, op.channel = 'ANCHOR', layer.uid, source.uid, role
        if not any_source:
            self.layout.label(text="Add a layer below this one first")


def draw_native_effects(layout, stack, layer):
    col = layout.column()
    col.enabled = not layer.locked
    row = col.row(align=True)
    row.menu("MATERIAL_MT_native_filter", text="Add Filter", icon='ADD')
    row.menu("MATERIAL_MT_native_anchor", text="Add Anchor", icon='LINKED')
    col.menu("MATERIAL_MT_native_generator", icon='TEXTURE')
    op = col.operator("paint.native_layer", text="Add Paint Mask Effect", icon='BRUSH_DATA')
    op.action, op.uid, op.name = 'PAINT_MASK', layer.uid, "Paint Mask"
    op = col.operator("paint.native_layer", text="Add Mask Folder", icon='NEWFOLDER')
    names = {e.name for e in stack.entries if e.parent_uid == layer.uid}
    index = 1
    while f"Mask Folder {index}" in names:
        index += 1
    op.action, op.uid, op.name = 'MASK_FOLDER', layer.uid, f"Mask Folder {index}"
    draw_native_effect_list(col, stack, layer)


def draw_native_pattern(col, stack, item):
    from bl_operators.surface_patterns import CHANNEL_LABELS, FUR, SCALES
    live = item.role.startswith("SURFACE.")
    baked = item.role == "BAKED_PATTERN"
    kind = item.role.partition('.')[2] if live else item.name if baked else item.role
    box = col.box()
    row = box.row(align=True)
    row.prop(item, 'hidden', text="", icon='HIDE_ON' if item.hidden else 'HIDE_OFF', emboss=False)
    row.label(text=CHANNEL_LABELS.get(kind, kind.title()))
    refs = [entry for entry in stack.entries if entry.source_uid == item.uid]
    if not refs:
        op = row.operator('paint.native_layer', text="", icon='X', emboss=False)
        op.action, op.uid = 'REMOVE_EFFECT', item.uid
    settings = box.column(align=True)
    settings.active = not item.hidden
    if live:
        mode = {0: "UV", 1: "Bound UV", 2: "Object", 3: "Triplanar"}.get(item.value[3], "Unknown")
        settings.label(text=mode, icon='UV')
        bind = settings.row(align=True)
        bind.enabled = not item.locked
        for mapping, label in (('UV', "Use UV"), ('OBJECT', "Bind Object"), ('TRIPLANAR', "Bind Triplanar")):
            op = bind.operator("paint.native_layer", text=label)
            op.action, op.uid, op.mapping = 'BIND_SURFACE', item.uid, mapping
        settings.prop(item, 'value', index=0, text="Size")
        settings.prop(item, 'value', index=1, text="Seed (integer)")
        if kind in FUR | SCALES:
            settings.prop(item, 'value', index=2, text="Rotation (rad)")
        original = next((e for e in stack.entries
                         if e.parent_uid == item.uid and e.role == 'SURFACE_ORIGINAL'), None)
        if original:
            row = settings.row()
            row.enabled = tuple(original.value) == tuple(item.value)
            row.prop(original, 'hidden', text="Recalculate Original", toggle=True)
    elif baked:
        signal = next((e for e in stack.entries if e.parent_uid == item.uid and e.role == 'SIGNAL'), None)
        if signal and signal.image:
            settings.label(text=signal.image.name, translate=False, icon='IMAGE_DATA')
        else:
            settings.label(text="Missing baked signal", icon='ERROR')
    else:
        settings.prop(item, 'value', index=0, text="Repeats")
    for ref in refs:
        role, _, mask = ref.role.partition('.')
        row = settings.row(align=True)
        row.prop(ref, 'hidden', text="", icon='HIDE_ON' if ref.hidden else 'HIDE_OFF', emboss=False)
        row.label(text=mask.title() + " Intensity" if role == 'local' else
                  role.title() + (" Mask" if mask else " Range"))
        op = row.operator('paint.native_layer', text="", icon='X', emboss=False)
        op.action, op.uid = 'REMOVE_EFFECT', ref.uid
        response = settings.column(align=True)
        response.active = not ref.hidden
        response.prop(ref, 'opacity', text="Strength", slider=True)
        response.prop(ref, 'invert', text="Invert Pattern")
        if not mask:
            row = response.row(align=True)
            for i in range(3 if role == 'color' else 1):
                row.prop(ref, 'value', index=i, text="Low" if not i else "")


def draw_native_effect_list(col, stack, layer):
    in_folder = layer.role == 'MASK.FOLDER'
    root = layer.parent_uid if in_folder else layer.uid
    folders = [e for e in stack.entries if e.parent_uid == root and e.role == 'MASK.FOLDER']
    for item in stack.entries:
        if item.parent_uid != layer.uid:
            continue
        target, _, kind = item.role.partition('.')
        anchor = item.kind == 'REFERENCE' and (target == 'anchor' or item.role == 'coverage')
        mask_image = item.kind == 'EFFECT' and item.role in {
            'MASK.SOURCE', 'MASK.PAINT', 'MASK.GRAPH', 'MASK.MAP', 'MASK.LEVEL_MAP', 'MASK.EDGE', 'MASK.WEAR',
            'MASK.RECESS', 'MASK.DIRT', 'MASK.MATERIAL_ID', 'MASK.THICKNESS', 'MASK.SLOPE',
            'MASK.DIRECTIONAL', 'MASK.HIGHLIGHT', 'MASK.EDGE_BREAK', 'MASK.SEAM', 'MASK.CHIPS',
            'MASK.EXPOSE', 'MASK.OXIDE', 'MASK.DUST', 'MASK.SNOW', 'MASK.MUD', 'MASK.MOSS',
            'MASK.ELEVATION', 'MASK.STREAKS', 'MASK.RUNOFF'}
        procedural = item.kind == 'EFFECT' and target == 'MASK' and kind in _NATIVE_GENERATORS
        if item.kind == 'EFFECT' and (target == 'SURFACE' or item.role in {
                'BAKED_PATTERN', 'STRIPES', 'WEAVE', 'DOTS', 'CHECKER'}):
            draw_native_pattern(col, stack, item)
            continue
        if item.kind == 'EFFECT' and item.role == 'MASK.FOLDER':
            title = item.name
            labels = ()
        elif mask_image or procedural:
            title = item.name
            anchor = kind not in {'PAINT', 'MAP', 'GRAPH'}
            labels = ("Threshold", "Width", "Edge", "Mix") if anchor else ()
        elif anchor:
            source = stack.entries.get(item.source_uid)
            title = f"{source.name} · {(kind or 'coverage').title()}"
            labels = ("Threshold", "Width", "Edge", "Mix") if kind else ("Threshold", "Width", "Edge")
        elif item.kind == 'EFFECT' and kind == 'UV_FILL':
            source = next((e for e in stack.entries if e.parent_uid == item.uid and e.role == 'UV_TEXTURE'), None)
            mode = source.value[2] if source else 0
            name = {0: "UV", 1: "Alternate UV", 2: "Object", 3: "Triplanar"}.get(mode, "Unknown")
            title = f"{target.title()} · {name} Fill"
            labels = ("Tile U", "Tile V", "Offset X", "Offset Y")
        elif item.kind == 'EFFECT' and kind in _NATIVE_FILTERS:
            title = f"{target.title()} · {kind.title()}"
            labels = _NATIVE_FILTERS[kind]
            if target == 'color' and kind == 'FILL':
                labels = ("Red", "Green", "Blue")
            if target != 'color' and kind == 'COLOR':
                labels = labels[:2]
        else:
            continue
        box = col.box()
        row = box.row(align=True)
        row.prop(item, 'hidden', text="", icon='HIDE_ON' if item.hidden else 'HIDE_OFF', emboss=False)
        row.label(text=title, translate=False)
        op = row.operator('paint.native_layer', text="", icon='X', emboss=False)
        op.action, op.uid = 'REMOVE_EFFECT', item.uid
        settings = box.column(align=True)
        settings.active = not item.hidden
        settings.prop(item, 'opacity', text="Strength" if anchor else "Mix", slider=True)
        if kind == 'UV_FILL':
            if source and source.image:
                settings.label(text=source.image.name, translate=False)
                settings.prop(source, 'value', index=0, text="Rotation (rad)")
                settings.prop(source, 'value', index=1, text="Repeat 0, Mirror 1, Clamp 2")
                if mode in {2, 3}:
                    coords = next((e for e in stack.entries
                                   if e.parent_uid == item.uid and e.role == 'PROJECTION_COORDS'), None)
                    if coords:
                        settings.prop(coords, 'value', index=0, text="Size")
                        if mode == 3:
                            settings.prop(coords, 'value', index=1, text="Offset Z")
                            settings.prop(coords, 'value', index=2, text="Blend Sharpness")
            else:
                settings.label(text="Missing UV texture", icon='ERROR')
        if kind == 'CURVE':
            points = sorted((e for e in stack.entries if e.parent_uid == item.uid and e.role == 'CURVE_POINT'),
                            key=lambda e: e.value[0])
            handles = {0: "Auto", 1: "Vector", 2: "Clamped"}
            for point in points:
                row = settings.row(align=True)
                row.prop(point, 'value', index=0, text="In")
                row.prop(point, 'value', index=1, text="Out")
                op = row.operator("paint.native_layer", text=handles.get(point.value[2], "Invalid"))
                op.action, op.uid = 'CHANGE_HANDLE', point.uid
                if len(points) > 2:
                    op = row.operator("paint.native_layer", text="", icon='X')
                    op.action, op.uid = 'REMOVE_POINT', point.uid
            row = settings.row(align=True)
            op = row.operator("paint.native_layer", text="Add Point", icon='ADD')
            op.action, op.uid = 'INSERT_POINT', item.uid
            op = row.operator("paint.native_layer", text="Extrapolated" if item.value[0] else "Horizontal")
            op.action, op.uid = 'TOGGLE_EXTEND', item.uid
        accumulation = kind in {'DUST', 'SNOW', 'MUD', 'MOSS', 'RUNOFF'}
        if procedural or (mask_image and (accumulation or kind in {'HIGHLIGHT', 'CHIPS', 'EXPOSE', 'SEAM', 'OXIDE', 'STREAKS'})):
            uv = next((e for e in stack.entries if e.parent_uid == item.uid and e.role == 'UV_SETTINGS'), None)
            if uv:
                settings.prop(uv, 'value', index=0, text="Frequency")
                settings.prop(uv, 'value', index=1, text="Seed")
                if kind in {'PORES', 'VEINS', 'RIDGES', 'WEAVE', 'WOOD', 'SEAM'}:
                    settings.prop(uv, 'value', index=2, text="Rotation (rad)")
            else:
                settings.label(text="Missing UV settings", icon='ERROR')
        if mask_image:
            sources = [e for e in stack.entries if e.parent_uid == item.uid and e.kind == 'TARGET']
            canvas = next((e for e in sources if not accumulation or e.role == 'NORMAL'), None)
            if canvas and canvas.image:
                if kind == 'GRAPH':
                    from bl_operators import material_graph_paint
                    material_graph_paint.draw_instance(settings, canvas.image, item.uid)
                elif kind != 'PAINT':
                    for source in sources:
                        if source.image:
                            settings.label(text=source.image.name, icon='IMAGE_DATA', translate=False)
                    if kind == 'MATERIAL_ID':
                        settings.prop(canvas, 'value', index=0, text="Material ID")
                    elif accumulation or kind in {'SLOPE', 'DIRECTIONAL', 'HIGHLIGHT', 'ELEVATION', 'STREAKS'}:
                        if any(e.parent_uid == item.uid and e.role == 'WORLD_X' for e in stack.entries):
                            settings.label(text="World direction at binding", icon='WORLD')
                        for index, axis in enumerate("XYZ"):
                            settings.prop(canvas, 'value', index=index, text="Direction " + axis)
                else:
                    op = settings.operator("paint.native_layer", text="Paint Mask", icon='BRUSH_DATA',
                                           depress=canvas.uid == stack.active_uid)
                    op.action, op.uid = 'SELECT', canvas.uid
            else:
                settings.label(text="Missing mask source", icon='ERROR')
        if anchor or mask_image or (target == 'MASK' and kind in {'FILL', 'FOLDER', 'UV_FILL'}):
            settings.prop(item, 'mask_operation', text="Combine")
        if item.role == 'MASK.FOLDER':
            draw_native_effect_list(settings, stack, item)
        elif anchor or target == 'MASK':
            if in_folder:
                op = settings.operator("paint.native_layer", text="Move Out of Folder")
                op.action, op.uid = 'MOVE_MASK', item.uid
            for folder in folders:
                if folder != layer and not folder.locked:
                    op = settings.operator("paint.native_layer", text="Move to " + folder.name)
                    op.action, op.uid, op.source_uid = 'MOVE_MASK', item.uid, folder.uid
        if anchor or (mask_image and kind == 'MAP'):
            settings.prop(item, 'invert', text="Invert")
        for index, label in enumerate(labels):
            settings.prop(item, 'value', index=index, text=label)
        if anchor:
            noise = next((e for e in stack.entries if e.parent_uid == item.uid and e.role == 'BREAKUP'), None)
            if noise:
                settings.prop(noise, 'opacity', text="Breakup", slider=True)
                settings.prop(noise, 'value', index=0, text="Scale")
                settings.prop(noise, 'value', index=1, text="Seed")
            else:
                op = settings.operator("paint.native_layer", text="Add Breakup")
                op.action, op.uid = 'BREAKUP', item.uid


def draw_native_style(layout, layer, controls):
    box = layout.box()
    box.enabled = not layer.locked
    main = controls['STYLE']
    for index, name in enumerate(("Contrast", "Simplify", "Tone Bands (2–64)", "Protect Detail")):
        box.prop(main, 'value', index=index, text=name)
    brush = controls.get('STYLE_BRUSH')
    if brush:
        box.prop(brush, 'opacity', text="Brushwork", slider=True)
        for index, name in enumerate(("Stroke Width (2–96)", "Seed", "Flat Area Direction", "Surface Grain")):
            box.prop(brush, 'value', index=index, text=name)
    maps = {e.role for e in layer.id_data.native_paint.entries if e.kind == 'TARGET' and not e.hidden}
    relief = controls.get('STYLE_RELIEF')
    if relief and 'CURVATURE' in maps:
        box.prop(relief, 'opacity', text="Edge Light", slider=True)
        box.prop(relief, 'value', index=0, text="Cavity")
    shade = controls.get('STYLE_SHADE')
    if shade and 'LIGHT' in maps:
        box.prop(shade, 'opacity', text="Baked Light", slider=True)
        if shade.opacity:
            box.label(text="Shadow Tint")
            row = box.row(align=True)
            for index, text in enumerate("RGB"):
                row.prop(shade, 'value', index=index, text=text)
    palette = controls.get('STYLE_PALETTE')
    if palette:
        box.prop(palette, 'value', index=0, text="Canvas Weave")
        box.prop(palette, 'opacity', text="Palette Influence", slider=True)
        if palette.opacity:
            for role, name in (('SHADOW', "Shadows"), ('MIDDLE', "Midtones"), ('LIGHT', "Highlights")):
                entry = controls.get('STYLE_' + role)
                if entry:
                    box.label(text=name)
                    row = box.row(align=True)
                    for index, text in enumerate("RGB"):
                        row.prop(entry, 'value', index=index, text=text)
    row = layout.row()
    row.operator_context = 'INVOKE_DEFAULT'
    op = row.operator('paint.native_evaluate', text="Quarter Size Preview", icon='IMAGE_DATA')
    op.quarter = True
    name = "Style Preview"
    index = 1
    while name in bpy.data.images:
        name = f"Style Preview {index}"
        index += 1
    op.output = name


def draw_native_paint(layout, context, material):
    """Thin panel for native stacks. All edits, evaluation and publication run in C++."""
    stack = material.native_paint
    if stack.version != 1 or not stack.is_valid:
        layout.label(text="Unrecognized paint data. Keep the original file.", icon='ERROR')
        return
    if not material.is_editable or material.override_library:
        layout.label(text="Make the material local before editing", icon='INFO')
        return
    layout.label(text=f"Native Paint (Beta) · {stack.resolution} px", icon='TPAINT_HLT')
    if len(context.object.material_slots) > 1:
        layout.template_list("MATERIAL_UL_matslots", "native_slots", context.object, "material_slots",
                             context.object, "active_material_index", rows=2)
    if context.mode == 'OBJECT':
        layout.operator("paint.texture_paint_toggle", text="Enter Texture Paint", icon='BRUSH_DATA')
    elif context.image_paint_object and context.tool_settings.image_paint.mode != 'MATERIAL':
        op = layout.operator("wm.context_set_enum", text="Use Layer Canvas")
        op.data_path, op.value = "tool_settings.image_paint.mode", 'MATERIAL'

    def command(row, action, text, uid="", icon='NONE', **settings):
        op = row.operator('paint.native_layer', text=text, icon=icon,
                          depress=bool(action == 'SELECT' and uid == stack.active_uid))
        op.action = action
        op.uid = uid
        for key, value in settings.items():
            setattr(op, key, value)

    active = stack.entries.get(stack.active_uid)
    selected = native_selection(stack)
    if active and active.image:
        from bl_operators.material_workspace import current_target
        layout.label(text=current_target(context)[2], icon='BRUSH_DATA', translate=False)
    elif selected:
        layout.label(text="Select a canvas to brush", icon='INFO')
    parent = selected.uid if selected and selected.kind == 'GROUP' else ""
    row = layout.row(align=True)
    command(row, 'PAINT', "Paint", parent, 'ADD', name="Paint")
    command(row, 'FILL', "Fill", parent, name="Fill")
    row.menu("MATERIAL_MT_native_pattern_layer", text="Pattern", icon='TEXTURE')
    command(row, 'GROUP', "Group", parent, 'FILE_FOLDER', name="Group")
    layout.operator('material.bind_native_map', icon='IMAGE_DATA')
    if selected and selected.kind == 'LAYER':
        layout.operator('material.apply_steel', icon='MATERIAL')
    command(layout, 'STYLE', "Add Stylization Layer", name="Stylization", icon='BRUSH_DATA')
    children = {}
    for entry in stack.entries:
        if entry.kind in {'LAYER', 'GROUP'}:
            children.setdefault(entry.parent_uid, []).append(entry)
    pending = [(entry, 0) for entry in children.get("", [])]
    while pending:
        item, depth = pending.pop()
        pending.extend((child, depth + 1) for child in children.get(item.uid, []))
        if item.role == 'GRAPH_MAPS':
            box = layout.box()
            box.label(text="Mesh Maps", icon='MESH_DATA')
            for entry in stack.entries:
                if entry.parent_uid == item.uid and entry.image:
                    op = box.operator('material.bind_native_map', text=f"{entry.name} · {entry.image.name}",
                                      icon='ERROR' if entry.hidden else 'IMAGE_DATA')
                    op.role, op.image = entry.role, entry.image.name
            continue
        if item.role == 'SCULPT_MAPS':
            box = layout.box()
            box.label(text="Saved Sculpt Maps", icon='SCULPTMODE_HLT')
            for entry in stack.entries:
                if entry.parent_uid == item.uid and entry.image:
                    box.label(text=entry.name, icon='ERROR' if entry.hidden else 'IMAGE_DATA')
            continue
        row = layout.row(align=True)
        if depth:
            row.separator(factor=min(depth, 4))
        row.prop(item, "hidden", text="", icon='HIDE_ON' if item.hidden else 'HIDE_OFF', emboss=False)
        row.prop(item, "locked", text="", icon='LOCKED' if item.locked else 'UNLOCKED', emboss=False)
        op = row.operator('paint.native_layer', text=item.name or "Layer", depress=item == selected,
                          icon='FILE_FOLDER' if item.kind == 'GROUP' else 'IMAGE_DATA')
        op.action = 'SELECT'
        op.uid = item.uid
    if selected:
        row = layout.row(align=True)
        command(row, "DOWN", "", selected.uid, 'TRIA_DOWN')
        command(row, "UP", "", selected.uid, 'TRIA_UP')
        row.menu("MATERIAL_MT_native_parent", text="", icon='FILE_FOLDER')
        row.operator_context = 'INVOKE_DEFAULT'
        rename = row.operator("material.native_name", text="", icon='GREASEPENCIL')
        rename.uid, rename.name = selected.uid, selected.name
        if selected.kind == 'LAYER':
            command(row, "DUPLICATE", "", selected.uid, 'DUPLICATE')
        row.operator("material.native_delete", text="", icon='TRASH').uid = selected.uid
        layout.prop(selected, 'opacity', text="Opacity", slider=True)
        if selected.kind == 'GROUP' and selected.role == 'STEEL':
            box = layout.box()
            box.enabled = not selected.locked
            box.operator('material.native_steel_controls', text="Edit Weathering").uid = selected.uid
            coats = {e.uid for e in stack.entries if e.parent_uid == selected.uid and e.role == 'coat'}
            for entry in stack.entries:
                if entry.parent_uid in coats and entry.kind == 'CHANNEL' and entry.role == 'color':
                    box.label(text="Paint Color")
                    row = box.row(align=True)
                    row.enabled = not stack.entries[entry.parent_uid].locked
                    for index, label in enumerate('RGB'):
                        row.prop(entry, 'value', index=index, text=label)
        if selected.kind == 'LAYER':
            row = layout.row(align=True)
            row.prop(selected, 'clip', text="Clip", toggle=True)
            mask = next((e for e in stack.entries if e.kind == 'MASK' and e.parent_uid == selected.uid), None)
            if mask:
                command(row, 'SELECT', "Mask", mask.uid)
                row.prop(mask, "invert", text="Invert", toggle=True)
            else:
                command(row, 'MASK', "Mask", selected.uid, 'ADD', name="Layer Mask")
            controls = {e.role: e for e in stack.entries
                        if e.parent_uid == selected.uid and e.kind == 'EFFECT' and e.role.startswith('STYLE')}
            pigment = next((e for e in stack.entries
                            if e.kind == 'EFFECT' and e.parent_uid == selected.uid and e.role == 'PIGMENT'), None)
            if selected.role == 'DESIGNER':
                from bl_operators import material_graph_paint
                instance = material_graph_paint.native_instance(stack, selected)
                if instance and instance.get('graph_source'):
                    material_graph_paint.draw_instance(layout, instance)
                else:
                    layout.label(text="Restore the graph to regenerate", icon='ERROR')
            if 'STYLE' in controls:
                if pigment:
                    layout.prop(pigment, 'hidden', text="Recalculate Style", toggle=True)
                    layout.label_multiline(text="Recalculation may change brush marks. Turn off to restore saved color.")
                if not pigment or pigment.hidden:
                    draw_native_style(layout, selected, controls)
            else:
                if pigment:
                    target = next((e for e in stack.entries if e.parent_uid == pigment.uid and e.image), None)
                    if target:
                        command(layout, 'SELECT', "Paint Pigment", target.uid, 'BRUSH_DATA')
                from bl_operators.material_channels import BUILTIN, SOCKETS
                bindings = {e.role[7:]: e for e in stack.entries if e.parent_uid == selected.uid and
                            e.kind == 'EFFECT' and e.role.startswith('OUTPUT.')}
                if selected.role != 'DESIGNER':
                    add = layout.row()
                    add.enabled = not selected.locked
                    add.menu("MATERIAL_MT_native_output", icon='ADD')
                if bindings:
                    layout.label_multiline(text="Choose Live or Publish to connect new shader inputs.")
                for channel in stack.entries:
                    if channel.kind != 'CHANNEL' or channel.parent_uid != selected.uid:
                        continue
                    target = next((e for e in stack.entries if e.kind == 'TARGET' and e.parent_uid == channel.uid), None)
                    row = layout.row(align=True)
                    enabled = not channel.locked
                    row.prop(channel, 'locked', text="", icon='CHECKBOX_HLT' if enabled else 'CHECKBOX_DEHLT')
                    binding = bindings.get(channel.role)
                    if binding:
                        key = 'normal' if channel.role == 'tangent_normal' else channel.role
                        desc = BUILTIN.get(key)
                        label = desc.label if desc else channel.name
                        if target:
                            command(row, 'SELECT', label, target.uid, 'BRUSH_DATA')
                        else:
                            row.label(text=label)
                        if key in SOCKETS:
                            row.prop(binding, "shader_output", text="Shader", toggle=True)
                        settings = layout.row(align=True)
                        settings.enabled = enabled and not selected.locked
                        settings.prop(channel, "opacity", text="Amount", slider=True)
                        size = desc.components if desc else 1
                        if target and (size == 1 or key == 'emission'):
                            settings.prop(channel, "value", index=3,
                                          text="Strength" if key == 'emission' else "White Value")
                        elif not target and not any(e.parent_uid == binding.uid for e in stack.entries):
                            if key == 'emission':
                                settings.prop(channel, "value", index=3, text="Strength")
                            values = layout.row(align=True)
                            values.enabled = settings.enabled
                            labels = "XYZ" if channel.signed_normal else "RGB"
                            for index in range(size):
                                values.prop(channel, "value", index=index, text=labels[index] if size == 3 else "Value")
                        continue
                    if target:
                        command(row, 'SELECT', channel.role.title(), target.uid, 'BRUSH_DATA')
                    elif not selected.fill:
                        op = row.operator('material.native_canvas', text=channel.role.title(), icon='ADD')
                        op.uid, op.channel = selected.uid, channel.role
                    else:
                        row.label(text=channel.role.title())
                    row.prop(channel, 'blend', text="")
                    if channel.role in {'color', 'roughness', 'metallic', 'height'}:
                        button = row.row(align=True)
                        button.enabled = not selected.locked
                        button.context_pointer_set("native_pattern_channel", channel)
                        button.menu("MATERIAL_MT_native_pattern", text="", icon='TEXTURE')
                    if selected.fill or not target:
                        row = layout.row(align=True)
                        for index in range(3 if channel.role == 'color' else 1):
                            row.prop(channel, 'value', index=index, text="" if channel.role == 'color' else "Value")
                draw_native_effects(layout, stack, selected)
    if active and active.image:
        layout.label(text=active.image.name, icon='IMAGE_DATA', translate=False)
        parent = stack.entries.get(active.parent_uid)
        if active.kind == 'MASK' or (parent and parent.role in {'color', 'MASK.PAINT'}):
            armed = material.get("_gu_record_canvas") == active.uid
            layout.operator("paint.native_record", text="Record Strokes", icon='REC',
                            depress=armed).action = 'ARM'
            if armed:
                layout.label_multiline(text="Draw in the viewport or Image Editor. Release to apply. Ctrl erases.")
            history = active.image.get("_gu_native_dabs")
            if hasattr(history, 'get') and history.get("version") in (1, 2, 3):
                count = history.get('count', 0)
                if isinstance(count, int) and 0 < count <= 2048:
                    head, body = layout.panel("gu_native_history", default_closed=True)
                    head.label(text=f"Recorded Strokes ({count})")
                    if body:
                        for index in reversed(range(count)):
                            record = history.get(str(index))
                            if not hasattr(record, '__len__') or len(record) < 7:
                                body.label(text="Damaged record", icon='ERROR')
                                continue
                            row = body.row(align=True)
                            label = "Sampled Color" if record[6] == -1 else "Erase" if record[4] else "Draw"
                            op = row.operator('paint.native_record', text=f"{index + 1} · {label}",
                                              icon='HIDE_OFF' if record[5] else 'HIDE_ON')
                            op.action, op.index = 'TOGGLE', index
    if material.get("_gu_native_live_v1"):
        layout.label_multiline(text="Live output refreshes while brushing and after layer edits.", icon='INFO')
    else:
        layout.label_multiline(text="Publish a snapshot or enable live shader updates.", icon='INFO')
    row = layout.row(align=True)
    row.operator("paint.native_publish", text="Live").live = True
    row.operator("paint.native_publish", text="Publish")
    row.operator("paint.native_publish", text="Disconnect").disconnect = True
    row = layout.row(align=True)
    command(row, 'MERGE', "Merge to Copy", name="Merged")
    command(row, 'FLATTEN', "Flatten to Copy", name="Flattened")
    layout.operator("paint.native_check_sources", icon='FILE_REFRESH')
    row = layout.row(align=True)
    row.operator_context = 'INVOKE_DEFAULT'
    op = row.operator("paint.native_evaluate", text="Inspect Channel", icon='IMAGE_DATA')
    name = "Paint Preview"
    index = 1
    while name in bpy.data.images:
        name = f"Paint Preview {index}"
        index += 1
    op.output = name
    op.reuse = False
    op.block = min(128, material.native_paint.resolution)
    row.operator("paint.native_export", text="Export EXR", icon='EXPORT')
    row = layout.row(align=True)
    row.operator("wm.call_panel", text="Output Template", icon='PRESET').name = "MATERIAL_PT_export_template"
    row.operator("material.export_template", text="Export Textures", icon='EXPORT')
    layout.prop(material.paint_stack.delivery, "enabled", text="Include in Batch")
    layout.operator("material.portable_project", icon='PACKAGE')
    layout.operator("material.paint_write_asset", icon='ASSET_MANAGER')
    baseline = material.get('_gu_native_asset_v1')
    if hasattr(baseline, 'get') and isinstance(baseline.get('revision'), int):
        box = layout.box()
        box.label(text=f"Asset revision {baseline['revision']}")
        box.menu("MATERIAL_MT_native_revision", icon='FILE_REFRESH')
        box.label(text="Updates keep local pixels and overrides")
        row = box.row(align=True)
        row.operator("paint.native_layer", text="Reset Settings").action = 'RESET_ASSET'
        row.operator("paint.native_layer", text="Disconnect Asset").action = 'LOCAL_ASSET'


def draw_paint_setup(layout, context, stack):
    """Keep the first canvas decision separate from choosing a workspace."""
    from bl_operators.material_stack_v2 import tile_ids
    obj = context.object
    if not obj.is_editable or not stack.id_data.is_editable:
        layout.label_multiline(text="Make the object and material local to paint", icon='INFO')
        return
    if not obj.data.uv_layers.active:
        layout.label_multiline(text="Unwrap the mesh before painting", icon='INFO')
        layout.operator("material.paint_unwrap", icon='UV')
        return
    if stack.layers or stack.id_data.override_library:
        layout.label_multiline(text="Start painting on a new local material", icon='INFO')
        return
    mat = stack.id_data
    shared_mesh = obj.data.users > 1 and obj.material_slots[obj.active_material_index].link == 'DATA'
    if mat.users - int(mat.use_fake_user) > 1 or shared_mesh:
        layout.label_multiline(text="Painting affects all users of this material", icon='INFO')
    layout.prop(stack, "resolution")
    row = layout.split(factor=0.66, align=True)
    if stack.custom_tiles:
        row.label(text="UDIM Tiles")
    else:
        row.prop(stack, "tile_count")
    row.prop(stack, "custom_tiles", toggle=True)
    if stack.custom_tiles:
        layout.prop(stack, "tile_list", text="", placeholder="1001, 1002, 1011")
    if not stack.custom_tiles and stack.tile_count == 1:
        op = layout.operator("material.native_start", text="Start Painting (Beta)", icon='TPAINT_HLT')
        op.resolution = stack.resolution
        return
    if not bpy.ops.material.paint_stack_setup.poll():
        layout.label_multiline(text="Legacy UDIM setup requires a Principled BSDF", icon='INFO')
        return
    try:
        tile_ids(stack)
    except ValueError as error:
        layout.label_multiline(text=str(error), icon='ERROR', translate=False)
    else:
        op = layout.operator("material.paint_stack_setup", text="Start UDIM Painting (Legacy)", icon='TPAINT_HLT')
        op.editable = True
        op.paint_rgb = True


def draw_paint_canvas(layout, context, stack):
    from bl_operators.paint_stack import layer_canvas

    layer = stack.active
    paint = context.tool_settings.image_paint
    brush = paint.brush
    target = layer_canvas(layer)
    material = stack.id_data
    stencil = context.image_paint_object and brush and brush.image_brush_type == 'MASK'
    canvas = layer.name
    if stencil:
        canvas = paint.stencil_image.name if paint.stencil_image else "No stencil"
        painting = "Brush Stencil"
    elif paint.mode != 'MATERIAL':
        canvas = paint.canvas.name if paint.canvas else "No image"
        painting = "Single Image"
    elif not target:
        painting = "Missing Image"
    elif layer.edit_effect:
        painting = next((e.name for e in layer.effects if e.uid == layer.edit_effect), "Paint Mask")
        canvas = target.name
    elif target == layer.mask:
        painting = "Layer Mask"
    elif layer.paint_rgb:
        from bl_operators.material_channel_paint import label
        painting = label(layer, layer.paint_target)
    elif target == layer.pigment:
        painting = "Image Color"
    else:
        painting = "Layer Coverage"

    if context.image_paint_object and paint.mode == 'MATERIAL' and not stencil:
        images = material.texture_paint_images
        index = material.paint_active_slot
        active = images[index] if images and 0 <= index < len(images) else None
        if active != target:
            canvas = active.name if active else "No image"
            painting = "Other Image" if active else "Missing Image"

    split = layout.split(factor=0.4)
    title = split.row()
    title.alignment = 'RIGHT'
    title.label(text="Canvas")
    row = split.row(align=True)
    row.label(text=canvas, translate=False)
    if not stencil and paint.mode == 'MATERIAL':
        row.operator("material.paint_stack_select", text="", icon='BRUSH_DATA')
    split = layout.split(factor=0.4)
    title = split.row()
    title.alignment = 'RIGHT'
    title.label(text="Painting")
    split.label(text=painting)
    if paint.mode != 'MATERIAL':
        layout.prop(paint, "mode", text="Painting Mode")
    elif painting in {"Other Image", "Missing Image"}:
        layout.label(text="Select the layer canvas", icon='INFO')
    elif painting == "Layer Coverage" and layer.fill:
        layout.label(text="Fill overrides painted coverage", icon='INFO')
    elif painting == "Layer Coverage" and layer.recipe_role == 'scratch' and layer.visible and (
            layer.group not in stack.groups or stack.groups[layer.group].visible):
        layout.label(text="Paint scratches · Ctrl to erase" if context.image_paint_object else
                     "Paint scratches in Texture Paint", icon='BRUSH_DATA')
    if not layer.visible or (layer.group in stack.groups and not stack.groups[layer.group].visible):
        layout.label(text="Active layer hidden", icon='HIDE_ON')
    if stack.inspection != 'MATERIAL':
        layout.prop(stack, "inspection")
        layout.label(text="Return to Material to edit the stack", icon='INFO')


def draw_paint_settings(layout, stack, context):
    from bl_operators import surface_patterns
    from bl_operators.paint_stack import CHANNELS, SURFACE_KINDS, pattern_owner, targets

    layer = stack.active
    if layer.raster:
        layout.label(text="Packed Images · Paint Coverage", icon='IMAGE_DATA')
        for prop, label in CHANNELS.items():
            row = layout.row(align=True)
            row.label(text=label)
            row.prop(getattr(layer, prop + "_settings"), "blend", text="")
            locked = getattr(layer, "lock_" + prop)
            row.prop(layer, "lock_" + prop, text="", icon='LOCKED' if locked else 'UNLOCKED')
        return
    layout.operator_menu_enum("material.paint_stack_preset", "preset", text="Material Presets")
    if layer.paint_rgb:
        layout.label(text="Select a brush icon to paint one channel", icon='BRUSH_DATA')
    if not layer.paint_rgb and layer.pattern.kind == 'NONE' and not layer.baked_mask:
        layout.prop(layer, "fill")
    for prop, label in CHANNELS.items():
        box = layout.box()
        settings = getattr(layer, prop + "_settings")
        locked = getattr(layer, "lock_" + prop)
        owner = pattern_owner(layer, prop)
        source = getattr(layer, owner + "_settings")
        icon = surface_patterns.channel_icon(source) if not locked else 0
        region = getattr(context, "region", None)
        width = region.width / bpy.context.preferences.system.ui_scale if region else 0
        wide = width >= (446 if icon else 386)
        header = box.row()
        if icon and width >= 342:
            header.template_icon(icon_value=icon, scale=1.15 if wide else 2.1)
        # Keep distinct row bounds for color picker, blend and pattern controls.
        controls = header.column()
        top = controls.row()
        name = top.row()
        name.ui_units_x = 5.0 if not wide else 4.2
        name.label(text=label)
        if layer.paint_rgb:
            targets.draw_target(top, layer, prop)
        interpolate = source.pattern != 'NONE' and not settings.use_pattern_as_mask
        if not interpolate:
            value = top.row()
            if wide:
                value.ui_units_x = 4.2
            value.enabled = not locked and not (prop == "color" and layer.pigment)
            if layer.paint_rgb and (prop == "color" or prop in layer.canvases):
                targets.draw_value(value, context, layer, prop)
            else:
                value.prop(layer, prop, text="", slider=prop != "color")
        if not locked:
            row = top if wide else controls.row()
            blend = row.row()
            if wide:
                blend.ui_units_x = 4.1
            blend.prop(settings, "blend", text="")
            picker = row.row(align=True)
            if owner == prop:
                surface_patterns.draw_channel_picker(picker, settings, prop)
            else:
                picker.label(text=surface_patterns.CHANNEL_LABELS[source.pattern], icon='LINKED')
            if source.pattern != 'NONE':
                top.prop(settings, "invert_pattern", text="", icon='ARROW_LEFTRIGHT', toggle=True)
        top.prop(layer, "lock_" + prop, text="", icon='LOCKED' if locked else 'UNLOCKED')
        if locked:
            continue
        link = box.split(factor=.44)
        link.label(text="Link Pattern From")
        link.prop(settings, "pattern_source", text="")
        if interpolate:
            endpoints = box.row(align=True)
            endpoints.prop(layer, "low_" + prop, text="Low")
            if prop in layer.canvases or (prop == "color" and (layer.paint_rgb or layer.pigment)):
                if layer.paint_rgb:
                    targets.draw_value(endpoints, context, layer, prop)
                else:
                    endpoints.label(text="High: Image", icon='IMAGE_DATA')
            else:
                endpoints.prop(layer, prop, text="High")
        if source.pattern != 'NONE':
            box.prop(settings, "use_pattern_as_mask")
        if owner != prop:
            if source.pattern != 'NONE':
                box.prop(settings, "strength", slider=True)
            else:
                box.label(text="Choose a pattern on " + CHANNELS[owner], icon='INFO')
        elif settings.pattern in SURFACE_KINDS:
            if not settings.baked:
                box.prop(settings, "mapping")
                if settings.mapping == 'UV':
                    box.prop_search(settings, "uv_map", context.object.data, "uv_layers")
                if settings.pattern == 'IMAGE':
                    box.template_ID(settings, "image", open="image.open")
                surface_patterns.draw_material_parameters(box, settings)
            box.prop(settings, "strength", slider=True)
            op = box.operator("material.channel_pattern_bake",
                              text="Return to Live Pattern" if settings.baked else "Bake for Export")
            op.channel = prop
            op.restore = bool(settings.baked)
        elif settings.pattern != 'NONE':
            row = box.row(align=True)
            row.prop(settings, "scale")
            row.prop(settings, "strength", slider=True)
        if layer.pattern.kind != 'NONE' or layer.baked_mask:
            value = box.row(align=True)
            value.prop(layer, "amount_" + prop, text="Intensity", slider=True)
            value.prop(layer, "invert_" + prop, text="", icon='ARROW_LEFTRIGHT')
    if layer.pigment and not layer.is_filter:
        layout.prop(layer, "edit_color", toggle=True)


def draw_layer_settings(layout, stack):
    layer = stack.active
    layout.prop(layer, "clip")
    layout.prop(layer, "group")
    if layer.group and layer.group in stack.groups:
        group = stack.groups[layer.group]
        layout.prop(group, "opacity", text="Group Opacity")


def preview_layers(stack):
    # A cached preview may remain after refinement. Only report images still in use.
    previews = {layer.uid: layer.preview for layer in stack.layers if layer.is_filter and layer.preview}
    if not previews or not stack.id_data.node_tree:
        return set()
    return {node.get("paint_uid") for node in stack.id_data.node_tree.nodes
            if node.type == 'TEX_IMAGE' and node.get("paint_role") == "pigment" and
            node.image and node.image == previews.get(node.get("paint_uid"))}


def draw_paint_style(layout, stack):
    if stack.tile_count != 1:
        layout.label(text="Styles require a single tile", icon='INFO')
        return
    layer = stack.active
    layout.operator("material.paint_style", text="New Style Layer").create = True
    if layer.is_filter:
        layout.operator_menu_enum("material.paint_style_preset", "preset", text="Style Presets")
        sections = (
            ("Tones", ("contrast", "simplify", "levels", "protect")),
            ("Brushwork", ("strokes", "direction", "size", "seed", "use_gpu")),
            ("Palette", ("palette", "shadow", "middle", "light")),
            ("Lighting", ("edge", "cavity", "lighting", "shade_tint")),
            ("Surface", ("finish", "weave")),
        )
        for title, props in sections:
            header, panel = layout.panel("paint_style_" + title, default_closed=True)
            header.label(text=title)
            if panel:
                for prop in props:
                    panel.prop(layer.style, prop)
                if title == "Lighting":
                    panel.label(text="Bake Curvature for edges and cavities")
                    panel.label(text="Bake Lighting for tinted shadows")
        if layer.uid in preview_layers(stack):
            layout.label(text="Preview only. Refine before export", icon='INFO')
        row = layout.row()
        row.operator("material.paint_style", text="Preview 25%").preview = True
        row.operator("material.paint_refine", text="Refine Full Size")
        layout.operator("material.paint_style_convert")


def draw_mesh_maps(panel, context, stack):
    if stack.tile_count != 1:
        panel.label(text="Mesh maps require a single tile", icon='INFO')
        return
    panel.prop(stack, "map_type")
    if stack.map_type == 'LIGHT':
        panel.label(text="Bake Object Normal and Ambient Occlusion first")
        panel.prop(stack, "light_direction")
        panel.prop(stack, "light_fill")
        panel.prop(stack, "light_wrap")
    panel.operator("material.paint_map_bake")
    entry = stack.maps.get(stack.map_type)
    if entry and entry.image:
        panel.label(text=entry.image.name, icon='IMAGE_DATA')
        panel.operator("material.paint_map_check")
        if stack.map_type in {'POSITION', 'NORMAL'}:
            panel.prop(stack, "map_axis", expand=True)
        panel.prop(stack, "map_threshold")
        panel.prop(stack, "map_width")
        panel.prop(stack, "map_inverse")
        panel.operator("material.paint_map_mask")
        if not context.scene.paint_stencil.generated:
            panel.operator("material.paint_map_restrict")
        if entry.stale:
            panel.label(text="Rebake after mesh changes", icon='ERROR')


def draw_paint_output(layout, stack, *, style_open):
    previews = preview_layers(stack)
    if style_open:
        previews.discard(stack.active.uid)
    if previews:
        layout.label(text="Refine previews before export", icon='INFO')
        for layer in stack.layers:
            if layer.uid in previews:
                layout.label(text=iface_("Layer: %s") % layer.name, icon='BLANK1', translate=False)
    if stack.version == 2:
        if not stack.template.maps:
            layout.operator_menu_enum("material.export_preset", "preset", text="Apply Preset", icon='PRESET')
        draw_texture_sets(layout)
        layout.operator("wm.call_panel", text="Output Template", icon='PRESET').name = "MATERIAL_PT_export_template"
        layout.operator("material.export_template", text="Export Textures", icon='EXPORT')
    header, panel = layout.panel("paint_stack_export", default_closed=True)
    header.label(text="Export")
    if panel:
        panel.prop(stack, "export_preset")
        panel.prop(stack, "export_format")
        if stack.export_preset != 'UNLIT':
            panel.prop(stack, "normal_convention")
            panel.prop(stack, "normal_strength")
        if stack.version == 2:
            panel.operator_menu_enum("material.paint_proof", "channel", text="Preview Export")
        panel.operator("material.paint_export", icon='EXPORT')
        if stack.version == 1:
            panel.operator("material.paint_write_asset")
    if stack.version == 2:
        from bl_operators.material_flatten import draw_flatten
        header, panel = layout.panel("paint_stack_results", default_closed=True)
        header.label(text="Merge & Flatten")
        if panel:
            draw_flatten(panel, stack)
        layout.operator("material.paint_stack_pack", icon='PACKAGE')
        return
    header, panel = layout.panel("paint_stack_results", default_closed=True)
    header.label(text="Merge & Flatten")
    if panel:
        row = panel.row()
        row.enabled = stack.active_index > 0
        row.operator("material.paint_stack_merge", text="Merge with Below").pair = True
        panel.operator("material.paint_stack_merge", text="Flatten All Paint").pair = False
        if stack.results:
            panel.label(text=stack.results[-1].name, icon='IMAGE_DATA')
    layout.operator("material.paint_stack_pack", icon='PACKAGE')


def draw_steel_controls(layout, group):
    header, panel = layout.panel("paint_steel", default_closed=False)
    header.label(text="Steel Settings")
    if panel:
        panel.use_property_split = True
        panel.use_property_decorate = False
        for key in ("color", "wear", "dirt", "scale", "seed"):
            panel.prop(group, key)
        panel.operator("material.recipe_rebake", icon='FILE_REFRESH')
        if hasattr(bpy.types, "MATERIAL_OT_paint_save_recipe"):
            panel.operator("material.paint_save_recipe", icon='ASSET_MANAGER')


def draw_material_layers(layout, context, material, *, viewport=False):
    from .space_view3d_toolbar import draw_brush_stencil, draw_layer_mask, draw_layer_stack, layer_section

    obj = context.object
    stack = material.paint_stack
    if getattr(getattr(material, "native_paint", None), "version", 0):
        draw_native_paint(layout, context, material)
        return
    if context.scene.paint_stencil.generated:
        layout.operator("material.paint_map_restrict", text="Restore Previous Stencil")
    if not stack.version:
        draw_paint_setup(layout, context, stack)
        if viewport:
            draw_brush_stencil(layout, context)
        return
    if not viewport and context.mode != 'SCULPT':
        from bl_operators.surface_patterns import draw_picker
        draw_picker(layout, context, layer=True)
    if stack.version == 2 and stack.delivery.locked:
        layout.prop(stack.delivery, 'locked', text="Set Paint Locked", icon='LOCKED')
    if stack.version == 1 and obj.is_editable:
        layout.operator("material.paint_convert_copy", icon='COPY_ID')
    if stack.version == 2:
        from bl_operators.material_stack_v2 import binding_error, issues
        problem = binding_error(stack, obj)
        if problem or not material.is_editable:
            layout.label(text=problem or "Linked material", icon='ERROR')
            if not obj.data.uv_layers.active:
                layout.label(text="Add a UV map first", icon='INFO')
            else:
                layout.operator("material.paint_local_copy", icon='DUPLICATE')
            return
        output = material.node_tree.get_output_node('ALL') if material.node_tree else None
        if output and output.get("material_preview"):
            layout.label(text="Export preview · static snapshot", icon='INFO')
            layout.operator("material.paint_proof", text="Return to Live Material").channel = 'CLOSE'
            layout.operator_menu_enum("material.paint_proof", "channel", text="Inspect Export")
            layout.operator("material.paint_export", icon='EXPORT')
            return
        issue = next(issues(stack), None)
        if issue:
            layout.label(text=issue, icon='ERROR', translate=False)
        tiles = "1 tile" if len(stack.tiles) == 1 else f"{len(stack.tiles)} tiles"
        row = layout.row(align=True)
        row.label(text=f"{stack.uv_map} · {tiles}", icon='GROUP_UVS', translate=False)
        row.operator("material.paint_resolution", text=f"{stack.resolution} px", icon='IMAGE_DATA')
        if len(stack.tiles) > 1 or stack.tiles[0].number != 1001:
            from bl_operators.material_graph_paint import active_tile
            layout.operator_menu_enum("material.paint_udim", "tile", text=f"UDIM {active_tile(stack)}")
    layout.enabled = material.is_editable
    if stack.version not in {1, 2} or not stack.active:
        layout.label(text="Unsupported or empty paint stack", icon='ERROR')
        return

    layer = stack.active
    if stack.version == 2:
        from bl_operators.material_layers import draw
        draw(layout, stack)
    else:
        draw_layer_stack(layout, stack, sculpt=False)
    if layer.pattern.kind != 'NONE':
        layout.label(text="Live Surface Pattern", icon='TEXTURE')
        layout.operator("material.pattern_bake")
        if context.mode == 'SCULPT':
            from bl_operators.surface_patterns import draw_material_parameters
            draw_material_parameters(layout, layer.pattern)
    else:
        draw_paint_canvas(layout, context, stack)

    if stack.version == 2:
        from bl_operators import material_history
        material_history.draw(layout, layer)
    from bl_operators.material_graph_paint import draw_instance
    draw_instance(layout, layer)
    group = stack.groups.get(layer.group)
    steel = group and group.recipe == 'STEEL'
    if steel:
        draw_steel_controls(layout, group)
    if stack.version == 2:
        from bl_operators.material_smart import draw_instances
        draw_instances(layout, stack)
    header, channels = layout.panel("paint_layer_channels", default_closed=bool(steel))
    header.label(text="Material Channels")
    if channels:
        draw_paint_settings(channels, stack, context)
        if stack.version == 2:
            from bl_operators.material_channels import draw_channels
            draw_channels(channels, context, stack)
    panel = layer_section(layout, "settings", "Layer Settings")
    if panel:
        panel.prop(layer, "name", text="Name")
        draw_layer_settings(panel, stack)
        if stack.inspection == 'MATERIAL':
            panel.prop(stack, "inspection")
    title = "Mask & Effects" if stack.version == 2 and stack.tile_count == 1 else "Mask"
    if stack.inspection == 'mask':
        title += " (Preview)"
    panel = layer_section(layout, "mask", title)
    if panel:
        draw_layer_mask(panel, context, stack)
        if stack.version == 2 and stack.tile_count == 1:
            from bl_operators.material_effects import draw as draw_effects
            draw_effects(panel, stack)
    panel = layer_section(layout, "operations", "Layer Operations")
    if panel:
        if stack.version == 2 and group:
            panel.operator("material.paint_create_smart", text="Create Smart Material",
                           icon='ASSET_MANAGER').kind = 'smart'
        if len(obj.material_slots) > 1:
            panel.operator("material.paint_all_slots")
        for prop in (("roughness_offset",) if layer.pigment or layer.paint_rgb else ("exposure", "saturation", "roughness_offset")):
            panel.prop(layer, prop)
    if viewport:
        panel = layer_section(layout, "transfer", "Transfer")
        if panel:
            if obj.data.uv_layers.active:
                panel.label(text="Use Layers > Transfer in Sculpt Mode")
                panel.operator("object.mode_set", text="Switch to Sculpt Mode", icon='SCULPTMODE_HLT').mode = 'SCULPT'
            else:
                panel.label(text="Transfer requires a UV map", icon='INFO')

    style = layer_section(layout, "stylization", "Stylization") if stack.version == 1 else None
    if style:
        draw_paint_style(style, stack)
    panel = layer_section(layout, "mesh_maps", "Mesh Maps")
    if panel:
        if stack.version == 2:
            from bl_operators.material_bake import draw_bake
            draw_bake(panel, context)
        if stack.version == 2 and stack.tile_count == 1:
            panel.operator("material.recipe_rebake")
        draw_mesh_maps(panel, context, stack)
    panel = layer_section(layout, "output", "Output")
    if panel:
        draw_paint_output(panel, stack, style_open=bool(style))
    panel = layer_section(layout, "maintenance", "Maintenance") if stack.version == 1 else None
    if panel:
        panel.prop(stack, "cache_mib")
        panel.operator("material.paint_audit")
        panel.operator("material.paint_refresh")


def draw_texture_sets(layout):
    button = layout.operator("wm.call_panel", text="Texture Sets", icon='MATERIAL')
    button.name = "MATERIAL_PT_texture_sets"
    button.keep_open = True


class MATERIAL_PT_slot_sets(MaterialButtonsPanel, Panel):
    """Offer batch setup beside the slots when there is a second material."""
    bl_label = "Texture Sets"
    bl_options = {'HIDE_HEADER'}
    bl_order = 1

    @classmethod
    def poll(cls, context):
        from bl_operators.material_workspace import active
        obj = context.object
        if not obj or obj.type != 'MESH' or len(obj.material_slots) < 2:
            return False
        mat = obj.active_material
        return (mat and mat == context.material and
                (active(context) or context.image_paint_object or mat.paint_stack.version or mat.native_paint.version) and
                any(slot.material and slot.material != mat for slot in obj.material_slots))

    def draw(self, context):
        draw_texture_sets(self.layout)


class MATERIAL_PT_paint_stack(MaterialButtonsPanel, Panel):
    bl_label = "Material Painting"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        obj = context.object
        from bl_operators.material_workspace import active
        return obj and obj.type == 'MESH' and context.material and context.material == obj.active_material and not active(context)

    def draw(self, context):
        self.layout.operator("material.paint_workspace", icon='TPAINT_HLT')
        self.layout.operator("material.designer_workspace", icon='NODETREE')
        draw_material_layers(self.layout, context, context.material)


classes = (
    MATERIAL_MT_native_generator,
    MATERIAL_MT_native_revision,
    MATERIAL_MT_native_pattern_layer,
    MATERIAL_MT_native_pattern,
    MATERIAL_MT_native_output,
    MATERIAL_MT_native_filter,
    MATERIAL_MT_native_parent,
    MATERIAL_MT_native_anchor,
    MATERIAL_PT_slot_sets,
    MATERIAL_PT_paint_stack,
    MATERIAL_MT_context_menu,
    MATERIAL_UL_matslots,
    MATERIAL_PT_preview,
    EEVEE_MATERIAL_PT_context_material,
    EEVEE_MATERIAL_PT_surface,
    EEVEE_MATERIAL_PT_volume,
    EEVEE_MATERIAL_PT_displacement,
    EEVEE_MATERIAL_PT_thickness,
    EEVEE_MATERIAL_PT_settings,
    EEVEE_MATERIAL_PT_settings_surface,
    EEVEE_MATERIAL_PT_settings_volume,
    MATERIAL_PT_lineart,
    MATERIAL_PT_viewport,
    EEVEE_MATERIAL_PT_viewport_settings,
    MATERIAL_PT_animation,
    MATERIAL_PT_custom_props,
)


if __name__ == "__main__":  # only for live edit.
    from bpy.utils import register_class
    for cls in classes:
        register_class(cls)
