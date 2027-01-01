# SPDX-License-Identifier: GPL-2.0-or-later
"""Portable, typed recipe data. Never adopt the asset's shader graph or original scene."""
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
import hashlib
import tempfile

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, StringProperty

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
    if source.version != 1 or source.kind not in {'SOURCE', 'GENERATOR', 'MAP', 'FOLDER', *(k for k, _, _ in material_effects.KINDS)}:
        raise ValueError(f"{source.name}: incompatible effect")
    external = source.anchor_uid and source.anchor_uid not in refs
    if external and size is not None:
        raise ValueError(f"{source.name}: missing internal reference")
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


def capture(block, stack, kind, freeze, *, template=False):
    if template:
        layers = list(stack.layers)
        known = set()
        for layer in layers:
            if not layer.uid or layer.uid in known or any(e.anchor_uid and e.anchor_uid not in known
                                                       for e in layer.effects):
                raise ValueError("Invalid local reference in recipe")
            known.add(layer.uid)
        roles = list(filter(None, stack.id_data["recipe_maps"].split(',')))
    else:
        layers, roles, _, _ = describe(stack, kind, freeze)
    data = block.paint_stack
    data.resolution = stack.resolution
    refs = {}
    root = "" if template else stack.active.group_uid
    for source in layers:
        layer = data.layers.add()
        # Keep source IDs inside this detached namespace for the swatch's live pattern lookup.
        # Instantiation creates new IDs and resolves references against those IDs.
        layer.uid = source.uid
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
            layer.paint_rgb = source.paint_rgb
            layer_data(source, layer, freeze)
            layer.group = source.group
            layer.group_uid = source.group_uid
            if freeze:
                layer.coverage = image_copy(source.coverage) if not source.fill else None
                for item in source.canvases:
                    saved = layer.canvases.add()
                    saved.name, saved.image = item.name, image_copy(item.image)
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
    """Preview the included fields in the current UV layout."""
    inputs = material_eval._Inputs(stack, stack.source_object, 1001)
    # Only use captured content. An excluded stroke must not leak into a public thumbnail.
    inputs.layers = list(block.paint_stack.layers)
    inputs.index = {l.uid: i for i, l in enumerate(inputs.layers)}
    if kind == 'mask':
        mask = inputs.effects(inputs.layers[0])
        values = (np.ones((inputs.size, inputs.size), np.float32) if mask is None else mask)[..., None]
    else:
        blank = None
        for layer in inputs.layers:
            if not layer.fill and not layer.coverage:
                if not blank:
                    blank = paint.new_canvas(stack, "Blank Recipe Preview")
                    blank.pack()
                layer.coverage = blank
        layers, samples = material_eval._extract(inputs, 'color', 1)
        for layer in inputs.layers:
            if blank and layer.coverage == blank:
                layer.coverage = None
        region = np.s_[0:stack.resolution, 0:stack.resolution]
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

    revision: BoolProperty(name="Publish Next Revision", options={'SKIP_SAVE'})
    kind: EnumProperty(items=KINDS, name="Asset")
    name: StringProperty(name="Name")
    directory: StringProperty(name="Library Folder", subtype='DIR_PATH')
    paint: EnumProperty(name="Local Paint", items=[
        ('EXCLUDE', "Exclude Paint", "Keep blank paint canvases and omit external references"),
        ('FREEZE', "Freeze Paint", "Snapshot pixels and external references in source UV space")])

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
        if self.previous(context):
            box.prop(self, "revision")
        box.prop(self, "paint", expand=True)
        try:
            _, roles, items, local = describe(context.object.active_material.paint_stack, self.kind,
                                               self.paint == 'FREEZE')
            box.label(text="Included", icon='PACKAGE')
            entries = box.column(align=True)
            entries.scale_y = .9
            for name in items:
                entries.label(text=name, translate=False)
            if roles:
                box.label(text="Bind on apply", icon='MESH_DATA')
                for i in range(0, len(roles), 3):
                    box.label(text=", ".join(r.replace('_', ' ').title() for r in roles[i:i+3]))
            if local:
                box.label(text="Freeze in UV space" if self.paint == 'FREEZE' else "Exclude local content",
                          icon='IMAGE_DATA')
                for name in local:
                    box.label(text=name, translate=False)
        except ValueError as ex:
            box.label(text=str(ex), icon='ERROR')

    def previous(self, context):
        return next((o["smart_base"] for o in owners(context.object.active_material.paint_stack)
                     if o["smart_base"]["recipe_kind"] == self.kind), None)

    def execute(self, context):
        try:
            previous = self.previous(context) if self.revision else None
            if self.revision and not previous:
                raise ValueError("Select an existing recipe to publish a revision")
            path = save(context, bpy.path.abspath(self.directory), self.name, self.kind, self.paint == 'FREEZE',
                        uid=previous["asset_id"] if previous else None, version=previous["revision"]+1 if previous else 1)
        except (ValueError, OSError, RuntimeError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        from .material_shelf import register_library
        try:
            register_library(context, path.parents[2])
        except (ValueError, RuntimeError, OSError) as exc:
            self.report({'WARNING'}, f"Saved in {path.parents[2]}. {exc}")
            return {'FINISHED'}
        self.report({'INFO'}, f"Saved {path}")
        return {'FINISHED'}




def load(path, item):
    """Retain a local reset point made of known data fields, without importing a shader."""
    from .material_shelf_io import temporary_asset
    if item['features'] != [FEATURE] or item['kind'] not in {'mask', 'smart'}:
        raise ValueError("Select an editable Smart Material or Smart Mask recipe")
    with temporary_asset(path, item) as block:
        data = block.paint_stack
        if (block.get("recipe_format") != 1 or block.get("recipe_kind") != item['kind'] or
                not data.layers or data.source_object or data.maps or data.version or
                (item['kind'] == 'mask' and len(data.layers) != 1)):
            raise ValueError("Invalid or newer recipe data")
        local = bpy.data.materials.new(".Recipe · " + item['title'])
        try:
            roles = capture(local, data, item['kind'], True, template=True)
            if set(roles) != set(item['required_maps']):
                raise ValueError("Recipe dependencies changed. Rebuild the asset")
            local["asset_id"] = item["id"]
            local["revision"] = item["version"]
            local["title"] = item["title"]
            return local
        except Exception:
            bpy.data.materials.remove(local)
            raise


@contextmanager
def native_template(context, path, item):
    """Own only the detached recipe, staged fields and temporary native copy."""
    from .material_legacy_import import compile_recipe
    dest = recipe.target(context).active_material
    before = set(bpy.data.user_map())
    try:
        base = load(path, item)
        compiled = compile_recipe(context, base, dest.native_paint.resolution)
    except Exception:
        created = set(bpy.data.user_map()) - before
        if created:
            bpy.data.batch_remove(ids=created)
        raise
    created = set(bpy.data.user_map()) - before
    try:
        yield compiled
    finally:
        bpy.data.batch_remove(ids=created)


def bind(context, stack, base):
    required = base['recipe_maps']
    if required:
        material_generators.bind(context, stack, required.split(','))


def initialize(layer, src, ids, key, *, mask=False):
    from . import paint_style
    stack = layer.id_data.paint_stack
    size = stack.resolution
    if not mask:
        layer_data(src, layer, True, size=size)
        if src.coverage:
            restored = image_copy(src.coverage, size)
            paint.copy_pixels(stack, restored, layer.coverage)
            bpy.data.images.remove(restored)
            layer.coverage.pack()
        from . import material_channel_paint as targets
        for item in src.canvases:
            restored = image_copy(item.image, size)
            targets.add_canvas(layer, item.name, restored)
            bpy.data.images.remove(restored)
        targets.sync_outputs(layer.id_data)
        if src.mask:
            restored = image_copy(src.mask, size)
            paint.add_mask(layer, restored)
            bpy.data.images.remove(restored)
        if src.pigment:
            restored = image_copy(src.pigment, size)
            color = material_eval._read(restored, size, 1001)
            paint_style.store_color(layer, color[..., :3])
            bpy.data.images.remove(restored)
        layer["recipe_instance"] = key
    groups = {}
    for e in src.effects:
        if e.anchor_uid and e.anchor_uid not in ids:
            raise ValueError("Missing or forward reference in recipe")
        attached = effect_data(e, layer, ids, True, size=size)
        if e.mask_group:
            attached.mask_group = groups.setdefault(e.mask_group, uuid4().hex)
        attached["recipe_instance"] = key
    if layer.effects:
        recipe.sync_effects(layer)
    ids[src.uid] = layer.uid


def apply(context, path, item, *, insert, resolution):
    """Use the same staged operation for a shelf drop, browser trial or background insert."""
    mask = item["kind"] == 'mask'
    old = recipe.target(context).active_material
    if mask and (not old or not old.paint_stack.active or old.paint_stack.active.locked):
        raise ValueError("Select an unlocked paint layer")
    key = uuid4().hex
    with recipe.destination(context, item['title'], insert or mask, resolution) as mat:
        base = load(path, item)
        data, stack = base.paint_stack, mat.paint_stack
        bind(context, stack, base)
        if mask:
            src = data.layers[0]
            if not src.effects:
                raise ValueError("Empty Smart Mask")
            start = len(stack.active.effects)
            initialize(stack.active, src, {}, key, mask=True)
            owner = stack.active.effects[start]
        else:
            folders, ids = {}, {}
            for group in data.groups:
                dst = recipe.new_group(stack, group.name)
                fields(group, dst, FOLDER)
                dst.recipe = group.recipe
                dst["recipe_instance"] = key
                folders[group.uid] = dst.name
            roots = [g for g in data.groups if not g.parent_uid]
            if len(roots) != 1:
                raise ValueError("Choose one recipe folder")
            for group in data.groups:
                if group.parent_uid:
                    if group.parent_uid not in folders:
                        raise ValueError("Missing parent in the recipe")
                    stack.groups[folders[group.uid]].parent_uid = stack.groups[folders[group.parent_uid]].uid
            for src in data.layers:
                if src.group_uid not in folders:
                    raise ValueError("Missing layer folder")
                layer = recipe.insert_layer(mat, src.name, group=folders[src.group_uid], paint_rgb=src.paint_rgb,
                                            fill=src.fill)
                initialize(layer, src, ids, key)
            owner = stack.groups[folders[roots[0].uid]]
        owner["smart_base"] = base
        v2.validate(stack, context.object)
    return mat


def owners(stack):
    if stack.active:
        for item in (*material_layers.ancestors(stack.active), *stack.active.effects):
            if item.get("smart_base"):
                yield item


def layout_signature(layer):
    return [(e.kind, bool(e.anchor_uid), e.generator, e.map_role) for e in layer.effects]


def pairs(stack, owner, base):
    """Reject structural conflicts before changing a single value or paint image."""
    key = owner["recipe_instance"]
    mask = base["recipe_kind"] == 'mask'
    if mask != (owner["smart_base"]["recipe_kind"] == 'mask'):
        raise ValueError("Use the same kind of recipe")
    current = [stack.active] if mask else [l for l in stack.layers if l.get("recipe_instance") == key]
    if len(current) != len(base.paint_stack.layers):
        raise ValueError("Layer count changed. Insert a separate copy to compare")
    for layer, src in zip(current, base.paint_stack.layers):
        effects = [e for e in layer.effects if e.get("recipe_instance") == key]
        if ([(e.kind, bool(e.anchor_uid), e.generator, e.map_role) for e in effects] != layout_signature(src)
                or (not mask and (layer.recipe_role != src.recipe_role or layer.paint_rgb != src.paint_rgb))):
            raise ValueError(f"{layer.name} changed structure. Insert separately to keep local work")
        yield layer, src, effects


def differences(stack, owner, base):
    previous = owner["smart_base"]
    yield f"{previous['title']} v{previous['revision']} → {base['title']} v{base['revision']}"
    for layer, src, effects in pairs(stack, owner, base):
        changes = []
        if base["recipe_kind"] == 'smart':
            changes = [k.replace('_', ' ') for k in LAYER if str(getattr(src, k)) != str(getattr(layer, k))]
        for e, item in zip(effects, src.effects):
            if any(str(getattr(e, k)) != str(getattr(item, k)) for k in EFFECT):
                changes.append(e.name)
        if changes:
            yield layer.name + " · " + ", ".join(changes)
    yield "Keep local paint, masks and extra effects"


def update_instance(context, key, action, base=None):
    """Reset, replace or apply a revision on a copy, leaving the previous material recoverable."""
    from . import material_effects
    old = context.object.active_material
    stack = old.paint_stack
    origin = next((o for o in owners(stack) if o.get('recipe_instance') == key), None)
    if not origin:
        raise ValueError("Select a recipe instance")
    previous = origin["smart_base"]
    if action == 'LOCAL':
        del origin['smart_base']
        return old
    if action == 'RESET':
        base = previous
    if not base:
        raise ValueError("Select a recipe")
    if action == 'UPDATE' and (base['asset_id'] != previous['asset_id'] or base['revision'] <= previous['revision']):
        raise ValueError("Select a newer revision of this asset or choose Replace")
    list(pairs(stack, origin, base))
    with recipe.destination(context, old.name, True, stack.resolution) as mat:
        stack = mat.paint_stack
        owner = next(o for o in owners(stack) if o.get('recipe_instance') == key)
        bind(context, stack, base)
        mask = base["recipe_kind"] == 'mask'
        if not mask:
            groups = [g for g in stack.groups if g.get('recipe_instance') == key]
            if len(groups) != len(base.paint_stack.groups):
                raise ValueError("Folder layout changed. Insert separately")
            for target, src in zip(groups, base.paint_stack.groups):
                fields(src, target, FOLDER)
                target.recipe = src.recipe
        ids = {}
        for layer, src, effects in pairs(stack, owner, base):
            if not mask:
                layer.material_outputs.clear()
                layer_data(src, layer, True, size=stack.resolution)
            for dst, e in zip(effects, src.effects):
                fields(e, dst, (k for k in EFFECT if k != 'mask_group'))
                if dst.kind == 'CURVE':
                    material_effects.new_curve(dst)
                    copy_curve(material_effects.curve_node(e).mapping, material_effects.curve_node(dst).mapping)
                if dst.kind != 'PAINT':
                    dst.frozen = image_copy(e.frozen, stack.resolution)
                dst.texture = image_copy(e.texture)
                if e.anchor_uid:
                    if e.anchor_uid not in ids:
                        raise ValueError("Reference order changed")
                    dst.anchor_uid = ids[e.anchor_uid]
            ids[src.uid] = layer.uid
            recipe.sync_effects(layer)
        owner["smart_base"] = base
        v2.validate(stack, context.object)
    return mat


def from_path(path):
    path = Path(path).resolve()
    if len(path.parents) >= 3 and path.name == "asset.blend":
        root = path.parents[2]
        data = material_pack.validate_pack(root, app_version=bpy.app.version)
        for item in data["items"]:
            if path == root / item["path"]:
                return load(path, item)
    raise ValueError("Select asset.blend inside a local recipe pack")


class MATERIAL_OT_smart_instance(bpy.types.Operator):
    """Preview and apply a recipe change, retaining local paint"""
    bl_idname = "material.paint_instance"
    bl_label = "Edit Smart Asset"
    bl_options = {'UNDO'}

    key: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    action: EnumProperty(items=[('RESET', "Reset", ""), ('LOCAL', "Make Local", ""),
                                ('UPDATE', "Update", ""), ('REPLACE', "Replace", "")])
    filepath: StringProperty(name="Asset", subtype='FILE_PATH', options={'SKIP_SAVE'})

    def owner(self, context):
        stack = context.object.active_material.paint_stack
        return next((o for o in owners(stack) if o['recipe_instance'] == self.key), None)

    def invoke(self, context, _event):
        if not self.owner(context):
            return {'CANCELLED'}
        self.check(context)
        return context.window_manager.invoke_props_dialog(self, width=440, confirm_text=self.action.title())

    def check(self, context):
        owner = self.owner(context)
        if not owner:
            return False
        temp = None
        try:
            base = owner["smart_base"]
            if self.action in {'UPDATE', 'REPLACE'}:
                temp = base = from_path(bpy.path.abspath(self.filepath))
            self._changes = list(differences(context.object.active_material.paint_stack, owner, base))
        except (ValueError, RuntimeError, OSError) as exc:
            self._changes = [str(exc)]
        finally:
            if temp:
                bpy.data.materials.remove(temp)
        return True

    def draw(self, context):
        if self.action == 'LOCAL':
            self.layout.label(text="Keep these edits and disconnect the recipe?")
            return
        if self.action in {'UPDATE', 'REPLACE'}:
            self.layout.prop(self, "filepath")
        for line in getattr(self, "_changes", ()):
            self.layout.label(text=line, translate=False)

    def execute(self, context):
        base = None
        try:
            if self.action in {'UPDATE', 'REPLACE'}:
                base = from_path(bpy.path.abspath(self.filepath))
            update_instance(context, self.key, self.action, base)
        except (RuntimeError, ValueError, OSError) as exc:
            if base and not base.users:
                bpy.data.materials.remove(base)
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_instances(layout, stack):
    for owner in owners(stack):
        base = owner["smart_base"]
        box = layout.box()
        box.label(text=f"{base['title']} · v{base['revision']}", icon='ASSET_MANAGER', translate=False)
        for row in (('RESET', 'LOCAL'), ('UPDATE', 'REPLACE')):
            buttons = box.row(align=True)
            for action in row:
                op = buttons.operator("material.paint_instance", text="Make Local" if action == 'LOCAL' else action.title())
                op.action, op.key = action, owner["recipe_instance"]


classes = (MATERIAL_OT_create_smart, MATERIAL_OT_smart_instance)
