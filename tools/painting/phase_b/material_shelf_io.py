# SPDX-License-Identifier: GPL-2.0-or-later
"""Portable, data-only inputs for the first editable material. No source mesh or brush history."""
from contextlib import contextmanager
from pathlib import Path
import tempfile
from uuid import uuid4

import bpy

from . import material_pack

STEEL = "weathered-steel-v1"
EDGE = "convex-wear-v1"
RANGES = {
    'red': (0., 1.), 'green': (0., 1.), 'blue': (0., 1.),
    'wear': (0., 1.), 'dirt': (0., 1.), 'scale': (.01, 100.), 'seed': (0, 16777215),
    'roughness': (0., 1.), 'metallic': (0., 1.), 'height': (-1., 1.), 'noise': (0., 1.),
}


def controls(**values):
    """Make the same scalar inputs available to both the local shelf and the pack validator."""
    if 'color' in values:
        values['red'], values['green'], values['blue'] = values.pop('color')
    return {key: {'min': RANGES[key][0], 'max': RANGES[key][1], 'default': value,
                  'unit': 'scene-linear' if key in {'red', 'green', 'blue'} else 'none'}
            for key, value in values.items()}


def parameters(item, feature, keys):
    if item['features'] != [feature] or set(item['inputs']) != set(keys):
        raise ValueError(f"{item['title']} needs a supported Material Paint recipe")
    result = {}
    for key in keys:
        low, high = RANGES[key]
        value = item['inputs'][key]['default']
        if not low <= value <= high or (key == 'seed' and type(value) is not int):
            raise ValueError(f"Check the {key} value in {item['title']}")
        result[key] = value
    if 'red' in result:
        result['color'] = tuple(result.pop(key) for key in ('red', 'green', 'blue'))
    return result


def write_steel(root, uid, block, settings, **metadata):
    return material_pack.write_asset(
        root, uid, 'smart', block, 'Material Paint/Smart Materials', tags=('Steel', 'Weathering'),
        features=[STEEL], inputs=controls(**settings), outputs=['color', 'metallic', 'roughness', 'height'],
        required_maps=['CURVATURE', 'CAVITY', 'AO'], **metadata)


def save_recipe(context, parent):
    """Write a fresh local pack. Preserve the active file, original material and user catalog."""
    from .material_recipe import read_steel
    from .material_shelf_preview import preview
    mat = context.object and context.object.active_material
    settings = read_steel(mat.paint_stack) if mat else None
    if not settings:
        raise ValueError("Select a material containing Weathered Painted Steel")
    # Blender stores the legal UI minimum .01 as a slightly smaller float32.
    settings['scale'] = max(.01, settings['scale'])
    block = bpy.data.materials.new("Weathered Painted Steel")
    try:
        # The Asset Browser also gets a plain representative finish for the native material.
        block.diffuse_color = (*settings['color'], 1.)
        block.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = block.diffuse_color
        uid = "steel-" + uuid4().hex
        with tempfile.TemporaryDirectory(dir=parent) as temp:
            root = Path(temp) / uid
            item = write_steel(root, uid, block, settings, preview=preview('smart', block, settings))
            material_pack.build_pack(root, uid=uid)
            target = Path(parent) / uid
            root.rename(target)
            return target / item['path']
    finally:
        bpy.data.materials.remove(block)


def steel_from_item(context, item, *, insert, resolution):
    from .material_recipe import apply_steel
    settings = parameters(item, STEEL, ('red', 'green', 'blue', 'wear', 'dirt', 'scale', 'seed'))
    return apply_steel(context, **settings, resolution=resolution, insert=insert)


def apply_recipe(context, path, *, insert=False, resolution=1024):
    """Reconstruct only from versioned parameter values, never append the source object."""
    path = Path(path).resolve()
    root = path.parent.parent.parent
    for item in material_pack.validate_pack(root, app_version=bpy.app.version)['items']:
        if item['kind'] == 'smart' and path == root / item['path']:
            from . import material_smart
            if item['features'] == [material_smart.FEATURE]:
                return material_smart.apply(context, path, item, insert=insert, resolution=resolution)
            if item['features'] == ['material-paint-core-v1']:
                from .material_shelf_core import apply
                return apply(context, path, item, insert=insert, resolution=resolution)
            return steel_from_item(context, item, insert=insert, resolution=resolution)
    raise ValueError("Select the smart material asset in its original pack")


@contextmanager
def temporary_asset(path, item):
    """Read a disposable local copy. Preserve any pre-existing IDs including duplicate names."""
    collection = {'MATERIAL': 'materials', 'IMAGE': 'images', 'WORLD': 'worlds',
                  'NODETREE': 'node_groups'}[item['type']]
    original = set(bpy.data.user_map())
    with bpy.data.libraries.load(str(path), assets_only=True) as (source, dest):
        if item['title'] not in getattr(source, collection):
            raise ValueError("The material asset is missing. Repair the local pack")
        setattr(dest, collection, [item['title']])
    created = set(bpy.data.user_map()) - original
    try:
        block, = getattr(dest, collection)
        if not block or block not in created or not block.asset_data or (
                block.asset_data.get('material_paint_uid') != item['id'] or
                block.asset_data.get('material_paint_kind') != item['kind']):
            raise ValueError("The asset does not match the catalog. Repair the local pack")
        material_pack.dependencies(block)
        yield block
    finally:
        if created:
            bpy.data.batch_remove(ids=created)


def base_values(path, item):
    """The pilot supports plain Principled materials. Never silently flatten a custom graph."""
    with temporary_asset(path, item) as block:
        outputs = block.node_tree.get_output_node('ALL')
        link = outputs.inputs['Surface'].links if outputs else ()
        shader = link[0].from_node if link else None
        if not shader or shader.type != 'BSDF_PRINCIPLED' or any(sock.is_linked for sock in shader.inputs):
            raise ValueError("Use the Asset Browser to assign this custom shader")
        return dict(color=tuple(shader.inputs['Base Color'].default_value[:3]),
                    metallic=shader.inputs['Metallic'].default_value,
                    roughness=shader.inputs['Roughness'].default_value,
                    height=0.)


def equip_alpha(context, path, item):
    brush = context.tool_settings.image_paint.brush
    if not brush or brush.image_brush_type != 'DRAW':
        raise ValueError("Activate a Draw brush to use a brush alpha")
    with temporary_asset(path, item) as source:
        if len(source.tiles) != 1:
            raise ValueError("Select a single-image brush alpha")
        image = source.copy()
        image.asset_clear()
        if not image.packed_file:
            image.pack()
    equip_image(context, image, item)


def equip_image(context, image, item):
    brush = context.tool_settings.image_paint.brush
    texture = bpy.data.textures.new(item['title'], type='IMAGE')
    texture.image = image
    decal = item['kind'] == 'decal'
    anchor = item['kind'] in {'stamp', 'decal'}
    texture.use_alpha = decal
    texture.extension = 'CLIP' if anchor else 'REPEAT'
    local = None
    try:
        # A stamp must not inherit pigment from the previous decal. Remember the
        # Draw brush's stroke method across repeated placements and undo steps.
        prior = brush.get("paint_anchor_method")
        if prior not in brush.bl_rna.properties['stroke_method'].enum_items.keys():
            prior = None
        if brush.library or anchor or prior:
            local = brush.copy()
            name = brush.get("paint_anchor_source", brush.name) if prior else brush.name
            local.name = f"{name} · {item['title']}"
            if not local.asset_data:
                local.asset_mark()
            if anchor:
                local["paint_anchor_method"] = prior or brush.stroke_method
                local["paint_anchor_source"] = name
                local.stroke_method = 'ANCHORED'
            elif prior:
                local.stroke_method = prior
                del local["paint_anchor_method"]
                if "paint_anchor_source" in local:
                    del local["paint_anchor_source"]
            if decal:
                local.texture = texture
                local.texture_slot.map_mode = 'VIEW_PLANE'
                local.mask_texture = None
            else:
                if anchor or prior:
                    local.texture = None
                local.mask_texture = texture
                if anchor:
                    local.mask_texture_slot.mask_map_mode = 'VIEW_PLANE'
            bpy.ops.brush.asset_activate(asset_library_type='LOCAL', relative_asset_identifier='Brush/' + local.name)
        else:
            brush.mask_texture = texture
        chosen = context.tool_settings.image_paint.brush
        if (chosen.texture if decal else chosen.mask_texture) != texture:
            raise ValueError("Select an editable Draw brush before adding an alpha")
    except Exception:
        if local:
            bpy.data.brushes.remove(local)
        bpy.data.textures.remove(texture)
        bpy.data.images.remove(image)
        raise


class LightPreview:
    """A temporary Material Preview studio light. Never change the scene world."""
    def __init__(self, context, path, item):
        if not context.area or context.area.type != 'VIEW_3D':
            raise ValueError("Preview the lighting in a 3D Viewport")
        with temporary_asset(path, item) as world:
            nodes = world.node_tree.nodes if world.node_tree else ()
            images = [n.image for n in nodes if n.type == 'TEX_ENVIRONMENT' and n.image]
            if len(images) != 1 or not images[0].packed_file:
                raise ValueError("Select a world with one packed environment texture")
            image = images[0]
            suffix = {'HDR': '.hdr', 'OPEN_EXR': '.exr', 'PNG': '.png'}.get(image.file_format)
            if not suffix:
                raise ValueError("Use an HDR, OpenEXR or PNG environment texture")
            payload = image.packed_file.data
        self.shading = shading = context.area.spaces.active.shading
        self.lights = context.preferences.studio_lights
        self.light = None
        self.folder = tempfile.TemporaryDirectory()
        self.mode = shading.type
        shading.type = 'MATERIAL'
        self.original = shading.studio_light, shading.use_scene_world
        try:
            file = Path(self.folder.name) / ("preview-" + uuid4().hex[:12] + suffix)
            file.write_bytes(payload)
            self.light = self.lights.load(str(file), 'WORLD')
            if not self.light:
                raise ValueError("Cannot load this preview light")
            shading.use_scene_world = False
            shading.studio_light = self.light.name
        except Exception:
            self.restore()
            raise

    def restore(self):
        try:
            self.shading.studio_light, self.shading.use_scene_world = self.original
            self.shading.type = self.mode
        finally:
            if self.light:
                self.lights.remove(self.light)
                self.light = None
            self.folder.cleanup()
