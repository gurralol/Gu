# SPDX-License-Identifier: GPL-2.0-or-later
"""The personal library: save layers and masks for reuse, update them and remove them.

It has the same files as an installed pack, so it can be copied to another computer and added there.
Replaced and removed items are moved to a folder beside it instead of being deleted.
"""
from pathlib import Path
import os
import re
import uuid

import bpy
from bpy.app.translations import pgettext_rpt as rpt_
from bpy.props import BoolProperty, EnumProperty, StringProperty

from . import material_pack as packs, paint_packs, paint_smart

FOLDER = 'own'
NAME = "My Library"
CATALOGS = {'smart': NAME + "/Smart Materials", 'mask': NAME + "/Masks", 'brush': NAME + "/My Brushes"}


# Files

def is_own(root):
    return root.name == FOLDER


def own(context):
    """The registered personal library, as (library, folder, pack ID)."""
    return next((entry for entry in paint_packs.libraries(context) if is_own(entry[1])), None)


def ensure(context):
    if found := own(context):
        found[0].enabled = True
        return found[1]
    # Use the folder again after its library was taken out of the preferences.
    old = sorted(paint_packs.location().glob('.material-pack-my-library-*/' + FOLDER))
    root = old[0] if old else \
        paint_packs.location() / ('.material-pack-my-library-' + uuid.uuid4().hex[:8]) / FOLDER
    (root / 'assets').mkdir(parents=True, exist_ok=True)
    context.preferences.filepaths.asset_libraries.new(name=NAME, directory=str(root))
    context.preferences.is_dirty = True
    return root


def items(root):
    result = {}
    for folder in sorted((root / 'assets').iterdir()):
        try:
            item = packs.validate_item(packs._load(folder / 'manifest.json'))
        except (ValueError, OSError, KeyError, TypeError):
            continue
        if item['id'] == folder.name:
            result[item['id']] = item
    return result


def rebuild(root):
    """Write the list of items and the catalogs again after a change."""
    found = items(root)
    catalog = packs._catalog(found.values())
    try:
        version = packs._load(root / 'pack.json')['version'] + 1
    except (OSError, ValueError, KeyError, TypeError):
        version = 1
    index = dict(schema=packs.SCHEMA, id=root.parent.name.removeprefix('.material-pack-'), version=version,
                 catalog_sha256=packs.hashlib.sha256(catalog).hexdigest(),
                 items=[packs._record(root, item) for item in found.values()])
    for name, data in ((packs.CATALOG, catalog), ('pack.json', packs.json.dumps(index, indent=1).encode())):
        # Beside the library, because only known files may be inside it.
        part = root.parent / (name + '.part')
        part.write_bytes(data)
        os.replace(part, root / name)
    paint_packs._known.pop(root, None)


def put_away(root, uid):
    """Keep a replaced or removed item outside the library."""
    parent = root.parent / 'previous'
    parent.mkdir(exist_ok=True)
    number = 1
    while (target := parent / f"{uid}-{number}").exists():
        number += 1
    (root / 'assets' / uid).rename(target)
    return target


def store(context, block, kind, title, *, uid="", detail=None, **settings):
    """Save a data-block as a new item, or as the next version of an existing one."""
    root = ensure(context)
    known = items(root)
    old = known.get(uid)
    if not old:
        stem = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:60] or kind
        uid, number = stem, 2
        while not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,95}', uid) or (root / 'assets' / uid).exists():
            uid, number = f"{stem}-{number}", number+1
    # The asset is found by its name, which another data-block of this project may have.
    other = bpy.data.materials.get(title)
    original = block.name
    if other and other != block:
        other.name = "Gu " + uuid.uuid4().hex
    else:
        other = None
    moved = None
    try:
        block.name = title
        if old:
            moved = put_away(root, uid)
        packs.write_asset(root, uid, kind, block, CATALOGS[kind], version=old['version']+1 if old else 1,
                          detail=detail, **settings)
    except Exception:
        if moved:
            moved.rename(root / 'assets' / uid)
        raise
    finally:
        block.name = original
        if other:
            other.name = title
    rebuild(root)
    refresh(context)
    return root.parent.name.removeprefix('.material-pack-') + '/' + uid


def refresh(context):
    """Show changes in asset shelves that are already loaded."""
    from . import paint_shelf
    paint_shelf.forget_pictures()
    for window in context.window_manager.windows:
        with context.temp_override(window=window):
            if bpy.ops.asset.library_refresh.poll():
                bpy.ops.asset.library_refresh()
                break
    paint_packs.redraw(context)


# Pictures

def encode(pixels, size):
    """PNG data of RGB bytes, ordered from the bottom row to the top."""
    import struct
    import zlib
    import numpy as np
    rows = np.zeros((size, size*3+1), np.uint8)
    rows[:, 1:] = pixels[::-1].reshape(size, size*3)

    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(rows.tobytes(), 6)) + chunk(b'IEND', b''))


def set_preview(block, pixels, size, small=256):
    """The same picture in the asset file, for asset shelves and browsers."""
    import numpy as np
    step = size//small
    values = pixels.reshape(small, step, small, step, 3).mean(axis=(1, 3), dtype=np.float32)/255
    rgba = np.ones((small, small, 4), np.float32)
    rgba[..., :3] = values
    preview = block.preview_ensure()
    preview.image_size = small, small
    preview.image_pixels_float.foreach_set(rgba.ravel())


def swatch(rows, size=1024):
    """Stripes with the colors of the layers, where no picture of the model can be made."""
    import numpy as np
    colors = [row['value'][:3] for row in rows if row['kind'] == 'CHANNEL' and row['role'] == 'color' and
              'locked' not in row['flags']] or [(.5, .5, .5)]
    values = np.clip(np.array(colors)[np.arange(size)*len(colors)//size], 0, 1)
    values = np.where(values < .0031308, values*12.92, 1.055*values**(1/2.4) - .055)
    return np.repeat((values*255).astype(np.uint8)[:, None], size, axis=1)


def photograph(context, size=1024):
    """The painted model as the viewport shows it, framed in a square."""
    from math import tan
    import gpu
    import numpy as np
    from mathutils import Matrix, Vector
    from . import paint_view
    space = paint_view.viewport(context)
    if bpy.app.background or not space:
        return None
    obj = context.object
    region = next((region for window in context.window_manager.windows for area in window.screen.areas
                   if area.spaces.active == space for region in area.regions if region.type == 'WINDOW'), None)
    if not region:
        return None
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    center = sum(corners, Vector())/8
    radius = max((corner-center).length for corner in corners) or 1
    fov = .6
    distance = radius/tan(fov/2)*1.02
    view = Matrix.Translation((0, 0, -distance)) @ space.region_3d.view_matrix.to_3x3().to_4x4() @ \
        Matrix.Translation(-center)
    near, far, f = distance*.05, distance+radius*50, 1/tan(fov/2)
    projection = Matrix(((f, 0, 0, 0), (0, f, 0, 0),
                         (0, 0, (far+near)/(near-far), 2*far*near/(near-far)), (0, 0, -1, 0)))
    offscreen = gpu.types.GPUOffScreen(size, size)
    overlays, hidden = space.overlay.show_overlays, []
    try:
        space.overlay.show_overlays = False
        for other in context.visible_objects:
            if other != obj and other.type != 'LIGHT' and not other.hide_get():
                other.hide_set(True)
                hidden.append(other)
        context.view_layer.update()
        offscreen.draw_view3d(context.scene, context.view_layer, space, region, view, projection,
                              do_color_management=True)
        buffer = offscreen.texture_color.read()
        buffer.dimensions = size*size*4
        values = np.array(buffer)
    finally:
        space.overlay.show_overlays = overlays
        for other in hidden:
            other.hide_set(False)
        offscreen.free()
    if values.dtype != np.uint8:
        values = (np.clip(values, 0, 1)*255).astype(np.uint8)
    return values.reshape(size, size, 4)[..., :3]


def brush_picture(brush, size=1024, small=256):
    """What the brush shows in its own shelf, or else its tip."""
    import numpy as np
    for block in (brush, brush.texture or brush.mask_texture):
        preview = block.preview if block else None
        if block == brush and preview and min(preview.image_size) >= 64:
            width, height = preview.image_size
            values = np.empty(width*height*4, np.float32)
            preview.image_pixels_float.foreach_get(values)
        elif block != brush and getattr(block, 'image', None) and min(block.image.size) > 0:
            width, height = block.image.size
            values = paint_smart.pixels_of(block.image)
        else:
            continue
        values = values.reshape(height, width, 4)
        values = values[np.arange(small)*height//small][:, np.arange(small)*width//small]
        if values[..., 3].max() > 0:
            values = values[..., :3]*values[..., 3:] + .12*(1-values[..., 3:])
            break
    else:
        # A round tip with the hardness of the brush.
        axis = (np.arange(small)+.5)/small*2-1
        distance = np.hypot(*np.meshgrid(axis, axis))/.8
        hard = min(brush.hardness, .97)
        tip = np.clip((1-distance)/(1-hard), 0, 1)
        values = np.repeat((.12 + .75*tip*tip*(3-2*tip))[..., None], 3, axis=2)
    values = (np.clip(values, 0, 1)*255).astype(np.uint8)
    return values.repeat(size//small, axis=0).repeat(size//small, axis=1)


# Operators

def source_item(context, mat, uid):
    """Personal library item that this group came from."""
    found, used = own(context), paint_smart.instance(mat, uid)
    if found and used:
        pack, _, name = used['key'].partition('/')
        if pack == found[2]:
            return name, items(found[1]).get(name)
    return "", None


def draw_name(layout, operator):
    """The name can be typed right away, which needs a row without the automatic split."""
    row = layout.split(factor=.4)
    label = row.row()
    label.alignment = 'RIGHT'
    label.label(text="Name")
    field = row.row()
    field.use_property_split = False
    field.activate_init = True
    field.prop(operator, "title", text="")


class MATERIAL_OT_library_save(bpy.types.Operator):
    """Save this for reuse on other models. It appears in My Library under Browse Materials"""
    bl_idname = "material.library_save"
    bl_label = "Save to My Library"

    kind: EnumProperty(items=[('smart', "Smart Material", ""), ('mask', "Mask", "")],
                       options={'HIDDEN', 'SKIP_SAVE'})
    title: StringProperty(name="Name", maxlen=60, options={'SKIP_SAVE'})
    mode: EnumProperty(name="Save As", items=[('NEW', "New", "Add another item to the library"),
                                              ('UPDATE', "Replace", "Save over the item that this came from. "
                                               "Models that use it can be updated")], options={'SKIP_SAVE'})
    paint: BoolProperty(name="Include Painting",
                        description="Also save what was painted by hand. It follows the UV map, so it only fits "
                        "models with the same UVs. Otherwise the layer starts empty",
                        options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        from .paint_shelf import painted
        mat = painted(context)
        return bool(mat and paint_smart.selected(mat.native_paint))

    def roots(self, context):
        stack = context.object.active_material.native_paint
        layer = paint_smart.selected(stack)
        return [layer.uid] if self.kind == 'smart' else paint_smart.mask_roots(stack, layer)

    def invoke(self, context, _event):
        mat = context.object.active_material
        layer = paint_smart.selected(mat.native_paint)
        name, item = source_item(context, mat, layer.uid) if self.kind == 'smart' else ("", None)
        self.title = item['title'] if item else layer.name if self.kind == 'smart' else \
            rpt_("{:s} Mask").format(layer.name)
        self.mode = 'UPDATE' if item else 'NEW'
        rows = paint_smart.read(mat.native_paint, self.roots(context), paint=False)
        self.by_hand = paint_smart.painted(mat.native_paint, rows)
        self.replaces = name if item else ""
        return context.window_manager.invoke_props_dialog(self, width=320, confirm_text="Save")

    def draw(self, _context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        draw_name(layout, self)
        if self.replaces:
            layout.row().prop(self, "mode", expand=True)
        if self.by_hand:
            layout.prop(self, "paint")

    def execute(self, context):
        mat = context.object.active_material
        stack = mat.native_paint
        title = self.title.strip()
        if not title:
            self.report({'WARNING'}, "Enter a name")
            return {'CANCELLED'}
        block = None
        try:
            roots = self.roots(context)
            if not roots:
                raise ValueError("This layer has no masks to save")
            rows = paint_smart.read(stack, roots, paint=self.paint)
            paint_smart.check_inside(stack, rows)
            if self.kind == 'smart':
                rows[0]['name'] = title
                # The library item is always fully visible at first.
                rows[0]['flags'] = [flag for flag in rows[0]['flags'] if flag not in {'hidden', 'locked', 'clip'}]
            uid = ""
            if self.kind == 'smart' and self.mode == 'UPDATE':
                uid, item = source_item(context, mat, roots[0])
                if not item:
                    raise ValueError("This did not come from My Library. Save it as new")
                rows = self.original_uids(mat, roots[0], rows)
            else:
                # Identifiers must stay apart from those of the layers it was made from.
                names = {row['uid']: uuid.uuid4().hex for row in rows}
                rows = [dict(row, uid=names[row['uid']], parent=names.get(row['parent'], ""),
                             source=names.get(row['source'], "")) for row in rows]
            block = paint_smart.pack(rows, context.object, self.kind, title)
            picture = photograph(context)
            if picture is None:
                picture = swatch(rows)
            set_preview(block, picture, len(picture))
            maps = sorted({row['role'] for row in rows if row.get('map')})
            key = store(context, block, self.kind, title, uid=uid, detail=encode(picture, len(picture)),
                        features=[paint_smart.FEATURE], required_maps=maps)
            if self.kind == 'smart':
                version = items(own(context)[1])[key.partition('/')[2]]['version']
                before = {row['uid']: row for row in paint_smart.read(stack, roots, paint=False)}
                paint_smart.remember(mat, roots[0], key, version,
                                     {new['uid']: old for new, old in zip(rows, before)})
        except (RuntimeError, ValueError, OSError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        finally:
            if block:
                images = [value for value in block.values() if isinstance(value, bpy.types.Image)]
                bpy.data.materials.remove(block)
                for image in images:
                    if not image.users:
                        bpy.data.images.remove(image)
        from .paint_shelf import used
        used(key)
        self.report({'INFO'}, rpt_("{:s} is in My Library").format(title))
        return {'FINISHED'}

    @staticmethod
    def original_uids(mat, root, rows):
        """Keep the identifiers of the library, so that other models can be updated."""
        known = paint_smart.instance(mat, root)['uids']
        names = {row['uid']: known.get(row['uid']) or uuid.uuid4().hex for row in rows}
        return [dict(row, uid=names[row['uid']], parent=names.get(row['parent'], ""),
                     source=names.get(row['source'], "")) for row in rows]


class MATERIAL_OT_library_save_brush(bpy.types.Operator):
    """Save the current brush with its settings, texture and stamp. It appears in the My Brushes tab of the brush shelf"""
    bl_idname = "material.library_save_brush"
    bl_label = "Save Brush to My Library"

    title: StringProperty(name="Name", maxlen=60, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return bool(context.tool_settings.image_paint and context.tool_settings.image_paint.brush)

    def invoke(self, context, _event):
        self.title = context.tool_settings.image_paint.brush.name[:60]
        return context.window_manager.invoke_props_dialog(self, width=320, confirm_text="Save")

    def draw(self, _context):
        draw_name(self.layout, self)

    def execute(self, context):
        title = self.title.strip()
        if not title:
            self.report({'WARNING'}, "Enter a name")
            return {'CANCELLED'}
        source = context.tool_settings.image_paint.brush
        made = []

        def local(block):
            copy = paint_smart.duplicate(block) if isinstance(block, bpy.types.Image) else block.copy()
            made.append(copy)
            if copy.asset_data:
                copy.asset_clear()
            if isinstance(copy, bpy.types.Image):
                # The picture is packed, and where it came from means nothing elsewhere.
                copy.filepath_raw = ""
                for file in copy.packed_files:
                    file.filepath = ""
            return copy
        try:
            picture = brush_picture(source)
            brush = local(source)
            for key in list(brush.keys()):
                if key.startswith("paint_stamp_"):
                    del brush[key]
            for name in ('texture', 'mask_texture'):
                if texture := getattr(brush, name):
                    texture = local(texture)
                    setattr(brush, name, texture)
                    if getattr(texture, 'image', None):
                        texture.image = local(texture.image)
            set_preview(brush, picture, len(picture))
            key = store(context, brush, 'brush', title, detail=encode(picture, len(picture)))
        except (RuntimeError, ValueError, OSError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        finally:
            bpy.data.batch_remove(made)
        from .paint_shelf import used
        used(key)
        for shelf in ("VIEW3D_AST_brush_texture_paint", "IMAGE_AST_brush_paint"):
            context.preferences.asset_shelf_tab_add(shelf, CATALOGS['brush'])
        self.report({'INFO'}, rpt_("{:s} is in the My Brushes tab").format(title))
        return {'FINISHED'}


class MATERIAL_OT_library_share(bpy.types.Operator):
    """Save My Library as one ZIP file. Use Add Materials on another computer to get everything in it"""
    bl_idname = "material.library_share"
    bl_label = "Share My Library"

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.zip", options={'HIDDEN'})
    check_existing: BoolProperty(default=True, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        found = own(context)
        return bool(found and paint_packs.status(found[1])[0])

    def invoke(self, context, _event):
        self.filepath = str(Path.home() / "My Gu Library.zip")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def check(self, _context):
        path = bpy.path.ensure_ext(self.filepath, ".zip")
        changed, self.filepath = path != self.filepath, path
        return changed

    def execute(self, context):
        import zipfile
        root = own(context)[1]
        path = Path(bpy.path.ensure_ext(bpy.path.abspath(self.filepath), ".zip"))
        part = path.with_name(path.name + '.part')
        try:
            packs.validate_pack(root)
            # The files are compressed already.
            with zipfile.ZipFile(part, 'w', zipfile.ZIP_STORED) as archive:
                for file in sorted(root.rglob('*')):
                    if file.is_file():
                        archive.write(file, file.relative_to(root).as_posix())
            part.replace(path)
        except (ValueError, OSError) as error:
            part.unlink(missing_ok=True)
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, rpt_("Saved {:s}").format(str(path)))
        return {'FINISHED'}


class MATERIAL_OT_library_discard(bpy.types.Operator):
    """Remove this from My Library. Models that use it stay as they are"""
    bl_idname = "material.library_discard"
    bl_label = "Remove from My Library"

    key: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Remove from My Library?", confirm_text="Remove",
            message="Models that use it stay as they are")

    def execute(self, context):
        found = own(context)
        pack, _, uid = self.key.partition('/')
        if not found or pack != found[2] or uid not in items(found[1]):
            return {'CANCELLED'}
        try:
            put_away(found[1], uid)
            rebuild(found[1])
        except OSError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        refresh(context)
        return {'FINISHED'}


class MATERIAL_OT_library_renew(bpy.types.Operator):
    bl_idname = "material.library_renew"
    bl_label = "Update from Library"
    bl_options = {'UNDO'}

    reset: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        if properties.reset:
            return "Undo all changes to these layers and use them as they are in the library. Painting stays"
        return "Use the newer version from the library. Your own changes and painting stay"

    def execute(self, context):
        from . import paint_shelf
        mat = context.object.active_material
        uid = used_group(mat)
        if not uid:
            return {'CANCELLED'}
        try:
            _, root, item = paint_shelf.find(context, paint_smart.instance(mat, uid)['key'])
            with paint_shelf.loaded(root, item) as source:
                paint_smart.renew(context, mat, uid, source, item['version'], reset=self.reset)
        except (RuntimeError, ValueError, OSError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        paint_packs.redraw(context)
        return {'FINISHED'}


def used_group(mat):
    """The library material that the selected layer belongs to."""
    stack = mat.native_paint
    known = paint_smart.instances(mat)
    entry = paint_smart.selected(stack)
    while entry and entry.uid not in known:
        entry = stack.entries.get(entry.parent_uid)
    return entry.uid if entry else ""


def draw_used(layout, context):
    """Reset and update, for a selected group that came from the library."""
    from . import paint_shelf
    mat = context.object.active_material
    uid = used_group(mat)
    if not uid or uid != getattr(paint_smart.selected(mat.native_paint), 'uid', ""):
        return
    used = paint_smart.instance(mat, uid)
    version = paint_shelf.version(context, used['key'])
    if not version:
        return
    row = layout.row(align=True)
    if version > used['version']:
        row.operator("material.library_renew", text="Update from Library", icon='FILE_REFRESH')
    row.operator("material.library_renew", text="Reset to Library", icon='LOOP_BACK').reset = True


classes = (MATERIAL_OT_library_save, MATERIAL_OT_library_save_brush, MATERIAL_OT_library_share,
           MATERIAL_OT_library_discard, MATERIAL_OT_library_renew)
