# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

from bpy.types import Header, Menu


class REFERENCES_HT_header(Header):
    bl_space_type = 'REFERENCES'

    def draw(self, context):
        layout = self.layout
        layout.template_header()
        REFERENCES_MT_editor_menus.draw_collapsible(context, layout)
        layout.separator_spacer()
        layout.template_ID(context.space_data, "board", new="references.new")
        layout.separator_spacer()
        layout.operator("references.pack", text="", icon='PACKAGE')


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
        layout.operator("references.select_all", text="Select All").deselect = False
        layout.operator("references.select_all", text="Deselect All").deselect = True
        layout.separator()
        layout.operator("references.transform", text="Move").mode = 'MOVE'
        layout.operator("references.transform", text="Scale").mode = 'SCALE'
        layout.operator("references.transform", text="Rotate").mode = 'ROTATE'
        layout.separator()
        layout.operator("references.equalize_size", text="Equalize Width").dimension = 'WIDTH'
        layout.operator("references.equalize_size", text="Equalize Height").dimension = 'HEIGHT'
        layout.operator("references.pack", icon='PACKAGE')
        layout.separator()
        layout.operator("references.delete", icon='X')


classes = (
    REFERENCES_HT_header,
    REFERENCES_MT_editor_menus,
    REFERENCES_MT_view,
    REFERENCES_MT_add,
    REFERENCES_MT_image,
)
