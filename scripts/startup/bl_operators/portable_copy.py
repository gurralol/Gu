# SPDX-License-Identifier: GPL-2.0-or-later
"""Save a copy of the project that contains its images, fonts, sounds and linked files.

A second Blender without a window packs the copy, so the open project does not change.
"""
import json
import os
import subprocess
import uuid
from pathlib import Path

import bpy
from bpy.app.translations import pgettext_rpt as rpt_
from bpy.props import BoolProperty, StringProperty
from bpy.types import Operator

MARK = "PORTABLE "


def outside():
    """Files that the open project still needs from this computer."""
    essentials = Path(bpy.utils.system_resource('DATAFILES'))/'assets'
    found = {}
    for path in bpy.utils.blend_paths(absolute=True, packed=False, local=False):
        if path and not path.startswith('<') and not Path(path).is_relative_to(essentials):
            found[os.path.normpath(path)] = None
    return list(found)


def pack():
    """Runs in the second Blender, with the copy open."""
    for operator in (bpy.ops.file.pack_libraries, bpy.ops.file.pack_all):
        try:
            operator()
        except RuntimeError as error:
            # Whatever could not be packed is in the list below.
            print(error)
    left = outside()
    bpy.context.preferences.filepaths.save_version = 0
    if bpy.ops.wm.save_mainfile(compress=True) != {'FINISHED'}:
        raise RuntimeError("Could not save the copy")
    print(MARK + json.dumps(left))


def save(path):
    """Write the copy. Returns the files that could not be included."""
    path = Path(path)
    # In the same folder, so that relative paths stay correct.
    part = str(path.with_name(f".gu-copy-{uuid.uuid4().hex}.blend"))
    try:
        if bpy.ops.wm.save_as_mainfile('EXEC_DEFAULT', False, filepath=part, copy=True,
                                       relative_remap=True) != {'FINISHED'}:
            raise ValueError(rpt_("Could not save the copy"))
        script = f"import sys; sys.path.insert(0, {os.path.dirname(os.path.dirname(__file__))!r}); " \
            "from bl_operators import portable_copy; portable_copy.pack()"
        result = subprocess.run(
            [bpy.app.binary_path, '--background', '--factory-startup', '--offline-mode', '--disable-autoexec',
             part, '--python-exit-code', '1', '--python-expr', script],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding='utf-8', errors='replace')
        answer = next((line for line in result.stdout.splitlines() if line.startswith(MARK)), None)
        if result.returncode or answer is None:
            print(result.stdout, result.stderr)
            raise ValueError(rpt_("Could not pack the copy"))
        os.replace(part, path)
    finally:
        Path(part).unlink(missing_ok=True)
    return json.loads(answer.removeprefix(MARK))


class WM_OT_save_portable_copy(Operator):
    """Save a copy that opens the same on another computer with Gu. """ \
        """Images, fonts, sounds and linked files go inside it. Your project stays as it is"""
    bl_idname = "wm.save_portable_copy"
    bl_label = "Save Copy for Another Computer"

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.blend", options={'HIDDEN'})
    check_existing: BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, _event):
        current = Path(bpy.data.filepath or Path.home()/"Untitled.blend")
        self.filepath = str(current.with_name(current.stem + " portable.blend"))
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def check(self, _context):
        path = bpy.path.ensure_ext(self.filepath, ".blend")
        changed, self.filepath = path != self.filepath, path
        return changed

    def execute(self, context):
        path = bpy.path.ensure_ext(bpy.path.abspath(self.filepath), ".blend")
        if bpy.data.filepath and os.path.realpath(path) == os.path.realpath(bpy.data.filepath):
            self.report({'WARNING'}, "Choose another name. This is the project that is open")
            return {'CANCELLED'}
        unsaved = [image.name for image in bpy.data.images
                   if image.is_dirty and image.source in {'FILE', 'TILED', 'SEQUENCE'} and not image.packed_files]
        if unsaved:
            self.report({'WARNING'}, rpt_("Save this image first: {:s}").format(unsaved[0]))
            return {'CANCELLED'}
        window = context.window
        if window:
            window.cursor_set('WAIT')
        try:
            left = save(path)
        except (RuntimeError, ValueError, OSError) as error:
            self.report({'ERROR'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        finally:
            if window:
                window.cursor_set('DEFAULT')
        size = os.path.getsize(path)/2**20
        if not left:
            self.report({'INFO'}, rpt_("Saved {:s} with everything inside, {:.0f} MB").format(
                os.path.basename(path), max(size, 1)))
            return {'FINISHED'}
        for name in left:
            print("Not in the copy:", name)
        popup = window and not bpy.app.background
        # The list explains it, a warning would open on top of that.
        self.report({'INFO' if popup else 'WARNING'}, rpt_("Saved. Files not included: {:d}").format(len(left)))
        if popup:
            def draw(menu, _context):
                menu.layout.label(text="Copy these files yourself, or look for them if they are missing:")
                for name in left[:15]:
                    menu.layout.label(text=name, icon='FILE' if os.path.exists(name) else 'ERROR', translate=False)
                if len(left) > 15:
                    menu.layout.label(text=rpt_("and {:d} more").format(len(left)-15), translate=False)
            context.window_manager.popup_menu(draw, title="Not in the Copy", icon='INFO')
        return {'FINISHED'}


classes = (WM_OT_save_portable_copy,)
