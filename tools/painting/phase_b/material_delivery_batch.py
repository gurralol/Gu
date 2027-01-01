# SPDX-License-Identifier: GPL-2.0-or-later
"""Plan a complete texture delivery, then write, decode and promote one private directory."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import bpy
import numpy as np
from bpy.props import EnumProperty, IntProperty, StringProperty

from . import material_sets

SCOPES = [('ACTIVE', "Active Set", "Export this set even when unchecked"),
          ('OBJECT', "Checked Sets on Object", "Use the checkboxes in Texture Sets"),
          ('SELECTED', "Checked Sets on Selection", "Use checked sets across selected meshes")]
ERRORS = (OSError, ValueError, RuntimeError, MemoryError, ReferenceError)


@dataclass
class Plan:
    destination: Path
    files: list
    errors: list
    size: int = 0


def resolution(stack):
    native = stack.id_data.native_paint
    return native.resolution if native.version else stack.resolution


def override_ids(stack):
    ids = {}
    if stack.template.source != 'BAKE':
        for item in stack.delivery.overrides:
            if not item.enabled:
                continue
            if item.role in ids:
                raise ValueError(f"Remove duplicate {item.role} overrides")
            image = item.image
            if not image or image.is_missing:
                raise ValueError(f"Restore the {item.role} override")
            if item.role not in {'color', 'emission'} and not image.colorspace_settings.is_data:
                raise ValueError(f"{image.name}: choose Non-Color for {item.role}")
            ids[item.role] = image.session_uid
    return tuple(ids.get(role, 0) for role, *_ in material_sets.ROLES)


def native_map(stack, tile, item, *, bake=None):
    from uuid import uuid4
    from .material_graph import pixels
    template = stack.template
    if len(item.routes) != 4:
        raise ValueError(f"{item.name}: restore all four channel routes")
    routes, constants, invert = [], [], []
    for i, route in enumerate(item.routes):
        opaque = i == 3 and item.alpha == 'OPAQUE'
        key = route.custom if route.source == 'user' else route.source
        routes.append('constant' if opaque else key)
        constants.append(1. if opaque else route.value)
        invert.append(False if opaque else route.invert)
    name = ".delivery-" + uuid4().hex
    result = bpy.ops.paint.native_pack_map(
        material_uid=stack.id_data.session_uid, bake_uid=bake.session_uid if bake else 0, tile=tile, output=name,
        material_channels=template.source == 'MATERIAL', overrides=override_ids(stack),
        red=routes[0], green=routes[1], blue=routes[2], alpha=routes[3],
        constants=constants, invert=invert, padding=template.padding,
        normal_strength=stack.normal_strength, directx=template.convention == 'DIRECTX',
        premul=item.alpha == 'PREMUL', srgb=item.encoding == 'SRGB')
    if result != {'FINISHED'}:
        raise ValueError(f"{item.name}: cannot prepare native map")
    image = bpy.data.images[name]
    try:
        return pixels(image)
    finally:
        bpy.data.images.remove(image)


def native_tiles(stack):
    numbers = {tile.number for entry in stack.entries if entry.image and entry.image.source == 'TILED'
               for tile in entry.image.tiles}
    return sorted(numbers or {1001})


def check_native(stack):
    if stack.template.source == 'BAKE':
        from .material_delivery_sources import preflight
        preflight(stack)
        return
    if stack.template.source == 'MATERIAL':
        from .paint_stack import principled
        if not principled(stack.id_data):
            raise ValueError("Connect a Principled surface for Material Channels")
    override_ids(stack)
    channels = {entry.role for entry in stack.id_data.native_paint.entries if entry.kind == 'CHANNEL'}
    for item in stack.template.maps:
        if not item.enabled:
            continue
        for route in item.routes:
            if route.source == 'user' and route.custom.partition('.')[0] not in channels:
                raise ValueError(f"{item.name}: select an existing custom channel")


def check_stack(stack, owner):
    from . import material_stack_v2 as v2, material_delivery_sources
    from .material_channels import descriptors
    if not stack.source_object or stack.source_object != owner:
        raise ValueError("Restore the original mesh binding")
    error = next(v2.issues(stack), '')
    if error:
        raise ValueError(error)
    for entry in stack.maps:
        if entry.stale or not entry.image or entry.image.is_missing:
            raise ValueError(f"Rebake missing or stale map {entry.name}")
    for item in stack.delivery.overrides:
        if stack.template.source != 'BAKE' and item.enabled and (not item.image or item.image.is_missing):
            raise ValueError(f"Select an image for the {item.role} override")
    extra = descriptors(stack)
    for item in stack.template.maps:
        if not item.enabled:
            continue
        for route in item.routes:
            if route.source == 'user' and route.custom.partition('.')[0] not in extra:
                raise ValueError(f"{item.name}: select an existing custom channel")
    material_delivery_sources.preflight(stack)


def plan(context, directory, scope='ACTIVE', version=0, *, refresh=False):
    """Use only the cached map status during UI draw. Recheck geometry before running."""
    from .material_delivery import filename
    from .paint_stack import tile_numbers
    from .paint_maps import validate_maps
    parent = Path(bpy.path.abspath(str(directory)))
    number = version or 1
    while not version and (parent / f"Textures-v{number:03d}").exists():
        number += 1
    result = Plan(parent / f"Textures-v{number:03d}", [], [])
    if not directory or not parent.is_dir():
        result.errors.append("Choose an existing output directory")
    if result.destination.exists() or result.destination.is_symlink():
        result.errors.append(f"{result.destination.name} already exists. Choose another version")
    known = set()
    for owner, index, stack in material_sets.sets(context, scope, checked=scope != 'ACTIVE', include_empty=True):
        native = stack.id_data.native_paint
        if not native.version and stack.version != 2:
            continue
        name = stack.id_data.name
        try:
            if not native.version and refresh and stack.maps and stack.source_object == owner:
                with material_sets.activate(context, owner, index):
                    validate_maps(context)
            if native.version:
                check_native(stack)
            else:
                check_stack(stack, owner)
        except ERRORS as error:
            result.errors.append(f"{name}: {error}")
        if not native.version and not stack.source_object:
            continue
        items = [m for m in stack.template.maps if m.enabled]
        if not items:
            hint = ("Enable a map in Output Template" if stack.template.maps else
                    "Apply a preset or add a map in Output Template")
            result.errors.append(f"{name}: {hint}")
        for tile in (native_tiles(native) if native.version else tile_numbers(stack)):
            for item in items:
                try:
                    path = filename(stack, item, tile, owner=owner)
                except ValueError as error:
                    result.errors.append(f"{name}: {error}")
                    continue
                key = path.casefold()
                if key in known:
                    result.errors.append(f"Duplicate filename: {path}")
                known.add(key)
                depth = {'EXR': 16, 'PNG16': 8, 'PNG8': 4, 'TGA': 4}[item.format]
                result.size += depth*resolution(stack)**2
                result.files.append((owner, index, stack, tile, item, path))
    if not result.files and not result.errors:
        result.errors.append("Check at least one set in Texture Sets")
    result.errors = list(dict.fromkeys(result.errors))
    return result


def verify(path, item, expected):
    """Read the actual file through Blender's independent decoder as packed linear data."""
    from .material_graph import pixels
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        image.colorspace_settings.name = 'Non-Color'
        image.alpha_mode = 'CHANNEL_PACKED'
        decoded = pixels(image)
        if decoded.shape != expected.shape:
            raise ValueError(f"{path.name}: wrong output dimensions")
        tolerance = {'EXR': 1e-6, 'PNG16': .51/65535, 'PNG8': .51/255, 'TGA': .51/255}[item.format]
        for offset in range(0, len(decoded), 128):
            reference = expected[offset:offset+128]
            if item.format != 'EXR':
                reference = np.clip(reference, 0, 1)
            if not np.allclose(decoded[offset:offset+128], reference, rtol=1e-6, atol=tolerance):
                raise ValueError(f"{path.name}: readback differs from exported pixels")
    finally:
        bpy.data.images.remove(image)
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def stage(context, jobs):
    """Yield only between verified files, after releasing any temporary object overrides."""
    from . import material_delivery as delivery
    from .material_output import validate_output
    if jobs.errors:
        raise ValueError(jobs.errors[0])
    destination = jobs.destination
    folder = Path(tempfile.mkdtemp(prefix='.textures-', dir=destination.parent))
    warnings, outputs = [], []
    try:
        last = None
        fields = None
        for owner, index, stack, tile, item, name in jobs.files:
            key = stack.id_data.session_uid, tile
            if stack.id_data.native_paint.version:
                if index >= len(owner.material_slots) or owner.material_slots[index].material != stack.id_data:
                    raise ValueError("Material assignments changed. Restart the export")
                fields = last = None
                if stack.template.source == 'BAKE':
                    from .material_delivery_sources import bake
                    rgba = bake(context, stack, tile, owner=owner,
                                pack=lambda image: native_map(stack, tile, item, bake=image))
                else:
                    rgba = native_map(stack, tile, item)
            elif key != last:
                fields = None
                with material_sets.activate(context, owner, index) as active:
                    if active != stack:
                        raise ValueError("Material assignments changed. Restart the export")
                    validate_output(active, context)
                    fields = delivery.inputs(stack, tile)
                last = key
            path = folder / name
            if fields is not None:
                rgba = delivery.routed(stack.template, item, fields)
            warning = delivery.write(path, item, rgba)
            if warning:
                warnings.append(warning)
            digest = verify(path, item, rgba)
            del rgba
            outputs.append(dict(file=name, sha256=digest, object=owner.name, material=stack.id_data.name,
                                tile=tile, size=resolution(stack), map=item.name, format=item.format,
                                encoding=item.encoding, alpha=item.alpha, normal=stack.template.convention,
                                source=stack.template.source))
            yield name
        manifest = dict(schema=1, files=outputs, warnings=warnings)
        (folder/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
        if destination.exists() or destination.is_symlink():
            raise ValueError(f"{destination.name} already exists. Choose another version")
        folder.rename(destination)
        return destination, warnings
    finally:
        if folder.is_dir():
            shutil.rmtree(folder)


def publish(context, directory, scope='ACTIVE', version=0):
    worker = stage(context, plan(context, directory, scope, version, refresh=True))
    while True:
        try:
            next(worker)
        except StopIteration as result:
            return result.value


class MATERIAL_OT_export_template(bpy.types.Operator):
    """Verify and export textures into a new version folder. Esc cancels between files"""
    bl_idname = "material.export_template"
    bl_label = "Export Textures"
    bl_options = {'BLOCKING'}
    directory: StringProperty(name="Directory", subtype='DIR_PATH')
    scope: EnumProperty(name="Texture Sets", items=SCOPES)
    version: IntProperty(name="Version", min=0, description="Zero chooses the next available version")
    page: IntProperty(name="Page", min=1, default=1, options={'SKIP_SAVE'})
    _interactive = False
    _worker = None
    _timer = None

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, 'active_material', None)
        return bool(mat and (mat.paint_stack.version == 2 or mat.native_paint.version))

    def invoke(self, context, _event):
        if not self.directory and bpy.data.filepath:
            self.directory = str(Path(bpy.data.filepath).parent)
        plan(context, self.directory, self.scope, self.version, refresh=True)
        self._interactive = True
        return context.window_manager.invoke_props_dialog(self, width=490, confirm_text="Export")

    def draw(self, context):
        layout = self.layout
        layout.prop(self, 'directory')
        layout.prop(self, 'scope')
        layout.prop(self, 'version')
        jobs = plan(context, self.directory, self.scope, self.version)
        name = jobs.destination.name
        layout.label(text=f"{name} · {len(jobs.files)} files · {jobs.size/1048576:.2f} MiB before compression",
                     icon='FILE_FOLDER')
        for error in jobs.errors[:4]:
            layout.label(text=error, icon='ERROR', translate=False)
        if len(jobs.errors) > 4:
            layout.label(text=f"{len(jobs.errors)-4} more issues")
        if jobs.errors:
            layout.operator('wm.call_panel', text="Output Template", icon='PRESET').name = "MATERIAL_PT_export_template"
        if jobs.files:
            pages = (len(jobs.files)+7)//8
            page = min(pages, self.page)
            if pages > 1:
                layout.prop(self, "page", text=f"File page (1–{pages})")
            col = layout.box().column(align=True)
            for _, _, stack, _, _, name in jobs.files[(page-1)*8:page*8]:
                col.label(text=f"{name}   ·   {resolution(stack)} px", icon='IMAGE_DATA', translate=False)
        layout.label(text="Esc cancels between files. Existing versions are kept.", icon='INFO')

    def finish(self, result):
        path, warnings = result
        for message in warnings:
            self.report({'WARNING'}, message)
        self.report({'INFO'}, f"Exported textures to {path}")
        return {'FINISHED'}

    def execute(self, context):
        try:
            if not self._interactive:
                return self.finish(publish(context, self.directory, self.scope, self.version))
            jobs = plan(context, self.directory, self.scope, self.version, refresh=True)
            if jobs.errors:
                raise ValueError(jobs.errors[0])
            self._worker = stage(context, jobs)
            self._total, self._done = len(jobs.files), 0
            wm = context.window_manager
            self._timer = wm.event_timer_add(.04, window=context.window)
            wm.progress_begin(0, self._total)
            wm.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        except ERRORS as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}

    def cancel(self, context):
        if self._timer:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
            context.window_manager.progress_end()
            context.workspace.status_text_set(None)
        if self._worker:
            self._worker.close()
            self._worker = None

    def modal(self, context, event):
        if event.type == 'ESC':
            self.cancel(context)
            return {'CANCELLED'}
        if event.type == 'TIMER':
            try:
                name = next(self._worker)
                self._done += 1
                context.window_manager.progress_update(self._done)
                context.workspace.status_text_set(f"Exporting {self._done}/{self._total} · {name}   —   Esc to cancel")
            except StopIteration as result:
                self.cancel(context)
                return self.finish(result.value)
            except Exception as error:
                self.cancel(context)
                self.report({'WARNING'}, str(error))
                return {'CANCELLED'}
        return {'RUNNING_MODAL'}
