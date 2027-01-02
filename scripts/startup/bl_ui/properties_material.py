# SPDX-FileCopyrightText: 2009-2023 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

import bpy
from bpy.types import Menu, Panel, UIList
from bpy.app.translations import contexts as i18n_contexts, pgettext_iface as iface_
from rna_prop_ui import PropertyPanel
from bpy_extras.node_utils import find_node_input

from bl_ui.space_properties import PropertiesAnimationMixin
from bl_ui.utils import PresetPanel


class MATERIAL_PT_paint_export_presets(PresetPanel, Panel):
    bl_label = "Saved Export Settings"
    preset_subdir = "material_paint_export"
    preset_operator = "script.execute_preset"
    preset_add_operator = "material.paint_export_preset"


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
            from bl_operators.paint_sets import draw_row
            draw_row(layout, ma)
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


def native_section(layout, idname, closed=True):
    """Collapsible header and body. The body is None while closed."""
    return layout.panel(idname, default_closed=closed)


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
        from bl_operators.paint_images import covered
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
            if not mask and covered(stack, layer.uid, channel.role):
                col.label(text="An image covers this channel")
                continue
            for source in sources:
                label = CHANNEL_LABELS.get(source.role.split('.')[-1], source.name)
                op = col.operator("paint.native_layer", text="Link " + label, icon='LINKED')
                op.action, op.uid, op.channel = 'PATTERN', layer.uid, channel.role
                op.pattern_mask, op.source_uid = mask, source.uid
            if sources:
                col.separator()
            opened = col.column()
            opened.operator_context = 'INVOKE_DEFAULT'
            op = opened.operator("material.native_image", text="Image...", icon='IMAGE_DATA')
            op.target, op.uid, op.channel = 'PATTERN_MASK' if mask else 'PATTERN', layer.uid, channel.role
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
        groups = (item for item in stack.entries
                  if item.kind == 'GROUP' and item.role not in {'GRAPH_MAPS', 'SCULPT_MAPS'})
        for group in [None, *groups]:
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
        if kind == 'IMAGE':
            from bl_operators.paint_images import image_entry
            source = image_entry(stack, item)
            row = settings.row(align=True)
            row.context_pointer_set("native_image_effect", item)
            row.menu("MATERIAL_MT_native_image", icon='IMAGE_DATA', translate=False,
                     text=source.image.name if source and source.image else "Missing Image")
        settings.label(text=mode, icon='UV')
        bind = settings.row(align=True)
        bind.enabled = not item.locked
        for mapping, label in (('UV', "Use UV"), ('OBJECT', "Bind Object"), ('TRIPLANAR', "Bind Triplanar")):
            op = bind.operator("paint.native_layer", text=label)
            op.action, op.uid, op.mapping = 'BIND_SURFACE', item.uid, mapping
        settings.prop(item, 'value', index=0, text="Size")
        if kind != 'IMAGE':
            settings.prop(item, 'value', index=1, text="Seed (integer)")
        if kind in FUR | SCALES:
            settings.prop(item, 'rotation')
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
            title = f"{'Mask' if target == 'MASK' else target.replace('_', ' ').title()} · Image"
            labels = ()
        elif item.kind == 'EFFECT' and kind in _NATIVE_FILTERS:
            title = f"{target.title()} · {kind.title()}"
            labels = _NATIVE_FILTERS[kind]
            if target == 'color' and kind == 'FILL':
                labels = ("Red", "Green", "Blue")
            if target != 'color' and kind == 'COLOR':
                labels = labels[:2]
        else:
            continue
        row, body = native_section(col, "gu_native_fx_" + item.uid)
        row.prop(item, 'hidden', text="", icon='HIDE_ON' if item.hidden else 'HIDE_OFF', emboss=False)
        row.label(text=title, translate=False)
        op = row.operator('paint.native_layer', text="", icon='X', emboss=False)
        op.action, op.uid = 'REMOVE_EFFECT', item.uid
        if not body:
            continue
        settings = body.column(align=True)
        settings.active = not item.hidden
        settings.prop(item, 'opacity', text="Strength" if anchor else "Mix", slider=True)
        if kind == 'UV_FILL':
            from bl_operators.paint_images import draw_mapping
            draw_mapping(settings, stack, item)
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
    from bl_operators.paint_styles import draw_choice
    col = layout.column()
    col.enabled = not layer.locked
    draw_choice(col, layer.id_data.native_paint, controls)
    main = controls['STYLE']
    brush = controls.get('STYLE_BRUSH')
    palette = controls.get('STYLE_PALETTE')
    if brush:
        col.prop(brush, 'opacity', text="Brushwork", slider=True)
        col.prop(brush, 'value', index=0, text="Stroke Width (2–96)")
    col.prop(main, 'value', index=0, text="Contrast")
    col.prop(main, 'value', index=1, text="Simplify")
    if palette:
        col.prop(palette, 'opacity', text="Palette Influence", slider=True)
        if palette.opacity:
            row = col.row(align=True)
            for role in ('SHADOW', 'MIDDLE', 'LIGHT'):
                entry = controls.get('STYLE_' + role)
                if entry:
                    row.prop(entry, 'color', text="")
    col.operator('material.paint_style_convert', icon='BRUSH_DATA')
    head, body = native_section(layout, "gu_native_style")
    head.label(text="More Style Settings")
    if not body:
        return
    body.enabled = not layer.locked
    body.prop(main, 'value', index=2, text="Tone Bands (2–64)")
    body.prop(main, 'value', index=3, text="Protect Detail")
    if brush:
        for index, name in ((3, "Surface Grain"), (2, "Flat Area Direction"), (1, "Seed")):
            body.prop(brush, 'value', index=index, text=name)
    if palette:
        body.prop(palette, 'value', index=0, text="Canvas Weave")
    maps = {e.role for e in layer.id_data.native_paint.entries if e.kind == 'TARGET' and not e.hidden}
    relief = controls.get('STYLE_RELIEF')
    if relief and 'CURVATURE' in maps:
        body.prop(relief, 'opacity', text="Edge Light", slider=True)
        body.prop(relief, 'value', index=0, text="Cavity")
    shade = controls.get('STYLE_SHADE')
    if shade and 'LIGHT' in maps:
        body.prop(shade, 'opacity', text="Baked Light", slider=True)
        if shade.opacity:
            body.prop(shade, 'color', text="Shadow Tint")
    row = body.row()
    row.operator_context = 'INVOKE_DEFAULT'
    op = row.operator('paint.native_evaluate', text="Quarter Size Preview", icon='IMAGE_DATA')
    op.quarter = True
    name = "Style Preview"
    index = 1
    while name in bpy.data.images:
        name = f"Style Preview {index}"
        index += 1
    op.output = name


_CHANNELS = ('color', 'roughness', 'metallic', 'height')


def native_channels(stack, layer):
    """Channels owned by a layer, each with its canvas when it has one."""
    targets = {e.parent_uid: e for e in stack.entries if e.kind == 'TARGET' and e.image}
    return [(e, targets.get(e.uid)) for e in stack.entries if e.kind == 'CHANNEL' and e.parent_uid == layer.uid]


def native_mask(stack, layer):
    return next((e for e in stack.entries if e.kind == 'MASK' and e.parent_uid == layer.uid), None)


def native_label(channel):
    from bl_operators.material_native import BUILTIN
    desc = BUILTIN.get('normal' if channel.role == 'tangent_normal' else channel.role)
    return desc.label if desc else channel.name or channel.role.title()


def native_name(stack, base):
    names = {e.name for e in stack.entries}
    index = 1
    name = base
    while name in names:
        index += 1
        name = f"{base} {index}"
    return name


def native_command(layout, action, text, uid="", icon='NONE', **settings):
    op = layout.operator('paint.native_layer', text=text, icon=icon)
    op.action, op.uid = action, uid
    for key, value in settings.items():
        setattr(op, key, value)
    return op


class MATERIAL_MT_smart_mask(Menu):
    bl_label = "Add Smart Mask"

    def draw(self, context):
        from bl_operators.material_native import SMART_MASKS
        for title, masks in SMART_MASKS:
            self.layout.label(text=title)
            for key, name, _ in masks:
                self.layout.operator('material.smart_mask', text=name).kind = key


class MATERIAL_MT_smart_material(Menu):
    bl_label = "Add Smart Material"

    def draw(self, context):
        from bl_operators.material_native import SMART_MATERIALS
        for key, name, _ in SMART_MATERIALS:
            self.layout.operator('material.smart_material', text=name).kind = key
        self.layout.operator('material.apply_steel')


class MATERIAL_MT_native_add(Menu):
    bl_label = "Add Layer"

    def draw(self, context):
        layout = self.layout
        stack = context.object.active_material.native_paint
        selected = native_selection(stack)
        parent = selected.uid if selected and selected.kind == 'GROUP' else ""
        native_command(layout, 'PAINT', "Paint Layer", parent, 'BRUSH_DATA', name=native_name(stack, "Paint"))
        native_command(layout, 'FILL', "Fill Layer", parent, 'SNAP_FACE', name=native_name(stack, "Fill"))
        native_command(layout, 'GROUP', "Group", parent, 'FILE_FOLDER', name=native_name(stack, "Group"))
        layout.separator()
        row = layout.row()
        if parent:
            row.context_pointer_set("native_image_group", selected)
        row.menu("MATERIAL_MT_native_image", text="Image", icon='IMAGE_DATA')
        layout.menu("MATERIAL_MT_native_pattern_layer", text="Pattern", icon='TEXTURE')
        layout.menu("MATERIAL_MT_paint_style", text="Painting Style", icon='SHADERFX')
        layout.menu("MATERIAL_MT_smart_material", text="Smart Material", icon='MATERIAL')
        from bl_operators import paint_packs, paint_shelf
        if paint_packs.libraries(context):
            layout.operator("wm.call_asset_shelf_popover", text="From Library...",
                            icon='ASSET_MANAGER').name = paint_shelf.SHELF


class MATERIAL_MT_native_layer(Menu):
    bl_label = "Layer Options"

    def draw(self, context):
        layout = self.layout
        stack = context.object.active_material.native_paint
        item = native_selection(stack)
        if item:
            native_command(layout, 'DUPLICATE', "Duplicate", icon='DUPLICATE', selected=True)
            native_command(layout, 'GROUP_ROWS', "Group Selected", icon='NEWFOLDER', name=native_name(stack, "Group"))
            native_command(layout, 'ISOLATE', "Isolate", icon='HIDE_OFF')
            layout.menu("MATERIAL_MT_native_parent", text="Move to Group", icon='FILE_FOLDER')
            layout.separator()
            layout.prop(item, 'locked', text="Lock")
            if item.kind == 'LAYER':
                layout.prop(item, 'clip', text="Clip to Layer Below")
            layout.separator()
            layout.operator("material.library_save", text="Save to My Library...", icon='ASSET_MANAGER').kind = 'smart'
            from bl_operators import paint_smart
            if item.kind == 'LAYER' and paint_smart.mask_roots(stack, item):
                layout.operator("material.library_save", text="Save Mask to My Library...",
                                icon='MOD_MASK').kind = 'mask'
            layout.separator()
        native_command(layout, 'MERGE', "Merge Visible to New Material", name="Merged")
        native_command(layout, 'FLATTEN', "Flatten to New Material", name="Flattened")


class MATERIAL_MT_native_effects(Menu):
    bl_label = "Add Effect"

    def draw(self, context):
        layout = self.layout
        stack = context.object.active_material.native_paint
        layer = native_selection(stack)
        if not layer or layer.kind != 'LAYER':
            return
        layout.menu("MATERIAL_MT_smart_mask", text="Smart Mask", icon='MOD_MASK')
        row = layout.row()
        row.context_pointer_set("native_image_layer", layer)
        row.menu("MATERIAL_MT_native_image", text="Image Mask", icon='IMAGE_DATA')
        layout.menu("MATERIAL_MT_native_generator", text="Procedural Mask", icon='TEXTURE')
        layout.menu("MATERIAL_MT_native_filter", text="Filter", icon='SHADERFX')
        layout.menu("MATERIAL_MT_native_anchor", text="Follow Another Layer", icon='LINKED')
        layout.separator()
        native_command(layout, 'PAINT_MASK', "Extra Painted Mask", layer.uid, 'BRUSH_DATA',
                       name=native_name(stack, "Paint Mask"))
        native_command(layout, 'MASK_FOLDER', "Mask Folder", layer.uid, 'NEWFOLDER',
                       name=native_name(stack, "Mask Folder"))


class MATERIAL_MT_native_more(Menu):
    bl_label = "More"

    def draw(self, context):
        layout = self.layout
        material = context.object.active_material
        stack = material.native_paint
        layout.operator_context = 'INVOKE_DEFAULT'
        op = layout.operator("paint.native_evaluate", text="Channel to Image...", icon='IMAGE_DATA')
        op.output = next(name for name in (f"Paint Preview {i}" if i else "Paint Preview" for i in range(10000))
                         if name not in bpy.data.images)
        op.reuse = False
        op.block = min(128, stack.resolution)
        layout.operator("paint.native_export", text="Export Raw Channels...", icon='EXPORT')
        layout.operator('material.paint_write_asset', icon='ASSET_MANAGER')
        layout.operator('material.bind_native_map', text="Bind Mesh Map...", icon='MESH_DATA')
        layout.separator()
        layout.operator('material.paint_resolution', text="Change Resolution...", icon='FULLSCREEN_ENTER')
        layout.operator('material.paint_transfer', text="Transfer Paint...", icon='MOD_DATA_TRANSFER')
        layout.separator()
        layout.operator_context = 'EXEC_DEFAULT'
        layout.operator("paint.native_publish", text="Reconnect Live Preview", icon='FILE_REFRESH').live = True
        layout.operator("paint.native_publish", text="Use Fixed Snapshot")
        layout.operator("paint.native_publish", text="Disconnect from Shader").disconnect = True
        layout.separator()
        layout.operator("paint.native_check_sources")


class MATERIAL_MT_native_no_canvas(Menu):
    """Offered when a stroke starts on a layer without a canvas"""
    bl_label = "Nothing to Brush Here"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'EXEC_DEFAULT'
        stack = context.object.active_material.native_paint
        if stack.locked:
            layout.label(text="This material is locked", icon='LOCKED')
            layout.prop(stack, "locked")
            return
        item = native_selection(stack)
        owner = item
        while owner and not owner.locked:
            owner = stack.entries.get(owner.parent_uid)
        if owner:
            layout.label(text=f"{owner.name or 'This layer'} is locked", icon='LOCKED')
            layout.prop(owner, 'locked', text="Locked")
            return
        if item and item.kind == 'LAYER':
            if item.fill:
                layout.label(text="A fill covers the whole surface")
            op = layout.operator('material.native_target', text="Paint a Mask", icon='MOD_MASK')
            op.uid, op.channel = item.uid, 'mask'
        parent = item.uid if item and item.kind == 'GROUP' else item.parent_uid if item else ""
        native_command(layout, 'PAINT', "Add Paint Layer", parent, 'BRUSH_DATA', name=native_name(stack, "Paint"))


def draw_native_target(layout, context, stack, layer):
    """One row decides what the next stroke changes."""
    active = stack.entries.get(stack.active_uid)
    mask = native_mask(stack, layer)
    masking = bool(active and active.uid == (mask.uid if mask else None))
    if not layer.fill:
        layout.label(text="Brush Paints On")
        channels = [(c, t) for c, t in native_channels(stack, layer) if t or c.role in _CHANNELS]
        several = context.tool_settings.image_paint.channels
        row = layout.row()
        row.enabled = not layer.locked
        row.prop(several, "use_channels")
        grid = layout.grid_flow(row_major=True, columns=2 if several.use_channels else 3, even_columns=True,
                                align=True)
        grid.enabled = not layer.locked
        if several.use_channels:
            # The stroke finds the other channels of the layer.
            op = grid.operator('material.native_target', text="Channels",
                               depress=any(t and t == active for _, t in channels))
            op.uid, op.channel = layer.uid, 'color'
        for channel, target in () if several.use_channels else channels:
            op = grid.operator('material.native_target', text=native_label(channel), icon='NONE' if target else 'ADD',
                               depress=bool(target and target == active))
            op.uid, op.channel = layer.uid, channel.role
        op = grid.operator('material.native_target', text="Mask", icon='MOD_MASK' if mask else 'ADD', depress=masking)
        op.uid, op.channel = layer.uid, 'mask'
    if layer.hidden:
        layout.label(text="This layer is hidden", icon='HIDE_ON')
    if not layer.fill or masking:
        from bl_operators.paint_limit import draw_brush_help, draw_limit
        draw_limit(layout, stack)
        draw_brush_help(layout, context, stack)
    if masking:
        layout.label(text="Draw to reveal, Ctrl-drag to hide", icon='INFO')
        return
    parent = stack.entries.get(active.parent_uid) if active and active.kind == 'TARGET' else None
    settings = context.tool_settings.image_paint
    if layer.fill or not parent or parent.kind != 'CHANNEL' or not context.image_paint_object or not settings.brush:
        return
    if settings.channels.use_channels:
        from bl_ui.properties_paint_common import draw_paint_channels
        draw_paint_channels(layout, settings, color=False)
    elif parent.role in _CHANNELS[1:]:
        layout.prop(context.object.active_material, 'paint_value', slider=True,
                    text="Height (0.5 is flat)" if parent.role == 'height' else native_label(parent))
    if settings.channels.use_color if settings.channels.use_channels else parent.role not in _CHANNELS[1:]:
        head, body = native_section(layout, "gu_native_brush_color", closed=False)
        head.label(text="Brush Color")
        owner = settings.unified_paint_settings if settings.brush.use_unified_color else settings.brush
        head.prop(owner, 'color', text="")
        if body:
            body.template_color_picker(owner, 'color', value_slider=True)


VECTORS = {'normal', 'tangent_normal', 'tangent', 'coat_normal', 'subsurface_radius'}


def draw_native_fill(layout, stack, layer):
    col = layout.column(align=True)
    col.enabled = not layer.locked
    for channel, target in native_channels(stack, layer):
        if target:
            continue
        row = col.row(align=True).split(factor=.45, align=True)
        name = row.row(align=True)
        name.alignment = 'LEFT'
        name.operator('material.native_use_channel', text=native_label(channel), emboss=False,
                      icon='CHECKBOX_DEHLT' if channel.locked else 'CHECKBOX_HLT').uid = channel.uid
        mapped = next((e for e in stack.entries if e.parent_uid == layer.uid and e.kind == 'EFFECT'
                       and e.role == channel.role + '.UV_FILL'), None)
        if channel.locked:
            row.label(text="")
        elif mapped:
            from bl_operators.paint_images import image_entry
            source = image_entry(stack, mapped)
            row.context_pointer_set("native_image_effect", mapped)
            row.menu("MATERIAL_MT_native_image", icon='IMAGE_DATA', translate=False,
                     text=source.image.name if source and source.image else "Missing Image")
            continue
        elif channel.role == 'color' or channel.role.endswith('_tint') or channel.role == 'emission':
            row.prop(channel, 'color', text="")
        elif channel.role in {'roughness', 'metallic'}:
            row.prop(channel, 'factor', text="", slider=True)
        elif channel.role in VECTORS:
            values = row.row(align=True)
            for index in range(3):
                values.prop(channel, 'value', index=index, text="")
        else:
            row.prop(channel, 'value', index=0, text="")
        if not channel.locked and channel.role not in VECTORS:
            row.context_pointer_set("native_image_channel", channel)
            row.menu("MATERIAL_MT_native_image", text="", icon='IMAGE_DATA')


def draw_native_channels(layout, stack, layer):
    """Blend modes, patterns and optional shader channels. Rarely needed while painting."""
    from bl_operators.material_native import BUILTIN, SOCKETS
    bindings = {e.role[7:]: e for e in stack.entries if e.parent_uid == layer.uid and
                e.kind == 'EFFECT' and e.role.startswith('OUTPUT.')}
    col = layout.column()
    col.enabled = not layer.locked
    for channel, target in native_channels(stack, layer):
        binding = bindings.get(channel.role)
        if channel.locked or not (target or layer.fill or binding):
            continue
        row = col.row(align=True)
        if not layer.fill:
            row.operator('material.native_use_channel', text="", emboss=False, icon='CHECKBOX_HLT').uid = channel.uid
        row.label(text=native_label(channel))
        if not binding:
            row.prop(channel, 'blend', text="")
            if channel.role in _CHANNELS:
                button = row.row(align=True)
                button.context_pointer_set("native_pattern_channel", channel)
                button.menu("MATERIAL_MT_native_pattern", text="", icon='TEXTURE')
            continue
        key = 'normal' if channel.role == 'tangent_normal' else channel.role
        if key in SOCKETS:
            row.prop(binding, "shader_output", text="Shader", toggle=True)
        row.prop(channel, 'opacity', text="", slider=True)
        desc = BUILTIN.get(key)
        if key == 'emission' or (target and desc and desc.components == 1):
            col.prop(channel, 'value', index=3, text="Strength" if key == 'emission' else "White Value")
    unused = [c for c, t in native_channels(stack, layer) if c.locked and t]
    for channel in unused:
        col.operator('material.native_use_channel', text=f"{native_label(channel)} (off)", emboss=False,
                     icon='CHECKBOX_DEHLT').uid = channel.uid
    if layer.role != 'DESIGNER':
        col.menu("MATERIAL_MT_native_output", icon='ADD')


def draw_native_recording(layout, context, material, active):
    """Strokes stored as editable records."""
    from bl_operators.paint_palette import brush_target
    several = brush_target(context)[0] == 'CHANNELS'
    armed = material.get("_gu_record_canvas") == active.uid and not several
    row = layout.row()
    row.enabled = not several
    row.operator("paint.native_record", text="Record Strokes", icon='REC', depress=armed).action = 'ARM'
    if several:
        layout.label_multiline(text="Recording works on one channel. Switch off Paint Several Channels to record.")
    elif armed:
        layout.label_multiline(text="Draw in the viewport or Image Editor. Release to apply. Ctrl erases.")


def draw_native_marks(layout, stack):
    """Stamps and clones are layers of their own. Paths are listed with the strokes."""
    from bl_operators.paint_surface import editable
    for label, index in editable(stack):
        if index < 0:
            layout.operator("paint.surface_edit", text=f"Edit {label}", icon='CURVE_BEZCURVE').index = index


def native_maps(stack):
    """Mesh maps with an image, by role."""
    groups = {e.uid for e in stack.entries if e.role == 'GRAPH_MAPS'}
    return {e.role: e for e in stack.entries if e.kind == 'TARGET' and e.parent_uid in groups and e.image}


def native_view_name(stack, view):
    from bl_operators.paint_bake import LABELS
    names = {'MATERIAL': "Material", 'LAYER': "Highlight Layer", 'LAYER_MASK': "Layer Mask",
             'CHECKER': "UV Checker"}
    if view in names:
        return names[view]
    if view in native_maps(stack):
        return LABELS.get(view, view.replace('_', ' ').title())
    channel = next((e for e in stack.entries if e.kind == 'CHANNEL' and e.role == view), None)
    return native_label(channel) if channel else view.replace('_', ' ').title()


class MATERIAL_MT_native_view(Menu):
    """Show one part of the paint on the model. Renders and files do not change"""
    bl_label = "Show"

    def draw(self, context):
        layout = self.layout
        stack = context.object.active_material.native_paint
        paint = context.tool_settings.image_paint
        known = paint.bl_rna.properties['view'].enum_items

        def item(layout, view, icon='NONE'):
            layout.prop_enum(paint, "view", view, text=native_view_name(stack, view), icon=icon)

        item(layout, 'MATERIAL', 'MATERIAL')
        layout.separator()
        layout.label(text="One Channel")
        used = {e.role for e in stack.entries if e.kind == 'CHANNEL'}
        for role in dict.fromkeys((*_CHANNELS, *(i.identifier for i in known if i.identifier in used))):
            item(layout, role)
        layout.separator()
        layout.label(text="Selected Layer")
        item(layout, 'LAYER', 'OVERLAY')
        item(layout, 'LAYER_MASK', 'MOD_MASK')
        layout.separator()
        layout.label(text="Mesh")
        item(layout, 'CHECKER', 'UV')
        for role in native_maps(stack):
            if role in known:
                item(layout, role)


def draw_native_view(layout, context, stack):
    """What the viewport shows while painting, and a way back to the material."""
    from bl_operators.paint_view import library_light, neutral, viewport
    paint = context.tool_settings.image_paint
    space = viewport(context)
    row = layout.row(align=True)
    shown = paint.view != 'MATERIAL'
    row.alert = shown
    row.menu("MATERIAL_MT_native_view", text=f"Show: {native_view_name(stack, paint.view)}",
             icon='HIDE_OFF', translate=False)
    if shown:
        row.prop_enum(paint, "view", 'MATERIAL', text="", icon='X')
    row = row.row(align=True)
    row.alert = False
    row.operator("material.paint_neutral_light", text="", icon='LIGHT_SUN', depress=bool(space and neutral(space)))
    if space and library_light(space):
        row = layout.row(align=True)
        row.label(text=space.shading.studio_light[3:].rpartition('.')[0], icon='WORLD', translate=False)
        row.operator("material.paint_library_light_off", text="", icon='X')
    if not shown:
        return
    if space and not space.overlay.show_overlays:
        row = layout.row()
        row.label(text="Viewport overlays are off", icon='INFO')
        row.prop(space.overlay, "show_overlays", text="Turn On", toggle=True)
    elif paint.view in {'LAYER', 'LAYER_MASK'}:
        selected = native_selection(stack)
        if not selected or selected.kind != 'LAYER':
            layout.label(text="Select a layer to see where it shows", icon='INFO')
    elif paint.view != 'CHECKER' and paint.view not in native_maps(stack):
        from bl_operators.paint_export import channels
        if paint.view not in channels(stack):
            layout.label(text="Checks: nothing painted here yet", icon='INFO')


def draw_native_maps(layout, stack):
    for group in stack.entries:
        if group.role not in {'GRAPH_MAPS', 'SCULPT_MAPS'}:
            continue
        for entry in stack.entries:
            if entry.parent_uid != group.uid or not entry.image:
                continue
            icon = 'ERROR' if entry.hidden else 'IMAGE_DATA'
            if group.role == 'SCULPT_MAPS':
                layout.label(text=entry.name, icon=icon)
            else:
                from bl_operators.paint_bake import LABELS
                made = ("Baked" if "gu_bake" in entry.image else "Automatic" if "gu_map_signature" in entry.image
                        else entry.image.name)
                op = layout.operator('material.bind_native_map', icon=icon,
                                     text=f"{LABELS.get(entry.role, entry.name.title())} · {made}")
                op.role, op.image = entry.role, entry.image.name


def draw_native_steel(layout, stack, group):
    box = layout.box()
    box.enabled = not group.locked
    row = box.row()
    row.operator_context = 'INVOKE_DEFAULT'
    row.operator('material.native_steel_controls', text="Edit Weathering").uid = group.uid
    coats = {e.uid for e in stack.entries if e.parent_uid == group.uid and e.role == 'coat'}
    for entry in stack.entries:
        if entry.parent_uid in coats and entry.kind == 'CHANNEL' and entry.role == 'color':
            row = box.row()
            row.enabled = not stack.entries[entry.parent_uid].locked
            row.prop(entry, 'color', text="Paint Color")


def draw_native_paint(layout, context, material, *, compact=False):
    """Layers first, then only what the selected layer needs. All edits and evaluation run in C++."""
    stack = material.native_paint
    if stack.version != 1 or not stack.is_valid:
        layout.label(text="Unrecognized paint data. Keep the original file.", icon='ERROR')
        return
    if not material.is_editable or material.override_library:
        layout.label(text="Make the material local before editing", icon='INFO')
        return
    if context.mode != 'PAINT_TEXTURE':
        layout.operator("paint.texture_paint_toggle", text="Continue Painting", icon='TPAINT_HLT')
    elif context.image_paint_object and context.tool_settings.image_paint.mode != 'MATERIAL':
        op = layout.operator("wm.context_set_enum", text="Paint on Layers", icon='TPAINT_HLT')
        op.data_path, op.value = "tool_settings.image_paint.mode", 'MATERIAL'

    if context.mode == 'PAINT_TEXTURE' and context.tool_settings.image_paint.mode == 'MATERIAL':
        draw_native_view(layout, context, stack)

    selected = native_selection(stack)
    row = layout.row()
    row.column().template_material_paint_layers(material)
    col = row.column(align=True)
    col.enabled = not stack.locked
    col.menu("MATERIAL_MT_native_add", text="", icon='ADD')
    sub = col.column(align=True)
    sub.enabled = bool(selected)
    sub.operator_context = 'INVOKE_DEFAULT'
    sub.operator("material.native_delete", text="", icon='REMOVE')
    col.menu("MATERIAL_MT_native_layer", text="", icon='DOWNARROW_HLT')
    col.separator()
    sub = col.column(align=True)
    sub.enabled = bool(selected)
    native_command(sub, 'UP', "", icon='TRIA_UP', selected=True)
    native_command(sub, 'DOWN', "", icon='TRIA_DOWN', selected=True)
    if stack.locked:
        # Everything that changes paint is left out. Selecting, previewing and exporting still work.
        layout.prop(stack, "locked", text="Locked. Click to Unlock", toggle=True)
        selected = None
    elif any(e.is_isolated_out for e in stack.entries):
        native_command(layout, 'SHOW_ALL', "Show All Layers", icon='HIDE_ON')

    if not material.get("_gu_native_live_v1"):
        row = layout.row()
        row.label(text="Live preview is off", icon='INFO')
        row.operator("paint.native_publish", text="Show on Model").live = True
    if stack.locked:
        pass
    elif not selected:
        layout.label(text="Add a layer to start", icon='INFO')
    else:
        layout.prop(selected, 'opacity', text="Opacity", slider=True)
        from bl_operators.paint_own import draw_used
        draw_used(layout, context)
    if selected and selected.kind == 'GROUP':
        if selected.role == 'STEEL':
            draw_native_steel(layout, stack, selected)
    elif selected:
        draw_native_layer(layout, context, stack, selected, compact)
    if compact:
        return

    if not stack.locked and context.object and context.object.type == 'MESH':
        from bl_operators.paint_bake import baked, draw_bake, fits
        head, body = native_section(layout, "gu_native_maps")
        stale = baked(stack) and fits(material) is False
        head.label(text="Mesh Maps: Out of Date" if stale else "Mesh Maps", icon='ERROR' if stale else 'NONE')
        if body:
            draw_bake(body, context, material)
            draw_native_maps(body.column(align=True), stack)
    head, body = native_section(layout, "gu_native_library")
    head.label(text="Material Library")
    if body:
        from bl_operators.paint_shelf import draw_library
        draw_library(body, context)
    head, body = native_section(layout, "gu_native_export")
    head.label(text="Export Textures")
    if body:
        from bl_operators.paint_export import draw_export
        draw_export(body, context, material)
    baseline = material.get('_gu_native_asset_v1')
    if not stack.locked and hasattr(baseline, 'get') and isinstance(baseline.get('revision'), int):
        head, body = native_section(layout, "gu_native_asset")
        head.label(text=f"Asset Revision {baseline['revision']}")
        if body:
            body.menu("MATERIAL_MT_native_revision", icon='FILE_REFRESH')
            body.label(text="Updates keep local pixels and overrides")
            row = body.row(align=True)
            native_command(row, 'RESET_ASSET', "Reset Settings")
            native_command(row, 'LOCAL_ASSET', "Disconnect Asset")
    layout.separator()
    row = layout.row(align=True)
    row.operator_context = 'INVOKE_DEFAULT'
    row.menu("MATERIAL_MT_native_more")
    from bl_operators.material_workspace import stack_tiles
    tiles = stack_tiles(stack)
    row = layout.row(align=True)
    text = (f"{stack.resolution} × {stack.resolution} px"
              + (f", UV tiles {', '.join(map(str, tiles[:4]))}{'…' if len(tiles) > 4 else ''}" if tiles != [1001] else ""))
    if stack.locked:
        row.label(text=text)
    else:
        row.operator_context = 'INVOKE_DEFAULT'
        row.operator("material.paint_resolution", text=text)
        row.operator("material.native_tiles", text="", icon='ADD')


def draw_native_layer(layout, context, stack, layer, compact):
    controls = {e.role: e for e in stack.entries
                if e.parent_uid == layer.uid and e.kind == 'EFFECT' and e.role.startswith('STYLE')}
    pigment = next((e for e in stack.entries
                    if e.kind == 'EFFECT' and e.parent_uid == layer.uid and e.role == 'PIGMENT'), None)
    if 'STYLE' in controls:
        if pigment:
            layout.prop(pigment, 'hidden', text="Recalculate Style", toggle=True)
            layout.label_multiline(text="Recalculation may change brush marks. Turn off to restore saved color.")
        if not pigment or pigment.hidden:
            draw_native_style(layout, layer, controls)
    else:
        if pigment:
            target = next((e for e in stack.entries if e.parent_uid == pigment.uid and e.image), None)
            if target:
                native_command(layout, 'SELECT', "Paint Pigment", target.uid, 'BRUSH_DATA')
        if layer.fill:
            draw_native_fill(layout, stack, layer)
            from bl_operators.paint_shelf import draw_placement
            draw_placement(layout, context.object.active_material)
    mask = native_mask(stack, layer)
    if layer.fill:
        row = layout.row()
        row.enabled = not layer.locked
        op = row.operator('material.native_target', text="Paint Mask" if mask else "Add Mask", icon='MOD_MASK',
                          depress=bool(mask and mask.uid == stack.active_uid))
        op.uid, op.channel = layer.uid, 'mask'
    draw_native_target(layout, context, stack, layer)
    draw_native_marks(layout, stack)
    if mask:
        layout.prop(mask, 'invert', text="Invert Mask")
    if compact:
        return
    if 'STYLE' not in controls:
        head, body = native_section(layout, "gu_native_effects")
        head.label(text="Effects")
        sub = head.row()
        sub.enabled = not layer.locked
        sub.menu("MATERIAL_MT_native_effects", text="", icon='ADD')
        if body:
            body.enabled = not layer.locked
            draw_native_effect_list(body, stack, layer)
        head, body = native_section(layout, "gu_native_channels")
        head.label(text="Channel Settings")
        if body:
            draw_native_channels(body, stack, layer)
    active = stack.entries.get(stack.active_uid)
    parent = stack.entries.get(active.parent_uid) if active else None
    if active and active.image and (active.kind == 'MASK' or parent):
        from bl_operators.paint_strokes import draw_strokes, records
        recordable = active.kind == 'MASK' or parent.role in {'color', 'MASK.PAINT'}
        count = sum(1 for _ in records(active.image))
        if recordable or count:
            head, body = native_section(layout, "gu_native_history", closed=False)
            head.label(text=f"Strokes and Paths ({count})" if count else "Strokes and Paths")
            if body:
                if recordable:
                    draw_native_recording(body, context, context.object.active_material, active)
                sub = body.column()
                sub.enabled = not layer.locked
                draw_strokes(sub, context, stack)


def draw_material_layers(layout, context, material, *, viewport=False):
    obj = context.object
    if material.native_paint.version:
        draw_native_paint(layout, context, material, compact=viewport)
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
    layout.prop(material, "paint_tiles", placeholder="From UVs")
    op = layout.operator("material.native_start", text="Start Painting", icon='TPAINT_HLT')
    op.resolution = material.paint_resolution
    op.tiles = material.paint_tiles
    from bl_operators.paint_sets import waiting
    others = len(waiting(obj))
    if others > 1:
        layout.operator("material.start_all", text=f"Start All {others} Materials").resolution = material.paint_resolution


class MATERIAL_PT_paint_stack(MaterialButtonsPanel, Panel):
    bl_label = "Material Painting"

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj and obj.type == 'MESH' and context.material and context.material == obj.active_material

    def draw(self, context):
        draw_material_layers(self.layout, context, context.material)


classes = (
    MATERIAL_PT_paint_export_presets,
    MATERIAL_MT_smart_mask,
    MATERIAL_MT_smart_material,
    MATERIAL_MT_native_add,
    MATERIAL_MT_native_layer,
    MATERIAL_MT_native_effects,
    MATERIAL_MT_native_more,
    MATERIAL_MT_native_view,
    MATERIAL_MT_native_no_canvas,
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
