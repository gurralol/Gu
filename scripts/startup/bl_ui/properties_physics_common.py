# SPDX-FileCopyrightText: 2009-2023 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

import bpy
from bl_ui.utils import PresetPanel
from bpy.types import (
    Panel,
    UIList,
)
from bpy.app.translations import (
    contexts as i18n_contexts,
    pgettext_iface as iface_,
)


class PhysicButtonsPanel:
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "physics"

    @classmethod
    def poll(cls, context):
        return (context.object) and context.engine in cls.COMPAT_ENGINES


def physics_add(layout, md, name, type, typeicon, toggles):
    row = layout.row(align=True)
    if md:
        row.operator(
            "object.modifier_remove",
            text=name,
            text_ctxt=i18n_contexts.default,
            icon='X',
        ).modifier = md.name
        if toggles:
            row.prop(md, "show_viewport", text="")
            row.prop(md, "show_render", text="")
        return row
    else:
        row.operator(
            "object.modifier_add",
            text=name,
            text_ctxt=i18n_contexts.default,
            icon=typeicon,
        ).type = type
        return None


def physics_add_special(layout, data, name, addop, removeop, typeicon):
    row = layout.row(align=True)
    if data:
        row.operator(removeop, text=name, text_ctxt=i18n_contexts.default, icon='X')
    else:
        row.operator(addop, text=name, text_ctxt=i18n_contexts.default, icon=typeicon)


def tetrahedral_soft_body_modifier(obj):
    return next((md for md in obj.modifiers if md.type == 'TETRAHEDRAL_SOFT_BODY'), None)


def liquid_modifier(obj):
    return next((md for md in obj.modifiers if md.type == 'LIQUID'), None)


def strand_modifier(obj):
    return next((md for md in obj.modifiers if md.type == 'STRAND'), None)


def physics_group(scene, obj):
    for group in scene.physics_groups:
        if any(member.object == obj for member in group.members):
            return group
    return scene.physics_groups[0]


def physics_group_ui(layout, context):
    group = physics_group(context.scene, context.object)
    layout.label(text=iface_("Simulation Group: %s") % group.name, translate=False)


def physics_diagnostics_ui(layout, context):
    group = physics_group(context.scene, context.object)
    header, panel = layout.panel("body_group_diagnostics", default_closed=True)
    header.label(text="Diagnostics")
    if panel:
        panel.label(text=group.point_cache.info, translate=False)
        index = context.scene.physics_groups.find(group.name)
        groups = context.scene.evaluated_get(context.evaluated_depsgraph_get()).physics_groups
        if 0 <= index < len(groups) and groups[index].active_device != 'NONE':
            panel.prop(groups[index], "active_device")
            panel.prop(groups[index], "solve_ms")
        else:
            panel.label(text="No live simulation")



def physics_vertex_group_source(context, modifier):
    obj = context.object
    for md in obj.modifiers:
        if md == modifier:
            break
        if md.type == 'VERTEX_GROUPS' and md.show_viewport:
            return obj.evaluated_get(context.evaluated_depsgraph_get())
    return obj


def pin_groups_ui(layout, obj, modifier):
    """The pin groups of a physics body modifier, each following its animation or a bone."""
    for index, pin in enumerate(modifier.pin_groups):
        box = layout.box()
        row = box.row()
        row.label(text=pin.name, icon='GROUP_VERTEX')
        row.operator("object.physics_pin_remove", text="", icon='X').index = index
        box.prop_search(pin, "vertex_group", obj, "vertex_groups")
        box.prop(pin, "object")
        if pin.object is not None:
            box.prop_search(pin, "bone", pin.object.data, "bones")
        col = box.column()
        col.use_property_decorate = True
        col.prop(pin, "strength", slider=True)
        col.prop(pin, "damping", slider=True)
    layout.operator("object.physics_pin_add", icon='ADD')


def attachments_ui(layout, context, modifier, *, jiggle=False, rigid_body=False):
    """Draw attachments for the active modifier, rigid body or jiggle constraint."""
    layout.use_property_split = True
    layout.use_property_decorate = True
    layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
    obj = context.object
    deformable = not (jiggle or rigid_body)
    if jiggle:
        layout.context_pointer_set("attachment_constraint", modifier)
    for index, attachment in enumerate(modifier.attachments):
        box = layout.box()
        row = box.row()
        row.label(text=attachment.name, icon='CONSTRAINT')
        remove = row.operator("object.physics_attachment_remove", text="", icon='X')
        remove.index = index
        remove.rigid_body = rigid_body
        if jiggle:
            box.prop(attachment, "bone_position", slider=True)
        elif obj.type == 'CURVES':
            box.prop_search(attachment, "point_attribute", obj.data, "attributes")
        else:
            group_owner = obj if rigid_body else physics_vertex_group_source(context, modifier)
            box.prop_search(attachment, "vertex_group", group_owner, "vertex_groups")
        box.prop(attachment, "target")
        if deformable:
            box.prop(attachment, "mode")
        mode = attachment.mode if deformable else None
        if mode == 'SURFACE_SLIDE':
            owner, collection = ((obj.data, "attributes") if obj.type == 'CURVES' else
                                 (physics_vertex_group_source(context, modifier), "vertex_groups"))
            box.prop_search(attachment, "slide_group", owner, collection)
            box.prop(attachment, "return_time")
            box.prop(attachment, "use_smooth_crossings")
            if attachment.use_smooth_crossings:
                box.prop(attachment, "surface_smoothing")
            box.prop_search(attachment, "settle_group", owner, collection)
        elif mode != 'SLIDING_EYELET':
            box.prop(attachment, "strength", slider=True)
        if mode != 'SLIDING_EYELET':
            box.prop(attachment, "patch_stiffness")
            box.prop(attachment, "break_force")
            if attachment.break_force > 0:
                box.prop(attachment, "release_time")
            if attachment.patch_stiffness > 0 or attachment.break_force > 0:
                box.prop(attachment, "patch_falloff")
        if deformable and modifier.type == 'TETRAHEDRAL_SOFT_BODY' and mode == 'PIVOT':
            for prop in ("bend_stiffness", "bend_damping"):
                box.prop(attachment, prop, slider=True)
                box.prop_search(attachment, prop + "_group", group_owner, "vertex_groups")
        if mode == 'SLIDING_EYELET':
            if obj.type == 'MESH':
                box.prop(attachment, "use_eyelet_bend")
            if obj.type != 'MESH' or not attachment.use_eyelet_bend:
                box.prop(attachment, "eyelet_smoothness", slider=True)
            box.prop(attachment, "max_distance", text="Max Bind Distance")
        else:
            box.prop(attachment, "max_distance")
        if deformable and modifier.type == 'TETRAHEDRAL_SOFT_BODY':
            box.prop(attachment, "show_links")
    layout.operator("object.physics_attachment_add", icon='ADD').rigid_body = rigid_body


class PHYSICS_PT_add(PhysicButtonsPanel, Panel):
    bl_label = ""
    bl_options = {'HIDE_HEADER'}
    COMPAT_ENGINES = {
        'BLENDER_RENDER',
        'BLENDER_EEVEE',
        'BLENDER_WORKBENCH',
    }

    def draw(self, context):
        layout = self.layout

        flow = layout.grid_flow(row_major=True, columns=0, even_columns=True, even_rows=False, align=True)

        obj = context.object

        col = flow.column()

        if not obj.field or obj.field.type == 'NONE':
            col.operator("object.forcefield_toggle", text="Force Field", icon='FORCE_FORCE')
        else:
            col.operator("object.forcefield_toggle", text="Force Field", icon='X')

        if obj.type == 'MESH':
            row = physics_add(col, context.collision, "Collision", 'COLLISION', 'MOD_PHYSICS', False)
            if row and obj.collision:
                row.prop(obj.collision, "use", text="", icon='HIDE_OFF' if obj.collision.use else 'HIDE_ON')

            physics_add(col, context.cloth, "Cloth", 'CLOTH', 'MOD_CLOTH', True)
            tet_soft_body = tetrahedral_soft_body_modifier(obj)
            physics_add(col, tet_soft_body, "Tetrahedral Soft Body", 'TETRAHEDRAL_SOFT_BODY', 'MOD_SOFT', True)

        if obj.type in {'MESH', 'CURVES'}:
            physics_add(col, strand_modifier(obj), "Strand", 'STRAND', 'STRANDS', True)

        if obj.type == 'MESH':
            physics_add(col, context.dynamic_paint, "Dynamic Paint", 'DYNAMIC_PAINT', 'MOD_DYNAMICPAINT', True)

        col = flow.column()

        if obj.type in {'MESH', 'LATTICE', 'CURVE', 'SURFACE', 'FONT'}:
            physics_add(col, context.soft_body, "Soft Body", 'SOFT_BODY', 'MOD_SOFT', True)

        if obj.type == 'MESH':
            physics_add(col, liquid_modifier(obj), "Liquid", 'LIQUID', 'MOD_FLUIDSIM', True)
            physics_add(col, context.fluid, "Fluid (Mantaflow)", 'FLUID', 'MOD_FLUIDSIM', True)

            physics_add_special(
                col, obj.rigid_body, "Rigid Body",
                "rigidbody.object_add",
                "rigidbody.object_remove",
                'RIGID_BODY',
            )

        # all types of objects can have rigid body constraint.
        physics_add_special(
            col, obj.rigid_body_constraint, "Rigid Body Constraint",
            "rigidbody.constraint_add",
            "rigidbody.constraint_remove",
            'RIGID_BODY_CONSTRAINT',
        )

class PHYSICS_UL_group_cache_slots(UIList):
    def draw_item(self, _context, layout, _data, item, icon, _active_data, _active_propname, index):
        layout.prop(item, "name", text="", icon_value=icon, emboss=False,
                    placeholder=iface_("Bake Slot %d") % (index + 1), translate=False)

def point_cache_bake_button(layout, cache):
    if cache.id_data.override_library and not cache.use_disk_cache:
        layout.operator("ptcache.bake", icon='STATUS_ERROR', text="Bake (Disk Cache mandatory)")
    elif cache.is_baked:
        layout.operator("ptcache.free_bake", text="Delete Bake")
    else:
        layout.operator("ptcache.bake", text="Bake").bake = True


def point_cache_ui(self, cache, enabled, cachetype, *, show_frame_range=True):
    layout = self.layout
    layout.use_property_split = True

    layout.context_pointer_set("point_cache", cache)

    is_saved = bpy.data.is_saved
    is_group = cachetype == 'PHYSICS_GROUP'

    # NOTE: TODO temporarily used until the animate properties are properly skipped.
    layout.use_property_decorate = False  # No animation (remove this later on).

    if not cachetype == 'RIGID_BODY':
        row = layout.row()
        row.template_list(
            "PHYSICS_UL_group_cache_slots" if is_group else "UI_UL_list", "point_caches", cache, "point_caches",
            cache.point_caches, "active_index", rows=1,
        )
        col = row.column(align=True)
        col.operator("ptcache.add", icon='ADD', text="")
        col.operator("ptcache.remove", icon='REMOVE', text="")

    if cachetype in {'PSYS', 'HAIR'}:
        col = layout.column()
        col.prop(cache, "use_external")

    if cache.use_external:
        col = layout.column()
        col.prop(cache, "index", text="Index")
        col.prop(cache, "filepath", text="Path")

        cache_info = cache.info
        if cache_info:
            col = layout.column()
            col.alignment = 'RIGHT'
            col.label(text=cache_info)
    else:
        if cachetype == 'DYNAMIC_PAINT':
            if not is_saved:
                col = layout.column(align=True)
                col.alignment = 'RIGHT'
                col.label(text="Cache is disabled until the file is saved")
                layout.enabled = False

    if not cache.use_external:
        col = layout.column(align=True)

        if show_frame_range and cachetype not in {'PSYS', 'DYNAMIC_PAINT'}:
            col.enabled = enabled
            col.prop(cache, "frame_start", text="Simulation Start")
            col.prop(cache, "frame_end")

        if cachetype not in {'CLOTH', 'TETRAHEDRAL_SOFT_BODY', 'DYNAMIC_PAINT', 'RIGID_BODY', 'PHYSICS_GROUP'}:
            col.prop(cache, "frame_step")

        cache_info = cache.info
        if cache_info:  # avoid empty space.
            col = layout.column(align=True)
            col.alignment = 'RIGHT'
            col.label(text=cache_info)

        has_disk_settings = cachetype not in {'DYNAMIC_PAINT', 'RIGID_BODY'}
        can_bake = not has_disk_settings or not cache.id_data.library or cache.use_disk_cache

        if is_group:
            row = layout.row()
            row.enabled = can_bake and not cache.is_baking and (enabled or cache.is_baked)
            point_cache_bake_button(row, cache)
            header, layout = layout.panel("physics_group_bake_tools", default_closed=True)
            header.label(text="Bake Tools")
            if layout is None:
                return
            layout.context_pointer_set("point_cache", cache)

        if has_disk_settings:
            if not is_saved:
                col = layout.column(align=True)
                col.alignment = 'RIGHT'
                col.label(text="Options are disabled until the file is saved")

            flow = layout.grid_flow(row_major=True, columns=0, even_columns=True, even_rows=False, align=True)
            flow.enabled = enabled and is_saved

            col = flow.column(align=True)
            col.prop(cache, "use_disk_cache")

            subcol = col.column()
            subcol.active = cache.use_disk_cache
            subcol.prop(cache, "use_library_path", text="Use Library Path")

            if not can_bake:
                col = layout.column(align=True)
                col.alignment = 'RIGHT'

                col.separator()

                col.label(text="Linked object baking requires Disk Cache to be enabled")
        else:
            layout.separator()

        flow = layout.grid_flow(row_major=True, columns=0, even_columns=True, even_rows=False, align=False)
        col = flow.column()
        col.active = can_bake

        if not is_group:
            point_cache_bake_button(col, cache)

        sub = col.row()
        sub.enabled = enabled
        sub.operator("ptcache.bake", text="Calculate to Frame").bake = False

        sub = col.column()
        sub.enabled = enabled
        sub.operator("ptcache.bake_from_cache", text="Current Cache to Bake")

        col = flow.column()
        col.operator("ptcache.bake_all", text="Bake All Physics").bake = True
        col.operator("ptcache.free_bake_all", text="Delete All Physics Bakes" if is_group else "Delete All Bakes")
        update_label = "Update All Physics to Frame" if is_group else "Update All to Frame"
        col.operator("ptcache.bake_all", text=update_label).bake = False


def effector_weights_ui(self, weights, weight_type):
    layout = self.layout
    layout.use_property_split = True

    # NOTE: TODO temporarily used until the animate properties are properly skipped.
    layout.use_property_decorate = False  # No animation (remove this later on).

    layout.prop(weights, "collection")

    flow = layout.grid_flow(row_major=True, columns=0, even_columns=True, even_rows=False, align=True)

    col = flow.column()
    col.prop(weights, "gravity", slider=True)
    col.prop(weights, "all", slider=True)
    col.prop(weights, "force", slider=True)
    col.prop(weights, "vortex", slider=True)

    col = flow.column()
    col.prop(weights, "magnetic", slider=True)
    col.prop(weights, "harmonic", slider=True)
    col.prop(weights, "charge", slider=True)
    col.prop(weights, "lennardjones", slider=True)

    col = flow.column()
    col.prop(weights, "wind", slider=True)
    col.prop(weights, "curve_guide", slider=True)
    col.prop(weights, "texture", slider=True)

    if weight_type != 'FLUID':
        col.prop(weights, "smokeflow", slider=True)

    col = flow.column()
    col.prop(weights, "turbulence", slider=True)
    col.prop(weights, "drag", slider=True)
    col.prop(weights, "boid", slider=True)


def basic_force_field_settings_ui(self, field):
    layout = self.layout
    layout.use_property_split = True

    if not field or field.type == 'NONE':
        return

    flow = layout.grid_flow(row_major=True, columns=0, even_columns=True, even_rows=False, align=True)

    col = flow.column()

    if field.type == 'DRAG':
        col.prop(field, "linear_drag", text="Linear")
    else:
        col.prop(field, "strength")

    if field.type == 'TURBULENCE':
        col.prop(field, "size")
        col.prop(field, "flow")

    elif field.type == 'HARMONIC':
        col.prop(field, "harmonic_damping", text="Damping")
        col.prop(field, "rest_length")

    elif field.type == 'VORTEX' and field.shape != 'POINT':
        col.prop(field, "inflow")

    elif field.type == 'DRAG':
        col.prop(field, "quadratic_drag", text="Quadratic")

    else:
        col.prop(field, "flow")

    sub = col.column(heading="Affect")

    sub.prop(field, "apply_to_location", text="Location")
    sub.prop(field, "apply_to_rotation", text="Rotation")

    col = flow.column()
    sub = col.column(align=True)
    sub.prop(field, "noise", text="Noise Amount")
    sub.prop(field, "seed", text="Seed")

    if field.type == 'TURBULENCE':
        col.prop(field, "use_global_coords", text="Global")

    elif field.type == 'HARMONIC':
        col.prop(field, "use_multiple_springs")

    if field.type == 'FORCE':
        col.prop(field, "use_gravity_falloff", text="Gravitation")

    col.prop(field, "use_absorption")
    col.prop(field, "wind_factor")


def basic_force_field_falloff_ui(self, field):
    layout = self.layout

    if not field or field.type == 'NONE':
        return

    col = layout.column()
    col.prop(field, "z_direction")
    col.prop(field, "falloff_power", text="Power", text_ctxt=i18n_contexts.id_particlesettings)

    col = layout.column(align=False, heading="Min Distance")
    col.use_property_decorate = False
    row = col.row(align=True)
    sub = row.row(align=True)
    sub.prop(field, "use_min_distance", text="")
    sub = sub.row(align=True)
    sub.active = field.use_min_distance
    sub.prop(field, "distance_min", text="")
    row.prop_decorator(field, "distance_min")

    col = layout.column(align=False, heading="Max Distance")
    col.use_property_decorate = False
    row = col.row(align=True)
    sub = row.row(align=True)
    sub.prop(field, "use_max_distance", text="")
    sub = sub.row(align=True)
    sub.active = field.use_max_distance
    sub.prop(field, "distance_max", text="")
    row.prop_decorator(field, "distance_max")


class TetrahedralSoftBodyPanel(PhysicButtonsPanel):
    COMPAT_ENGINES = PHYSICS_PT_add.COMPAT_ENGINES

    @classmethod
    def poll(cls, context):
        return super().poll(context) and tetrahedral_soft_body_modifier(context.object) is not None


class PhysicsMaterialPreset(PresetPanel):
    # Blender's preset menu title is global. Only show it on the body it came
    # from, and only while its material still matches the applied values.
    _applied = {}

    @staticmethod
    def signature(modifier):
        from bl_operators.presets import AddPresetCloth, AddPresetLiquid, AddPresetStrand, AddPresetTetrahedralSoftBody
        from operator import attrgetter

        preset = {
            'CLOTH': AddPresetCloth,
            'LIQUID': AddPresetLiquid,
            'STRAND': AddPresetStrand,
            'TETRAHEDRAL_SOFT_BODY': AddPresetTetrahedralSoftBody,
        }[modifier.type]
        values = []
        for path in preset.preset_values:
            value = attrgetter(path.split(".", 1)[1])(modifier)
            values.append(tuple(value) if hasattr(value, "__len__") else value)
        return tuple(values)

    @classmethod
    def post_cb(cls, context, _filepath):
        if cls.preset_subdir == "cloth":
            modifier = context.cloth
        elif cls.preset_subdir == "liquid":
            modifier = liquid_modifier(context.object)
        elif cls.preset_subdir == "strand":
            modifier = strand_modifier(context.object)
        else:
            modifier = tetrahedral_soft_body_modifier(context.object)
        key = (modifier.id_data.session_uid, modifier.persistent_uid, modifier.type)
        cls._applied[key] = (cls.bl_label, cls.signature(modifier))

    @classmethod
    def draw_selector(cls, layout, context, modifier):
        key = (modifier.id_data.session_uid, modifier.persistent_uid, modifier.type)
        last = cls._applied.get(key)
        label = iface_("Choose Preset")
        if modifier.type == 'LIQUID':
            water = (modifier.density == 1000.0 and abs(modifier.viscosity - 0.001) < 1e-8 and
                     abs(modifier.surface_tension - 0.072) < 1e-8)
            label = iface_("Water") if water else iface_("Custom")
        if last:
            label = last[0] if last[1] == cls.signature(modifier) else iface_("Custom")
        split = layout.split(factor=0.4)
        split.enabled = not physics_group(context.scene, context.object).point_cache.is_baked
        label_row = split.row()
        label_row.alignment = 'RIGHT'
        label_row.label(text="Preset")
        split.popover(panel=cls.__name__, text=label, translate=False)


class PhysicsGroupFooter:
    bl_label = "Simulation Group"
    bl_options = {'HIDE_HEADER'}

    def draw(self, context):
        physics_group_ui(self.layout, context)


class PHYSICS_PT_tetrahedral_soft_body_presets(PhysicsMaterialPreset, Panel):
    bl_label = "Tetrahedral Soft Body Presets"
    preset_subdir = "tetrahedral_soft_body"
    preset_operator = "script.execute_preset"
    preset_add_operator = "object.tetrahedral_soft_body_preset_add"


class PHYSICS_PT_tetrahedral_soft_body(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Tetrahedral Soft Body"

    def draw(self, context):
        PHYSICS_PT_tetrahedral_soft_body_presets.draw_selector(
            self.layout, context, tetrahedral_soft_body_modifier(context.object),
        )


def elasticity_conflict(modifier):
    animation = modifier.id_data.animation_data
    if not animation:
        return False

    def channels(owner):
        if owner.action and owner.action_slot:
            for layer in owner.action.layers:
                for strip in layer.strips:
                    bag = strip.channelbag(owner.action_slot)
                    if bag:
                        yield from bag.fcurves

    def strips(items):
        for strip in items:
            if strip.type == 'CLIP':
                yield from channels(strip)
            elif strip.type == 'META':
                yield from strips(strip.strips)

    curves = list(animation.drivers)
    curves.extend(channels(animation))
    for track in animation.nla_tracks:
        curves.extend(strips(track.strips))
    paths = {curve.data_path for curve in curves if not curve.mute}
    return (any(modifier.path_from_id(p) in paths for p in ("young_modulus", "poisson_ratio")) and
            any(modifier.path_from_id(p) in paths for p in ("edge_compliance", "volume_compliance")))


class PHYSICS_PT_tetrahedral_soft_body_physical_properties(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Material"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"

    def draw(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        if elasticity_conflict(modifier):
            layout.label(text="Advanced Elasticity overrides Stiffness and Poisson's Ratio", icon='ERROR')
        layout.prop(modifier, "density", text="Density (kg/m³)")
        layout.prop(modifier, "young_modulus", text="Stiffness (Pa)")
        layout.prop(modifier, "damping")


class PHYSICS_PT_tetrahedral_soft_body_activation(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Activation"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"
    bl_options = {'DEFAULT_CLOSED'}

    def draw_header(self, context):
        layout = self.layout
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        layout.prop(tetrahedral_soft_body_modifier(context.object), "use_activation", text="")

    def draw(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.active = modifier.use_activation and not physics_group(context.scene, context.object).point_cache.is_baked
        layout.prop(modifier, "fiber_modulus", text="Passive Stiffness (Pa)")
        if not modifier.fiber_modulus:
            layout.label(text="Set fiber stiffness to enable shortening", icon='INFO')
        controls = layout.column()
        controls.active = modifier.fiber_modulus > 0
        controls.prop(modifier, "fiber_direction")
        controls.prop(modifier, "fiber_contraction", text="Maximum Shortening", slider=True)
        controls.prop(modifier, "activation", slider=True)
        controls.prop(modifier, "activation_rise")
        controls.prop(modifier, "activation_release")
        controls.operator("object.muscle_driver", icon='DRIVER').index = -1
        controls.operator("object.muscle_pulse", icon='ACTION')
        controls.label(text=iface_("Full Weight Target: %.1f%%") %
                       (100 * modifier.fiber_contraction * modifier.activation), translate=False)
        row = controls.row(align=True)
        row.label(text="Activation Regions")
        row.operator("object.muscle_region", text="", icon='ADD').operation = 'ADD'
        for i, region in enumerate(modifier.activation_regions):
            box = controls.box()
            row = box.row(align=True)
            row.label(text=region.name, translate=False)
            for op, icon in (('PAINT', 'WPAINT_HLT'), ('REMOVE', 'REMOVE')):
                button = row.operator("object.muscle_region", text="", icon=icon)
                button.index, button.operation = i, op
            box.prop_search(region, "vertex_group", context.object, "vertex_groups", text="Group")
            box.prop(region, "activation", slider=True)
            box.operator("object.muscle_driver", icon='DRIVER').index = i
        if modifier.activation_regions:
            controls.label(text="Unpainted points stay passive", icon='INFO')
        row = controls.row(align=True)
        for key, label in (('AXES', "Show Axes"), ('WEIGHTS', "Show Activation")):
            row.operator("object.muscle_overlay", text=label).mode = key
        row = controls.row(align=True)
        row.operator("object.muscle_overlay", text="Response").mode = 'STATS'
        row.operator("object.muscle_axes", icon='BRUSH_DATA')
        from bl_operators.muscle import AXIS, TOPOLOGY, topology
        mesh = context.object.data
        if AXIS in mesh.attributes:
            row.operator("object.muscle_axes", text="", icon='TRASH').clear = True
            if mesh.get(TOPOLOGY) != topology(mesh):
                controls.label(text="Topology changed. Repaint fiber axes", icon='ERROR')


class PHYSICS_PT_tetrahedral_soft_body_advanced(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Advanced"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        layout.prop(modifier, "iterations")
        layout.prop(modifier, "poisson_ratio")
        header, advanced = layout.panel("tetrahedral_compliance", default_closed=True)
        header.label(text="Advanced Elasticity")
        if advanced:
            advanced.prop(modifier, "edge_compliance")
            advanced.prop(modifier, "volume_compliance")
        header, fibers = layout.panel("tetrahedral_fibers", default_closed=True)
        header.label(text="Muscle Fibers")
        if fibers:
            fibers.prop(modifier, "fiber_modulus")
            column = fibers.column()
            column.active = modifier.fiber_modulus > 0
            column.prop(modifier, "fiber_direction")
            column.use_property_decorate = True
            if not modifier.use_activation:
                column.prop(modifier, "fiber_contraction")
            else:
                column.label(text="Shortening controlled by Activation", icon='INFO')
        header, plastic = layout.panel("tetrahedral_plasticity", default_closed=True)
        header.label(text="Plasticity")
        if plastic:
            plastic.prop(modifier, "plastic_rate")
            plastic.prop(modifier, "yield_strain")
            plastic.prop(modifier, "recovery_rate")
        physics_diagnostics_ui(layout, context)


class LiquidInteractionPanel:
    bl_label = "Liquid Interaction"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        md = self.receiver(context)
        layout.prop(md, "use_liquid_wetness")
        if md.use_liquid_wetness:
            layout.prop(md, "liquid_drying_time", text="Drying Time (s)")
            layout.prop(md, "liquid_adhesion", text="Wet Clumping" if md.type == 'STRAND' else "Wet Adhesion")
            layout.prop(md, "liquid_capacity", text="Particles per Point")
            if md.liquid_capacity:
                layout.prop(md, "liquid_evaporation_time", text="Evaporation (s)")
                layout.label(text="liquid_retained_mass", translate=False, icon='SPREADSHEET')
            layout.label(text="liquid_wetness", translate=False, icon='SPREADSHEET')


class PHYSICS_PT_tetrahedral_soft_body_liquid(LiquidInteractionPanel, TetrahedralSoftBodyPanel, Panel):
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"

    def receiver(self, context):
        return tetrahedral_soft_body_modifier(context.object)


class PHYSICS_PT_tetrahedral_soft_body_group(PhysicsGroupFooter, TetrahedralSoftBodyPanel, Panel):
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"


class PHYSICS_PT_tetrahedral_soft_body_skin(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Skin"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"
    bl_options = {'DEFAULT_CLOSED'}

    def draw_header(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        self.layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        self.layout.prop(modifier, "use_skin", text="")

    def draw(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = True
        layout.active = modifier.use_skin and not physics_group(context.scene, context.object).point_cache.is_baked
        layout.prop(modifier, "skin_stretch_compliance")
        layout.prop(modifier, "skin_shear")
        layout.prop(modifier, "skin_bending_compliance")


class PHYSICS_PT_tetrahedral_soft_body_property_weights(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Property Weights"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked

        flow = layout.grid_flow(row_major=True, columns=0, even_columns=True, even_rows=False, align=True)
        for group, value in (
                ("vertex_group_density", "density_max"),
                ("vertex_group_shear", "shear_compliance_max"),
                ("vertex_group_volume", "volume_compliance_max"),
                ("vertex_group_damping", "damping_max"),
                ("vertex_group_plasticity", "plastic_rate_max"),
        ):
            col = flow.column()
            col.prop_search(modifier, group, physics_vertex_group_source(context, modifier), "vertex_groups")
            row = col.row()
            row.active = bool(getattr(modifier, group))
            row.prop(modifier, value, text="At Weight 1")
            col.separator()


class PHYSICS_PT_tetrahedral_soft_body_shape(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Shape"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        if modifier.driver_object is not None:
            layout.prop(modifier, "driver_object")
        pin_groups_ui(layout, physics_vertex_group_source(context, modifier), modifier)


class PHYSICS_PT_tetrahedral_soft_body_attachments(TetrahedralSoftBodyPanel, Panel):
    """Vertex groups held to the surface of this or another physics body."""
    bl_label = "Attachments"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        attachments_ui(self.layout, context, tetrahedral_soft_body_modifier(context.object))


def collision_layers_ui(layout, modifier):
    layout.separator()
    # One decorator per layer would stretch the two-row grid to 20 rows.
    row = layout.row(align=True)
    layers = row.column()
    layers.use_property_decorate = False
    layers.prop(modifier, "collision_layers")
    if layout.use_property_decorate:
        row.label(text="", icon='BLANK1')


def body_collision_filter_ui(layout, modifier):
    collision_layers_ui(layout, modifier)
    layout.prop(modifier, "collision_exclusion_group")
    layout.prop(modifier, "collision_pair_object")
    if modifier.collision_pair_object:
        layout.prop(modifier, "collision_pair_enabled")


def body_friction_ui(layout, modifier):
    settings = modifier.collision_settings if modifier.type == 'CLOTH' else modifier
    layout.prop(settings, "self_friction", text="Dynamic Friction (%)")
    layout.prop(modifier, "use_custom_static_friction")
    if modifier.use_custom_static_friction:
        layout.prop(modifier, "static_friction", text="Static Friction (%)")
        if modifier.static_friction < settings.self_friction:
            layout.label(text="Static friction limited to dynamic friction", icon='INFO')


class PHYSICS_PT_tetrahedral_soft_body_collisions(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Collisions"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked and (modifier.use_collision or modifier.use_self_collision)
        layout.prop(modifier, "collision_quality")
        body_friction_ui(layout, modifier)


class PHYSICS_PT_tetrahedral_soft_body_object_collision(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Object Collisions"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body_collisions"

    def draw_header(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        self.layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        self.layout.prop(modifier, "use_collision", text="")

    def draw(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked and modifier.use_collision
        layout.prop(modifier, "distance_min")
        layout.prop(modifier, "impulse_clamp")
        layout.prop_search(modifier, "vertex_group_object_collisions", physics_vertex_group_source(context, modifier), "vertex_groups")
        body_collision_filter_ui(layout, modifier)


class PHYSICS_PT_tetrahedral_soft_body_self_collision(TetrahedralSoftBodyPanel, Panel):
    bl_label = "Self Collisions"
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body_collisions"

    def draw_header(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        self.layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        self.layout.prop(modifier, "use_self_collision", text="")

    def draw(self, context):
        modifier = tetrahedral_soft_body_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked and modifier.use_self_collision
        layout.prop(modifier, "self_distance_min")
        layout.prop(modifier, "self_impulse_clamp")
        layout.prop_search(modifier, "vertex_group_self_collisions", physics_vertex_group_source(context, modifier), "vertex_groups")


class BuiltInFloorPanel:
    bl_label = "Built-in Floor"
    bl_options = {'DEFAULT_CLOSED'}

    def floor_cache(self, context):
        return physics_group(context.scene, context.object).point_cache

    def draw_header(self, context):
        self.layout.active = not self.floor_cache(context).is_baked
        self.layout.prop(self.floor_modifier(context), "use_floor", text="")

    def draw(self, context):
        modifier = self.floor_modifier(context)
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = True
        layout.active = not self.floor_cache(context).is_baked and modifier.use_floor
        layout.prop(modifier, "floor_height")
        layout.prop(modifier, "floor_friction")


class PHYSICS_PT_tetrahedral_soft_body_floor(BuiltInFloorPanel, TetrahedralSoftBodyPanel, Panel):
    bl_parent_id = "PHYSICS_PT_tetrahedral_soft_body_collisions"

    def floor_modifier(self, context):
        return tetrahedral_soft_body_modifier(context.object)


def liquid_narrow(context):
    return context.region is not None and context.region.width < 260 * context.preferences.system.ui_scale


class LiquidPanel(PhysicButtonsPanel):
    COMPAT_ENGINES = PHYSICS_PT_add.COMPAT_ENGINES

    @classmethod
    def poll(cls, context):
        return super().poll(context) and liquid_modifier(context.object) is not None

    def settings(self, context):
        self.layout.use_property_split = not liquid_narrow(context)
        self.layout.use_property_decorate = False
        self.layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        return liquid_modifier(context.object)


class PHYSICS_PT_native_liquid_presets(PhysicsMaterialPreset, Panel):
    bl_label = "Liquid Presets"
    preset_subdir = "liquid"
    preset_operator = "script.execute_preset"
    preset_add_operator = "object.liquid_preset_add"


class PHYSICS_PT_native_liquid(LiquidPanel, Panel):
    """Fill a closed mesh at the start of the group's simulation"""
    bl_label = "Liquid"

    def draw(self, context):
        PHYSICS_PT_native_liquid_presets.draw_selector(self.layout, context, liquid_modifier(context.object))


class PHYSICS_PT_native_liquid_material(LiquidPanel, Panel):
    bl_label = "Material"
    bl_parent_id = "PHYSICS_PT_native_liquid"

    def draw(self, context):
        modifier = self.settings(context)
        for name, label in (("density", "Density (kg/m³)"),
                            ("viscosity", "Viscosity (Pa·s)"),
                            ("surface_tension", "Tension (N/m)")):
            if liquid_narrow(context):
                self.layout.label(text=label)
                self.layout.prop(modifier, name, text="")
            else:
                self.layout.prop(modifier, name, text=label)


class PHYSICS_PT_native_liquid_shape(LiquidPanel, Panel):
    bl_label = "Shape"
    bl_parent_id = "PHYSICS_PT_native_liquid"

    def draw(self, context):
        modifier = self.settings(context)
        layout = self.layout
        if liquid_narrow(context):
            layout.label(text="Particle Spacing")
            layout.prop(modifier, "spacing", text="")
        else:
            layout.prop(modifier, "spacing")
        obj = context.object
        graph = context.evaluated_depsgraph_get()
        liquid = liquid_modifier(obj.evaluated_get(graph))
        group = physics_group(context.scene, obj)
        evaluated = graph.scene_eval.physics_groups.get(group.name)
        if evaluated and evaluated.active_device != 'NONE':
            layout.prop(evaluated, "active_device", text="Device")
        if modifier.show_viewport and liquid and (liquid.particle_count or modifier.use_inflow or modifier.use_drain):
            count = liquid.particle_count
            layout.label(text=iface_("%d particles") % count, translate=False)
            if modifier.use_inflow:
                layout.label(text=iface_("%d emitted") % liquid.emitted_count, translate=False)
            if modifier.use_drain:
                layout.label(text=iface_("%d drained") % liquid.drained_count, translate=False)
        else:
            from math import prod
            count = prod(max(0, int(length / modifier.spacing + 1e-6)) for length in obj.dimensions)
            layout.label(text=iface_("Estimated particles: %d") % count, translate=False)
        # Five double3 arrays in the solver and two float3 arrays for display.
        layout.label(text=iface_("State: %.2f MiB") % (count * 144 / 1048576), translate=False)


class PHYSICS_PT_native_liquid_flow(LiquidPanel, Panel):
    bl_label = "Sources and Drains"
    bl_parent_id = "PHYSICS_PT_native_liquid_shape"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        md = self.settings(context)
        layout = self.layout
        layout.prop(md, "use_inflow")
        if md.use_inflow:
            layout.prop(md, "inflow_rate", text="Particles/s")
            layout.prop(md, "inherited_velocity")
            layout.prop(md, "particle_limit")
        layout.prop(md, "use_drain")
        if md.use_drain:
            layout.prop(md, "drain_height")


class PHYSICS_PT_native_liquid_output(LiquidPanel, Panel):
    bl_label = "Output"
    bl_parent_id = "PHYSICS_PT_native_liquid"

    def draw(self, context):
        self.layout.prop(liquid_modifier(context.object), "surface_detail", text="")


class PHYSICS_PT_native_liquid_collisions(LiquidPanel, Panel):
    bl_label = "Collisions"
    bl_parent_id = "PHYSICS_PT_native_liquid"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        pass


class PHYSICS_PT_native_liquid_object_collision(LiquidPanel, Panel):
    bl_label = "Object Collisions"
    bl_parent_id = "PHYSICS_PT_native_liquid_collisions"

    def draw_header(self, context):
        self.layout.prop(self.settings(context), "use_collision", text="")

    def draw(self, context):
        modifier = self.settings(context)
        self.layout.enabled = modifier.use_collision
        body_collision_filter_ui(self.layout, modifier)


class PHYSICS_PT_native_liquid_floor(BuiltInFloorPanel, LiquidPanel, Panel):
    bl_parent_id = "PHYSICS_PT_native_liquid_collisions"

    def floor_modifier(self, context):
        return liquid_modifier(context.object)


class PHYSICS_PT_native_liquid_advanced(LiquidPanel, Panel):
    bl_label = "Advanced"
    bl_parent_id = "PHYSICS_PT_native_liquid"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        self.layout.prop(self.settings(context), "iterations")


class PHYSICS_PT_native_liquid_group(PhysicsGroupFooter, LiquidPanel, Panel):
    bl_parent_id = "PHYSICS_PT_native_liquid"

    def draw(self, context):
        if liquid_narrow(context):
            self.layout.label(text="Simulation Group")
            self.layout.label(text=physics_group(context.scene, context.object).name, translate=False)
        else:
            super().draw(context)


class StrandPanel(PhysicButtonsPanel):
    COMPAT_ENGINES = PHYSICS_PT_add.COMPAT_ENGINES

    @classmethod
    def poll(cls, context):
        return super().poll(context) and strand_modifier(context.object) is not None


class PHYSICS_PT_strand_presets(PhysicsMaterialPreset, Panel):
    bl_label = "Strand Presets"
    preset_subdir = "strand"
    preset_operator = "script.execute_preset"
    preset_add_operator = "object.strand_preset_add"


class PHYSICS_PT_strand(StrandPanel, Panel):
    """Strings, necklaces and cords made of edges, and hair made of curves."""
    bl_label = "Strand"

    def draw(self, context):
        PHYSICS_PT_strand_presets.draw_selector(self.layout, context, strand_modifier(context.object))
        if context.object.type == 'CURVES':
            self.layout.operator("sculpt_curves.groom_material", icon='PHYSICS')


class PHYSICS_PT_strand_liquid(LiquidInteractionPanel, StrandPanel, Panel):
    bl_parent_id = "PHYSICS_PT_strand"

    def receiver(self, context):
        return strand_modifier(context.object)


class PHYSICS_PT_strand_group(PhysicsGroupFooter, StrandPanel, Panel):
    bl_parent_id = "PHYSICS_PT_strand"


class PHYSICS_PT_strand_physical_properties(StrandPanel, Panel):
    bl_label = "Material"
    bl_parent_id = "PHYSICS_PT_strand"

    def draw(self, context):
        modifier = strand_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        layout.prop(modifier, "density", text="Density (kg/m)")
        layout.prop(modifier, "radius")
        layout.prop(modifier, "stretch_compliance")
        layout.prop(modifier, "bending_compliance")
        layout.prop(modifier, "damping")


class PHYSICS_PT_strand_advanced(StrandPanel, Panel):
    bl_label = "Advanced"
    bl_parent_id = "PHYSICS_PT_strand"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        modifier = strand_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        layout.prop(modifier, "iterations")
        layout.separator()
        layout.prop(modifier, "use_rods")
        if modifier.use_rods:
            layout.prop(modifier, "tip_radius_ratio")
            layout.prop(modifier, "root_stiffness")
            layout.prop(modifier, "cross_stiffness")
            layout.prop(modifier, "twist_compliance")
            layout.prop(modifier, "root_roll")
            layout.prop(modifier, "rest_twist")
            layout.separator()
            layout.prop(modifier, "clump_strength")
            if modifier.clump_strength:
                layout.prop(modifier, "clump_size")
        physics_diagnostics_ui(layout, context)


class PHYSICS_PT_strand_shape(StrandPanel, Panel):
    """Pin groups. The first two points of each hair curve always follow the incoming curves."""
    bl_label = "Shape"
    bl_parent_id = "PHYSICS_PT_strand"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return super().poll(context) and context.object.type == 'MESH'

    def draw(self, context):
        modifier = strand_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        pin_groups_ui(layout, context.object, modifier)


class PHYSICS_PT_strand_attachments(StrandPanel, Panel):
    """Vertex groups held to the surface of another physics body or of this one's other pieces."""
    bl_label = "Attachments"
    bl_parent_id = "PHYSICS_PT_strand"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        attachments_ui(self.layout, context, strand_modifier(context.object))


class PHYSICS_PT_strand_collisions(StrandPanel, Panel):
    bl_label = "Collisions"
    bl_parent_id = "PHYSICS_PT_strand"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        modifier = strand_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked and (modifier.use_collision or modifier.use_self_collision)
        layout.prop(modifier, "collision_quality")
        body_friction_ui(layout, modifier)


class PHYSICS_PT_strand_object_collision(StrandPanel, Panel):
    bl_label = "Object Collisions"
    bl_parent_id = "PHYSICS_PT_strand_collisions"

    def draw_header(self, context):
        modifier = strand_modifier(context.object)
        self.layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        self.layout.prop(modifier, "use_collision", text="")

    def draw(self, context):
        modifier = strand_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked and modifier.use_collision
        layout.prop(modifier, "distance_min")
        layout.prop(modifier, "impulse_clamp")
        if context.object.type == 'MESH':
            layout.prop_search(modifier, "vertex_group_object_collisions", context.object, "vertex_groups")
        body_collision_filter_ui(layout, modifier)


class PHYSICS_PT_strand_floor(BuiltInFloorPanel, StrandPanel, Panel):
    bl_parent_id = "PHYSICS_PT_strand_collisions"

    def floor_modifier(self, context):
        return strand_modifier(context.object)


class PHYSICS_PT_strand_self_collision(StrandPanel, Panel):
    bl_label = "Self Collisions"
    bl_parent_id = "PHYSICS_PT_strand_collisions"

    def draw_header(self, context):
        modifier = strand_modifier(context.object)
        self.layout.active = not physics_group(context.scene, context.object).point_cache.is_baked
        self.layout.prop(modifier, "use_self_collision", text="")

    def draw(self, context):
        modifier = strand_modifier(context.object)
        layout = self.layout
        layout.use_property_split = True
        layout.active = not physics_group(context.scene, context.object).point_cache.is_baked and modifier.use_self_collision
        layout.prop(modifier, "self_distance_min")
        layout.prop(modifier, "self_impulse_clamp")
        if context.object.type == 'MESH':
            layout.prop_search(modifier, "vertex_group_self_collisions", context.object, "vertex_groups")


classes = (
    PHYSICS_UL_group_cache_slots,
    PHYSICS_PT_add,
    PHYSICS_PT_tetrahedral_soft_body_presets,
    PHYSICS_PT_tetrahedral_soft_body,
    PHYSICS_PT_tetrahedral_soft_body_physical_properties,
    PHYSICS_PT_tetrahedral_soft_body_shape,
    PHYSICS_PT_tetrahedral_soft_body_skin,
    PHYSICS_PT_tetrahedral_soft_body_attachments,
    PHYSICS_PT_tetrahedral_soft_body_collisions,
    PHYSICS_PT_tetrahedral_soft_body_object_collision,
    PHYSICS_PT_tetrahedral_soft_body_self_collision,
    PHYSICS_PT_tetrahedral_soft_body_floor,
    PHYSICS_PT_tetrahedral_soft_body_property_weights,
    PHYSICS_PT_tetrahedral_soft_body_activation,
    PHYSICS_PT_tetrahedral_soft_body_advanced,
    PHYSICS_PT_tetrahedral_soft_body_liquid,
    PHYSICS_PT_tetrahedral_soft_body_group,
    PHYSICS_PT_native_liquid_presets,
    PHYSICS_PT_native_liquid,
    PHYSICS_PT_native_liquid_material,
    PHYSICS_PT_native_liquid_shape,
    PHYSICS_PT_native_liquid_flow,
    PHYSICS_PT_native_liquid_output,
    PHYSICS_PT_native_liquid_collisions,
    PHYSICS_PT_native_liquid_object_collision,
    PHYSICS_PT_native_liquid_floor,
    PHYSICS_PT_native_liquid_advanced,
    PHYSICS_PT_native_liquid_group,
    PHYSICS_PT_strand_presets,
    PHYSICS_PT_strand,
    PHYSICS_PT_strand_physical_properties,
    PHYSICS_PT_strand_shape,
    PHYSICS_PT_strand_attachments,
    PHYSICS_PT_strand_collisions,
    PHYSICS_PT_strand_object_collision,
    PHYSICS_PT_strand_self_collision,
    PHYSICS_PT_strand_floor,
    PHYSICS_PT_strand_advanced,
    PHYSICS_PT_strand_liquid,
    PHYSICS_PT_strand_group,
)


if __name__ == "__main__":  # only for live edit.
    from bpy.utils import register_class
    for cls in classes:
        register_class(cls)
