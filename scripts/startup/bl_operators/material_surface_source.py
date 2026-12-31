# SPDX-License-Identifier: GPL-2.0-or-later
"""Nondestructive surface sources. Replacing buffers leaves Blender's undo image intact."""
import json

import bpy
import numpy as np

from . import material_recipe, paint_stack, material_surface_mesh as surf, material_surface_paths as paths


from . import material_surface_projection as projection, material_surface_clone as clone
from . import material_surface_stamps as stamps, material_surface_trails as trails


LABELS = {'STITCHES': "Stitches", 'RIBBON': "Ribbon", 'DECAL': "Decal"}
IMAGE_TOOLS = {'DECAL', 'PROJECTION'}
CHANNELS = ('use_color', 'use_roughness', 'use_metallic', 'use_height')
FIELDS = {'STITCHES': ('width', 'spacing', 'twist', 'taper', 'closed', 'smooth')}
FIELDS['RIBBON'] = ('width', 'profile', 'taper', 'cap', 'closed', 'smooth', 'stripe', 'spacing', 'phase')
FIELDS['DECAL'] = ('width', 'scale', 'rotation', 'depth', 'angle', 'wrap', 'opacity', *CHANNELS)
RENDER = {'STITCHES': paths.paint_stitches, 'RIBBON': paths.paint_ribbon, 'DECAL': projection.paint_decal}


LABELS['PROJECTION'] = "Projection"
FIELDS['PROJECTION'] = ('scale', 'rotation', 'flip_x', 'flip_y', 'lock_view', 'reference_opacity',
                        'stencil', 'invert', 'opacity')
RENDER['PROJECTION'] = projection.paint_projection


LABELS['CLONE'] = "Clone"
FIELDS['CLONE'] = ('source_layer', 'width', 'opacity')
RENDER['CLONE'] = clone.paint_clone


LABELS['STAMP'] = "Material Stamp"
FIELDS['STAMP'] = ('mark', 'width', 'rotation', 'tint', 'relief', 'pressure_height', 'opacity')
RENDER['STAMP'] = stamps.paint


LABELS['TRAILS'] = "Particle Trails"
FIELDS['TRAILS'] = ('trail', 'particles', 'steps', 'seed', 'field', 'travel', 'turbulence', 'width', 'opacity')
RENDER['TRAILS'] = trails.paint


def bind_raster(layer, images):
    from . import material_channels, material_flatten
    normal = images.pop('normal', None)
    if normal:
        item = layer.material_outputs.get('normal') or material_channels.add_output(layer, 'normal')
        item.source = 'IMAGE'
        item.enabled = True
        item.image = normal
    elif 'normal' in layer.material_outputs:
        layer.material_outputs['normal'].enabled = False
    if layer.raster:
        for node in layer.id_data.node_tree.nodes:
            if node.get("paint_uid") == layer.uid and node.get("paint_role", "").startswith("raster_"):
                node.image = images[node.get("paint_role")[7:]]
    else:
        material_flatten.connect(layer, images)


def description(layer):
    if not layer or not layer.get('gu_surface_tool'):
        raise ValueError("Select an editable surface layer")
    try:
        data = json.loads(layer['gu_surface_data'])
        if data['version'] != 1 or data['tool'] not in RENDER:
            raise ValueError
        return data
    except (ValueError, KeyError, TypeError):
        raise ValueError("Restore a supported surface layer source") from None


def settings(opt):
    return {key: list(getattr(opt, key)) if key in {'tint', 'field'} else getattr(opt, key)
            for key in FIELDS[opt.tool]}


def create(obj, surface, handles, options, tool, layer=None, *, image=None):
    """Render into detached images before inserting or changing the layer."""
    stack = obj.active_material.paint_stack if layer is None else layer.id_data.paint_stack
    mat = stack.id_data
    surf.target(obj, mat)
    if not paint_stack.principled(mat):
        raise ValueError("Restore the managed Principled shader")
    if layer and (layer.locked or layer.coverage.get('_gu_history')):
        raise ValueError("Unlock the target and use an unrecorded surface source")
    label = LABELS[tool]
    data = json.dumps(dict(version=1, handles=handles, options=options, tool=tool), allow_nan=False)
    if 'use_color' in options and not any(options[name] for name in CHANNELS):
        raise ValueError("Enable at least one material channel")
    source_image = image
    if tool in IMAGE_TOOLS:
        options = dict(options, _pixels=projection.linear(image))
    snapshot = {}
    fresh = False
    if tool == 'CLONE':
        snapshot, fresh = clone.snapshot(stack, options['source_layer'], layer)
        options = dict(options, _snapshot=snapshot)
    images = {}
    seen = False
    try:
        for tile in paint_stack.tile_numbers(stack):
            fields = RENDER[tool](surface, stack, tile, handles, options)
            alpha = fields['coverage']
            seen |= bool(alpha.max() > 0)
            for role, value in fields.items():
                if role not in images:
                    images[role] = paint_stack.new_canvas(stack, f"{label} {role.title()}", floating=role != 'coverage')
                    if role != 'coverage':
                        images[role].alpha_mode = 'CHANNEL_PACKED'
                rgba = np.ones((*alpha.shape, 4), np.float32)
                if role == 'coverage':
                    rgba[..., 3] = value
                elif value.ndim == 3 and value.shape[2] == 4:
                    rgba = value
                else:
                    rgba[..., :3] = value if value.ndim == 3 else value[..., None]
                paint_stack.tile_buffer(images[role], tile).pixels.foreach_set(rgba.ravel())
        if not seen:
            raise ValueError("No visible texels. Increase width or use a larger canvas")
        for image in images.values():
            image.update()
            image.pack()
    except Exception:
        if fresh:
            for image in snapshot.values():
                bpy.data.images.remove(image)
        for image in images.values():
            bpy.data.images.remove(image)
        raise
    if not layer:
        layer = material_recipe.insert_layer(mat, label, fill=False)
        layer.color = (.76, .47, .12)
        layer.height = .045
        if tool == 'TRAILS':
            if options['trail'] in {'CRACK', 'IMPACT'}:
                layer.color, layer.height = (.06, .038, .025), -.075
            else:
                layer.color, layer.height, layer.roughness = (.17, .24, .27), .012, .1
    canvas = next(n for n in mat.node_tree.nodes if n.get('paint_uid') == layer.uid and
                  n.get('paint_role') == 'canvas')
    layer.coverage = canvas.image = images.pop('coverage')
    if tool in IMAGE_TOOLS:
        layer.surface_image = source_image
    if tool == 'PROJECTION' and options['stencil'] and layer.pigment:
        node = next(n for n in mat.node_tree.nodes if n.get('paint_uid') == layer.uid and
                    n.get('paint_role') == 'pigment')
        mat.node_tree.nodes.remove(node)
        layer.pigment = None
    if 'pigment' in images:
        tree = mat.node_tree
        owned = {n.get('paint_role'): n for n in tree.nodes if n.get('paint_uid') == layer.uid}
        node = owned.get('pigment')
        if not node:
            mix = owned['color']
            node = paint_stack.layer_node(tree, layer, "ShaderNodeTexImage", "pigment",
                                          (mix.location.x-620, mix.location.y+400))
            tree.links.new(node.outputs['Color'], mix.inputs[7])
        layer.pigment = node.image = images.pop('pigment')
    if images:
        bind_raster(layer, images)
    if fresh:
        for key in list(layer.keys()):
            if key.startswith('gu_clone_'):
                del layer[key]
        for role, snapshot_image in snapshot.items():
            layer['gu_clone_'+role] = snapshot_image
        layer['gu_clone_name'] = options['source_layer']
    if 'opacity' in options:
        layer.opacity = options['opacity']
    if 'use_color' in options:
        for role in paint_stack.CHANNELS:
            setattr(layer, 'lock_'+role, not options['use_'+role])
    layer['gu_surface_tool'] = tool
    layer['gu_surface_data'] = data
    mat.update_tag()
    return layer


def rebuild(obj, layer):
    data = description(layer)
    with surf.geometry(obj, bpy.context.evaluated_depsgraph_get()) as mesh:
        return create(obj, surf.Surface(obj, mesh), data['handles'], data['options'], data['tool'], layer,
                      image=layer.surface_image)
