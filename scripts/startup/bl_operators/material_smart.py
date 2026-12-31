# SPDX-License-Identifier: GPL-2.0-or-later
"""Portable, typed recipe data. Never adopt the asset's shader graph or original scene."""
from pathlib import Path
from uuid import uuid4
import hashlib
import tempfile

import bpy
import numpy as np
from bpy.props import EnumProperty, StringProperty

from . import material_anchors, material_eval, material_generators, material_layers
from . import material_pack, material_recipe as recipe, material_stack_v2 as v2, paint_stack as paint

FEATURE = 'material-paint-recipe-v1'
LAYER = ('name', 'anchor_name', 'recipe_role', 'opacity', 'visible', 'fill', 'clip', 'exposure', 'saturation',
         'roughness_offset', 'use_mask', 'invert_mask', *v2.ROLES,
         *(prefix + role for role in v2.ROLES for prefix in ('lock_', 'low_', 'amount_', 'invert_')))
FOLDER = ('color', 'wear', 'dirt', 'scale', 'seed', 'opacity', 'visible', 'isolate')
CHANNEL = ('blend', 'scale', 'strength', 'invert_pattern', 'mapping', 'uv_map', 'size', 'seed', 'angle', 'pattern')
EFFECT = tuple(k for k in v2.MaterialPaintEffect.__annotations__ if k not in {
    'uid', 'frozen', 'texture', 'curve_tree', 'gizmo', 'expanded', 'anchor_uid'})
KINDS = [('smart', "Smart Material", "Use the active folder and its subfolders"),
         ('mask', "Smart Mask", "Use the active layer's ordered mask effects")]


def selection(stack, kind):
    if stack.version != 2 or not stack.active or stack.tile_count != 1:
        raise ValueError("Select an editable single-tile paint layer")
    if kind == 'mask':
        return [stack.active]
    root = stack.groups.get(stack.active.group)
    if not root:
        raise ValueError("Select a layer in a folder")
    return [l for l in stack.layers if any(g == root for g in material_layers.ancestors(l))]


def describe(stack, kind, freeze):
    """Use the same dependency classification in the preview and the writer."""
    layers = selection(stack, kind)
    known = set()
    roles, portable, local = set(), [], []
    for layer in layers:
        if kind == 'smart':
            if layer.raster or layer.pattern.kind != 'NONE' or layer.baked_mask:
                raise ValueError(f"{layer.name}: use an editable paint or fill layer")
            if layer.clip and not known:
                raise ValueError(f"{layer.name}: include its clipping source")
            portable.append(layer.name)
            if not layer.fill:
                local.append(layer.name + " · painted coverage")
            for key in ('mask', 'pigment'):
                if getattr(layer, key):
                    local.append(layer.name + " · " + key)
            for role in v2.ROLES:
                channel = getattr(layer, role + "_settings")
                if channel.baked:
                    local.append(layer.name + " · baked " + role)
                if channel.image:
                    portable.append(role + " · " + channel.image.name)
            for output in layer.material_outputs:
                portable.append(output.label)
        for e in layer.effects:
            if kind == 'mask' and e.target != 'MASK':
                continue
            if e.anchor_uid and e.anchor_uid not in known:
                local.append(e.name + " · external reference")
                if not freeze:
                    continue
            if e.kind == 'PAINT':
                local.append(layer.name + " · " + e.name)
            if e.map_role:
                roles.add(e.map_role)
            if e.kind == 'GENERATOR':
                spec = material_generators.GENERATORS.get(e.generator)
                if not spec:
                    raise ValueError("Missing generator in " + layer.name)
                roles.update(spec.maps)
            portable.append("  " + e.name)
        known.add(layer.uid)
    if not portable:
        raise ValueError("Add a mask effect or freeze the external reference")
    return layers, sorted(roles), portable, local


def image_copy(image, size=None):
    """Snapshot dirty buffers without touching the artist's packed data."""
    if not image:
        return None
    w, h = image.size
    if not w or not h or image.source == 'TILED' or image.is_missing:
        raise ValueError(f"{image.name}: choose an available single image")
    data = np.empty((h, w, 4), np.float32)
    image.pixels.foreach_get(data.ravel())
    if size and (w, h) != (size, size):
        x = (np.arange(size)+.5)/size
        data = data[(x*h).astype(int)[:, None], (x*w).astype(int)]
    result = bpy.data.images.new(image.name, data.shape[1], data.shape[0], float_buffer=image.is_float, alpha=True)
    result.colorspace_settings.name = image.colorspace_settings.name
    result.alpha_mode = image.alpha_mode
    result.pixels.foreach_set(np.ascontiguousarray(data).ravel())
    result.update()
    result.pack()
    return result


def fields(src, dst, keys):
    for key in keys:
        setattr(dst, key, getattr(src, key))


def effect_data(source, target, refs, freeze, *, size=None):
    from . import material_effects
    if source.version != 1 or source.kind not in {'SOURCE', 'GENERATOR', *(k for k, _, _ in material_effects.KINDS)}:
        raise ValueError(f"{source.name}: incompatible effect")
    external = source.anchor_uid and source.anchor_uid not in refs
    if external and not freeze:
        return None
    item = v2.add_effect(target, source.name)
    fields(source, item, EFFECT)
    if external:
        old = source.id_data.paint_stack
        anchor = next((l for l in old.layers if l.uid == source.anchor_uid), None)
        if not anchor:
            raise ValueError(f"{source.name}: missing reference")
        item.frozen = material_anchors.freeze(old, anchor, source.anchor_channel)
    elif source.anchor_uid:
        item.anchor_uid = refs[source.anchor_uid]
    elif source.kind == 'PAINT' and not freeze:
        item.frozen = paint.new_canvas(target.id_data.paint_stack, source.name, white=True)
        item.frozen.pack()
    else:
        item.frozen = image_copy(source.frozen, size)
    item.texture = image_copy(source.texture)
    if source.kind == 'CURVE':
        material_effects.new_curve(item)
        original = material_effects.curve_node(source).mapping
        dest = material_effects.curve_node(item).mapping
        copy_curve(original, dest)
    return item


def copy_curve(original, dest):
    src, dst = original.curves[0], dest.curves[0]
    for i, point in enumerate(src.points):
        if i in (0, len(src.points)-1):
            target = dst.points[0 if not i else -1]
            target.location = point.location
        else:
            target = dst.points.new(*point.location)
        target.handle_type = point.handle_type
    dest.update()


def layer_data(source, layer, freeze, *, size=None):
    from .material_channels import copy_outputs
    fields(source, layer, LAYER)
    copy_outputs(source, layer)
    for output in layer.material_outputs:
        output.image = image_copy(output.image, size)
    for role in v2.ROLES:
        src, dst = (getattr(item, role + "_settings") for item in (source, layer))
        dst.image = image_copy(src.image)
        fields(src, dst, CHANNEL)
        dst.use_pattern_as_mask = src.use_pattern_as_mask
        if freeze:
            dst.baked = image_copy(src.baked, size)
    for role in v2.ROLES:
        src = getattr(source, role + "_settings")
        if src.pattern_source != 'NONE':
            getattr(layer, role + "_settings").pattern_source = src.pattern_source


def capture(block, stack, kind, freeze):
    layers, roles, _, _ = describe(stack, kind, freeze)
    data = block.paint_stack
    data.resolution = stack.resolution
    refs = {}
    root = stack.active.group_uid
    for source in layers:
        layer = data.layers.add()
        layer.uid = uuid4().hex
        if kind == 'smart':
            for group in material_layers.ancestors(source):
                if group.name not in data.groups:
                    dest = data.groups.add()
                    dest.name = group.name
                    dest.uid = group.uid
                    dest.parent_uid = "" if group.uid == root else group.parent_uid
                    fields(group, dest, FOLDER)
                    dest.recipe = group.recipe
                if group.uid == root:
                    break
            layer_data(source, layer, freeze)
            layer.group = source.group
            layer.group_uid = source.group_uid
            if freeze:
                layer.coverage = image_copy(source.coverage) if not source.fill else None
                layer.mask = image_copy(source.mask)
                layer.pigment = image_copy(source.pigment)
        for e in source.effects:
            if kind == 'smart' or e.target == 'MASK':
                effect_data(e, layer, refs, freeze)
        refs[source.uid] = layer.uid
    block["recipe_format"] = 1
    block["recipe_kind"] = kind
    block["recipe_maps"] = ",".join(roles)
    return roles


def swatch(block, stack, kind):
    """Preview the selected source subset in UV space, including its current painted response."""
    layer = stack.active
    if kind == 'mask':
        values = material_eval.effective_mask(stack, layer)[..., None]
    else:
        inputs = material_eval._Inputs(stack, stack.source_object, 1001)
        layers, samples = material_eval._extract(inputs, 'color', 1, selection(stack, kind))
        region = np.s_[:stack.resolution, :stack.resolution]
        samples = {key: pixels.dense() if isinstance(pixels, material_eval.Plane) else pixels[region]
                   for key, pixels in samples.items()}
        material_eval._sample_motifs(layers, samples, region, stack.resolution, 1, 1001)
        values, alpha = material_eval._compose(layers, samples, (stack.resolution, stack.resolution, 3), None)
        values = values + .12 * (1 - alpha)
    i = ((np.arange(256)+.5)*len(values)/256).astype(int)
    rgba = np.ones((256, 256, 4), np.float32)
    rgba[..., :3] = np.clip(values[i[:, None], i], 0, 1) ** (1/2.2)
    native = block.preview_ensure()
    native.image_size = (256, 256)
    native.image_pixels_float[:] = rgba.ravel()
    digest = hashlib.sha256(np.asarray(native.image_pixels[:], dtype='<i4').tobytes()).hexdigest()
    return dict(camera='Source UV', rig='Unlit', settings='256 px', seed=0, sha256=digest)


def save(context, parent, title, kind, freeze=False, *, uid=None, version=1):
    stack = recipe.target(context).active_material.paint_stack
    v2.validate(stack, context.object)
    uid = uid or "custom-" + uuid4().hex
    if not title.strip():
        raise ValueError("Name the asset")
    keep = set(bpy.data.user_map())
    block = bpy.data.materials.new(title.strip())
    try:
        roles = capture(block, stack, kind, freeze)
        catalog = "Material Paint/" + ("Smart Materials" if kind == 'smart' else "Smart Masks")
        with tempfile.TemporaryDirectory(dir=parent) as temp:
            root = Path(temp) / uid
            item = material_pack.write_asset(
                root, uid, kind, block, catalog, version=version, features=[FEATURE], required_maps=roles,
                outputs=list(v2.ROLES) if kind == 'smart' else ['mask'], preview=swatch(block, stack, kind))
            material_pack.build_pack(root, uid=uid, version=version)
            target = Path(parent) / (uid + "-v" + str(version))
            if target.exists():
                raise ValueError("This asset revision already exists")
            root.rename(target)
            return target / item['path']
    finally:
        created = {b for b in set(bpy.data.user_map())-keep if b.id_type in {'MATERIAL', 'NODETREE', 'IMAGE'}}
        if created:
            bpy.data.batch_remove(ids=created)


class MATERIAL_OT_create_smart(bpy.types.Operator):
    """Save an editable folder or mask as a reusable local asset"""
    bl_idname = "material.paint_create_smart"
    bl_label = "Create Smart Asset"

    kind: EnumProperty(items=KINDS, name="Asset")
    name: StringProperty(name="Name")
    directory: StringProperty(name="Library Folder", subtype='DIR_PATH')
    paint: EnumProperty(name="Local Paint", items=[
        ('EXCLUDE', "Exclude", "Keep blank paint canvases and omit external references"),
        ('FREEZE', "Freeze", "Snapshot pixels and external references in source UV space")])

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, 'active_material', None)
        return bool(mat and mat.paint_stack.version == 2 and mat.paint_stack.active)

    def invoke(self, context, _event):
        stack = context.object.active_material.paint_stack
        self.name = (stack.active.group if self.kind == 'smart' else stack.active.name) or "New Asset"
        self.directory = bpy.path.abspath("//") if bpy.data.filepath else str(Path.home())
        return context.window_manager.invoke_props_dialog(self, width=435, confirm_text="Create Asset")

    def draw(self, context):
        box = self.layout
        box.prop(self, "kind")
        box.prop(self, "name")
        box.prop(self, "directory")
        box.prop(self, "paint", expand=True)
        try:
            _, roles, items, local = describe(context.object.active_material.paint_stack, self.kind,
                                               self.paint == 'FREEZE')
            box.label(text="Included", icon='PACKAGE')
            for name in items:
                box.label(text=name, translate=False)
            if roles:
                box.label(text="Bind on apply · " + ", ".join(roles), icon='MESH_DATA')
            if local:
                box.label(text="Freeze in UV space" if self.paint == 'FREEZE' else "Exclude local content",
                          icon='IMAGE_DATA')
                for name in local:
                    box.label(text=name, translate=False)
        except ValueError as ex:
            box.label(text=str(ex), icon='ERROR')

    def execute(self, context):
        try:
            path = save(context, bpy.path.abspath(self.directory), self.name, self.kind, self.paint == 'FREEZE')
        except (ValueError, OSError, RuntimeError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Saved {path}")
        return {'FINISHED'}


classes = (MATERIAL_OT_create_smart,)
