# SPDX-License-Identifier: GPL-2.0-or-later
"""Review and try a verified asset without destructively replacing the current material."""
import textwrap

import bpy
from bpy.props import StringProperty

from . import material_shelf

OBJECT_TYPES = {'base', 'smart', 'pattern', 'mask', 'generator', 'filter', 'procedural'}
_USES = {
    'base': "Insert a layer or replace the active material",
    'smart': "Apply an editable group",
    'pattern': "Add a surface pattern",
    'mask': "Mask the active paint layer",
    'generator': "Generate a layer mask",
    'filter': "Filter the visible layer color",
    'brush': "Paint with a brush",
    'stamp': "Paint with a brush alpha",
    'grunge': "Paint with a textured brush alpha",
    'decal': "Paint a decal",
    'environment': "Preview viewport lighting",
    'procedural': "Apply an editable graph",
    'template': "Apply export settings to the active paint stack",
}


def entry_for(context, token):
    from . import material_browser
    entry = material_browser.catalog().entries.get(token)
    if entry is None or entry.status != 'Available' or not material_browser.available(context, entry):
        raise ValueError("Check the library location and refresh")
    return entry


def human_size(value):
    if value >= 1024**3:
        return f"{value / 1024**3:.2f} GiB"
    if value >= 1024**2:
        return f"{value / 1024**2:.2f} MiB"
    return f"{value / 1024:.1f} KiB"


def details(entry):
    item = entry.item
    dimensions = item['dimensions_m']
    source = item['source']
    if item['type'] == 'NODETREE' and item['kind'] == 'brush':
        yield "Use", "Generate an alpha for the active Draw brush"
    else:
        yield "Use", _USES.get(item['kind'], "Open in the Asset Browser")
    yield "Surface", " × ".join(f"{n:g}" for n in dimensions) + " m" if dimensions else "No fixed scale"
    yield "Mapping", item['mapping'] + " · " + entry.facets[4]
    yield "Maps", ", ".join(item['outputs']) or "None"
    yield "Inputs", ", ".join(key.replace('_', ' ').title() for key in item['inputs']) or "None"
    yield "Required bakes", ", ".join(item['required_maps']) or "None"
    if item['optional_maps']:
        yield "Optional bakes", ", ".join(item['optional_maps'])
    yield "Package", human_size(item['bytes']) + " payload"
    yield "On disk", human_size(entry.size) + " including previews & manifest"
    yield "Source", " · ".join(filter(None, (entry.facets[5], source['author'], source['record'])))
    yield "License", source['license'] or "Local use · no license recorded"
    if source['credit']:
        yield "Credit", source['credit']
    yield "Library", f"{entry.pack} · {item['id']} · v{item['version']}"


class MATERIAL_OT_browser_details(bpy.types.Operator):
    """Inspect the asset, its editable inputs, required bakes, storage and source"""
    bl_idname = "material.browser_details"
    bl_label = "Asset Details"
    bl_options = {'INTERNAL'}

    token: StringProperty(options={'SKIP_SAVE'})

    def invoke(self, context, _event):
        context.window_manager.material_browser.details = self.token
        bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='VIEW3D_PT_material_browser_details', keep_open=True)
        return {'FINISHED'}


class VIEW3D_PT_material_browser_details(bpy.types.Panel):
    bl_label = "Asset Details"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_context = ".material_browser"
    bl_ui_units_x = 23

    def draw(self, context):
        from .material_browser import catalog, thumbnail, preview_button
        entry = catalog().entries.get(context.window_manager.material_browser.details)
        if entry is None:
            self.layout.label(text="Refresh the Material Library", icon='INFO')
            return
        layout = self.layout.column(align=True)
        layout.label(text=entry.item['title'], translate=False)
        icon = thumbnail(entry)
        if icon:
            row = layout.row()
            row.alignment = 'CENTER'
            row.template_icon(icon_value=icon, scale=7)
        for label, value in details(entry):
            row = layout.split(factor=.31)
            row.label(text=label)
            col = row.column(align=True)
            for line in textwrap.wrap(value, width=41):
                col.label(text=line, translate=False)
        preview_button(layout, context, entry)


class Trial:
    """Preview a new material or independent local copy. Collect only this operation's transient IDs."""

    def __init__(self, context, entry):
        from . import material_recipe
        self.entry = entry
        self.obj = obj = material_recipe.target(context)
        self.index = obj.active_material_index
        self.link = obj.material_slots[self.index].link if obj.material_slots else None
        self.old = obj.active_material
        self.areas = [(a.spaces.active, a.spaces.active.image)
                      for a in context.screen.areas if a.type == 'IMAGE_EDITOR'] if context.screen else []
        self.space = next((a.spaces.active for a in context.screen.areas if a.type == 'VIEW_3D'), None
                          ) if not bpy.app.background and context.screen else None
        self.shading = self.space.shading.type if self.space else None
        self.candidate = None
        self.label = material_shelf.target_label(context, entry.item['kind'], False, entry.item['type'])
        self.native = bool(self.old and self.old.native_paint.version)
        self.resolution = (self.old.native_paint.resolution if self.native else
                           self.old.paint_stack.resolution if self.old else 1024)
        self.closed = False

    def begin(self, context):
        # Resolve against the verified native shelf again, including the payload and mandatory metadata.
        item = self.entry.item
        report = material_shelf.checked_pack(self.entry.root)
        if item not in report['items'] or item['kind'] not in OBJECT_TYPES or (
                not material_shelf.accepts(item['kind'], item['type'])):
            raise ValueError("This asset changed or can't be previewed. Refresh the library")
        groups = (bpy.data.materials, bpy.data.node_groups, bpy.data.images)
        original = {block.session_uid for group in groups for block in group}
        mesh = self.obj.data
        attributes = set(mesh.attributes.keys())
        try:
            try:
                if self.native:
                    from uuid import uuid4
                    from .material_stack_v2 import assign_material
                    # Native commands edit in place. Stage on independent canvases and
                    # output images before running any browser operation.
                    name = "Preview " + uuid4().hex
                    if bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='SNAPSHOT',
                                                  name=name) != {'FINISHED'}:
                        raise ValueError("Cannot stage a native paint preview")
                    candidate = bpy.data.materials[name]
                    candidate.use_fake_user = False
                    assign_material(self.obj, candidate)
                    context.view_layer.update()
                material_shelf.apply_material(context, self.entry.root / item['path'], item,
                                              insert=bool(material_shelf.stack_target(context)),
                                              resolution=self.resolution)
                self.candidate = self.obj.active_material
                if not self.candidate or self.candidate == self.old:
                    raise ValueError("This asset needs a separate preview material")
                if self.space and self.shading in {'SOLID', 'WIREFRAME'}:
                    self.space.shading.type = 'MATERIAL'
            finally:
                self.candidate = self.obj.active_material
                self.created = [(group, [block for block in group if block.session_uid not in original])
                                for group in groups]
                self.attributes = [name for name in mesh.attributes.keys()
                                   if name not in attributes and name.startswith('gu_')]
        except Exception:
            self.finish(context, False)
            raise

    def finish(self, context, apply):
        if self.closed:
            return
        self.closed = True
        if self.space:
            self.space.shading.type = self.shading
        obj = self.obj
        if apply and obj.active_material == self.candidate:
            from .material_browser import catalog
            catalog().used(self.entry.key)
            return
        if obj.active_material == self.candidate and obj.active_material != self.old:
            if self.link is None:
                # pop() can retain an empty last slot. Only the single new slot belongs to us.
                if len(obj.data.materials) == 1:
                    obj.data.materials.clear()
                else:
                    obj.data.materials.pop(index=self.index)
            else:
                slot = obj.material_slots[self.index]
                if slot.link != self.link:
                    slot.material = None
                    slot.link = self.link
                if slot.material != self.old:
                    slot.material = self.old
        for space, image in self.areas:
            if space.image in self.created[-1][1]:
                space.image = image
        for name in self.attributes:
            if name in obj.data.attributes:
                obj.data.attributes.remove(obj.data.attributes[name])
        # Releasing an image may drop the last user of its recorded original or
        # Designer graph. Revisit only the IDs allocated by this trial.
        pending = [(group, block) for group, blocks in self.created for block in blocks]
        while pending:
            retained = []
            for group, block in pending:
                if block.users:
                    retained.append((group, block))
                else:
                    group.remove(block)
            if len(retained) == len(pending):
                break
            pending = retained
        context.view_layer.update()


class MATERIAL_OT_browser_preview(bpy.types.Operator):
    """Try this asset on your object and choose Apply or Cancel"""
    bl_idname = "material.browser_preview"
    bl_label = "Preview on Object"
    bl_options = {'UNDO'}

    token: StringProperty(options={'SKIP_SAVE'})

    def invoke(self, context, _event):
        try:
            entry = entry_for(context, self.token)
            self.trial = Trial(context, entry)
            self.trial.begin(context)
        except (RuntimeError, ValueError, OSError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, title=entry.item['title'], confirm_text="Apply")

    def draw(self, _context):
        self.layout.label(text=self.trial.label, icon='MATERIAL', translate=False)

    def execute(self, context):
        if not hasattr(self, 'trial'):
            return {'CANCELLED'}
        self.trial.finish(context, True)
        return {'FINISHED'}

    def cancel(self, context):
        if hasattr(self, 'trial'):
            self.trial.finish(context, False)
