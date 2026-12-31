# SPDX-License-Identifier: GPL-2.0-or-later
"""Explicit hosted-library controls in the existing Material Library."""
from pathlib import Path
import threading
import time

import bpy
import bpy.utils.previews
from bpy.props import EnumProperty, StringProperty

from . import material_browser_io as io, material_remote as remote, material_pack
from .material_browser_preview import human_size

_icons = None
_busy = None
_cache = {}


def clear():
    global _icons, _busy
    if _busy:
        _busy.client.stop.set()
        _busy = None
    if _icons is not None:
        bpy.utils.previews.remove(_icons)
        _icons = None
    _cache.clear()


def cached(state, index):
    directory = remote.cache_folder(index.directory, state.hosted_url)
    path = directory/'index.json'
    if not path.is_file() or path.is_symlink():
        return {}, directory, 0
    stamp = path.stat().st_mtime_ns
    if (path, stamp) not in _cache:
        _cache.clear()
        _cache[path, stamp] = remote.cached(directory)
    return _cache[path, stamp], directory, stamp


def load_icon(path, link):
    global _icons
    if bpy.app.background:
        return 0
    if _icons is None:
        _icons = bpy.utils.previews.new()
    key = link['sha256']
    if key not in _icons:
        if path.is_symlink() or not path.is_file() or path.stat().st_size != link['bytes'] or (
                material_pack.file_digest(path) != key):
            return 0
        if len(_icons) >= 24:
            del _icons[next(iter(_icons))]
        _icons.load(key, str(path), 'IMAGE')
    return _icons[key].icon_id


def selection(state, uid, token):
    from .material_browser import catalog
    data, _, _ = cached(state, catalog())
    for item in data.get('packs', ()):
        if item['id'] == uid and item['archive']['sha256'] == token:
            return item
    raise ValueError("The selected pack has changed. Refresh the list")


class Request:
    """Only networking and private file operations run off the main thread."""

    def __init__(self, state, action, uid, token):
        from .material_browser import catalog
        self.client = remote.Hosted(state.hosted_url, catalog().directory)
        self.action = action
        self.entry = selection(state, uid, token) if action != 'REFRESH' else None
        self.destination = io.location(state)
        self.error = None
        self.work = None

    def run(self):
        try:
            if self.action == 'REFRESH':
                self.client.refresh()
            elif self.action == 'PREVIEW':
                self.client.preview(self.entry)
            else:
                self.work = self.client.stage(self.entry, self.destination)
        except Exception as error:
            self.error = str(error) or "Hosted request failed"

    def finish(self, context):
        try:
            if self.error:
                raise ValueError(self.error)
            self.client.check()
            if self.work:
                io.install(context, Path(self.work.name), self.destination)
                return "Installed " + self.entry['title']
            return "Preview ready" if self.entry else "Listing refreshed"
        finally:
            if self.work:
                self.work.cleanup()
                self.work = None


class MATERIAL_OT_hosted_library(bpy.types.Operator):
    """Request only this listing, thumbnail or selected pack. Esc cancels the transfer"""
    bl_idname = "material.hosted_library"
    bl_label = "Online Material Library"
    bl_options = {'BLOCKING'}
    action: EnumProperty(items=[('REFRESH', "Refresh", "Request the current listing"),
                                ('PREVIEW', "Preview", "Request this thumbnail"),
                                ('INSTALL', "Install", "Download and inspect this resolution")])
    uid: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    token: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    _interactive = False
    _timer = None

    def invoke(self, context, event):
        self._interactive = True
        if self.action == 'INSTALL':
            return context.window_manager.invoke_props_dialog(self, width=440, confirm_text="Download and Install")
        return self.execute(context)

    def draw(self, context):
        state = context.window_manager.material_browser
        try:
            item = selection(state, self.uid, self.token)
        except (ValueError, OSError) as exc:
            self.layout.label(text=str(exc), icon='ERROR')
            return
        self.layout.label(text=f"{item['title']}  ·  {item['resolution']} px  ·  v{item['version']}",
                          icon='PACKAGE', translate=False)
        self.layout.label(text=f"Download  ·  {human_size(item['archive']['bytes'])}")
        self.layout.label(text=state.hosted_url, icon='INTERNET', translate=False)
        self.layout.label(text=str(io.location(state)), icon='FILE_FOLDER', translate=False)
        self.layout.label(text="Install Blender files only from a host you trust.", icon='INFO')

    def complete(self, context):
        try:
            message = self._task.finish(context)
        except Exception as error:
            return self.failure(context, error)
        context.window_manager.material_browser.hosted_status = message
        self.report({'INFO'}, message)
        return {'FINISHED'}

    def failure(self, context, error):
        message = str(error)[:240]
        context.window_manager.material_browser.hosted_status = message
        self.report({'WARNING'}, message)
        return {'CANCELLED'}

    def execute(self, context):
        global _busy
        if _busy:
            self.report({'WARNING'}, "A hosted library request is already in progress")
            return {'CANCELLED'}
        try:
            task = Request(context.window_manager.material_browser, self.action, self.uid, self.token)
            self._task = task
        except (OSError, ValueError, RuntimeError) as error:
            return self.failure(context, error)
        if not self._interactive:
            task.run()
            return self.complete(context)
        self._thread = threading.Thread(target=task.run, daemon=True)
        wm = context.window_manager
        self._timer = wm.event_timer_add(.1, window=context.window)
        wm.progress_begin(0, 100)
        wm.modal_handler_add(self)
        _busy = task
        self._thread.start()
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        global _busy
        if self._timer:
            self._task.client.stop.set()
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
            context.window_manager.progress_end()
            context.workspace.status_text_set(None)
            _busy = None

    def modal(self, context, event):
        client = self._task.client
        if event.type == 'ESC' or not bpy.app.online_access:
            client.stop.set()
        if event.type == 'TIMER':
            if not self._thread.is_alive():
                self._thread.join()
                try:
                    return self.complete(context)
                finally:
                    self.cancel(context)
            text = "Contacting library"
            if self.action == 'INSTALL' and client.progress:
                size = self._task.entry['archive']['bytes']
                context.window_manager.progress_update(client.progress/size*100)
                text = f"Downloaded {human_size(client.progress)} of {human_size(size)}"
            if client.stop.is_set():
                text = "Cancelling"
            context.workspace.status_text_set(text+"   ·   Esc to cancel")
        return {'RUNNING_MODAL'}


def age(stamp):
    elapsed = max(0, int(time.time()-stamp/1e9))
    if elapsed < 60:
        return "less than a minute ago"
    for seconds, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if elapsed >= seconds:
            n = elapsed//seconds
            return f"{n} {unit}{'s' if n != 1 else ''} ago"


def installed(item, directory):
    """Report the managed revision at this destination without opening or rehashing payloads."""
    uid = item['id']
    folder = directory/('.material-pack-'+uid)
    if not folder.exists():
        return None
    try:
        folder = material_pack._container(uid, directory)
        return material_pack._state(folder, uid)['active']
    except (OSError, ValueError):
        return None


def changed_host(state, _context):
    state.hosted_status = ""
    state.hosted_page = 1


def draw(layout, context, state, index):
    row = layout.row(align=True)
    row.label(text="Online Libraries", icon='INTERNET')
    row.operator("material.browser_install", text="Install Local Pack", icon='FILE_FOLDER').mode = 'INSTALL'
    row = layout.row(align=True)
    row.prop(state, 'hosted_url', text="", placeholder="https://host/library/")
    sub = row.row(align=True)
    sub.enabled = bool(state.hosted_url and bpy.app.online_access)
    sub.operator('material.hosted_library', text="", icon='FILE_REFRESH').action = 'REFRESH'
    if not bpy.app.online_access:
        layout.label(text="Offline · enable access in Preferences", icon='INFO')
    if state.hosted_status:
        layout.label(text=state.hosted_status, translate=False)
    if not state.hosted_url:
        layout.label(text="Enter a trusted library URL and refresh")
        return
    try:
        data, folder, stamp = cached(state, index)
    except (ValueError, OSError) as exc:
        layout.label(text=str(exc), icon='INFO')
        return
    if not data:
        return
    layout.label(text=f"Listing cached {age(stamp)}", icon='TIME')
    layout.prop(state, 'hosted_query', text="", icon='VIEWZOOM', placeholder="Search hosted packs")
    layout.prop(state, 'hosted_size', text="Resolution (0 for all)")
    results = list(remote.search(data, state.hosted_query, state.hosted_size))
    if not results:
        layout.label(text="No matching packs")
        return
    pages = (len(results)+3)//4
    first = (min(pages, state.hosted_page)-1)*4
    if pages > 1:
        layout.prop(state, 'hosted_page', text=f"Page (1–{pages})")
    for item in results[first:first+4]:
        box = layout.box().column(align=True)
        revision = installed(item, io.location(state))
        row = box.row(align=True)
        row.label(text=item['title'], translate=False)
        if revision:
            row.label(text=f"Installed v{revision['version']}", icon='CHECKMARK')
        else:
            row.label(text="Online only", icon='INTERNET')
        link = item['preview']
        try:
            icon = load_icon(folder/(link['sha256']+'.png'), link)
        except (OSError, RuntimeError):
            icon = 0
        if icon:
            box.template_icon(icon_value=icon, scale=3.)
        box.label(text=f"{item['resolution']} px · v{item['version']} · {human_size(item['archive']['bytes'])}")
        row = box.row(align=True)
        row.enabled = bpy.app.online_access
        op = row.operator('material.hosted_library', text="Preview", icon='IMAGE_DATA')
        op.uid, op.token, op.action = item['id'], item['archive']['sha256'], 'PREVIEW'
        if not revision or revision['version'] < item['version']:
            caption = "Update" if revision else "Install"
            op = row.operator('material.hosted_library', text=caption, icon='IMPORT')
            op.uid, op.token, op.action = item['id'], item['archive']['sha256'], 'INSTALL'
