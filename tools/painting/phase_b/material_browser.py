# SPDX-License-Identifier: GPL-2.0-or-later
"""Native controls for browsing Material Paint libraries and their offline assets."""
from pathlib import Path
from time import perf_counter

import bpy
import bpy.utils.previews
from bpy.props import BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from . import material_remote_ui as hosted_ui
from . import material_browser_io as io, material_browser_preview as preview, material_catalog, material_pack

_catalog = None
_icons = None
_job = _request = _indexing = None
PER_PAGE = 6


def catalog():
    global _catalog
    if _catalog is None:
        _catalog = material_catalog.Catalog(Path(bpy.utils.user_resource('CONFIG')) / 'material_library')
        _catalog.remember = io.remember
        if getattr(bpy.context, "preferences", None):
            refresh(bpy.context)
    return _catalog


def available(context, entry):
    return next((lib for lib in context.preferences.filepaths.asset_libraries
                 if lib.enabled and not lib.use_remote_url and lib.path and Path(lib.path) == entry.root), None)


def has_shelf_assets(context):
    """Keep the texture paint shortcut usable before the first local library is registered."""
    roots = {Path(lib.path) for lib in context.preferences.filepaths.asset_libraries
             if lib.enabled and not lib.use_remote_url and lib.path}
    return bool(roots) and any(entry.status == 'Available' and entry.root in roots for entry in catalog().ordered)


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
    hosted: BoolProperty(name="Online Libraries")
    hosted_url: StringProperty(name="Library URL", update=hosted_ui.changed_host, options={'SKIP_SAVE'})
    hosted_query: StringProperty(name="Search Hosted Packs", options={'TEXTEDIT_UPDATE', 'SKIP_SAVE'})
    hosted_size: IntProperty(name="Resolution", min=0, max=16384)
    hosted_page: IntProperty(name="Page", min=1, default=1)
    hosted_status: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    storage: BoolProperty(name="Library Storage")
    selected: StringProperty(options={'HIDDEN'})
    details: StringProperty(options={'HIDDEN'})
    location: StringProperty(name="Install Folder", subtype='DIR_PATH')
    page: IntProperty(min=0, options={'HIDDEN'})


for label in material_catalog.FILTERS:
    MaterialBrowserState.__annotations__["filter_" + label.lower()] = filter_property(label)


def criteria(state):
    filters = {}
    for label in material_catalog.FILTERS:
        value = getattr(state, "filter_" + label.lower())
        if value.startswith('='):
            filters[label] = value[1:]
    return state.view.title(), state.query, filters


def matches(state):
    return catalog().search(*criteria(state))


def redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {'PROPERTIES', 'VIEW_3D'}:
                area.tag_redraw()


def tick():
    global _indexing
    until = perf_counter() + .004
    while _indexing is not None and perf_counter() < until:
        if next(_indexing, None) is None:
            _indexing = None
    while _job and not _job.cancelled and perf_counter() < until:
        if not _job.advance():
            break
    redraw()
    if _indexing is not None or (_job and not _job.cancelled and _job.offset < len(_job.rows)):
        return .001


def schedule():
    if not bpy.app.timers.is_registered(tick):
        bpy.app.timers.register(tick)


def visible(state, layout):
    global _request, _job
    index = catalog()
    request = (index.generation, *criteria(state))
    if _request != request:
        if _job is not None:
            _job.cancel()
        _request = request
        _job = index.begin(*request[1:])
        if len(_job.rows) <= 1024:
            _job.advance()
        else:
            schedule()
    if _job.cancelled:
        action(layout, 'RETRY', 'VIEWZOOM', text="Resume Search")
        return None
    if _job.offset < len(_job.rows):
        row = layout.row(align=True)
        row.progress(factor=_job.offset/len(_job.rows), text="Searching")
        action(row, 'CANCEL', 'X')
        return None
    return _job.results


def scan(libraries):
    index = catalog()
    index.message = ""
    for root, enabled in libraries:
        if (root / "pack.json").is_file():
            try:
                report = material_pack.validate_pack(root, app_version=bpy.app.version)
                yield from index.incremental(root, report, status="Available" if enabled else "Disabled")
            except (ValueError, OSError) as exc:
                index.message = str(exc)
                io.restore(index, root, "Damaged")
        else:
            io.restore(index, root, "Missing")
        yield 1


def refresh(context):
    global _indexing
    libraries = [(Path(lib.path), lib.enabled) for lib in context.preferences.filepaths.asset_libraries
                 if not lib.use_remote_url and lib.path]
    _indexing = scan(libraries)
    if bpy.app.background:
        for _ in _indexing:
            pass
        _indexing = None
    else:
        schedule()


class MATERIAL_OT_browser_action(bpy.types.Operator):
    """Update the local material library view"""
    bl_idname = "material.browser_action"
    bl_label = "Material Library"
    bl_options = {'INTERNAL'}

    action: EnumProperty(items=[(v, v.title(), "") for v in
                                ('SELECT', 'FAVORITE', 'PREVIOUS', 'NEXT', 'CLEAR', 'REFRESH', 'CANCEL', 'RETRY', 'STOP')])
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
            'CANCEL': "Cancel search",
            'RETRY': "Search again",
            'STOP': "Stop indexing",
        }.get(properties.action, "")

    def execute(self, context):
        global _request, _indexing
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
        elif self.action == 'CANCEL':
            if _job:
                _job.cancel()
        elif self.action == 'RETRY':
            _request = None
        elif self.action == 'STOP':
            _indexing = None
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


def action(layout, kind, icon, *, text="", token="", selected=False, icon_value=0):
    op = layout.operator("material.browser_action", text=text, icon=icon, icon_value=icon_value,
                         depress=selected, translate=False)
    op.action = kind
    op.token = token


def clear_icons():
    global _icons
    if _icons is not None:
        bpy.utils.previews.remove(_icons)
        _icons = None


def thumbnail(entry):
    global _icons
    data = entry.item['preview'].get('detail')
    if not data or bpy.app.background:
        return 0
    if _icons is None:
        _icons = bpy.utils.previews.new()
    key = data['sha256']
    if key not in _icons:
        try:
            path = io.preview_path(catalog(), entry, data)
            if path is None:
                return 0
            if len(_icons) >= 96:
                del _icons[next(iter(_icons))]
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
    if lib and entry.status == 'Available' and entry.item['type'] == 'NODETREE':
        from .material_publish_versions import draw_browser
        draw_browser(layout, context, entry)
    if not lib or entry.status != 'Available':
        layout.label(text=entry.status + " · " + entry.root.name, icon='ERROR', translate=False)
        if entry.status in {'Damaged', 'Missing'}:
            row = layout.row(align=True)
            relink = row.operator("material.browser_install", text="Relink", icon='FILE_FOLDER')
            relink.token, relink.mode = entry.token, 'RELINK'
            if entry.installed:
                repair = row.operator("material.browser_install", text="Repair", icon='FILE_REFRESH')
                repair.token, repair.mode = entry.token, 'REPAIR'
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


def show_builtin_steel(context, state, index):
    """Use the native asset when available. Keep the built-in out of installed and personal lists."""
    from .material_recipe import STEEL
    view, query, filters = criteria(state)
    if view != 'All':
        return False
    facets = {'Type': 'Smart', 'Family': 'Smart Materials', 'Mapping': 'UV', 'Availability': 'Available'}
    if any(facets.get(key) != value for key, value in filters.items()):
        return False
    text = material_catalog.search_text('smart', STEEL + ' Smart Material Metal Weathering UV Built-in')
    if not all(word in text for word in material_catalog.query_terms(query)):
        return False
    return not any(entry.item['kind'] == 'smart' and entry.item['title'] == STEEL and
                   entry.status == 'Available' and available(context, entry) for entry in index.ordered)


def draw_builtin_steel(layout, context):
    obj = getattr(context, 'object', None)
    mat = obj.active_material if obj and obj.type == 'MESH' else None
    title = ("Insert Weathered Painted Steel" if mat and mat.paint_stack.active else
             "Apply Weathered Painted Steel")
    # The operator's poll explains unsupported targets, UVs and tile settings.
    row = layout.row()
    row.enabled = bool(obj and obj.mode in {'OBJECT', 'TEXTURE_PAINT'})
    row.operator("material.apply_steel", text=title, icon='MATERIAL')


def draw(layout, context):
    state = context.window_manager.material_browser
    index = catalog()
    row = layout.row(align=True)
    if state.hosted:
        row.prop(state, "hosted", text="Back to Library", icon='BACK')
        hosted_ui.draw(layout, context, state, index)
        return
    if state.storage:
        row.prop(state, "storage", text="Back to Library", icon='BACK')
        io.draw_storage(layout, state, index)
        return
    row.prop(state, "view", text="")
    action(row, 'REFRESH', 'FILE_REFRESH')
    row.operator("material.paint_library_add", icon='FILE_FOLDER', text="")
    row.operator("material.publish_asset", icon='EXPORT', text="")
    row.prop(state, "hosted", text="", icon='INTERNET')
    row.prop(state, "storage", text="", icon='PREFERENCES')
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
    if _indexing is not None:
        action(layout, 'STOP', 'X', text="Stop Indexing")
    results = visible(state, layout)
    if results is None:
        return
    builtin = show_builtin_steel(context, state, index)
    if builtin and (not state.page or len(results) <= PER_PAGE):
        draw_builtin_steel(layout, context)
    if not results:
        if builtin:
            return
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
        icon_value = thumbnail(entry)
        action(row, 'SELECT', 'NONE' if icon_value else 'MATERIAL', icon_value=icon_value,
               token=entry.token, text=entry.item['title'], selected=entry == selected)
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
    hosted_ui.MATERIAL_OT_hosted_library,
    io.MATERIAL_OT_browser_install,
    io.MATERIAL_OT_browser_enqueue,
    io.MATERIAL_OT_browser_storage,
    preview.MATERIAL_OT_browser_details,
    preview.VIEW3D_PT_material_browser_details,
    preview.MATERIAL_OT_browser_preview,
    MATERIAL_OT_browser_action,
    MATERIAL_PT_material_browser,
    VIEW3D_PT_material_browser,
)


def register(enable):
    global _catalog, _icons, _job, _request, _indexing
    if enable:
        bpy.types.WindowManager.material_browser = PointerProperty(type=MaterialBrowserState, options={'SKIP_SAVE'})
    else:
        if bpy.app.timers.is_registered(tick):
            bpy.app.timers.unregister(tick)
        _job = _request = _indexing = None
        clear_icons()
        hosted_ui.clear()
        io._queue.clear()
        del bpy.types.WindowManager.material_browser
        _catalog = None
