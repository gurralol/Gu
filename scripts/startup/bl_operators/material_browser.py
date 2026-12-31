# SPDX-License-Identifier: GPL-2.0-or-later
"""Native controls for browsing Material Paint libraries and their offline assets."""
from pathlib import Path

import bpy
import bpy.utils.previews
from bpy.props import BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from . import material_browser_preview as preview, material_catalog, material_pack

_catalog = None
_icons = None
PER_PAGE = 6


def catalog():
    global _catalog
    if _catalog is None:
        _catalog = material_catalog.Catalog(Path(bpy.utils.user_resource('CONFIG')) / 'material_library')
    return _catalog


def available(context, entry):
    return next((lib for lib in context.preferences.filepaths.asset_libraries
                 if lib.enabled and not lib.use_remote_url and lib.path and Path(lib.path) == entry.root), None)


def changed(state, _context):
    state.page = 0
    state.selected = ""


def filter_property(label):
    def choices(_state, _context):
        return catalog().options[label]
    return EnumProperty(name=label, items=choices, update=changed)


class MaterialBrowserState(bpy.types.PropertyGroup):
    view: EnumProperty(items=[(v.upper(), v, "") for v in material_catalog.VIEWS], update=changed)
    query: StringProperty(name="Search materials", update=changed, options={'TEXTEDIT_UPDATE'})
    filters: BoolProperty(name="Show Filters")
    selected: StringProperty(options={'HIDDEN'})
    details: StringProperty(options={'HIDDEN'})
    page: IntProperty(min=0, options={'HIDDEN'})


for label in material_catalog.FILTERS:
    MaterialBrowserState.__annotations__["filter_" + label.lower()] = filter_property(label)


def matches(state):
    filters = {}
    for label in material_catalog.FILTERS:
        value = getattr(state, "filter_" + label.lower())
        if value.startswith('='):
            filters[label] = value[1:]
    return catalog().search(state.view.title(), state.query, filters)


def refresh(context):
    index = catalog()
    index.message = ""
    for lib in context.preferences.filepaths.asset_libraries:
        if lib.use_remote_url or not lib.path:
            continue
        root = Path(lib.path)
        if (root / "pack.json").is_file():
            try:
                report = material_pack.validate_pack(root, app_version=bpy.app.version)
                index.add(root, report, status="Available" if lib.enabled else "Disabled")
            except (ValueError, OSError) as exc:
                index.message = str(exc)


class MATERIAL_OT_browser_action(bpy.types.Operator):
    """Update the local material library view"""
    bl_idname = "material.browser_action"
    bl_label = "Material Library"
    bl_options = {'INTERNAL'}

    action: EnumProperty(items=[(v, v.title(), "") for v in
                                ('SELECT', 'FAVORITE', 'PREVIOUS', 'NEXT', 'CLEAR', 'REFRESH')])
    token: StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        return {
            'SELECT': "Show asset details",
            'FAVORITE': "Toggle favorite",
            'PREVIOUS': "Previous page",
            'NEXT': "Next page",
            'CLEAR': "Reset search and filters",
            'REFRESH': "Refresh registered material libraries",
        }.get(properties.action, "")

    def execute(self, context):
        state = context.window_manager.material_browser
        index = catalog()
        if self.action in {'SELECT', 'FAVORITE'}:
            entry = index.entries.get(self.token)
            if not entry:
                return {'CANCELLED'}
            if self.action == 'FAVORITE':
                index.toggle(entry.key)
            else:
                state.selected = entry.token
        elif self.action == 'CLEAR':
            for label in material_catalog.FILTERS:
                setattr(state, "filter_" + label.lower(), 'ANY')
            state.query = ""
        elif self.action == 'REFRESH':
            refresh(context)
            state.page = 0
        else:
            state.page += 1 if self.action == 'NEXT' else -1
        return {'FINISHED'}


def action(layout, kind, icon, *, text="", token="", selected=False):
    op = layout.operator("material.browser_action", text=text, icon=icon, depress=selected, translate=False)
    op.action = kind
    op.token = token


def thumbnail(entry):
    global _icons
    data = entry.item['preview'].get('detail')
    if not data or entry.status != 'Available' or bpy.app.background:
        return 0
    if _icons is None:
        _icons = bpy.utils.previews.new()
    key = data['sha256']
    if key not in _icons:
        path = (entry.root / entry.item['path']).with_name("detail.png")
        try:
            if path.stat().st_size != data['bytes'] or material_pack.file_digest(path) != key:
                return 0
            _icons.load(key, str(path), 'IMAGE')
        except (OSError, RuntimeError):
            return 0
    return _icons[key].icon_id


def preview_button(layout, context, entry):
    obj = getattr(context, 'object', None)
    if entry.item['kind'] in preview.OBJECT_TYPES and entry.status == 'Available' and available(context, entry):
        if obj and obj.type == 'MESH' and obj.mode in {'OBJECT', 'TEXTURE_PAINT'}:
            layout.operator("material.browser_preview", icon='HIDE_OFF').token = entry.token
        else:
            layout.label(text="Select a mesh to preview", icon='INFO')


def draw_selection(layout, context, entry):
    from . import material_shelf
    layout.operator("material.browser_details", text="Details", icon='INFO').token = entry.token
    preview_button(layout, context, entry)
    lib = available(context, entry)
    if not lib:
        layout.label(text="Library unavailable", icon='ERROR')
    elif entry.item['type'] not in material_shelf._GROUPS:
        layout.label(text="Open in the Asset Browser", icon='INFO')
    elif not getattr(context, 'image_paint_object', None):
        if entry.item['kind'] not in preview.OBJECT_TYPES:
            layout.label(text="Use in Texture Paint", icon='INFO')
    else:
        item = entry.item
        group = material_shelf._GROUPS[item['type']]
        button = layout.operator('material.paint_asset', text="Use Paint Asset", icon='BRUSH_DATA')
        button.asset_library_type = 'CUSTOM'
        button.asset_library_identifier = lib.name
        button.relative_asset_identifier = f"{item['path']}/{group}/{item['title']}"


def draw(layout, context):
    state = context.window_manager.material_browser
    index = catalog()
    row = layout.row(align=True)
    row.prop(state, "view", text="")
    action(row, 'REFRESH', 'FILE_REFRESH')
    row.operator("material.paint_library_add", icon='FILE_FOLDER', text="")
    row = layout.row(align=True)
    row.prop(state, "query", icon='VIEWZOOM', text="")
    row.prop(state, "filters", text="", icon='FILTER')
    if state.filters:
        box = layout.box()
        box.use_property_split = True
        box.use_property_decorate = False
        for label in material_catalog.FILTERS:
            box.prop(state, "filter_" + label.lower())
        action(box, 'CLEAR', 'X', text="Clear Filters")
    if index.message:
        layout.label(text=index.message, icon='ERROR', translate=False)
    results = matches(state)
    if not results:
        if index.entries:
            layout.label(text="No matching assets", icon='INFO')
        else:
            layout.operator("material.paint_library_add", icon='FILE_FOLDER')
        return
    page = min(state.page, (len(results)-1)//PER_PAGE)
    start = page*PER_PAGE
    rows = results[start:start+PER_PAGE]
    selected = next((entry for entry in rows if entry.token == state.selected), rows[0])
    box = layout.box().column(align=True)
    for entry in rows:
        row = box.row(align=True)
        icon = 'SOLO_ON' if entry.key in index.favorites else 'SOLO_OFF'
        action(row, 'FAVORITE', icon, token=entry.token)
        action(row, 'SELECT', 'MATERIAL', token=entry.token, text=entry.item['title'], selected=entry == selected)
    row = layout.row(align=True)
    previous = row.row(align=True)
    previous.enabled = page > 0
    action(previous, 'PREVIOUS', 'TRIA_LEFT')
    row.label(text=f"{start+1} – {start+len(rows)} / {len(results)}")
    following = row.row(align=True)
    following.enabled = start+len(rows) < len(results)
    action(following, 'NEXT', 'TRIA_RIGHT')
    draw_selection(layout, context, selected)


class MATERIAL_PT_material_browser(bpy.types.Panel):
    bl_label = "Material Library"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'material'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        draw(self.layout, context)


class VIEW3D_PT_material_browser(bpy.types.Panel):
    bl_label = "Material Library"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_context = ".material_browser"
    bl_ui_units_x = 20

    def draw(self, context):
        draw(self.layout, context)


classes = (
    MaterialBrowserState,
    preview.MATERIAL_OT_browser_details,
    preview.VIEW3D_PT_material_browser_details,
    preview.MATERIAL_OT_browser_preview,
    MATERIAL_OT_browser_action,
    MATERIAL_PT_material_browser,
    VIEW3D_PT_material_browser,
)


def register(enable):
    global _catalog, _icons
    if enable:
        bpy.types.WindowManager.material_browser = PointerProperty(type=MaterialBrowserState, options={'SKIP_SAVE'})
    else:
        if _icons is not None:
            bpy.utils.previews.remove(_icons)
            _icons = None
        del bpy.types.WindowManager.material_browser
        _catalog = None
