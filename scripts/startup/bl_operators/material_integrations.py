# SPDX-License-Identifier: GPL-2.0-or-later
"""One-way links from mesh fields to Material Paint coverage. Never write the driving mesh."""
from hashlib import blake2b
import json
from types import SimpleNamespace

import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup

from . import material_recipe, paint_maps, paint_stack, material_pattern_link
from . import material_garment_inputs as garment
from . import material_wear_inputs as wear
from . import material_pose_inputs as pose


KINDS = [
    *garment.KINDS,
    *wear.KINDS,
    *pose.KINDS,
    ('PATTERN', "Shared Pattern", "A common object-space pattern for sculpt and paint"),
    ('SCULPT_MASK', "Sculpt Mask", "Live sculpt mask or a saved sculpt layer mask"),
    ('RELIEF', "Sculpt Relief", "Signed height relative to the mesh sculpt layer basis"),
    ('WRINKLE', "Wrinkle Shadows", "Darken compressed sculpt relief without modifying geometry"),
]


class MaterialInputOptions(PropertyGroup):
    kind: EnumProperty(name="Input", items=KINDS, default='SCULPT_MASK')
    sculpt_layer: StringProperty(name="Sculpt Layer", description="Leave empty to follow the current sculpt mask")
    first: IntProperty(name="Start", default=1)
    last: IntProperty(name="End", default=1)
    follow: BoolProperty(name="Through Current Frame", description="Accumulate samples up to the displayed frame")
    wear_attribute: StringProperty(name="Field", description="Evaluated Float point attribute to record")
    reference: EnumProperty(name="Rest", items=[
        ('MESH', "Original Mesh", "Capture edge lengths before deformation"),
        ('CURRENT', "Current Pose", "Capture the displayed shape when adding the layer")])
    full_strain: FloatProperty(name="Full Strength", subtype='PERCENTAGE', default=15., min=.01, max=1000.,
                               description="Edge length change giving full coverage at unit gain")
    panel: IntProperty(name="Panel ID", default=1, min=1)
    pitch: FloatProperty(name="Pitch", description="Pattern UV intervals for grain or rest length for stitches",
                         default=.08, min=.0001, precision=4)
    trim_width: FloatProperty(name="Seam Width", subtype='DISTANCE', default=.032, min=.0001, precision=4)
    angle: FloatProperty(name="Grain Rotation", subtype='ANGLE')
    gain: FloatProperty(name="Gain", default=1., min=.0001, max=1000.)
    invert: BoolProperty(name="Invert")


def options(opt):
    return {'kind': opt.kind, 'gain': opt.gain, 'invert': opt.invert, 'sculpt_layer': opt.sculpt_layer,
            'first': opt.first, 'last': opt.last, 'follow': opt.follow,
            'reference': opt.reference, 'full_strain': opt.full_strain,
            'panel': opt.panel, 'pitch': opt.pitch, 'trim_width': opt.trim_width, 'angle': opt.angle}


def read(collection, prop, width=1, dtype=np.float32):
    data = np.empty((len(collection), width), dtype)
    collection.foreach_get(prop, data.ravel())
    return data if width > 1 else data[:, 0]


def sculpt_mask(mesh, name):
    if name:
        sculpt = mesh.get('_bp_sculpt_layers', {})
        for ix in sculpt.get('order', ()):
            layer = sculpt['layer_%d' % ix]
            if layer.get('name') == name and 'mask' in layer:
                values = np.asarray(layer['mask'], np.float32)
                if len(values) == len(mesh.vertices):
                    return values
        raise ValueError("Restore the named mesh sculpt layer mask")
    attr = mesh.attributes.get('.sculpt_mask')
    if not attr:
        raise ValueError("Paint a sculpt mask before linking it")
    return read(attr.data, 'value')


def field(obj, stack, data, layer, *, scene=None, graph=None):
    mesh = obj.data
    kind = data['kind']
    if kind in pose.NAMES:
        return pose.values(obj, layer, data, graph)
    if kind in wear.ATTRIBUTES:
        return wear.values(obj, data, (scene or bpy.context.scene).frame_current)
    if kind in garment.NAMES:
        return garment.values(obj, data)
    if kind == 'SCULPT_MASK':
        return sculpt_mask(mesh, data['sculpt_layer'])
    if kind in {'RELIEF', 'WRINKLE'}:
        height = paint_maps.sculpt_field(mesh, stack, 'RELIEF')[:, 0]
        if kind == 'RELIEF':
            return height
        # A dent in a fold is darker than a raised ridge or a flat rest position.
        return np.maximum(-height, 0.)*20.
    raise ValueError("Restore a supported material input")


def layout_id(mesh, stack, slots):
    digest = blake2b(digest_size=16)
    for data in (read(mesh.loops, 'vertex_index', dtype=np.int32),
                 read(mesh.loop_triangles, 'loops', 3, np.int32),
                 read(mesh.polygons, 'loop_total', dtype=np.int32),
                 read(mesh.polygons, 'material_index', dtype=np.int32), read(mesh.uv_layers.active.uv, 'vector', 2)):
        digest.update(data)
    return (digest.digest(), stack.resolution, tuple(paint_stack.tile_numbers(stack)), tuple(sorted(slots)))


def affected(mesh, changed):
    """Include UV overlaps to preserve the same triangle order as a full rasterization."""
    tris = mesh.loop_triangles
    if changed is None:
        return mesh
    indices = read(tris, 'vertices', 3, np.int32)
    touched = np.any(changed[indices], axis=1)
    if not touched.any():
        return SimpleNamespace(uv_layers=mesh.uv_layers, loop_triangles=())
    uv = read(mesh.uv_layers.active.uv, 'vector', 2)[read(tris, 'loops', 3, np.int32)]
    dirty = uv[touched].reshape(-1, 2)
    include = np.all((uv.max(1) >= dirty.min(0)) & (uv.min(1) <= dirty.max(0)), axis=1)
    return SimpleNamespace(uv_layers=mesh.uv_layers, loop_triangles=[tris[i] for i in np.flatnonzero(include)])


_cache = {}
_pending = set()
_errors = {}
_busy = False


def refresh(layer, *, force=False, data=None, scene=None, graph=None):
    """Update changed triangles only. Each changed image tile is published in one RNA write."""
    stack = layer.id_data.paint_stack
    obj = stack.source_object
    if not obj or not obj.data.uv_layers.active or obj.data.uv_layers.active.name != stack.uv_map:
        raise ValueError("Restore the bound mesh and UV map")
    mesh = obj.data
    data = data or json.loads(layer['gu_input'])
    values = np.asarray(field(obj, stack, data, layer, scene=scene, graph=graph), np.float32)
    if len(values) != len(mesh.vertices) or not np.isfinite(values).all():
        raise ValueError("Restore matching finite mesh data")
    def adjust(signal):
        adjusted = np.clip(signal*data['gain'], 0., 1.)
        return 1.-adjusted if data['invert'] else adjusted

    if values.ndim == 1:
        values = adjust(values)
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == stack.id_data}
    if not slots:
        raise ValueError("Restore the material slot on the bound mesh")
    image = layer.coverage
    key = stack.id_data.session_uid, layer.uid
    layout = layout_id(mesh, stack, slots), image.session_uid
    _errors.pop(key, None)
    previous = _cache.get(key)
    changed = None
    if previous and not force and previous[0] == layout and previous[1].shape == values.shape:
        changed = previous[1] != values
        if changed.ndim > 1:
            changed = changed.any(axis=1)
        if not changed.any():
            return 0
    animated = data['kind'] in pose.NAMES or data['kind'] in wear.ATTRIBUTES
    selected = None if animated else affected(mesh, changed)
    count = 0
    for tile in paint_stack.tile_numbers(stack):
        buffer = paint_stack.tile_buffer(image, tile)
        n = stack.resolution
        if buffer.size[:] != (n, n):
            raise ValueError("Restore the linked layer's image dimensions")
        rgba = np.zeros((n, n, 4), np.float32)
        if animated:
            n_values = pose.project(mesh, slots, n, tile, layout[0], values, rgba)
            if n_values is not None:
                buffer.pixels.foreach_set(rgba.ravel())
                count += n_values
                continue
            if selected is None:
                selected = affected(mesh, changed)
        if changed is not None:
            buffer.pixels.foreach_get(rgba.ravel())
        wrote = False
        for y, x, tri, weights in paint_maps.fragments(selected, slots, n, tile):
            rgba[y, x, :3] = 1.
            projected = weights @ values[list(tri.vertices)]
            rgba[y, x, 3] = adjust(garment.mask(data, projected)) if data['kind'] in garment.NAMES else projected
            count += len(x)
            wrote = True
        if wrote or changed is None:
            buffer.pixels.foreach_set(rgba.ravel())
    image.update()
    _cache[key] = layout, values.copy()
    return count


def links():
    for mat in bpy.data.materials:
        if mat.is_editable and mat.paint_stack.version == 2:
            for layer in mat.paint_stack.layers:
                if layer.get('gu_input'):
                    yield mat, layer


def schedule(obj):
    if not obj or _busy:
        return
    _pending.add(obj.session_uid)
    if not bpy.app.background and not bpy.app.timers.is_registered(flush):
        bpy.app.timers.register(flush, first_interval=.085)


def flush():
    global _busy
    if _busy:
        return
    _busy = True
    try:
        targets = set(_pending)
        _pending.clear()
        active = set()
        for mat, layer in links():
            key = mat.session_uid, layer.uid
            active.add(key)
            obj = mat.paint_stack.source_object
            if obj and obj.session_uid in targets:
                try:
                    refresh(layer)
                except (ValueError, KeyError, RuntimeError) as error:
                    _errors[key] = str(error)
        for store in (_cache, _errors):
            for key in store.keys()-active:
                del store[key]
    finally:
        _busy = False


@persistent
def updated(_scene, graph):
    if _busy or not (graph.id_type_updated('MESH') or graph.id_type_updated('OBJECT')):
        return
    meshes = {change.id.original for change in graph.updates if isinstance(change.id, bpy.types.Mesh)}
    posed = {change.id.original for change in graph.updates
             if change.is_updated_geometry and isinstance(change.id, bpy.types.Object)}
    if not posed and not meshes:
        return
    for mat, layer in links():
        obj = mat.paint_stack.source_object
        if obj and (obj.data in meshes or obj in posed):
            schedule(obj)


@persistent
def frame_changed(scene, graph=None):
    """Render and scrubbing both read existing samples, in either frame order."""
    global _busy
    if _busy:
        return
    _busy = True
    try:
        for mat, layer in links():
            obj = mat.paint_stack.source_object
            if not obj or obj.name not in scene.objects:
                continue
            try:
                data = json.loads(layer['gu_input'])
                if data['kind'] in pose.NAMES or (data['kind'] in wear.ATTRIBUTES and data['follow']):
                    refresh(layer, data=data, scene=scene, graph=graph)
            except (ValueError, KeyError, RuntimeError) as error:
                _errors[mat.session_uid, layer.uid] = str(error)
    finally:
        _busy = False


@persistent
def reset(_unused):
    pose.layouts.clear()
    _cache.clear()
    _errors.clear()
    _pending.clear()
    for mat, layer in links():
        schedule(mat.paint_stack.source_object)


@persistent
def before_save(_unused):
    flush()
    for mat, layer in links():
        if layer.coverage and layer.coverage.is_dirty:
            layer.coverage.pack()


def listen(enable):
    handlers = bpy.app.handlers
    if enable:
        bpy.types.Scene.material_input = PointerProperty(type=MaterialInputOptions)
        bpy.types.Scene.material_pattern_link = PointerProperty(type=material_pattern_link.MaterialPatternLink)
        paint_stack.MaterialPaintLayer.pattern_asset = PointerProperty(type=bpy.types.Texture)
        paint_stack.MaterialPaintLayer.pattern_linked = BoolProperty(default=False)
    else:
        if bpy.app.timers.is_registered(flush):
            bpy.app.timers.unregister(flush)
        del bpy.types.Scene.material_input
        del bpy.types.Scene.material_pattern_link
        del paint_stack.MaterialPaintLayer.pattern_asset
        del paint_stack.MaterialPaintLayer.pattern_linked
        pose.layouts.clear()
        _cache.clear()
        _pending.clear()
    for registry, fn in ((handlers.depsgraph_update_post, updated), (handlers.load_post, reset),
                         (handlers.frame_change_post, frame_changed),
                         (handlers.undo_post, reset), (handlers.redo_post, reset), (handlers.save_pre, before_save)):
        if enable:
            registry.append(fn)
        else:
            registry.remove(fn)


def active(context):
    mat = getattr(getattr(context, 'object', None), 'active_material', None)
    return mat.paint_stack if mat and mat.is_editable and mat.paint_stack.version == 2 else None


def add(obj, data):
    from . import material_surface_mesh
    mat = obj.active_material
    stack = material_surface_mesh.target(obj, mat)
    if not paint_stack.principled(mat):
        raise ValueError("Restore the live Principled shader")
    if data['kind'] in pose.NAMES:
        rest = pose.capture(obj, data)
    else:
        rest = None
        field(obj, stack, data, None)
    label = next(name for kind, name, _ in KINDS if kind == data['kind'])
    layer = material_recipe.insert_layer(mat, label, fill=False)
    if rest is not None:
        layer['gu_rest_length'] = rest
    layer['gu_input'] = json.dumps(data)
    layer.coverage['_gu_paint_lock'] = 1
    layer.lock_height = layer.lock_roughness = layer.lock_metallic = True
    layer.color = (.055, .029, .023)
    refresh(layer, force=True)
    layer.coverage.pack()
    return layer


class MATERIAL_OT_input_layer(Operator):
    """Link an independent coverage layer to a mesh field, refresh it or keep the current pixels"""
    bl_idname = "material.input_layer"
    bl_label = "Material Input"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[('ADD', "Add", ""), ('REFRESH', "Refresh", ""), ('FREEZE', "Freeze", "")])

    @classmethod
    def poll(cls, context):
        stack = active(context)
        return bool(stack and stack.active and stack.source_object == context.object)

    def execute(self, context):
        stack = active(context)
        layer = stack.active
        try:
            if self.action == 'ADD':
                add(context.object, options(context.scene.material_input))
                context.view_layer.update()
                paint_stack.select_canvas(stack.id_data)
            elif not layer.get('gu_input'):
                raise ValueError("Choose a live layer")
            elif self.action == 'REFRESH':
                refresh(layer, force=True)
            else:
                refresh(layer)
                layer.coverage.pack()
                del layer['gu_input']
                if 'gu_rest_length' in layer:
                    del layer['gu_rest_length']
                if not layer.locked and '_gu_paint_lock' in layer.coverage:
                    del layer.coverage['_gu_paint_lock']
        except (ValueError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class VIEW3D_PT_material_inputs(Panel):
    bl_label = "Material Inputs"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tool"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_input_layer.poll(context)

    def draw(self, context):
        layout = self.layout
        opt = context.scene.material_input
        layout.prop(opt, 'kind', text="")
        if opt.kind == 'PATTERN':
            material_pattern_link.draw(layout, context, active(context))
            return
        if opt.kind == 'SCULPT_MASK':
            layout.prop(opt, 'sculpt_layer')
        if opt.kind in pose.NAMES:
            layout.prop(opt, 'reference')
            layout.prop(opt, 'full_strain')
        if opt.kind in wear.ATTRIBUTES:
            wear.draw(layout, context, opt)
        if opt.kind == 'PANEL':
            layout.prop(opt, 'panel')
        if opt.kind in {'SEAM', 'STITCH'}:
            layout.prop(opt, 'trim_width')
        if opt.kind == 'GRAIN':
            layout.prop(opt, 'angle')
        if opt.kind in {'STITCH', 'GRAIN'}:
            layout.prop(opt, 'pitch')
        layout.prop(opt, 'gain')
        layout.prop(opt, 'invert')
        layout.operator("material.input_layer", text="Add Live Layer", icon='ADD').action = 'ADD'
        layer = active(context).active
        if layer.get('gu_input'):
            layout.label(text=layer.name, icon='LINKED')
            data = json.loads(layer['gu_input'])
            if data['kind'] in pose.NAMES:
                ref = "Original Mesh" if data['reference'] == 'MESH' else f"Frame {data['frame']}"
                layout.label(text=f"Rest · {ref}", icon='ARMATURE_DATA')
            error = _errors.get((layer.id_data.session_uid, layer.uid))
            if error:
                layout.label(text=error, icon='ERROR')
            row = layout.row(align=True)
            row.operator("material.input_layer", text="Refresh").action = 'REFRESH'
            row.operator("material.input_layer", text="Freeze").action = 'FREEZE'


classes = (MaterialInputOptions, MATERIAL_OT_input_layer, wear.MATERIAL_OT_record_wear,
           VIEW3D_PT_material_inputs) + material_pattern_link.classes
