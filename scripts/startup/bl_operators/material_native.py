# SPDX-License-Identifier: GPL-2.0-or-later
"""Native painting UI settings, mesh inputs and stock weathered steel."""
from contextlib import contextmanager
from typing import NamedTuple

import bpy
from bpy.app.translations import pgettext_rpt as rpt_
from bpy.props import EnumProperty, StringProperty

class Channel(NamedTuple):
    label: str
    components: int
    default: tuple
    encoding: str
    export_role: str
    precision: str = 'float32'
    blends: tuple = ('MIX', 'MULTIPLY', 'SCREEN', 'OVERLAY', 'ADD', 'SUBTRACT')


BUILTIN = {
    'opacity': Channel("Material Opacity", 1, (1.,), 'DATA', 'opacity', blends=('MIX',)),
    'emission': Channel("Emission", 3, (0., 0., 0.), 'SCENE_LINEAR', 'emission', blends=('MIX',)),
    'normal': Channel("Tangent Normal", 3, (.5, .5, 1.), 'DATA', 'normal', blends=('MIX',)),
    'ao': Channel("Ambient Occlusion", 1, (1.,), 'DATA', 'ao', blends=('MIX',)),
}



# Socket names and defaults from this build's Principled BSDF. The internal Weight
# input is unavailable to artists. Height continues to feed the bump node.
PRINCIPLED = {
    'specular': ('Specular IOR Level', .5),
    'specular_tint': ('Specular Tint', (1., 1., 1.)),
    'subsurface': ('Subsurface Weight', 0.),
    'subsurface_radius': ('Subsurface Radius', (1., .2, .1)),
    'subsurface_scale': ('Subsurface Scale', .05),
    'subsurface_ior': ('Subsurface IOR', 1.4),
    'subsurface_anisotropy': ('Subsurface Anisotropy', 0.),
    'transmission': ('Transmission Weight', 0.),
    'dispersion_scale': ('Transmission Dispersion Scale', 0.),
    'dispersion_abbe': ('Transmission Dispersion Abbe Number', 20.),
    'thin_wall': ('Thin Wall', 0.),
    'ior': ('IOR', 1.5),
    'diffuse_roughness': ('Diffuse Roughness', 0.),
    'anisotropic': ('Anisotropic', 0.),
    'anisotropic_rotation': ('Anisotropic Rotation', 0.),
    'tangent': ('Tangent', (0., 0., 0.)),
    'coat': ('Coat Weight', 0.),
    'coat_roughness': ('Coat Roughness', .03),
    'coat_ior': ('Coat IOR', 1.5),
    'coat_tint': ('Coat Tint', (1., 1., 1.)),
    'coat_normal': ('Coat Normal', (.5, .5, 1.)),
    'sheen': ('Sheen Weight', 0.),
    'sheen_roughness': ('Sheen Roughness', .5),
    'sheen_tint': ('Sheen Tint', (1., 1., 1.)),
    'emission_strength': ('Emission Strength', 0.),
    'thin_film_thickness': ('Thin Film Thickness', 0.),
    'thin_film_ior': ('Thin Film IOR', 1.33),
}
SOCKETS = {'emission': 'Emission Color', 'opacity': 'Alpha', 'normal': 'Normal'}
for key, (socket, default) in PRINCIPLED.items():
    SOCKETS[key] = socket
    values = default if isinstance(default, tuple) else (default,)
    encoding = 'SCENE_LINEAR' if key.endswith('_tint') else 'DATA'
    BUILTIN[key] = Channel(socket, len(values), values, encoding, key, blends=('MIX',))

RANGES = {'ior': 3., 'coat_ior': 3., 'subsurface_ior': 3., 'thin_film_ior': 3.,
          'dispersion_abbe': 100., 'thin_film_thickness': 1000., 'emission_strength': 10.}


_MAPS = ('AO', 'CURVATURE', 'CAVITY', 'COVERAGE', 'POSITION', 'NORMAL', 'WORLD_NORMAL',
         'BENT_NORMAL', 'THICKNESS', 'HEIGHT', 'DISPLACEMENT', 'MATERIAL_ID', 'OBJECT_ID',
         'ATTRIBUTE', 'SCULPT_MASK', 'SCULPT_RELIEF', 'SCULPT_COLOR', 'LIGHT')


def native_layer(stack):
    entry = stack.entries.get(stack.active_uid)
    while entry and entry.kind != 'LAYER':
        entry = stack.entries.get(entry.parent_uid)
    return entry


class MATERIAL_OT_bind_native_map(bpy.types.Operator):
    """Use a packed float image for shading"""
    bl_idname = "material.bind_native_map"
    bl_label = "Bind Mesh Map"
    bl_options = {'UNDO'}

    role: EnumProperty(name="Map", items=[(name, name.replace('_', ' ').title(), "") for name in _MAPS])
    image: StringProperty(name="Image")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "role")
        self.layout.prop_search(self, "image", bpy.data, "images")
        self.layout.label(text="Use a packed float image with Channel Packed alpha.")

    def execute(self, context):
        image = bpy.data.images.get(self.image)
        if not image:
            self.report({'WARNING'}, "Choose a mesh map image")
            return {'CANCELLED'}
        try:
            return bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='BIND_MAP',
                                              channel=self.role, map_image_uid=image.session_uid)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}


MAPS = ('CURVATURE', 'CAVITY', 'AO')
AUTOMATIC_MAPS = (*MAPS, 'NORMAL', 'POSITION')
DEFAULT_COLOR = (.035, .23, .24)


def target(context):
    obj = context.object
    if not obj or obj.type != 'MESH' or not obj.is_editable:
        raise ValueError("Select an editable mesh")
    if not obj.data.uv_layers.active:
        raise ValueError("Unwrap the mesh before applying the material")
    return obj


def map_signature(mesh, slots, size, tiles=(1001,)):
    """Hash of everything a mesh map depends on, to reuse it while the mesh is unchanged."""
    import hashlib
    import numpy as np
    digest = hashlib.sha256(repr((sorted(slots), size, *tiles)).encode())

    def add(items, name, dtype, width=1):
        values = np.empty(len(items)*width, dtype=dtype)
        items.foreach_get(name, values)
        digest.update(values.tobytes())

    add(mesh.vertices, 'co', np.float32, 3)
    add(mesh.corner_normals, 'vector', np.float32, 3)
    add(mesh.loops, 'vertex_index', np.int32)
    add(mesh.polygons, 'loop_start', np.int32)
    add(mesh.polygons, 'material_index', np.int32)
    add(mesh.uv_layers.active.uv, 'vector', np.float32, 2)
    return digest.hexdigest()


def refresh_maps(context, mat):
    """Make the automatic mesh maps again for the current tiles. Return the names of maps bound by hand."""
    from .material_workspace import stack_tiles
    from .paint_maps import rasterize_tiles, store_tiles
    obj, stack = context.object, mat.native_paint
    groups = {item.uid for item in stack.entries if item.kind == 'GROUP' and item.role == 'GRAPH_MAPS'}
    maps = {item.image: item.role for item in stack.entries if item.image and item.image.get("gu_map_signature")}
    by_hand = [item.name for item in stack.entries if item.image and item.parent_uid in groups
               and item.image not in maps and "gu_bake" not in item.image]
    if maps:
        tiles = stack_tiles(stack)
        slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == mat}
        evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            signature = map_signature(mesh, slots, stack.resolution, tiles)
            for image, role in maps.items():
                store_tiles(image, rasterize_tiles(mesh, slots, stack.resolution, role, tiles))
                image["gu_map_signature"] = signature
        finally:
            evaluated.to_mesh_clear()
    if stack.limit_kind not in {'NONE', 'IMAGE'}:
        from .paint_limit import limit
        limit(context, mat, stack.limit_kind, keep=True)
    return by_hand


@contextmanager
def mesh_maps(context, mat, roles):
    """Maps of the painted mesh by name. Uses bound maps and current automatic maps before making new ones."""
    from .material_workspace import stack_tiles
    from .paint_maps import packed_tiles, rasterize_tiles
    obj = target(context)
    stack = mat.native_paint
    numbers = stack_tiles(stack)
    groups = {item.uid for item in stack.entries if item.kind == 'GROUP' and item.role == 'GRAPH_MAPS'}
    bound = {item.role: item for item in stack.entries if item.parent_uid in groups}
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == mat}
    context.view_layer.update()
    evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
    mesh = None
    created, result = [], {}
    try:
        for role in sorted(roles):
            if role in bound:
                entry = bound[role]
                if not entry.image or entry.hidden:
                    raise ValueError(f"Bind a current {role} map")
                result[role] = entry.image
                continue
            if role not in AUTOMATIC_MAPS:
                raise ValueError(rpt_("Bake the {:s} map under Mesh Maps first").format(
                    role.replace('_', ' ').title()))
            if mesh is None:
                mesh = evaluated.to_mesh()
                signature = map_signature(mesh, slots, stack.resolution, numbers)
            image = next((item.image for item in stack.entries if item.image and item.role == role
                          and item.image.get("gu_map_signature") == signature), None)
            if image is None:
                image = packed_tiles(role, rasterize_tiles(mesh, slots, stack.resolution, role, numbers))
                image["gu_map_signature"] = signature
                created.append(image)
            result[role] = image
        yield result
    finally:
        if mesh is not None:
            evaluated.to_mesh_clear()
        for image in created:
            if not image.users:
                bpy.data.images.remove(image)


def native_recipe(context, mat, action, *, required=None, **settings):
    """Stage destination bakes before installing the group or wear mask."""
    obj = target(context)
    layer = native_layer(mat.native_paint)
    if not layer:
        raise ValueError("Select a native paint layer")
    roles = MAPS if required is None else AUTOMATIC_MAPS
    if required is None:
        required = MAPS if action == 'STEEL' else MAPS[:1]
        name = 'recipe_maps'
    else:
        name = 'shelf_maps'
        settings.update(reference_size=max(obj.dimensions),
                        extent=tuple(abs(x-y) for x, y in zip(obj.bound_box[6], obj.bound_box[0])))
    with mesh_maps(context, mat, set(required)) as images:
        settings[name] = [images[role].session_uid if role in images else 0 for role in roles]
        if bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action=action,
                                      uid=layer.uid, **settings) != {'FINISHED'}:
            raise ValueError("Cannot install the native recipe")
        return mat


class MATERIAL_OT_apply_steel(bpy.types.Operator):
    """Add weathered steel above the selected layer using the current UVs"""
    bl_idname = "material.apply_steel"
    bl_label = "Weathered Painted Steel"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.is_editable and native_layer(mat.native_paint))

    def execute(self, context):
        try:
            native_recipe(context, context.object.active_material, 'STEEL',
                          color=(*DEFAULT_COLOR, 1), wear=.39, dirt=.35, scale=48., seed=7)
        except (RuntimeError, ValueError, MemoryError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


# Groups of smart masks with the mesh maps that each one reads.
SMART_MASKS = (
    ("Edges", (
        ('WEAR', "Convex Wear", ('CURVATURE',)),
        ('EDGE', "Edge Band", ('CURVATURE',)),
        ('EDGE_BREAK', "Curvature Breakup", ('CURVATURE',)),
        ('CHIPS', "Paint Chips", ('CURVATURE',)),
        ('EXPOSE', "Metal Exposure", ('CURVATURE',)),
        ('SEAM', "Thread Abrasion", ('CURVATURE',)),
    )),
    ("Cavities", (
        ('DIRT', "Cavity Dirt", ('CAVITY',)),
        ('RECESS', "Recess Depth", ('CAVITY',)),
        ('OXIDE', "Patchy Oxidation", ('CAVITY',)),
    )),
    ("Direction", (
        ('DUST', "Upward Dust", ('NORMAL', 'AO')),
        ('RUNOFF', "Runoff", ('NORMAL', 'POSITION', 'AO')),
        ('STREAKS', "Directional Streaks", ('POSITION',)),
        ('SLOPE', "Slope", ('NORMAL',)),
        ('ELEVATION', "Elevation", ('POSITION',)),
        ('HIGHLIGHT', "Painted Highlight", ('NORMAL',)),
    )),
    ("Surface", (
        ('SCRATCH', "Scratches", ()),
        ('PORES', "Pores", ()),
        ('WOOD', "Wood Grain", ()),
    )),
)
_MASK_MAPS = {key: maps for _, masks in SMART_MASKS for key, _, maps in masks}

SMART_MATERIALS = (
    ('offline-smart-002', "Tarnished Brass", ('OXIDE', 'DIRT', 'EXPOSE')),
    ('offline-smart-003', "Worn Satchel Leather", ('PORES', 'SEAM', 'DIRT')),
    ('offline-smart-004', "Dusty Stone", ('STREAKS', 'DIRT', 'DUST')),
    ('offline-smart-005', "Glazed Pottery", ('ELEVATION', 'RUNOFF', 'CHIPS')),
    ('offline-smart-006', "Hand-Painted Wood", ('WOOD', 'SCRATCH', 'HIGHLIGHT')),
)


class SmartRecipe:
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.is_editable and native_layer(mat.native_paint))

    def install(self, context, action, key, masks):
        required = {role for mask in masks for role in _MASK_MAPS[mask]}
        context.window.cursor_set('WAIT')
        try:
            native_recipe(context, context.object.active_material, action, required=required, effect=key)
        except (RuntimeError, ValueError, MemoryError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        finally:
            context.window.cursor_set('DEFAULT')
        return {'FINISHED'}


class MATERIAL_OT_smart_mask(SmartRecipe, bpy.types.Operator):
    """Limit the selected layer with a mask that follows the shape of the mesh"""
    bl_idname = "material.smart_mask"
    bl_label = "Add Smart Mask"

    kind: EnumProperty(name="Mask", items=[(key, name, "") for _, masks in SMART_MASKS for key, name, _ in masks])

    def execute(self, context):
        return self.install(context, 'SHELF_MASK', self.kind, (self.kind,))


class MATERIAL_OT_smart_material(SmartRecipe, bpy.types.Operator):
    """Add a group of editable layers above the selected layer, with masks that follow the shape of the mesh"""
    bl_idname = "material.smart_material"
    bl_label = "Add Smart Material"

    kind: EnumProperty(name="Material", items=[(key, name, "") for key, name, _ in SMART_MATERIALS])

    def execute(self, context):
        masks = next(masks for key, _, masks in SMART_MATERIALS if key == self.kind)
        stack = context.object.active_material.native_paint
        status = self.install(context, 'SHELF_MATERIAL', self.kind, masks)
        if status == {'FINISHED'}:
            # Place it beside the smart material of the selected layer, not inside.
            folder = stack.entries[native_layer(stack).parent_uid]
            outer = stack.entries.get(folder.parent_uid)
            while outer and not outer.role:
                outer = stack.entries.get(outer.parent_uid)
            if outer:
                active = stack.active_uid
                bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='MOVE', uid=folder.uid,
                                           source_uid=outer.uid, location='ABOVE')
                bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='SELECT', uid=active)
        return status


class MATERIAL_OT_native_steel_controls(bpy.types.Operator):
    """Update only the changed weathering controls and keep independent edits"""
    bl_idname = "material.native_steel_controls"
    bl_label = "Weathered Painted Steel"
    bl_options = {'UNDO'}

    uid: bpy.props.StringProperty(options={'HIDDEN'})
    wear: bpy.props.FloatProperty(name="Edge Wear", min=0, max=1)
    dirt: bpy.props.FloatProperty(name="Dirt", min=0, max=1)
    scale: bpy.props.FloatProperty(name="Scale", min=.01, soft_max=100)
    seed: bpy.props.IntProperty(name="Seed", min=0, max=16777215)

    def invoke(self, context, event):
        folder = context.object.active_material.native_paint.entries.get(self.uid)
        if not folder or folder.role != 'STEEL':
            return {'CANCELLED'}
        self.wear, self.dirt, self.scale, seed = folder.value
        self.seed = int(seed)
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        try:
            settings = {name: getattr(self, name) for name in ('wear', 'dirt', 'scale', 'seed')
                        if self.properties.is_property_set(name)}
            return bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='UPDATE_STEEL',
                                              uid=self.uid, **settings)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}


class MATERIAL_OT_set_batch(bpy.types.Operator):
    """Initialize new checked materials once, preserving existing stacks and active slot"""
    bl_idname = "material.set_batch"
    bl_label = "Start Checked Materials"
    bl_options = {'UNDO'}
    action: EnumProperty(items=[('SETUP', "Start Painting", "")])

    @classmethod
    def poll(cls, context):
        obj = context.object
        return bool(obj and obj.type == 'MESH' and obj.is_editable and obj.data.uv_layers.active)

    def execute(self, context):
        from .material_workspace import standard_shader, uv_tiles
        obj = context.object
        original = obj.active_material_index
        try:
            for index, slot in enumerate(obj.material_slots):
                mat = slot.material
                if not mat or mat.native_paint.version or not mat.paint_checked:
                    continue
                if not mat.is_editable or mat.override_library:
                    self.report({'WARNING'}, f"Skipped linked material {mat.name}")
                    continue
                obj.active_material_index = index
                tiles = " ".join(map(str, uv_tiles(obj, mat)))
                if bpy.ops.paint.native_layer(action='START', resolution=mat.paint_resolution,
                                              tiles=tiles) != {'FINISHED'}:
                    self.report({'WARNING'}, f"Could not initialize {mat.name}")
                    break
                if standard_shader(mat):
                    bpy.ops.paint.native_publish(live=True)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error))
        finally:
            obj.active_material_index = original
            mat = obj.active_material
            if mat and mat.native_paint.active_uid:
                mat.native_paint.select(mat.native_paint.active_uid)
        return {'FINISHED'}


classes = (
    MATERIAL_OT_set_batch,
    MATERIAL_OT_apply_steel,
    MATERIAL_OT_smart_mask,
    MATERIAL_OT_smart_material,
    MATERIAL_OT_native_steel_controls,
    MATERIAL_OT_bind_native_map,
)


def register():
    bpy.types.Material.paint_checked = bpy.props.BoolProperty(name="Include in Setup", default=True)
    bpy.types.Material.paint_tiles = bpy.props.StringProperty(
        name="UV Tiles", description="UDIM numbers to paint on, such as 1001, 1003. Empty to use the tiles of the UVs")
    bpy.types.Material.paint_resolution = bpy.props.IntProperty(
        name="Resolution", default=2048, min=32, max=8192, description="Width and height of each paint canvas")


def unregister():
    del bpy.types.Material.paint_checked
    del bpy.types.Material.paint_tiles
    del bpy.types.Material.paint_resolution
