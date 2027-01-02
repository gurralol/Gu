# SPDX-License-Identifier: GPL-2.0-or-later
"""Export painted textures as files for other programs.

A preset decides which files are written and what goes in their color channels. The pixels are
evaluated, packed and written in C++ (paint.native_pack_map). All files are written next to the
destination first, and only take their place once every one of them is complete.
"""
import os
import re
import shutil
import tempfile
from dataclasses import dataclass

import bpy
from bpy.app.translations import pgettext_rpt as rpt_
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from .presets import AddPresetBase

PRESETS = [
    ('PBR', "Separate Textures", "One file for each channel. Works in most programs"),
    ('GLTF', "glTF, Godot and Web", "Shade, roughness and metallic share one file"),
    ('UNREAL', "Unreal Engine", "Shade, roughness and metallic share one file. DirectX normals"),
    ('UNITY', "Unity URP", "Smoothness is stored in the alpha of metallic"),
    ('HDRP', "Unity HDRP", "Metallic, shade and smoothness share a mask map"),
    ('COLOR', "Color Only", "Only the painted color, for unlit materials"),
    ('HEIGHT', "Height Only", "Only the painted height, for displacement"),
    ('CUSTOM', "Custom", "Choose the files yourself. Starts with the files of the last choice"),
]
# What one color channel of a custom file can hold.
SINGLE = [
    ('roughness', "Roughness", ""),
    ('metallic', "Metallic", ""),
    ('ao', "Shade", "Ambient occlusion"),
    ('height', "Height", ""),
    ('opacity', "Opacity", ""),
    ('!roughness', "Smoothness", "The opposite of roughness"),
    ('specular', "Specular", ""),
    ('transmission', "Transmission", ""),
    ('subsurface', "Subsurface", ""),
    ('coat', "Coat", ""),
    ('sheen', "Sheen", ""),
]
EMPTY = [('white', "White", "Nothing from the paint"), ('black', "Black", "Nothing from the paint")]
CONTENT = [
    ('color', "Color", ""),
    ('normal', "Normal", ""),
    ('emission', "Emission", ""),
    *SINGLE,
    ('PACKED', "Packed", "A different channel in red, green, blue and alpha"),
]
EXTENSIONS = {'PNG8': '.png', 'PNG16': '.png', 'TGA': '.tga', 'EXR': '.exr'}
TOKENS = ('material', 'map', 'object', 'udim')
CORE = {'color', 'roughness', 'metallic', 'height', 'tangent_normal', 'opacity', 'emission', 'ao'}


class MaterialExportFile(bpy.types.PropertyGroup):
    """One file of a custom export."""
    name: StringProperty(name="Name", default="Texture", maxlen=60, description="Used for {map} in the file name")
    content: EnumProperty(name="Content", items=CONTENT, default='color', description="What the file shows")
    red: EnumProperty(name="Red", items=SINGLE+EMPTY, default='ao')
    green: EnumProperty(name="Green", items=SINGLE+EMPTY, default='roughness')
    blue: EnumProperty(name="Blue", items=SINGLE+EMPTY, default='metallic')
    alpha: EnumProperty(name="Alpha", items=[('NONE', "None", "No alpha channel"), *SINGLE], default='NONE')


def preset_changed(self, _context):
    if self.preset == 'CUSTOM':
        if not self.files:
            start_custom(self)
        return
    self.previous = self.preset
    self.directx = self.preset == 'UNREAL'
    self.format = {'PBR': 'PNG16', 'HEIGHT': 'EXR'}.get(self.preset, 'PNG8')


class MaterialExportSettings(bpy.types.PropertyGroup):
    scope: EnumProperty(name="Export", default='MATERIAL', items=[
        ('MATERIAL', "This Material", "Only the material that you are painting"),
        ('OBJECTS', "Selected Objects", "All painted materials of the selected objects"),
        ('FILE', "All Materials", "All painted materials in this file")],
        description="All of them use the settings below")
    previous: StringProperty(default='PBR', options={'HIDDEN'})
    files: CollectionProperty(type=MaterialExportFile)
    versions: BoolProperty(name="New Folder Each Time", default=False,
                           description="Export to v001, v002 and so on inside the folder, and keep the earlier ones")
    preset: EnumProperty(name="For", items=PRESETS, default='PBR', update=preset_changed,
                         description="The program that will use the textures")
    format: EnumProperty(name="Format", default='PNG16', items=[
        ('PNG8', "PNG", "Small files that open everywhere"),
        ('PNG16', "PNG 16-bit", "Smoother gradients, larger files"),
        ('TGA', "TGA", "For older programs and game engines"),
        ('EXR', "EXR", "Full precision, also for values above one")])
    directory: StringProperty(name="Folder", subtype='DIR_PATH', default="//textures", options={'PATH_SUPPORTS_BLEND_RELATIVE'},
                              description="Where the files go. It is created when it does not exist")
    pattern: StringProperty(
        name="File Name", default="{material}_{map}",
        description="{material}, {object}, {map} and {udim} are replaced. The ending is added for you")
    directx: BoolProperty(name="DirectX Normals", default=False,
                          description="Flip the green of the normal map, as Unreal Engine expects")
    fill: BoolProperty(
        name="Fill Unpainted Areas", default=True,
        description="Show the color and values of the material where nothing is painted. "
                    "Otherwise those areas are transparent")
    padding: IntProperty(name="Edge Padding", min=0, max=64, default=16, subtype='PIXEL',
                         description="Continue the paint past the UV islands, which prevents visible seams")
    replace: BoolProperty(name="Replace Existing Files", default=False,
                          description="Overwrite files with the same names")


@dataclass
class File:
    """What the color channels hold: a role, its opposite with ! in front, white or black."""
    name: str
    red: str
    green: str
    blue: str
    alpha: str = ''
    srgb: bool = False


def rgb(name, role, **settings):
    return File(name, role+'.r', role+'.g', role+'.b', **settings)


def gray(name, role):
    return File(name, role, role, role)


def channels(stack):
    """Roles that any visible layer writes, by the order of the layers.

    New paint layers list the usual channels before anything is painted on them.
    """
    entries = {e.uid: e for e in stack.entries}
    filled = {e.parent_uid for e in stack.entries if e.kind in {'TARGET', 'EFFECT'} and not e.hidden}
    effects = {(e.parent_uid, e.role.partition('.')[0]) for e in stack.entries if e.kind == 'EFFECT' and not e.hidden}
    used = {}
    for entry in stack.entries:
        if entry.kind != 'CHANNEL' or entry.locked:
            continue
        layer = owner = entries.get(entry.parent_uid)
        while owner and not owner.hidden:
            owner = entries.get(owner.parent_uid)
        if owner or not layer:
            continue
        if (entry.role not in CORE or layer.fill or entry.uid in filled or (layer.uid, entry.role) in effects):
            used[entry.role] = None
    return used


def shelter(stack):
    """Baked ambient occlusion, used when the channel is not painted."""
    groups = {e.uid for e in stack.entries if e.role == 'GRAPH_MAPS'}
    return next((e.image for e in stack.entries if e.role == 'AO' and e.parent_uid in groups and e.image), None)


def shader(mat):
    return next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if mat.node_tree else None


def title(role):
    from .material_native import BUILTIN
    desc = BUILTIN.get(role)
    return desc.label if desc else role.removeprefix('user_').replace('_', ' ').title()


def start_custom(settings):
    """Begin with the files of the last preset."""
    def source(route, empty):
        return {'': empty, 'bias': 'height', 'white': 'white' if empty != 'NONE' else 'NONE'}.get(route, route)
    for file in files(settings.id_data, settings, settings.previous)[0]:
        item = settings.files.add()
        item.name = file.name
        role = file.red.removesuffix('.r')
        if role != file.red or file.red == file.green == file.blue and not file.alpha:
            role = source(role, 'white')
            if role in {entry[0] for entry in CONTENT}:
                item.content = role
                continue
        known = {entry[0] for entry in SINGLE+EMPTY}
        item.content = 'PACKED'
        for name in ('red', 'green', 'blue', 'alpha'):
            value = source(getattr(file, name), 'NONE' if name == 'alpha' else 'white')
            setattr(item, name, value if value in known or value == 'NONE' else 'white')


def files(mat, settings=None, preset=None):
    """What the preset writes, and the names of used channels that it leaves out."""
    from .material_native import BUILTIN
    stack = mat.native_paint
    settings = settings or mat.paint_export
    used, preset = channels(stack), preset or settings.preset
    node = shader(mat)
    clear = (not settings.fill or 'opacity' in used
             or bool(node and not node.inputs['Alpha'].is_linked and node.inputs['Alpha'].default_value < 1))
    color = rgb("BaseColor", 'color', alpha='alpha' if clear else '', srgb=settings.format != 'EXR')
    extra = [role for role in used if role not in CORE]
    if preset == 'CUSTOM':
        scalar = 'height' if settings.format == 'EXR' else 'bias'
        result, shown = [], set()
        for item in settings.files:
            name = item.name.strip()
            if not name:
                raise ValueError(rpt_("Give every file a name"))
            if item.content == 'color':
                result.append(rgb(name, 'color', alpha=color.alpha, srgb=color.srgb))
            elif item.content == 'PACKED':
                routes = [scalar if route == 'height' else route
                          for route in (item.red, item.green, item.blue, item.alpha.replace('NONE', ''))]
                result.append(File(name, *routes))
                shown |= {item.red, item.green, item.blue, item.alpha}
            elif item.content in {'normal', 'emission'}:
                result.append(rgb(name, item.content,
                                  srgb=item.content == 'emission' and settings.format != 'EXR'))
            else:
                result.append(gray(name, scalar if item.content == 'height' else item.content))
            shown.add(item.content)
        if not result:
            raise ValueError(rpt_("Add a file to export"))
        shown = {role.removeprefix('!') for role in shown}
        if 'color' in shown:
            shown.add('opacity')
        return result, [title(r) for r in used if r.replace('tangent_normal', 'normal') not in shown]
    if preset == 'COLOR':
        return [color], [title(r) for r in used if r not in {'color', 'opacity'}]
    height = gray("Height", 'height' if settings.format == 'EXR' else 'bias')
    if preset == 'HEIGHT':
        return [height], [title(r) for r in used if r != 'height']
    result = [color, rgb("Normal", 'normal')]
    shade = 'ao' in used or shelter(stack) is not None
    if preset in {'GLTF', 'UNREAL'}:
        result.append(File("ORM", 'ao', 'roughness', 'metallic'))
    elif preset == 'UNITY':
        result.append(File("MetallicSmoothness", 'metallic', 'metallic', 'metallic', '!roughness'))
        if shade:
            result.append(gray("Occlusion", 'ao'))
    elif preset == 'HDRP':
        result.append(File("MaskMap", 'metallic', 'ao', 'white', '!roughness'))
    else:
        result += [gray("Roughness", 'roughness'), gray("Metallic", 'metallic')]
        if shade:
            result.append(gray("Occlusion", 'ao'))
    if 'emission' in used:
        result.append(rgb("Emission", 'emission', srgb=settings.format != 'EXR'))
    if 'height' in used and preset in {'PBR', 'UNITY', 'HDRP'}:
        result.append(height)
    left = ["Height"] if 'height' in used and height not in result else []
    if preset != 'PBR':
        return result, left+[title(r) for r in extra]
    for role in extra:
        desc = BUILTIN.get(role)
        name = ''.join(part.title() for part in role.removeprefix('user_').split('_'))
        if desc and desc.components == 3:
            result.append(rgb(name, role, srgb=desc.encoding == 'SCENE_LINEAR' and settings.format != 'EXR'))
        else:
            result.append(gray(name, role))
    return result, left


def painted(context, mat):
    """The materials to export, each with an object that uses it."""
    scope = mat.paint_export.scope
    if scope == 'MATERIAL':
        return [(mat, context.object)]
    result = {}
    for obj in context.selected_objects if scope == 'OBJECTS' else bpy.data.objects:
        for slot in obj.material_slots:
            if slot.material and slot.material.native_paint.version and slot.material.native_paint.entries:
                result.setdefault(slot.material, obj)
    if scope == 'FILE':
        for other in bpy.data.materials:
            if other.users and other.native_paint.version and other.native_paint.entries:
                result.setdefault(other, None)
    return sorted(result.items(), key=lambda pair: pair[0].name)


def next_version(folder):
    """The folder for a new export, one after the highest that exists."""
    found = [int(name[1:]) for name in (os.listdir(folder) if os.path.isdir(folder) else ())
             if re.fullmatch(r'v\d{3,6}', name)]
    return os.path.join(folder, f"v{max(found, default=0)+1:03d}")


def filename(mat, obj, item, tile, tiled, settings, several=False):
    """Expand the pattern. It names a file, never a folder."""
    pattern = settings.pattern.strip()
    if '/' in pattern or '\\' in pattern:
        raise ValueError(rpt_("Choose the folder above. The file name cannot contain slashes"))
    if '{map}' not in pattern:
        raise ValueError(rpt_("Keep {map} in the file name, so that every file gets its own name"))
    if tiled and '{udim}' not in pattern:
        pattern += '.{udim}'
    if several and '{material}' not in pattern:
        pattern = '{material}_' + pattern
    values = dict(zip(TOKENS, (mat.name, item.name, obj.name if obj else mat.name, str(tile))))
    unknown = [word for word in re.findall(r'{([^{}]*)}', pattern) if word not in values]
    rest = re.sub(r'{[^{}]*}', '', pattern)
    if unknown or '{' in rest or '}' in rest:
        raise ValueError(rpt_("Use {material}, {object}, {map} and {udim} in the file name"))
    name = re.sub(r'{([^{}]*)}', lambda match: values[match[1]], pattern)
    name = re.sub(r'[\s/\\:*?"<>|\x00-\x1f]+', '_', name).strip('. ')
    if not name or len(name.encode()) > 200:
        raise ValueError(rpt_("Choose a shorter file name"))
    return name + EXTENSIONS[settings.format]


@dataclass
class Plan:
    folder: str
    jobs: list  # Of (file, tile, name, material).
    left: list
    existing: list
    error: str = ""


def plan(context, mat):
    """Everything the export will do, for the panel and for the operator."""
    from .material_workspace import stack_tiles
    settings = mat.paint_export
    folder = bpy.path.abspath(settings.directory)
    result = Plan(folder, [], [], [])
    try:
        materials = painted(context, mat)
        if not materials:
            raise ValueError(rpt_("Select objects with painted materials"))
        seen = set()
        for other, obj in materials:
            items, left = files(other, settings)
            result.left += [name for name in left if name not in result.left]
            tiles = stack_tiles(other.native_paint)
            for tile in tiles:
                for item in items:
                    name = filename(other, obj, item, tile, tiles != [1001], settings, len(materials) > 1)
                    if name.casefold() in seen:
                        raise ValueError(rpt_("Two files would be called {:s}").format(name))
                    seen.add(name.casefold())
                    result.jobs.append((item, tile, name, other))
        if not settings.directory:
            raise ValueError(rpt_("Choose a folder"))
        if settings.directory.startswith('//') and not bpy.data.filepath:
            raise ValueError(rpt_("Save the file first, or choose a folder"))
        if not os.path.isabs(folder):
            raise ValueError(rpt_("Choose a folder"))
        if os.path.exists(folder) and not os.path.isdir(folder):
            raise ValueError(rpt_("The folder is the name of a file"))
        if settings.versions:
            result.folder = folder = next_version(folder)
        found = {name.casefold() for name in os.listdir(folder)} if os.path.isdir(folder) else set()
        result.existing = [name for _, _, name, _ in result.jobs if name.casefold() in found]
        if result.existing and not settings.replace:
            raise ValueError(rpt_("Some files already exist"))
        for item, _, _, other in result.jobs:
            ao = shelter(other.native_paint)
            if ao and ao.is_missing and 'ao' in (item.red, item.green, item.blue, item.alpha):
                raise ValueError(rpt_("The shade map is missing. Bake the mesh maps again"))
    except (ValueError, OSError) as error:
        result.error = str(error)
    return result


def write(mat, item, tile, path, settings):
    stack = mat.native_paint
    routes = [item.red, item.green, item.blue, item.alpha or 'white']
    overrides = [0]*8
    image = shelter(stack)
    if image and 'ao' not in channels(stack):
        overrides[6] = image.session_uid
    return bpy.ops.paint.native_pack_map(
        material_uid=mat.session_uid, tile=tile,
        **{name: 'constant' if route in {'white', 'black'} else route.removeprefix('!')
           for name, route in zip(('red', 'green', 'blue', 'alpha'), routes)},
        constants=[route != 'black' for route in routes], invert=[route.startswith('!') for route in routes],
        overrides=overrides, material_channels=settings.fill, padding=settings.padding, directx=settings.directx,
        srgb=item.srgb, filepath=path, format=settings.format, use_alpha=bool(item.alpha))


def export(mat, todo):
    """Yield the number of finished files. Nothing in the folder changes until all are written."""
    settings = mat.paint_export
    added = not os.path.exists(todo.folder)
    os.makedirs(todo.folder, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".gu-export-", dir=todo.folder)
    try:
        for index, (item, tile, name, other) in enumerate(todo.jobs):
            yield index
            try:
                done = write(other, item, tile, os.path.join(stage, name), settings)
            except RuntimeError as error:
                text = str(error).removeprefix("Error: ").strip()
                raise ValueError(f"{other.name}: {text}" if other != mat else text) from None
            if done != {'FINISHED'}:
                raise ValueError(rpt_("Could not write {:s}").format(name))
        for _, _, name, _ in todo.jobs:
            path = os.path.join(todo.folder, name)
            if os.path.lexists(path) and not settings.replace:
                raise ValueError(rpt_("{:s} already exists").format(name))
        for _, _, name, _ in todo.jobs:
            os.replace(os.path.join(stage, name), os.path.join(todo.folder, name))
        yield len(todo.jobs)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        if added and os.path.isdir(todo.folder) and not os.listdir(todo.folder):
            os.rmdir(todo.folder)


class MATERIAL_OT_paint_export(bpy.types.Operator):
    bl_idname = "material.paint_export"
    bl_label = "Export Textures"
    bl_description = "Write the painted textures as files. The paint does not change"

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, 'active_material', None) if context.object else None
        if not mat or not mat.native_paint.version:
            return False
        error = plan(context, mat).error
        if error:
            cls.poll_message_set(error)
        return not error

    def begin(self, context):
        self.mat = context.object.active_material
        self.todo = plan(context, self.mat)
        self.steps = export(self.mat, self.todo)

    def advance(self):
        """True when done, False to go on and None after an error."""
        try:
            self.index = next(self.steps)
            return self.index == len(self.todo.jobs)
        except (ValueError, OSError) as error:
            self.report({'ERROR'}, rpt_("Nothing was exported. {:s}").format(str(error)))
            return None

    def finish(self):
        self.report({'INFO'}, rpt_("Exported {:d} files to {:s}").format(len(self.todo.jobs), self.todo.folder))
        return {'FINISHED'}

    def execute(self, context):
        self.begin(context)
        while not (done := self.advance()):
            if done is None:
                return {'CANCELLED'}
        return self.finish()

    def invoke(self, context, _event):
        if bpy.app.background:
            return self.execute(context)
        self.begin(context)
        self.index = 0
        wm = context.window_manager
        wm.progress_begin(0, len(self.todo.jobs))
        self.timer = wm.event_timer_add(.02, window=context.window)
        wm.modal_handler_add(self)
        self.status(context)
        return {'RUNNING_MODAL'}

    def status(self, context):
        name = self.todo.jobs[min(self.index, len(self.todo.jobs)-1)][2]
        context.workspace.status_text_set(
            rpt_("Exporting {:d} of {:d}: {:s}   Esc to stop").format(self.index+1, len(self.todo.jobs), name))

    def end(self, context):
        wm = context.window_manager
        wm.event_timer_remove(self.timer)
        wm.progress_end()
        context.workspace.status_text_set(None)
        for area in context.screen.areas:
            area.tag_redraw()

    def modal(self, context, event):
        if event.type == 'ESC' and event.value == 'PRESS':
            self.steps.close()
            self.end(context)
            self.report({'INFO'}, rpt_("Export stopped. No files were changed"))
            return {'CANCELLED'}
        if event.type != 'TIMER':
            return {'RUNNING_MODAL'}
        done = self.advance()
        if done is None or done:
            self.end(context)
            return self.finish() if done else {'CANCELLED'}
        context.window_manager.progress_update(self.index)
        self.status(context)
        return {'RUNNING_MODAL'}


class MATERIAL_OT_paint_export_file(bpy.types.Operator):
    """Add or remove a file of the custom export"""
    bl_idname = "material.paint_export_file"
    bl_label = "Edit Export Files"
    bl_options = {'UNDO', 'INTERNAL'}

    index: IntProperty(default=-1, description="The file to remove, or add one when negative")

    @classmethod
    def description(cls, _context, properties):
        return rpt_("Add another file") if properties.index < 0 else rpt_("Remove this file from the export")

    @classmethod
    def poll(cls, context):
        return bool(context.object and context.object.active_material)

    def execute(self, context):
        found = context.object.active_material.paint_export.files
        if self.index < 0:
            names = {item.name for item in found}
            name = next(n for i in range(1, 1000) if (n := f"Texture{i}") not in names)
            found.add().name = name
        else:
            found.remove(self.index)
        return {'FINISHED'}


class MATERIAL_OT_paint_export_preset(AddPresetBase, bpy.types.Operator):
    """Save or remove export settings, to use them for other materials and projects"""
    bl_idname = "material.paint_export_preset"
    bl_label = "Save Export Settings"
    preset_menu = "MATERIAL_PT_paint_export_presets"
    preset_defines = ["settings = bpy.context.object.active_material.paint_export"]
    # The folder belongs to the project. The preset comes first because it changes the others.
    preset_values = ["settings." + name for name in (
        "preset", "files", "format", "pattern", "directx", "fill", "padding", "versions")]
    preset_subdir = "material_paint_export"


def draw_custom(layout, settings):
    """The files of the custom export."""
    for index, item in enumerate(settings.files):
        box = layout.box().column(align=True)
        row = box.row(align=True)
        row.prop(item, "name", text="")
        row.prop(item, "content", text="")
        row.operator("material.paint_export_file", text="", icon='X').index = index
        if item.content == 'PACKED':
            col = box.column(align=True)
            col.use_property_split = True
            col.use_property_decorate = False
            for name in ("red", "green", "blue", "alpha"):
                col.prop(item, name)
    layout.operator("material.paint_export_file", text="Add File", icon='ADD').index = -1


def draw_export(layout, context, mat):
    settings = mat.paint_export
    todo = plan(context, mat)
    col = layout.column()
    col.use_property_split = True
    col.use_property_decorate = False
    col.prop(settings, "scope")
    row = col.row(align=True)
    row.prop(settings, "preset")
    row.popover("MATERIAL_PT_paint_export_presets", text="", icon='PRESET')
    if settings.preset == 'CUSTOM':
        draw_custom(layout, settings)
        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
    col.prop(settings, "format")
    col.prop(settings, "directory")
    col.prop(settings, "versions")
    col.prop(settings, "pattern")
    col.prop(settings, "fill")
    col.prop(settings, "padding")
    if settings.preset not in {'COLOR', 'HEIGHT'}:
        col.prop(settings, "directx")
    box = layout.box().column(align=True)
    shown = 10
    existing = set(todo.existing)
    if settings.versions and not todo.error:
        box.label(text=os.path.basename(todo.folder), icon='NEWFOLDER', translate=False)
    for _, _, name, _ in todo.jobs[:shown]:
        box.label(text=name, icon='FILE_REFRESH' if name in existing else 'FILE_IMAGE', translate=False)
    if len(todo.jobs) > shown:
        box.label(text=rpt_("and {:d} more").format(len(todo.jobs)-shown), translate=False)
    if todo.left:
        layout.label_multiline(text=rpt_("Not in this preset: {:s}").format(", ".join(todo.left)), icon='INFO')
    if todo.existing:
        layout.prop(settings, "replace", text=rpt_("Replace {:d} Existing Files").format(len(todo.existing)),
                    translate=False)
    elif todo.error:
        layout.label_multiline(text=todo.error, icon='INFO')
    row = layout.row(align=True)
    row.scale_y = 1.3
    row.operator("material.paint_export", text=rpt_("Export {:d} Files").format(len(todo.jobs)), icon='EXPORT',
                 translate=False)
    folder = os.path.dirname(todo.folder) if settings.versions and not todo.error else todo.folder
    if os.path.isdir(folder):
        row.operator("wm.path_open", text="", icon='FOLDER_REDIRECT').filepath = folder


classes = (MaterialExportFile, MaterialExportSettings, MATERIAL_OT_paint_export, MATERIAL_OT_paint_export_file,
           MATERIAL_OT_paint_export_preset)


def register():
    bpy.types.Material.paint_export = PointerProperty(type=MaterialExportSettings)


def unregister():
    del bpy.types.Material.paint_export
