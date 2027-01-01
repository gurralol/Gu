# SPDX-License-Identifier: GPL-2.0-or-later
"""Native local assets. Only versioned predefined effects and numeric image values are consumed."""
import bpy
import numpy as np

from . import material_recipe as recipe, material_shelf_io as io, paint_style

FEATURE = 'material-paint-core-v1'
MAPSET = 'material-paint-maps-v1'
PATTERNS = ('PORES', 'FUR', 'WRINKLE', 'FISH', 'REPTILE', 'HEX', 'VEINS', 'CRACKS',
            'CELLS', 'BARK', 'ROCK', 'WOOD', 'WEAVE', 'DOTS', 'STRIPES', 'CHECKER')


def filter_color(index, rgb, alpha, amount=1., seed=7):
    """Filter straight color on a complete tile. Leave transparent pixels and alpha intact."""
    if not 0 <= amount <= 1:
        raise ValueError("Choose filter strength between 0 and 1")
    if amount == 0:
        return rgb.copy()
    if index == 1:
        out = np.clip((rgb-.045)/.76, 0, 1)
    elif index == 2:
        out = paint_style.palette_map(rgb, (.025, .017, .045), (.43, .14, .065), (1., .86, .47))
    elif index == 3:
        # Toroidal finite differences, including edges between repeating copies.
        level = np.mean(rgb, axis=2, keepdims=True)
        edge = sum(np.abs(level-np.roll(level, 1, axis=a)) for a in range(2))
        out = rgb + (1.-rgb)*np.clip(edge*2.7, 0, 1)
    elif index == 4:
        out = np.square(np.rint(6*np.sqrt(np.maximum(rgb, 0)))/6)
    elif index == 5:
        out = paint_style.surface(rgb, seed, 1., 0.)
    elif index == 6:
        # Raked brush marks. Wrap the footprint and normalize only over painted neighbors.
        weight = np.zeros_like(alpha)
        painted = np.zeros_like(rgb)
        for t in range(-6, 7):
            offset = (t//3, t)
            tap = np.roll(alpha, offset, axis=(0, 1))*(7-abs(t))
            painted += tap*np.roll(rgb, offset, axis=(0, 1))
            weight += tap
        y, x = np.ogrid[:rgb.shape[0], :rgb.shape[1]]
        grain = np.sin(2*np.pi*(x*25/rgb.shape[1] - y*75/rgb.shape[0]) + seed)
        out = np.divide(painted, np.maximum(weight, 1e-8))*(1+.087*grain[..., None])
    else:
        raise ValueError("Unknown paint filter")
    return np.where(alpha > 0, rgb + amount*(out-rgb), rgb).astype(np.float32)


def read_maps(path, item, size):
    with io.temporary_asset(path, item) as block:
        nodes = block.node_tree.nodes
        channels = {n.label: n.image for n in nodes if n.type == 'TEX_IMAGE'}
        if set(channels) != {'color', 'roughness', 'height'}:
            raise ValueError("Repair the material map set")
        result = {'metallic': block.metallic}
        for role, image in channels.items():
            if not image or not image.packed_file:
                raise ValueError(f"Missing embedded {role} map")
            if image.size[:] != (size, size):
                image.scale(size, size)
            pixels = np.empty(size*size*4, np.float32)
            image.pixels.foreach_get(pixels)
            rgba = pixels.reshape(size, size, 4)
            result[role] = rgba[..., :3].copy() if role == 'color' else rgba[..., 0].copy()
    return result


def scalar_map(layer, key, values):
    size = len(values)
    image = bpy.data.images.new(layer.name + ' ' + key.title(), size, size, alpha=True, float_buffer=True)
    image.colorspace_settings.name = 'Non-Color'
    image.alpha_mode = 'CHANNEL_PACKED'
    image.pixels.foreach_set(np.repeat(values[:, :, None], 4, axis=2).ravel())
    image.update()
    image.pack()
    settings = getattr(layer, key + '_settings')
    settings.image = image
    settings.mapping = 'UV'
    settings.uv_map = layer.id_data.paint_stack.uv_map
    settings.pattern = 'IMAGE'
    settings.use_pattern_as_mask = False
    settings.baked = image
    low, high = (0., 1.) if key == 'roughness' else (-.065, .065)
    setattr(layer, 'low_' + key, low)
    setattr(layer, key, high)


def native_maps(context, path, item):
    """Import packed pixels only. The library shader never participates in evaluation."""
    from . import material_designer as md
    mat = context.object.active_material
    size = mat.native_paint.resolution
    tree = md.new(item['title'])
    tree.use_fake_user = False
    images = []
    try:
        with io.temporary_asset(path, item) as block:
            textures = [n for n in block.node_tree.nodes if n.type == 'TEX_IMAGE']
            if len(textures) != 3 or {n.label for n in textures} != {'color', 'roughness', 'height'}:
                raise ValueError("Repair the material map set")
            metal = md.add(tree, 'CONSTANT', Value=block.metallic, x=440, y=-720)
            md.output(tree, metal, 'Value', 'metallic')
            md.expose(metal, 'Value', name="Metallic", minimum=0, maximum=1)
            for i, texture in enumerate(textures):
                role = texture.label
                image = texture.image
                if not image or not image.packed_file or image.source == 'TILED' or image.is_missing:
                    raise ValueError(f"Missing embedded {role} map")
                local = image.copy()
                local.use_fake_user = False
                images.append(local)
                if local.size[:] != (size, size):
                    local.scale(size, size)
                    local.pack()
                source = md.add(tree, 'IMAGE', image=local, x=0, y=-240*i)
                split = md.add(tree, 'SPLIT', x=220, y=-240*i)
                md.link(tree, source, 'Color', split, 'Color')
                if role == 'color':
                    color = md.add(tree, 'COMBINE', x=440, y=-240*i)
                    for key in 'RGB':
                        md.link(tree, split, key, color, key)
                    md.output(tree, color, 'Color', role)
                elif role == 'height':
                    height = md.add(tree, 'REMAP', ToMin=-.065, ToMax=.065, Clamp=False, x=440, y=-240*i)
                    md.link(tree, split, 'R', height, 'Value')
                    md.output(tree, height, 'Value', role)
                else:
                    md.output(tree, split, 'R', role)
        md.apply(context, tree, kind='material')
        return mat
    except Exception:
        if not tree.users:
            bpy.data.node_groups.remove(tree)
        for image in images:
            if not image.users:
                bpy.data.images.remove(image)
        raise


def native_filter(context, title, index):
    from . import material_designer as md
    from .material_style_nodes import SHELF_FILTERS
    tree = md.new(title)
    tree.use_fake_user = False
    try:
        source = md.add(tree, 'SOURCE')
        node = md.add(tree, 'PAINT_PRESET', x=240, Treatment=SHELF_FILTERS[index-1], Seed=7)
        md.link(tree, source, 0, node, 'Color')
        md.output(tree, node, 'Color', 'color')
        md.expose(node, 'Amount')
        md.apply(context, tree, kind='filter')
    except Exception:
        if not tree.users:
            bpy.data.node_groups.remove(tree)
        raise
    return context.object.active_material


def apply(context, path, item, *, insert, resolution):
    from . import material_generators, material_eval
    kind, uid = item['kind'], item['id']
    prefix = 'offline-' + kind + '-'
    if item['features'] == [MAPSET] and kind == 'base':
        # The shader graph is never run. Only read the embedded, labeled map set.
        i = None
    elif (item['features'] == [FEATURE] and uid.startswith(prefix) and
          uid[len(prefix):].isdigit() and len(uid) == len(prefix)+3):
        i = int(uid[-3:])
    else:
        raise ValueError("Unsupported core asset revision")
    if kind in {'mask', 'generator', 'smart'} and 1 <= i <= 6:
        return material_generators.make(context, kind, uid, insert=insert, resolution=resolution)
    if i is not None and (kind not in {'base', 'pattern', 'filter'} or
                          not 1 <= i <= {'base': 12, 'pattern': 16, 'filter': 6}[kind]):
        raise ValueError("Choose an available core material, pattern or filter")
    old = context.object.active_material
    if kind == 'base' and insert and old and old.native_paint.version:
        return native_maps(context, path, item)
    if kind == 'pattern' and insert and old and old.native_paint.version:
        from .material_graph_paint import native_layer
        from .surface_patterns import UV_KEYS
        layer = native_layer(old.native_paint)
        if not layer:
            raise ValueError("Select a native paint layer before inserting")
        key = PATTERNS[i-1]
        effect = key if key in UV_KEYS else 'SURFACE.' + key
        if bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='FILL', name=item['title'],
                                      uid=layer.parent_uid, source_uid=layer.uid, pattern_fill=True,
                                      effect=effect, color=(.75, .75, .75, 1)) != {'FINISHED'}:
            raise ValueError("Cannot insert the shelf pattern")
        return old
    if kind == 'filter' and insert and old and old.native_paint.version:
        return native_filter(context, item['title'], i)
    if kind == 'filter' and not (insert and old and old.paint_stack.active):
        raise ValueError("Select a painted layer to filter")
    with recipe.destination(context, item['title'], insert, resolution) as mat:
        stack = mat.paint_stack
        if kind == 'filter':
            if stack.active_index != len(stack.layers)-1:
                raise ValueError("Select the top layer before filtering the visible color")
            pixels, alpha = material_eval.evaluate(stack, 'color', obj=context.object)
            if not np.any(alpha):
                raise ValueError("Paint some color before applying the filter")
            rgb = pixels / np.maximum(alpha, 1e-8)
            layer = recipe.insert_layer(mat, item['title'], fill=False)
            layer.lock_metallic = layer.lock_roughness = layer.lock_height = True
            layer.coverage.pixels.foreach_set(np.repeat(alpha, 4, axis=2).ravel())
            layer.coverage.update()
            layer.coverage.pack()
            paint_style.store_color(layer, filter_color(i, rgb, alpha))
        elif kind == 'pattern':
            layer = recipe.insert_layer(mat, item['title'])
            layer.low_color, layer.color = (.023,)*3, (.75,)*3
            layer.lock_metallic = layer.lock_roughness = layer.lock_height = True
            layer.color_settings.pattern = PATTERNS[i-1]
            layer.color_settings.use_pattern_as_mask = False
        else:
            channels = read_maps(path, item, stack.resolution)
            layer = recipe.insert_layer(mat, item['title'])
            layer.metallic = channels['metallic']
            paint_style.store_color(layer, channels['color'])
            for role in ('roughness', 'height'):
                scalar_map(layer, role, channels[role])
            mat.diffuse_color = (*channels['color'].mean(axis=(0, 1)), 1.)
    return mat
