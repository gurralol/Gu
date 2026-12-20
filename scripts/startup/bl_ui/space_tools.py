# SPDX-License-Identifier: GPL-2.0-or-later

"""Scene-owned tool setups for the Tools editor."""

from uuid import uuid4

import bpy
from bpy.app.translations import pgettext_iface as iface_, pgettext_n as n_
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Header, Menu, Operator, Panel, PropertyGroup

from bl_operators import garment
from bl_operators.fascia import (
    GenerationSettings,
    anatomy_parts,
    copy_character_inputs,
    make_active,
    mesh_object,
    tet_count,
    validate_anatomy,
)


def load_body_inputs(settings, _context):
    body = settings.body
    if body:
        setup = body.blendphys_setup
        if setup.skeleton or setup.muscles:
            copy_character_inputs(setup, settings)


def character_inputs(settings):
    # Keep one authoritative configuration for an existing rig, including
    # characters created before the Tools editor and external fat size edits.
    body = settings.body
    return body.blendphys_setup if body and body.blendphys_setup.generated else settings


class CharacterToolSettings(GenerationSettings, PropertyGroup):
    preview = False

    body: PointerProperty(
        name="Body Sculpt", type=bpy.types.Object,
        description="Original outer mesh before adding body physics",
        poll=lambda self, obj: mesh_object(self.id_data, obj),
        update=load_body_inputs,
    )
    skeleton: PointerProperty(
        name="Skeleton", type=bpy.types.Collection,
        description="Collection containing modeled bones with Collision enabled",
    )
    muscles: PointerProperty(
        name="Muscles", type=bpy.types.Collection,
        description="Collection containing Tetrahedral Soft Body muscles",
    )
    show_anatomy: BoolProperty(default=True, options=set())
    show_fascia: BoolProperty(options=set())
    show_fat: BoolProperty(options=set())
    show_layers: BoolProperty(default=True, options=set())
    show_statistics: BoolProperty(options=set())
    show_editing: BoolProperty(default=True, options=set())
    show_advanced: BoolProperty(options=set())


class GarmentToolSettings(PropertyGroup):
    patterns: CollectionProperty(type=garment.GarmentPattern)
    seams: CollectionProperty(type=garment.GarmentSeam)
    result: PointerProperty(type=bpy.types.Object)
    form: PointerProperty(type=bpy.types.Object)
    colliders: PointerProperty(type=bpy.types.Collection)
    width: FloatProperty(name="Width", subtype='DISTANCE', default=.62, min=.001)
    length: FloatProperty(name="Length", subtype='DISTANCE', default=.65, min=.001)
    columns: IntProperty(name="Columns", default=20, min=8, max=128)
    rows: IntProperty(name="Rows", default=24, min=8, max=128)
    clearance: FloatProperty(name="Clearance", subtype='DISTANCE', default=.025, min=.001)
    shoulder_height: FloatProperty(name="Top Height", subtype='FACTOR', default=.86, min=0, max=1.5,
                                   description="Fraction of body height measured from the bottom")
    force: FloatProperty(name="Force Limit (N)", default=.4, min=0, max=10000)
    frames: IntProperty(name="Drape Frames", default=24, min=1, max=120)
    preview_piece: IntProperty(default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    design_mode: EnumProperty(name="Pattern Tool", items=(
        ('EDIT', "Edit", "Select a piece or drag boundary points and Bézier handles"),
        ('CURVE', "Curve", "Drag between two boundary points to fit a cubic Bézier"),
        ('CUT', "Cut", "Split internal edges on the drape copy"),
        ('DART', "Dart", "Pinch a strip sewn between the two adjacent rows"),
        ('FOLD', "Fold", "Pre-form a ridge on the drape copy"),
    ), options=set())
    fold_depth: FloatProperty(name="Depth", subtype='DISTANCE', default=.012, min=-1, max=1)
    show_grid: BoolProperty(name="Show Mesh", options=set())
    weight_scale: FloatProperty(name="Weight", default=1, min=.1, soft_max=3, max=10, options=set())
    stiffness: FloatProperty(name="Stretch Resistance", default=1, min=.05, soft_max=3, max=10, options=set())
    bend: FloatProperty(name="Bend Resistance", default=1, min=.05, soft_max=3, max=10, options=set())
    color: FloatVectorProperty(name="Viewport Color", subtype='COLOR', default=(.09, .39, .48), min=0, max=1)
    gather: BoolProperty(name="Gather Unequal Runs", options=set(),
                         description="Distribute extra stitches from the longer edge run along the shorter one")
    layer: IntProperty(name="Layer", min=0, max=1000, default=1, options=set(),
                       description="Higher layers sit outside lower layers")
    wrap_torso: BoolProperty(name="Round Torso Panels", options=set(),
                             description="Curve front and back around the sides for layered fitting")
    in_outfit: BoolProperty(name="Include in Outfit", options=set())
    contact_gap: FloatProperty(name="Collision Distance", subtype='DISTANCE', default=.004, min=.001, max=.05)
    air_damping: FloatProperty(name="Air Damping", default=1, min=0, max=50)
    preserve_uv: BoolProperty(name="Keep Pattern UVs", default=True, options=set(),
                              description="Keep painted locations when refitting pieces with unchanged topology")
    hair: PointerProperty(type=bpy.types.Object, name="Strand Hair", poll=garment.garment_finish.strand_poll,
                          description="Move these default-group guides into the fit until reset")
    follow_deformation: BoolProperty(name="Follow Deformed Body", options=set(),
                                     description="Use the evaluated character surface for the whole fitting group")
    material: PointerProperty(type=bpy.types.Material, name="Fabric Material")
    trim_material: PointerProperty(type=bpy.types.Material, name="Thread Material")
    resolution: IntProperty(name="Paint Resolution", default=1024, min=32, max=8192, options=set())
    thickness: FloatProperty(name="Thickness", subtype='DISTANCE', default=0, min=0, max=.05, options=set())
    hem: BoolProperty(name="Rolled Hems", options=set())
    hem_size: FloatProperty(name="Hem Diameter", subtype='DISTANCE', default=.005, min=.0001, max=.05, options=set())
    stitching: BoolProperty(name="Visible Stitches", options=set())
    pitch: FloatProperty(name="Stitch Spacing", subtype='DISTANCE', default=.008, min=.001, max=.1, options=set())
    thread_size: FloatProperty(name="Thread Diameter", subtype='DISTANCE', default=.0015, min=.0001, max=.02, options=set())
    show_finish: BoolProperty(options=set())
    show_paint: BoolProperty(options=set())
    show_fabric: BoolProperty(options=set())
    show_elastic: BoolProperty(options=set())
    show_fasteners: BoolProperty(options=set())
    show_clothing: BoolProperty(options=set())
    show_patterns: BoolProperty(default=True, options=set())
    show_dimensions: BoolProperty(options=set())
    show_seams: BoolProperty(default=True, options=set())
    show_stitches: BoolProperty(name="Show Stitches", options=set(), update=garment.redraw_views)
    show_arrangement: BoolProperty(options=set())
    show_simulation: BoolProperty(options=set())
    character_uid: StringProperty(options={'HIDDEN'})
    fabric: EnumProperty(
        name="Fabric",
        description="Cloth preset to use when creating the garment",
        items=(
            ('COTTON', "Cotton", "", 0),
            ('DENIM', "Denim", "", 1),
            ('LEATHER', "Leather", "", 2),
            ('RUBBER', "Rubber", "", 3),
            ('SILK', "Silk", "", 4),
            ('LINEN', "Linen", "Crisper than cotton", 5),
            ('JERSEY', "Jersey", "Flexible knit", 6),
            ('WOOL', "Wool", "Heavier soft fabric", 7),
            ('CANVAS', "Canvas", "Stiff outerwear", 8),
        ),
        options=set(),
    )

    @property
    def character(self):
        uid = self.character_uid
        if uid:
            return next((tool for tool in self.id_data.blendphys_tools
                         if tool.kind == 'CHARACTER' and tool.uid == uid), None)
        return None


TOOL_TYPES = (
    ('CHARACTER', "Character Setup", "Configure a body sculpt, skeleton and muscles", 'ARMATURE_DATA', 0),
    ('GARMENT', "Garment Setup", "Set up a garment for a character", 'MOD_CLOTH', 1),
)


class BlendPhysTool(PropertyGroup):
    uid: StringProperty(options={'HIDDEN'})
    name: StringProperty(name="Name", options=set())
    kind: EnumProperty(items=TOOL_TYPES, options=set())
    expanded: BoolProperty(default=True, options=set())
    character: PointerProperty(type=CharacterToolSettings)
    garment: PointerProperty(type=GarmentToolSettings)

    @classmethod
    def register(cls):
        bpy.types.Scene.blendphys_tools = CollectionProperty(type=cls)

    @classmethod
    def unregister(cls):
        del bpy.types.Scene.blendphys_tools


def unique_name(tools, base):
    names = {tool.name for tool in tools}
    if base not in names:
        return base
    number = 1
    while (name := f"{base}.{number:03d}") in names:
        number += 1
    return name


def refresh_editors(context):
    for window in context.window_manager.windows:
        if window.scene == context.scene:
            for area in window.screen.areas:
                if area.type in {'TOOLS', 'PATTERN'}:
                    area.tag_redraw()


class SceneToolOperator:
    bl_options = {'UNDO', 'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.scene and context.scene.is_editable


class SCENE_OT_blendphys_tool_add(SceneToolOperator, Operator):
    """Add an independent setup to this scene without changing any objects"""
    bl_idname = "scene.blendphys_tool_add"
    bl_label = "Add Tool"

    kind: EnumProperty(items=TOOL_TYPES)

    def execute(self, context):
        tools = context.scene.blendphys_tools
        name = unique_name(tools, iface_("Garment") if self.kind == 'GARMENT' else iface_("Character"))
        item = tools.add()
        item.uid = uuid4().hex
        item.kind = self.kind
        item.name = name
        refresh_editors(context)
        return {'FINISHED'}


class SCENE_OT_blendphys_tool_edit(SceneToolOperator, Operator):
    bl_idname = "scene.blendphys_tool_edit"
    bl_label = "Edit Tool"

    index: IntProperty(default=-1)
    action: EnumProperty(items=(
        ('DUPLICATE', "Duplicate", "Copy settings and keep the same input references"),
        ('UP', "Move Up", "Move this tool up in the list"),
        ('DOWN', "Move Down", "Move this tool down in the list"),
        ('REMOVE', "Remove Tool", "Remove only this setup, keeping all scene objects"),
    ))

    @classmethod
    def description(cls, _context, properties):
        return properties.bl_rna.properties["action"].enum_items[properties.action].description

    def execute(self, context):
        tools = context.scene.blendphys_tools
        i = self.index
        if not 0 <= i < len(tools):
            return {'CANCELLED'}
        if self.action == 'REMOVE':
            if tools[i].kind == 'GARMENT':
                settings = tools[i].garment
                if settings.result or settings.form or settings.colliders:
                    self.report({'ERROR'}, "Return to Patterns before removing a fitted garment")
                    return {'CANCELLED'}
            if tools[i].kind == 'CHARACTER' and tools[i].uid:
                for tool in tools:
                    if tool.kind == 'GARMENT' and tool.garment.character_uid == tools[i].uid:
                        tool.garment.character_uid = ""
            tools.remove(i)
        elif self.action == 'DUPLICATE':
            name = unique_name(tools, tools[i].name)
            copy = tools.add()
            original = tools[i]
            copy.uid = uuid4().hex
            copy.name = name
            copy.kind = original.kind
            if original.kind == 'GARMENT':
                garment.copy_garment(context, original.garment, copy.garment)
            else:
                copy.character.body = original.character.body
                copy_character_inputs(character_inputs(original.character), copy.character)
                for prop in ("show_anatomy", "show_fascia", "show_fat", "show_advanced",
                             "show_layers", "show_statistics", "show_editing"):
                    setattr(copy.character, prop, getattr(original.character, prop))
            tools.move(len(tools) - 1, i + 1)
        else:
            destination = i + (-1 if self.action == 'UP' else 1)
            if not 0 <= destination < len(tools):
                return {'CANCELLED'}
            tools.move(i, destination)
        refresh_editors(context)
        return {'FINISHED'}


class SCENE_OT_garment_character(SceneToolOperator, Operator):
    """Assign a character setup to this garment or clear the assignment"""
    bl_idname = "scene.garment_character"
    bl_label = "Assign Character"

    garment: IntProperty(default=-1)
    character: IntProperty(default=-1)

    def execute(self, context):
        tools = context.scene.blendphys_tools
        if not 0 <= self.garment < len(tools) or tools[self.garment].kind != 'GARMENT':
            return {'CANCELLED'}
        uid = ""
        if self.character != -1:
            if not 0 <= self.character < len(tools) or tools[self.character].kind != 'CHARACTER':
                return {'CANCELLED'}
            character = tools[self.character]
            # Character setups saved before garment support have no ID yet.
            if not character.uid:
                character.uid = uuid4().hex
            uid = character.uid
        tools[self.garment].garment.character_uid = uid
        refresh_editors(context)
        return {'FINISHED'}


class TOOLS_HT_header(Header):
    bl_space_type = 'TOOLS'

    def draw(self, context):
        layout = self.layout
        layout.template_header()
        layout.label(text="Tools")
        if context.region.width / context.preferences.system.ui_scale > 340:
            layout.label(text=context.scene.name, icon='SCENE_DATA', translate=False)
        layout.separator_spacer()
        row = layout.row(align=True)
        row.ui_units_x = 5.5
        row.menu("TOOLS_MT_add", icon='ADD')


class TOOLS_MT_add(Menu):
    bl_label = "Add Tool"

    def draw(self, _context):
        self.layout.operator_enum("scene.blendphys_tool_add", "kind")


def tool_action(layout, index, action, text, icon):
    props = layout.operator("scene.blendphys_tool_edit", text=text, icon=icon)
    props.index = index
    props.action = action


class TOOLS_MT_actions(Menu):
    bl_label = "Tool Options"

    def draw(self, context):
        tools = context.scene.blendphys_tools
        selected = getattr(context, "scene_tool", None)
        index = next((i for i, tool in enumerate(tools) if tool == selected), None)
        if index is None:
            return
        layout = self.layout
        tool_action(layout, index, 'DUPLICATE', "Duplicate", 'DUPLICATE')
        layout.separator()
        up = layout.row()
        up.enabled = index > 0
        tool_action(up, index, 'UP', "Move Up", 'TRIA_UP')
        down = layout.row()
        down.enabled = index < len(tools) - 1
        tool_action(down, index, 'DOWN', "Move Down", 'TRIA_DOWN')


def anatomy_status(context, settings):
    body = settings.body
    if not body:
        return 'INFO', iface_("Choose the original body sculpt")
    if not mesh_object(context.scene, body) or body.name not in context.view_layer.objects:
        return 'ERROR', iface_("Choose an editable body in this view layer without body physics")
    inputs = character_inputs(settings)
    if not inputs.skeleton:
        return 'INFO', iface_("Choose a collection of bone meshes")
    if not inputs.muscles:
        return 'INFO', iface_("Choose a collection of muscle meshes")
    try:
        parts = anatomy_parts(context, body, inputs=inputs)
        _group, bone_objects = validate_anatomy(context, body, parts)
    except ValueError as exc:
        return 'ERROR', str(exc)
    bones = len(bone_objects)
    muscles = len(parts) - bones
    if not muscles:
        return 'ERROR', iface_("No muscles with Tetrahedral Soft Body")
    if context.mode != 'OBJECT':
        return 'INFO', iface_("Return to Object Mode to build the body")
    return 'CHECKMARK', iface_("Body assigned  ·  Bones %d  ·  Muscles %d") % (bones, muscles)


def section(layout, owner, prop, title):
    row = layout.row()
    row.alignment = 'LEFT'
    opened = getattr(owner, prop)
    row.prop(owner, prop, text=title, emboss=False, icon='TRIA_DOWN' if opened else 'TRIA_RIGHT')
    return opened


def draw_message(layout, context, icon, text):
    from textwrap import wrap
    width = max(20, int(context.region.width / (7 * context.preferences.system.ui_scale)) - 6)
    for i, line in enumerate(wrap(text, width)):
        layout.label(text=line, translate=False, icon=icon if i == 0 else 'BLANK1')


LAYER_TYPES = (
    ('fascia', "Fascia", "Open fascia cloth physics"),
    ('fat', "Fat", "Open fat soft body physics"),
    ('skin', "Skin", "Open skin modifiers"),
)


def layer_status(rig, layer):
    """Check links against this rig, including hidden simulation objects."""
    obj = getattr(rig, layer)
    if not obj:
        return iface_("Missing"), iface_("%s object is missing") % iface_(layer.title())
    kind = {'fascia': 'CLOTH', 'fat': 'TETRAHEDRAL_SOFT_BODY', 'skin': 'DEFORM_POINTS'}[layer]
    mods = [mod for mod in obj.modifiers if mod.type == kind and mod.show_viewport]
    if layer == 'skin':
        if rig.fat and any(mod.target == rig.fat and mod.is_bound for mod in mods):
            return iface_("Bound to Fat"), None
        return iface_("Not Bound"), iface_("Skin is not bound to this character’s fat volume")

    def attached(link):
        return link.target and (not link.vertex_group or link.vertex_group in obj.vertex_groups)

    links = [link for mod in mods for link in mod.attachments]
    if layer == 'fat':
        if any(attached(link) and link.target == rig.fascia for link in links):
            return iface_("Attached to Fascia"), None
        return iface_("Not Attached"), iface_("Fat has no active attachment to this character’s fascia")

    bones = rig.skeleton.all_objects if rig.skeleton else ()
    if links and all(attached(link) and link.target.name in bones and
                     any(m.type == 'COLLISION' and m.show_viewport for m in link.target.modifiers)
                     for link in links):
        return iface_("Attached to Bones"), None
    return iface_("Check Attachments"), iface_("Fascia bone attachments are missing or invalid")


def properties_area(context):
    # Reuse an unpinned editor, including a separate Properties window opened here.
    windows = context.window_manager.windows
    for window in (context.window, *(w for w in windows if w != context.window and len(w.screen.areas) == 1)):
        if window.view_layer == context.view_layer:
            for area in window.screen.areas:
                if area.type == 'PROPERTIES' and not area.spaces.active.use_pin_id:
                    return area
    previous = set(windows)
    bpy.ops.screen.area_dupli('INVOKE_DEFAULT')
    for window in windows:
        if window not in previous:
            area = window.screen.areas[0]
            area.type = 'PROPERTIES'
            return area
    return None


class SCENE_OT_character_layer_settings(Operator):
    """Reveal the generated object and open its settings"""
    bl_idname = "scene.character_layer_settings"
    bl_label = "Open Layer Settings"
    bl_options = {'INTERNAL'}

    layer: EnumProperty(items=LAYER_TYPES)

    @classmethod
    def description(cls, _context, properties):
        return properties.bl_rna.properties["layer"].enum_items[properties.layer].description

    def execute(self, context):
        tool = getattr(context, "character_tool", None)
        if not tool or not tool.body or context.mode != 'OBJECT':
            return {'CANCELLED'}
        obj = getattr(tool.body.blendphys_setup, self.layer)
        if not obj or obj.name not in context.view_layer.objects:
            self.report({'WARNING'}, "Include the generated object in this view layer")
            return {'CANCELLED'}
        area = properties_area(context)
        if not area:
            self.report({'WARNING'}, "Open an unpinned Properties editor")
            return {'CANCELLED'}
        obj.hide_set(False)
        make_active(context, obj)
        tab = 'MODIFIER' if self.layer == 'skin' else 'PHYSICS'
        area.tag_redraw()
        # The available tabs are calculated during the first redraw with the new object.
        address = area.as_pointer()
        uid = obj.session_uid

        def switch_tab():
            for window in bpy.context.window_manager.windows:
                active = window.view_layer.objects.active
                if not active or active.session_uid != uid:
                    continue
                for editor in window.screen.areas:
                    if editor.as_pointer() == address and editor.type == 'PROPERTIES':
                        space = editor.spaces.active
                        if not space.use_pin_id:
                            space.context = tab
                            editor.tag_redraw()
                        return

        bpy.app.timers.register(switch_tab, first_interval=0.1)
        return {'FINISHED'}


def draw_generated_layers(layout, context, settings, rig):
    if not section(layout, settings, "show_layers", "Generated Layers"):
        return
    content = layout.row()
    content.separator(factor=1.5)
    layout = content.column()
    warnings = []
    for layer, name, _ in LAYER_TYPES:
        status, warning = layer_status(rig, layer)
        row = layout.row()
        labels = row.split(factor=0.36)
        labels.alert = bool(warning)
        labels.label(text=name, icon='ERROR' if warning else 'CHECKMARK')
        labels.label(text=status, translate=False)
        jump = row.row()
        jump.enabled = bool(getattr(rig, layer)) and context.mode == 'OBJECT'
        jump.operator("scene.character_layer_settings", text="", icon='FORWARD').layer = layer
        if warning:
            warnings.append(warning)
    for warning in warnings:
        draw_message(layout, context, 'ERROR', warning)
    if section(layout, settings, "show_statistics", "Statistics"):
        stats = layout.column(align=True)
        if rig.fascia:
            stats.label(text=iface_("Fascia: %d vertices") % len(rig.fascia.data.vertices), icon='BLANK1', translate=False)
        if rig.fat:
            stats.label(text=iface_("Fat: %d tetrahedra") % tet_count(rig.fat.data), icon='BLANK1', translate=False)
        if rig.skin:
            stats.label(text=iface_("Skin: %d vertices") % len(rig.skin.data.vertices), icon='BLANK1', translate=False)


def draw_character(layout, context, settings):
    layout.use_property_decorate = False
    body = settings.body
    inputs = character_inputs(settings)
    generated = body and body.blendphys_setup.generated
    if section(layout, settings, "show_anatomy", "Anatomy"):
        panel = layout.column()
        panel.use_property_split = True
        for owner, prop in ((settings, "body"), (inputs, "skeleton"), (inputs, "muscles")):
            row = panel.row()
            row.alert = not getattr(owner, prop)
            row.prop(owner, prop)
    icon, status = anatomy_status(context, settings)
    draw_message(layout, context, icon, status)
    for prop, label, fields in (
        ("show_fascia", n_("Fascia Settings"), ("voxel_size", "bridge_distance")),
        ("show_fat", n_("Fat Settings"), ("fat_tet_size",)),
        ("show_advanced", n_("Advanced"), ("auto_prepare", "clearance_tolerance")),
    ):
        if section(layout, settings, prop, label):
            panel = layout.column()
            panel.use_property_split = True
            for field in fields:
                panel.prop(inputs, field)

    if body and body.get("fascia_fit_failure"):
        layout.label(text="Previous rig kept" if generated else "Fascia mesh only", icon='ERROR')
        draw_message(layout, context, 'INFO', body["fascia_fit_failure"])

    actions = layout.column()
    actions.context_pointer_set("character_tool", settings)
    actions.operator_context = 'INVOKE_REGION_WIN'
    if not generated:
        actions.enabled = icon == 'CHECKMARK'
        actions.operator("object.blendphys_generate", icon='MOD_PHYSICS')
        return

    draw_generated_layers(actions, context, settings, inputs)
    if not section(actions, settings, "show_editing", "Editing & Rebuilding"):
        return
    content = actions.row()
    content.separator(factor=1.5)
    editing = content.column()
    status = editing.split(factor=0.36)
    status.label(text="Active")
    status.label(text="Body Sculpt" if inputs.editing else "Generated Skin")
    label = "Return to Skin" if inputs.editing else "Edit Body Sculpt"
    editing.operator("object.edit_body_sculpt", text=label, icon='LOOP_BACK' if inputs.editing else 'SCULPTMODE_HLT')
    rebuild = editing.row()
    rebuild.enabled = icon == 'CHECKMARK'
    rebuild.operator("object.regenerate_body", icon='FILE_REFRESH')
    if inputs.editing:
        draw_message(editing, context, 'INFO', iface_("Regenerate to apply sculpt changes."))


class TOOLS_MT_garment_character(Menu):
    bl_label = "Character"

    def draw(self, context):
        tools = context.scene.blendphys_tools
        selected = getattr(context, "scene_tool", None)
        index = next((i for i, tool in enumerate(tools) if tool == selected), None)
        if index is None:
            return
        layout = self.layout
        op = layout.operator("scene.garment_character", text="Unassigned", icon='X')
        op.garment = index
        op.character = -1
        layout.separator()
        current = selected.garment.character
        for i, tool in enumerate(tools):
            if tool.kind == 'CHARACTER':
                op = layout.operator("scene.garment_character", text=tool.name, translate=False,
                                     icon='CHECKMARK' if current == tool else 'ARMATURE_DATA')
                op.garment = index
                op.character = i


def draw_garment(layout, context, tool):
    settings = tool.garment
    character = settings.character
    fitted = bool(settings.result or settings.form or settings.colliders)
    layout.context_pointer_set("scene_tool", tool)
    layout.use_property_decorate = False
    layout.operator_context = 'INVOKE_REGION_WIN'

    def button(row, action, text, icon='NONE', index=-1, depress=False):
        op = row.operator("scene.garment_edit", text=text, icon=icon, depress=depress)
        op.tool_uid, op.action, op.index = tool.uid, action, index
        return op

    def finishing():
        if section(layout, settings, "show_finish", "Finishing"):
            col = layout.column()
            col.use_property_split = True
            col.prop(settings, "thickness")
            col.prop(settings, "hem")
            if settings.hem:
                col.prop(settings, "hem_size")
            col.prop(settings, "stitching")
            if settings.stitching:
                col.prop(settings, "pitch")
                col.prop(settings, "thread_size")
            if settings.stitching or settings.hem:
                col.prop(settings, "trim_material")
            if fitted:
                button(layout, 'FINISHING', "Update Finish", 'FILE_REFRESH')
        if section(layout, settings, "show_paint", "Material Painting"):
            col = layout.column()
            col.use_property_split = True
            if not fitted:
                col.prop(settings, "preserve_uv")
                col.prop(settings, "material")
                layout.label(text="Pattern UVs are generated during fitting.", icon='UV')
                return
            mat = settings.material
            if not mat or not mat.paint_stack.version:
                col.prop(settings, "resolution")
            else:
                layout.label(text=mat.name, translate=False, icon='MATERIAL')
            button(layout, 'PAINT', "Paint Fabric", 'TPAINT_HLT')
            if mat and mat.paint_stack.version and context.object == settings.result:
                col.prop(mat.paint_stack, "export_preset")
                col.prop(mat.paint_stack, "export_format")
                layout.operator("material.paint_export", icon='EXPORT')

    def fasteners():
        closures = [(i, s) for i, s in enumerate(settings.seams) if s.closure != 'SEWN']
        if not section(layout, settings, "show_fasteners", iface_("Fasteners (%d)") % len(closures)):
            return
        if not closures:
            draw_message(layout, context, 'INFO', "Expand a seam and choose a closure.")
        for i, seam in closures:
            row = layout.row()
            row.label(text=seam.name, translate=False)
            if fitted:
                kind = seam.bl_rna.properties["closure"].enum_items[seam.closure].name
                row.label(text=f"{kind}  ·  {seam.closed:.0%}")
                row = layout.row(align=True)
                for amount, text in ((0, "Open"), (.5, "Half"), (1, "Close")):
                    button(row, 'FASTEN', text, index=i, depress=seam.closed == amount).amount = amount
            else:
                row.prop(seam, "closure", text="")
                row = layout.row(align=True)
                row.prop(seam, "closed", slider=True)
                if seam.closure in {'BUTTONS', 'SNAPS'}:
                    row.prop(seam, "spacing")

    fields = layout.column()
    fields.enabled = not fitted
    split = fields.split(factor=0.4)
    label = split.row()
    label.alignment = 'RIGHT'
    label.label(text="Character")
    split.menu("TOOLS_MT_garment_character", text=character.name if character else iface_("Unassigned"),
               translate=False)
    fabric = fields.row()
    fabric.use_property_split = True
    fabric.prop(settings, "fabric")
    layout.separator(factor=0.4)
    if not fitted and section(layout, settings, "show_fabric", "Fabric Settings"):
        col = layout.column()
        col.use_property_split = True
        for key in ("weight_scale", "stiffness", "bend", "color"):
            col.prop(settings, key)
    count = len(settings.patterns)
    seams = len(settings.seams)
    if fitted:
        if context.mode == 'PAINT_TEXTURE' and settings.result and settings.result == context.object:
            from .properties_material import draw_material_layers
            button(layout, 'END_PAINT', "Finish Painting", 'CHECKMARK')
            if not any(a.type == 'VIEW_3D' and a.spaces.active.shading.type in {'MATERIAL', 'RENDERED'}
                       for a in context.screen.areas):
                layout.label(text="Use Material Preview to see all layers.", icon='INFO')
            if context.object.active_material:
                draw_material_layers(layout.column(), context, context.object.active_material)
            return
        row = layout.row()
        row.label(text=iface_("Patterns: %d") % count, icon='MESH_PLANE')
        row.label(text=iface_("Seams: %d") % seams, icon='EDGESEL')
        group = None
        if settings.result:
            button(layout, 'RESULT', settings.result.name, 'MOD_CLOTH')
            group = next((item for item in context.scene.physics_groups if settings.colliders and
                          item.override_colliders and item.colliders == settings.colliders), None)
            if group:
                from .properties_physics_common import point_cache_bake_button
                row = layout.row()
                row.context_pointer_set("point_cache", group.point_cache)
                row.label(text=iface_("Cache  ·  %d–%d") % (group.effective_frame_start, group.effective_frame_end))
                point_cache_bake_button(row, group.point_cache)
                if group.point_cache.is_baked:
                    layout.label(text="Delete the bake to edit the fit.", icon='LOCKED')
                else:
                    layout.label(text="Replay from the simulation start frame.", icon='PLAY')
        else:
            layout.label(text="Fitting mesh missing", icon='ERROR')
        if settings.result and any(s.closure != 'SEWN' for s in settings.seams):
            fasteners()
        if settings.result:
            finishing()
        shared = garment.fitted_tools(context.scene, tool)
        if len(shared) > 1:
            layout.label(text=f"Outfit  ·  {len(shared)} garments  ·  Layer {settings.layer}", icon='MOD_CLOTH')
        default = context.scene.physics_groups[0]
        if garment.garment_finish.cache_locked(default):
            layout.label(text="Free the default bake before reset", icon='LOCKED')
            layout.label(text="Scene Properties → Physics Groups")
        reset = layout.row()
        reset.enabled = not any(garment.garment_finish.cache_locked(item) for item in (group, default) if item)
        button(reset, 'RESET', "Reset Entire Outfit" if len(shared) > 1 else "Return to Patterns", 'LOOP_BACK')
        return
    if context.mode != 'OBJECT':
        if any(p.obj and p.obj.mode == 'EDIT' for p in settings.patterns):
            if sum(p.obj is not None and p.obj.mode == 'EDIT' for p in settings.patterns) >= 2:
                draw_message(layout, context, 'EDGESEL', "Select boundary edges on two panels.")
                layout.prop(settings, "gather")
                button(layout, 'SEW', "Sew Selected Edges", 'EDGESEL')
            else:
                draw_message(layout, context, 'INFO', "Keep the panel flat in its local XZ plane.")
            button(layout, 'FINISH', "Finish Editing", 'CHECKMARK')
        else:
            layout.label(text="Return to Object Mode to edit patterns.", icon='INFO')
        return
    if section(layout, settings, "show_patterns", iface_("Patterns (%d)") % count):
        for i, pattern in enumerate(settings.patterns):
            row = layout.row(align=True)
            if pattern.obj:
                button(row, 'SELECT', "", 'RESTRICT_SELECT_OFF', i)
                row.prop(pattern.obj, "name", text="")
                row = row.row(align=True)
                row.ui_units_x = 6
                button(row, 'EDIT', "Edit", 'EDITMODE_HLT', i)
            else:
                row.label(text="Missing pattern", icon='ERROR')
            button(row, 'UNLINK', "", 'X', i)
        row = layout.row()
        button(row, 'ADD', "Add Rectangle", 'ADD')
        if not count:
            row = layout.row()
            button(row, 'SHIRT', "Sleeveless Shirt", 'MOD_CLOTH')
            button(row, 'SLEEVED', "Short Sleeve Shirt", 'MOD_CLOTH')
            row = layout.row()
            button(row, 'TROUSERS', "Trousers", 'MOD_CLOTH')
            button(row, 'JACKET', "Jacket", 'MOD_CLOTH')
        if section(layout, settings, "show_dimensions", "New Pattern Dimensions"):
            for pair in (("width", "length"), ("columns", "rows")):
                row = layout.row(align=True)
                for prop in pair:
                    row.prop(settings, prop)
    if section(layout, settings, "show_seams", iface_("Seams (%d)") % seams):
        for i, seam in enumerate(settings.seams):
            row = layout.row(align=True)
            row.prop(seam, "expanded", text="", emboss=False, icon='TRIA_DOWN' if seam.expanded else 'TRIA_RIGHT')
            row.prop(seam, "name", text="")
            row = row.row(align=True)
            row.ui_units_x = 6
            button(row, 'REVERSE', "Reverse", 'ARROW_LEFTRIGHT', i, seam.reverse)
            button(row, 'REMOVE', "", 'X', i)
            if seam.expanded:
                col = layout.column()
                col.use_property_split = True
                col.prop(seam, "style")
                col.prop(seam, "allowance")
                col.prop(seam, "closure")
        if count >= 2:
            row = layout.row()
            button(row, 'EDIT', "Select Seam Edges", 'EDGESEL')
            if seams:
                row.prop(settings, "show_stitches")
    if not count:
        return
    if section(layout, settings, "show_elastic", "Elastic & Gathering"):
        layout.prop(settings, "gather")
        for p in settings.patterns:
            if not p.obj:
                continue
            row = layout.row(align=True)
            row.label(text=p.obj.name, translate=False)
            row.prop(p, "elastic", text="", slider=True)
            if p.elastic:
                row = layout.row(align=True)
                row.prop(p, "band", text="")
                row.prop(p, "band_width")
            if p.wrap_legs:
                layout.prop(p, "pin_waist")
    if seams:
        fasteners()
    if section(layout, settings, "show_clothing", "Clothing Layers"):
        layout.prop(settings, "in_outfit")
        if settings.in_outfit and character:
            for other in garment.outfit(context.scene, settings):
                row = layout.row(align=True)
                row.label(text=other.name, translate=False, icon='MOD_CLOTH')
                row.enabled = not other.garment.result
                row.prop(other.garment, "layer")
            layout.label(text="Higher layers sit on the outside.", icon='INFO')
    if section(layout, settings, "show_arrangement", "Arrangement"):
        col = layout.column()
        col.use_property_split = True
        for pattern in settings.patterns:
            if pattern.obj:
                col.row(align=True).prop(pattern, "side", text=pattern.obj.name,
                                             expand=context.region.width > 390, translate=False)
        col.prop(settings, "shoulder_height", slider=True)
        col.prop(settings, "clearance")
        col.prop(settings, "wrap_torso")
    finishing()
    if seams and section(layout, settings, "show_simulation", "Simulation"):
        col = layout.column()
        col.use_property_split = True
        col.prop(settings, "force")
        col.prop(settings, "contact_gap")
        col.prop(settings, "air_damping")
        col.prop(settings, "follow_deformation")
        col.prop(settings, "hair")
        col.prop(settings, "frames")
    if not character or not character.character.body:
        draw_message(layout, context, 'INFO', "Assign a character with a Body Sculpt to arrange the panels.")
        return
    row = layout.row()
    button(row, 'ARRANGE', "Arrange on Character", 'ORIENTATION_LOCAL')
    if seams:
        button(row, 'SIMULATE', "Simulate Garment", 'PLAY')
        if settings.in_outfit:
            button(layout, 'OUTFIT', "Simulate Outfit", 'MOD_CLOTH')


class TOOLS_PT_stack(Panel):
    bl_space_type = 'TOOLS'
    bl_region_type = 'WINDOW'
    bl_label = "Tools"
    bl_options = {'HIDE_HEADER'}

    def draw(self, context):
        layout = self.layout
        tools = context.scene.blendphys_tools
        if not tools:
            layout.separator()
            layout.label(text="No tools in this scene", icon='TOOL_SETTINGS')
            layout.label(text="Use Add Tool to create a setup.")
            return
        for index, tool in enumerate(tools):
            box = layout.box()
            header = box.row(align=True)
            header.prop(tool, "expanded", text="", emboss=False,
                        icon='TRIA_DOWN' if tool.expanded else 'TRIA_RIGHT')
            title = header.row()
            title.alignment = 'LEFT'
            width = context.region.width / context.preferences.system.ui_scale
            kind = tool.bl_rna.properties["kind"].enum_items[tool.kind]
            title.label(text=kind.name if width >= 280 else "", icon=kind.icon)
            header.prop(tool, "name", text="")
            actions = header.row(align=True)
            actions.context_pointer_set("scene_tool", tool)
            actions.menu("TOOLS_MT_actions", text="", icon='DOWNARROW_HLT')
            tool_action(actions, index, 'REMOVE', "", 'X')
            if tool.expanded:
                if tool.kind == 'GARMENT':
                    draw_garment(box, context, tool)
                else:
                    draw_character(box, context, tool.character)


classes = (
    CharacterToolSettings,
    GarmentToolSettings,
    BlendPhysTool,
    SCENE_OT_blendphys_tool_add,
    SCENE_OT_blendphys_tool_edit,
    SCENE_OT_garment_character,
    SCENE_OT_character_layer_settings,
    TOOLS_HT_header,
    TOOLS_MT_add,
    TOOLS_MT_actions,
    TOOLS_MT_garment_character,
    TOOLS_PT_stack,
)
