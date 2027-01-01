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
        from bl_operators.material_native import BUILTIN, RANGES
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
                if kind != 'PAINT':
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
        if active.kind == 'MASK':
            layout.label_multiline(text="Ctrl-drag to hide paint. Draw to reveal it.")
    elif selected:
        layout.label(text="Select a canvas to brush", icon='INFO')
    parent = selected.uid if selected and selected.kind == 'GROUP' else ""
    row = layout.row(align=True)
    command(row, 'PAINT', "Paint", parent, 'ADD', name="Paint")
    command(row, 'FILL', "Fill", parent, name="Fill")
    command(row, 'GROUP', "Group", parent, 'FILE_FOLDER', name="Group")
    row = layout.row(align=True)
    row.menu("MATERIAL_MT_native_pattern_layer", text="Pattern", icon='TEXTURE')
    row.operator('material.bind_native_map', text="Bind Map", icon='IMAGE_DATA')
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
                from bl_operators.material_native import BUILTIN, SOCKETS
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
    layout.operator('material.paint_write_asset', icon='ASSET_MANAGER')
    baseline = material.get('_gu_native_asset_v1')
    if hasattr(baseline, 'get') and isinstance(baseline.get('revision'), int):
        box = layout.box()
        box.label(text=f"Asset revision {baseline['revision']}")
        box.menu("MATERIAL_MT_native_revision", icon='FILE_REFRESH')
        box.label(text="Updates keep local pixels and overrides")
        row = box.row(align=True)
        row.operator("paint.native_layer", text="Reset Settings").action = 'RESET_ASSET'
        row.operator("paint.native_layer", text="Disconnect Asset").action = 'LOCAL_ASSET'


def draw_material_layers(layout, context, material, *, viewport=False):
    obj = context.object
    materials = {slot.material for slot in obj.material_slots if slot.material}
    if len(materials) > 1 and any(not mat.native_paint.version for mat in materials):
        head, body = layout.panel("native_setup_sets", default_closed=True)
        head.label(text="Set Up Materials")
        if body:
            for mat in sorted(materials, key=lambda mat: mat.name):
                if not mat.native_paint.version:
                    row = body.row(align=True)
                    row.prop(mat, 'paint_checked', text=mat.name, translate=False)
                    row.prop(mat, 'paint_resolution', text="")
            body.operator("material.set_batch")
    if material.native_paint.version:
        draw_native_paint(layout, context, material)
        return
    if not obj.is_editable or not material.is_editable or material.override_library:
        layout.label_multiline(text="Make the object and material local to paint", icon='INFO')
        return
    if not obj.data.uv_layers.active:
        layout.label_multiline(text="Unwrap the mesh before painting", icon='INFO')
        layout.operator("material.paint_unwrap", icon='UV')
        return
    shared = obj.data.users > 1 and obj.material_slots[obj.active_material_index].link == 'DATA'
    if material.users - int(material.use_fake_user) > 1 or shared:
        layout.label_multiline(text="Painting affects all users of this material", icon='INFO')
    layout.prop(material, "paint_resolution")
    op = layout.operator("material.native_start", text="Start Painting (Beta)", icon='TPAINT_HLT')
    op.resolution = material.paint_resolution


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
