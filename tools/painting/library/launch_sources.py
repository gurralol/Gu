# SPDX-License-Identifier: GPL-2.0-or-later
"""Fixed maps, brush tips, HDR studio lighting and editable layer studies."""
import bpy
import numpy as np
from bl_operators import material_eval as ev, material_generators as gens, material_motifs as motifs
from bl_operators import material_publish as library, material_publish_graph as graphs, material_shelf_core as actions
from bl_operators import material_shelf_preview as views, material_smart

import core
from launch_graphs import make, rgb
import quality
import review_scene as rig


def fixed(row, recipe, evidence):
    kind = row['kind']
    tree = make(row, recipe)
    fields = graphs.evaluate(tree, 512)
    name = row['brief']
    if kind == 'grunge':
        signal = fields['mask'][..., 0]
        if signal.std() < .02:
            raise ValueError(f"{name} lacks contrast")
        evidence['seams'] = quality.seams(signal)
        evidence['frequencies'] = [float(np.diff(quality.repeat(signal, n, 160)).std()) for n in (.5, 3, 9)]
        block = core.packed(name, signal)
        display = np.repeat(np.repeat(signal, 2, axis=0), 2, axis=1)
        return block, dict(outputs=['mask'], tiling='XY', **views.catalog_views(
            block, np.repeat(display[..., None], 3, axis=2), 'Repeating mask'))
    channels = {key: value[..., 0] if value.shape[-1] == 1 else value[..., :3] for key, value in fields.items()}
    evidence['audit'] = quality.audit({(key, 1001): channels[key] for key in ('color', 'height', 'roughness')})
    assert not evidence['audit']['errors']
    evidence['seams'] = {key: quality.seams(channels[key]) for key in ('color', 'height', 'roughness')}
    channels['metallic'] = float(channels['metallic'][0, 0])
    block = core.shader(name, channels)
    tile = graphs.render(fields)
    display = np.repeat(np.repeat(tile, 2, axis=0), 2, axis=1)
    example = quality.grazing(channels['height'], tile_width=tree.size)
    return block, dict(features=[actions.MAPSET], dimensions_m=[float(tree.size)]*2, tiling='XY',
                       outputs=['color', 'metallic', 'roughness', 'height'],
                       **views.catalog_views(block, display, 'Studio tile', width=tree.size,
                                             transform='Studio approximation', example=example))


def lighting(row, recipe, evidence):
    """Equirectangular radiance, a shaped horizon, a row of area lights and a separate rim."""
    title = row['brief']
    sky, earth, key, fill = map(rgb, recipe[0].split())
    count, x, y, w, h, energy, rim, raised = map(float, recipe[1].split())
    v, u = (np.arange(512, dtype=np.float32)[:, None]+.5)/512, (np.arange(1024, dtype=np.float32)+.5)/1024
    wall = np.clip((v-.49)*20 - raised*(1+np.cos(8*np.pi*u)), 0., 1.)
    radiance = (.035 + .5*(earth + wall[..., None]*(np.subtract(sky, earth))))
    radiance *= (.7+.8*v[..., None])
    dx = ((u-x)*count+.5) % 1.-.5
    main = np.exp(-((dx/(w*count))**6 + ((v-y)/h)**6))
    side = np.exp(-((((u-rim+.5) % 1.-.5)/(.5*w+.015))**2 + ((v-.58)/(.35*h+.04))**2))
    radiance += main[..., None]*energy*key + side[..., None]*energy*.33*fill
    radiance = radiance.astype(np.float32)
    assert np.isfinite(radiance).all() and radiance.max() > 2 and radiance.min() > 0
    evidence['range'] = [float(radiance.min()), float(radiance.max())]
    evidence['seams'] = quality.seams(radiance, 'X')
    block = bpy.data.worlds.new(title)
    tree = block.node_tree
    env = tree.nodes.new('ShaderNodeTexEnvironment')
    env.location = (-430, 80)
    env.image = core.packed(title+" Radiance", radiance, color=True, floating=True)
    tree.links.new(env.outputs['Color'], tree.nodes['Background'].inputs['Color'])
    # Two spheres show the incident light and the corresponding sharp reflections.
    axis = (np.arange(1024, dtype=np.float32)+.5)/512.-1
    x = axis[None, :] - np.sign(axis[None, :])*.48
    y = axis[:, None]+.19
    r = (x*x+y*y)/.45**2
    z = np.sqrt(np.maximum(0., 1.-r))
    xx, yy, zz = 2*x*z/.45, 2*y*z/.45, 2*z*z-1.
    s = np.arctan2(xx, zz)/(2*np.pi)+.5
    t = np.arcsin(np.clip(yy, -1., 1.))/np.pi+.5
    mirror = radiance[np.minimum(511, (t*512).astype(int)), (s*1024).astype(int) % 1024]
    diffuse = .2*radiance.mean(axis=(0, 1))*(.36+z+.55*y)[..., None]
    panel = np.where((axis[None, :] < 0)[..., None], mirror, diffuse)
    panel = np.where((r < 1.)[..., None], panel, .037)
    panel[720:] = radiance[np.arange(304)*512//304]
    return block, dict(mapping='Equirectangular', tiling='X', outputs=['radiance'],
                       **views.catalog_views(block, np.sqrt(panel/(1.+panel)), 'Radiance and reflection',
                                             transform='Reinhard'))


def brush(row, recipe, evidence):
    """Author a packed shaped mask and demonstrate a fixed and a pressure-sensitive stroke."""
    profile, footprint, settings = recipe
    key, nx, ny, width, rotation = profile.split()
    rx, ry, power, wear, spray = map(float, footprint.split())
    size, spacing, strength, direction, jitter = settings.split()
    block = bpy.data.brushes.new(row['brief'], mode='TEXTURE_PAINT')
    block.image_brush_type = 'DRAW'
    block.spacing = int(spacing)
    block.size = int(size)
    block.strength = float(strength)
    block.use_pressure_size = True
    block.use_pressure_strength = True
    block.curve_distance_falloff_preset = 'CONSTANT'
    block.use_accumulate = True
    block.stroke_method = 'SPACE'
    block.jitter = float(jitter)
    axis = (np.arange(256, dtype=np.float32)+.5)/128.-1.
    angle = np.deg2rad(float(rotation))
    x = (axis[None, :]*np.cos(angle)+axis[:, None]*np.sin(angle))/rx
    y = (axis[:, None]*np.cos(angle)-axis[None, :]*np.sin(angle))/ry
    rng = np.random.default_rng(8091)
    warp = rng.random(x.shape, dtype=np.float32)-.5
    footprint = np.clip(1.-(x*x+y*y), 0., 1.)**power
    relief = motifs.profile(key.upper(), (x*.5+.5)*int(nx)+spray*warp,
                             (y*.5+.5)*int(ny)+spray*np.flipud(warp), float(width))
    signal = np.clip(footprint*relief*(1.-wear*(.5+warp)), 0., 1.).astype(np.float32)
    assert signal.max() > .2 and not np.any(signal[[0, -1]]) and not np.any(signal[:, [0, -1]])
    tex = bpy.data.textures.new(row['brief']+' Shape', type='IMAGE')
    tex.image = core.packed(row['brief']+' Tip', signal)
    tex.extension, tex.use_alpha = 'CLIP', False
    block.mask_texture = tex
    slot = block.mask_texture_slot
    slot.mask_map_mode = 'VIEW_PLANE'
    slot.use_rake = direction == 'rake'
    if slot.use_rake:
        slot.angle = 1.5*np.pi
    slot.use_random = direction == 'random'
    slot.random_angle = np.pi
    card = np.zeros((1024, 1024), np.float32)
    card[660:916, 384:640] = signal
    for line in (0, 1):
        for cx in range(120, 905, max(4, round(1.85*block.spacing))):
            t = (cx-120)/784
            cy = int(170+line*277+48*np.sin(t*np.pi*2)+rng.normal()*float(jitter)*55)
            cy = max(105, min(cy, 574))
            pressure = .15+.85*np.sin(t*np.pi) if line else 1.
            radius = round(88*pressure)
            i = np.arange(2*radius)*256//(2*radius)
            dab = signal[i[:, None], i]*(block.strength*pressure)
            target = card[cy-radius:cy+radius, cx-radius:cx+radius]
            target[:] += dab*(1.-target)
    evidence['tip'] = float(signal.mean())
    ink = np.array([.88, .795, .61], dtype=np.float32)
    return block, dict(outputs=['stroke'], mapping='View plane',
                       **views.catalog_views(block, .09+card[..., None]*ink, 'Tip and pressure reference'))


def smart(row, recipe, evidence):
    """Capture only the actual layers and their map roles. Neither fixture enters the asset."""
    uid = row['id']
    layers = []
    for line in recipe:
        label, code, rough, metallic, keys, depth = line.split()
        layers.append((label.replace('_', ' '), rgb(code), float(rough), float(metallic),
                       () if keys == '-' else tuple(keys.split('+')), float(depth)))
    gens.SMART[uid] = row['brief'], layers
    evidence['responses'] = {}
    for shape in ('surface', 'wear'):
        rig.create(shape)
        ctx = bpy.context
        mat = gens.make_smart(ctx, uid, False, 256)
        stack = mat.paint_stack
        stack.active_index = len(stack.layers)-1
        painted, alpha = ev.evaluate(stack, 'color', obj=ctx.object)
        assert np.isfinite(painted).all() and np.any(alpha > .2)
        clean = np.array(layers[0][1])
        evidence['responses'][shape] = float(np.mean(abs(painted[alpha[..., 0] > .5]-clean)))
    assert max(evidence['responses'].values()) > 1e-5
    mat.name = 'Local review'
    block = bpy.data.materials.new(row['brief'])
    roles = material_smart.capture(block, stack, 'smart', False)
    assert roles and not block.paint_stack.source_object
    # The reference mesh is lit using the same view and illumination for every recipe.
    settings = bpy.context.scene.render
    settings.resolution_percentage = 50
    image = core.render('wear')
    display = np.repeat(np.repeat(image, 2, axis=0), 2, axis=1)
    uv = np.repeat(np.repeat(np.sqrt(np.clip(painted, 0., 1.)), 4, axis=0), 4, axis=1)
    return block, dict(outputs=['color', 'metallic', 'roughness', 'height'], required_maps=sorted(roles),
                       features=[material_smart.FEATURE], **views.catalog_views(
                           block, display, 'Wear fixture', transform='Cycles AgX', example=uv))
