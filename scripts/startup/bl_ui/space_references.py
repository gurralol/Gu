# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

from bpy.types import Header, Menu, Panel


class REFERENCES_HT_header(Header):
    bl_space_type = 'REFERENCES'

    def draw(self, context):
        layout = self.layout
        layout.template_header()
        REFERENCES_MT_editor_menus.draw_collapsible(context, layout)
        layout.separator_spacer()
        layout.template_ID(context.space_data, "board", new="references.new")
        layout.separator_spacer()
        space = context.space_data
        if space.board:
            settings = space.board.adjustments
            row = layout.row(align=True)
            row.operator("references.grayscale", text="", icon='IMAGE_ALPHA',
                         depress=settings.enabled and settings.grayscale and not space.show_original)
            row.popover(panel="REFERENCES_PT_adjustments", text="", icon='PREFERENCES')
            if space.show_original:
                row.prop(space, "show_original", text="Original", toggle=True)
        layout.operator("references.pack", text="", icon='PACKAGE')


class REFERENCES_PT_layout(Panel):
    bl_space_type = 'REFERENCES'
    bl_region_type = 'UI'
    bl_category = "Board"
    bl_label = "Layout"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        space = context.space_data
        layout.prop(space, "initial_width")
        layout.prop(space, "pack_padding")
        col = layout.column(align=True)
        col.operator("references.equalize_size", text="Equalize Width").dimension = 'WIDTH'
        col.operator("references.equalize_size", text="Equalize Height").dimension = 'HEIGHT'
        layout.operator("references.pack", icon='PACKAGE')


class REFERENCES_PT_adjustments(Panel):
    bl_space_type = 'REFERENCES'
    bl_region_type = 'HEADER'
    bl_label = "Adjustments"
    bl_ui_units_x = 17

    @classmethod
    def poll(cls, context):
        return context.space_data.board is not None

    def draw(self, context):
        layout = self.layout
        space = context.space_data
        board = space.board
        selected = [item.adjustments for item in board.images if item.selected]
        row = layout.row()
        row.label(text="Adjustments")
        row.prop(space, "show_original", toggle=True)
        row = layout.row(align=True)
        row.prop(space, "edit_selection", text="Entire Board", toggle=True, invert_checkbox=True)
        sub = row.row(align=True)
        sub.enabled = bool(selected)
        sub.prop(space, "edit_selection", text="Selected Images (%d)" % len(selected), toggle=True)
        if space.edit_selection and not selected:
            layout.label(text="Select images or choose Entire Board", icon='INFO')
            return
        targets = selected if space.edit_selection else [board.adjustments]
        settings = targets[0]

        def field(parent, name):
            row = parent.row(align=True)
            if any(getattr(a, name) != getattr(settings, name) for a in targets[1:]):
                row.label(text="", icon='REMOVE')
            row.prop(settings, name, slider=True)

        col = layout.column()
        col.enabled = board.is_editable
        row = col.row()
        field(row, "enabled")
        row.operator_menu_enum("references.preset", "preset", text="Presets")
        controls = col.column()
        controls.active = any(a.enabled for a in targets)
        field(controls, "grayscale")
        for label, fields in (
                ("Light", ("brightness", "contrast", "exposure", "gamma", "shadows", "highlights")),
                ("Color", ("saturation", "hue", "temperature"))):
            controls.label(text=label)
            group = controls.column(align=True)
            for name in fields:
                field(group, name)

        header, levels = controls.panel("references_levels", default_closed=True)
        header.label(text="Levels")
        if levels:
            levels.label(text="Selected Images" if space.edit_selection else "Entire Board")
            if any(item.image and (not space.edit_selection or item.selected) for item in board.images):
                levels.template_histogram(space, "histogram")
            else:
                levels.label(text="No images to sample", icon='INFO')
            sliders = levels.column(align=True)
            for name in ("black_point", "midtones", "white_point"):
                field(sliders, name)

        header, tools = controls.panel("references_study", default_closed=True)
        header.label(text="Study Tools")
        if tools:
            study = tools.column(align=True)
            field(study, "mode")
            if settings.mode == 'POSTERIZE':
                field(study, "steps")
            elif settings.mode == 'THRESHOLD':
                field(study, "threshold")
            field(study, "blur")
            field(study, "invert")
            field(study, "flip")
            field(study, "flip_vertical")
            field(study, "false_color")
            if board.adjustments.enabled and board.adjustments.grayscale and settings.false_color:
                tools.label(text="Board grayscale hides false color", icon='INFO')

        header, curves = controls.panel("references_curves", default_closed=True)
        header.label(text="Curves")
        if curves:
            if settings.curves:
                row = curves.row()
                row.label(text="RGB Curves")
                row.operator("references.curves", text="", icon='X').clear = True
                curves.template_curve_mapping(settings, "curves", type='COLOR')
                if len(targets) > 1:
                    curves.operator("references.curves", text="Copy First Curve to Selected").copy_to_selected = True
            else:
                curves.operator("references.curves", text="Add RGB Curves", icon='ADD')

        row = col.row(align=True)
        row.operator("references.reset_adjustments",
                     text="Reset Selected" if space.edit_selection else "Reset Board").all = False
        row.operator("references.reset_adjustments", text="Reset All…").all = True


class REFERENCES_MT_editor_menus(Menu):
    bl_label = ""

    def draw(self, context):
        layout = self.layout
        layout.menu("REFERENCES_MT_view")
        layout.menu("REFERENCES_MT_add")
        layout.menu("REFERENCES_MT_image")


class REFERENCES_MT_view(Menu):
    bl_label = "View"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        layout.prop(context.space_data, "show_region_ui")
        layout.separator()
        if context.space_data.board:
            layout.operator("references.grayscale")
            layout.popover(panel="REFERENCES_PT_adjustments")
            layout.separator()
        layout.operator("references.view", text="Frame All").action = 'ALL'
        layout.operator("references.view", text="Frame Selected").action = 'SELECTED'
        layout.separator()
        layout.operator("references.view", text="Zoom In").action = 'IN'
        layout.operator("references.view", text="Zoom Out").action = 'OUT'


class REFERENCES_MT_add(Menu):
    bl_label = "Add"

    def draw(self, context):
        layout = self.layout
        layout.operator("references.add", text="Open Images...", icon='FILE_FOLDER').link = False
        layout.operator("references.add", text="Link Images...", icon='LINKED').link = True
        layout.operator("references.existing", text="Blender Image...", icon='IMAGE_DATA')
        layout.operator("references.add", text="Paste", icon='PASTEDOWN').clipboard = True


class REFERENCES_MT_image(Menu):
    bl_label = "Image"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        layout.operator("references.select_box")
        layout.operator("references.select_all", text="Select All").deselect = False
        layout.operator("references.select_all", text="Deselect All").deselect = True
        layout.separator()
        layout.operator("references.transform", text="Move").mode = 'MOVE'
        layout.operator("references.transform", text="Scale").mode = 'SCALE'
        layout.operator("references.transform", text="Rotate").mode = 'ROTATE'
        layout.operator("references.flip", text="Flip Horizontally").axis = 'HORIZONTAL'
        layout.operator("references.flip", text="Flip Vertically").axis = 'VERTICAL'
        layout.separator()
        layout.operator("references.equalize_size", text="Equalize Width").dimension = 'WIDTH'
        layout.operator("references.equalize_size", text="Equalize Height").dimension = 'HEIGHT'
        layout.operator("references.pack", icon='PACKAGE')
        layout.separator()
        layout.operator("references.delete", icon='X')


classes = (
    REFERENCES_HT_header,
    REFERENCES_PT_layout,
    REFERENCES_PT_adjustments,
    REFERENCES_MT_editor_menus,
    REFERENCES_MT_view,
    REFERENCES_MT_add,
    REFERENCES_MT_image,
)
