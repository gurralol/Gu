# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a fresh local collection. Development tools and original signal recipes stay in source control."""
import argparse
import csv
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from types import SimpleNamespace
import uuid

import bpy
import numpy as np
from bl_operators import material_generators as generators, material_recipe as recipe, material_eval
from bl_operators import material_pack as pack, material_shelf_core as core
from bl_operators import material_shelf_preview as views, paint_stack, surface_patterns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import core_art as art
import pilot
import quality
import review_scene as rig
from vocabulary import tags_for
from ledger import read_rows
from sources import register

SOURCES = register(read_rows(HERE / "sources.tsv", delimiter="\t"))

CATALOGS = dict(base='Materials', smart='Smart Materials', mask='Masks', generator='Generators',
                filter='Filters', pattern='Patterns', stamp='Stamps', decal='Decals',
                grunge='Grunge', brush='Brushes', environment='Lighting')


def rows():
    with (HERE/'ledger.csv').open(encoding='utf-8', newline='') as file:
        for record in csv.DictReader(file):
            if record['pack'] == 'offline' and record['kind'] in CATALOGS:
                yield record


def packed(name, data, *, color=False, floating=False):
    height, width = data.shape[:2]
    plane = np.ones((height, width, 4), np.float32)
    plane[:, :, :3] = data[:, :, None] if data.ndim == 2 else data[:, :, :3]
    if data.shape == plane.shape:
        plane[:, :, 3] = data[:, :, 3]
    block = bpy.data.images.new(name, width, height, alpha=True, float_buffer=floating)
    if not color:
        block.colorspace_settings.name = 'Non-Color'
    block.pixels.foreach_set(plane.ravel())
    block.update()
    block.pack()
    return block


def pixels(image):
    w, h = image.size
    plane = np.empty(h*w*4, np.float32)
    image.pixels.foreach_get(plane)
    return plane.reshape(h, w, 4)


def render(stage):
    scene = bpy.context.scene
    scene.cycles.samples = 4
    with tempfile.TemporaryDirectory() as work:
        scene.render.filepath = str(Path(work) / (stage+'.png'))
        scene.render.image_settings.file_format = 'PNG'
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath)
        rgb = pixels(image)[..., :3].copy()
        bpy.data.images.remove(image)
    return rgb


def shader(title, channels):
    block = rig.material(title, channels['color'].mean(axis=(0, 1)), metal=channels['metallic'])
    block.metallic = channels['metallic']
    tree = block.node_tree
    bsdf = tree.nodes['Principled BSDF']
    for i, (role, socket) in enumerate((('color', 'Base Color'), ('roughness', 'Roughness'), ('height', 'Normal'))):
        texture = tree.nodes.new('ShaderNodeTexImage')
        texture.image = packed(title + ' ' + role.title(), channels[role], color=role == 'color',
                               floating=role == 'color')
        texture.label = role
        texture.location = (-890, 360-i*380)
        signal = texture.outputs['Color']
        if role == 'height':
            bump = tree.nodes.new('ShaderNodeBump')
            bump.location = (-520, -245)
            bump.inputs['Distance'].default_value = .018
            tree.links.new(signal, bump.inputs['Height'])
            signal = bump.outputs['Normal']
        tree.links.new(signal, bsdf.inputs[socket])
    return block


def pattern(i, size=1024, seed=7):
    key = core.PATTERNS[i-1]
    settings = SimpleNamespace(kind=key, pattern=key, size=.12, scale=8., seed=seed, angle=0.)
    if key in surface_patterns.UV_KEYS:
        data = paint_stack.pattern_pixels(settings, np.s_[0:size, 0:size], size, 1, 1001)
        return np.broadcast_to(data[:, :, 0], (size, size)).astype(np.float32)
    return np.asarray(surface_patterns.sample_pixels(settings, size, None), np.float32).reshape(size, size, 4)[:, :, 0]


def brush_views(block):
    mask = pixels(block.mask_texture.image)[:, :, 0]
    panel = np.full((1024, 1024, 3), (.13, .145, .16), dtype=np.float32)
    smear = block.image_brush_type == 'SMEAR'
    if smear:
        panel[:, :512] = (.72, .35, .145)
    for row, t, (u, v), pressure in rig.stroke_samples(max(6, int(800 / max(4, block.spacing*1.6)))):
        radius = int(96*(pressure if block.use_pressure_size else 1))
        x, y = round(u*1024), round(v*1024)
        section = np.s_[y-radius:y+radius, x-radius:x+radius]
        coord = np.arange(2*radius)*mask.shape[0]//(2*radius)
        coverage = mask[coord[:, None], coord]*(pressure if block.use_pressure_strength else 1.)
        tint = (.28, .79, .79)
        if smear:
            tint = np.array([.72, .35, .145])*(1.-t)+np.array([.13, .145, .16])*t
        panel[section] += (tint-panel[section])*(coverage*block.strength)[:, :, None]
    original = np.array(block.preview.image_pixels_float[:], dtype=np.float32).reshape(256, 256, 4)
    reference = np.repeat(np.repeat(original[:, :, :3], 4, axis=0), 4, axis=1)
    return views.catalog_views(block, panel, 'Tip footprint and pressure guides', example=reference)


def filter_reference(i):
    x, y = art.grid(1024)
    relief = art.grunge(7, 1024)
    color = np.stack((.09+.58*x, .06+.55*y, .14+.13*relief), axis=2)
    color[(x-.31)**2+(y-.45)**2 < .056] *= [.55, .81, 2.9]
    color[np.abs(y-.68-.14*np.sin(8*x)) < .023] = (.94, .59, .25)
    alpha = np.ones((1024, 1024, 1), np.float32)
    filtered = core.filter_color(i, color, alpha)
    filtered[:, :512] = color[:, :512]
    return np.sqrt(np.clip(filtered, 0, 1))


def generate(row):
    uid, kind, title = row['id'], row['kind'], row['brief']
    i = int(uid[-3:])
    meta = {}
    if kind == 'base':
        channels = art.surface(i)
        stage = 'textile' if i == 11 else 'surface'
        rig.create(stage)
        block = shader(title, channels)
        for obj in bpy.context.scene.objects:
            if obj.type == 'MESH':
                obj.active_material = block
        rgb = render(stage)
        meta.update(features=[core.FEATURE], dimensions_m=[channels['width']]*2, tiling='XY',
                    outputs=['color', 'metallic', 'roughness', 'height'])
        images = views.catalog_views(block, rgb, stage, transform='Cycles AgX', width=channels['width'],
                                    example=quality.grazing(channels['height'], tile_width=channels['width']))
    elif kind in {'smart', 'mask', 'generator'}:
        rig.create('wear', recess=kind in {'mask', 'generator'} and i == 2)
        context = bpy.context
        if kind != 'smart':
            recipe.apply_base(context, resolution=256)
        mat = generators.make(context, kind, uid, resolution=256, insert=False)
        if kind == 'smart':
            color = mat.diffuse_color[:3]
            rgb = render('wear')
            meta.update(outputs=['color', 'metallic', 'roughness', 'height'])
        else:
            signal = material_eval.effective_mask(mat.paint_stack, mat.paint_stack.active, obj=context.object)
            if not np.isfinite(signal).all() or np.ptp(signal) < .001:
                raise ValueError(f"{title} did not respond on the wear test piece")
            color = (.4,)*3
            tree = mat.node_tree
            tex = tree.nodes.new('ShaderNodeTexImage')
            tex.image = packed(title + ' Response', signal)
            emission = tree.nodes.new('ShaderNodeEmission')
            tree.links.new(tex.outputs['Color'], emission.inputs['Color'])
            tree.links.new(emission.outputs['Emission'], tree.get_output_node('ALL').inputs['Surface'])
            context.scene.view_settings.view_transform = 'Standard'
            context.scene.world.node_tree.nodes['Background'].inputs['Color'].default_value = (.035, .035, .035, 1.)
            rgb = render('response')
            meta.update(outputs=['mask'])
        mat.name = "Review object material"
        block = rig.material(title, color)
        meta.update(features=[core.FEATURE], required_maps=list(generators.roles(kind, uid)))
        images = views.catalog_views(block, rgb, 'Beveled bore' if kind == 'smart' else 'Bore response',
                                    transform='Cycles AgX' if kind == 'smart' else 'Grayscale')
    elif kind == 'environment':
        rig.create('lighting')
        scene = bpy.context.scene
        block = scene.world
        block.name = title
        tree = block.node_tree
        env = tree.nodes.new('ShaderNodeTexEnvironment')
        env.image = packed(title+' Radiance', art.lighting(i), floating=True, color=True)
        env.location = (-550, 0)
        tree.links.new(env.outputs['Color'], tree.nodes['Background'].inputs['Color'])
        for obj in scene.objects:
            if obj.type == 'LIGHT':
                obj.hide_render = True
        images = views.catalog_views(block, render('lighting'), 'Chrome and gray', transform='Cycles AgX')
        meta.update(mapping='Equirectangular', tiling='X', outputs=['radiance'])
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if kind == 'brush':
            base = Path(bpy.utils.system_resource('DATAFILES', path='assets'))
            with bpy.data.libraries.load(str(base/'brushes/blendphys_stylized.blend'), assets_only=True) as (_, dst):
                dst.brushes = [title]
            block, = dst.brushes
            block.mask_texture.image.filepath_raw = ''
            # Give this pack its own umbrella catalog while keeping the installed brush intact.
            block.asset_data.catalog_id = str(uuid.UUID(int=0))
            images = brush_views(block)
            meta.update(mapping='View plane', outputs=['stroke'])
        elif kind == 'pattern':
            signal = pattern(i)
            block = rig.material(title, (.5,)*3)
            tree = block.node_tree
            texture = tree.nodes.new('ShaderNodeTexImage')
            texture.location = (-785, 200)
            texture.image = packed(title+' Sample', signal)
            tree.links.new(texture.outputs['Color'], tree.nodes['Principled BSDF'].inputs['Base Color'])
            images = views.catalog_views(block, np.repeat(signal[:, :, None], 3, axis=2), 'Surface pattern')
            meta.update(features=[core.FEATURE], outputs=['color'], mapping='Object' if i <= 12 else 'UV',
                        tiling='NONE' if i <= 12 else 'XY')
        elif kind == 'filter':
            block = rig.material(title, (.36,)*3)
            images = views.catalog_views(block, filter_reference(i), 'Input left, filtered right')
            meta.update(features=[core.FEATURE], outputs=['color'])
        elif kind == 'decal':
            rgba = art.decal(i, 1024)
            block = packed(title, rgba, color=True)
            images = views.catalog_views(block, views.composite(rgba[:, :, :3], rgba[:, :, 3]), 'Cutout')
            meta.update(mapping='View plane', outputs=['color', 'alpha'])
        else:
            signal = art.stamp(i, 1024) if kind == 'stamp' else art.grunge(i, 1024)
            block = packed(title, signal)
            rgb = np.repeat(signal[:, :, None], 3, axis=2)
            if kind == 'stamp':
                rgb = views.composite(np.full_like(rgb, .96), signal)
            images = views.catalog_views(block, rgb, 'Brush alpha' if kind == 'stamp' else 'Tile', seed=7)
            meta.update(mapping='View plane' if kind == 'stamp' else 'UV',
                        tiling='NONE' if kind == 'stamp' else 'XY', outputs=['mask'])
    return block, dict(**meta, **images)


def publish(root, row):
    t = perf_counter()
    uid, kind, title = row['id'], row['kind'], row['brief']
    block, info = generate(row)
    if block.name != title:
        raise ValueError(f"{uid} requested {title} but got {block.name}")
    info['source'] = dict(origin=SOURCES[row['source']]['origin'] if row['source'] else 'original', author=None,
                          record=row['source'] or 'tools/painting/library/core.py',
                          permissions=[], acquired=None, license=None, credit=None, evidence=None)
    info['style'] = 'Stylized' if kind in {'brush', 'filter'} else 'Studio'
    info['version'] = 2 if uid.endswith('-001') and kind in pilot.KINDS else 1
    if uid == 'offline-smart-001':
        from bl_operators import material_shelf_io as io
        for key in ('features', 'required_maps', 'outputs'):
            info.pop(key)
        item = io.write_steel(root, uid, block, pilot.STEEL, **info)
    else:
        tags = tuple(sorted(tags_for(kind, title)))
        item = pack.write_asset(root, uid, kind, block, 'Material Paint/'+CATALOGS[kind], tags=tags, **info)
    print("AUTHORED", uid, title, item['bytes'], round(perf_counter()-t, 3), flush=True)


def main(args):
    if not bpy.app.background or bpy.data.filepath:
        raise ValueError("Use a new --factory-startup background session")
    root = Path(args.output).resolve()
    selected = set(args.kinds or CATALOGS)
    if not selected <= CATALOGS.keys():
        raise ValueError("Unknown asset kind")
    for row in rows():
        if row['kind'] in selected:
            publish(root, row)
    if not args.kinds:
        pack.build_pack(root, uid='paint-core')
        report = pack.validate_pack(root, inspect=True)
        print("PASS local pack", report['counts'], report['payload_bytes'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output')
    parser.add_argument('--kinds', nargs='+', help="Develop only the listed kinds, omit finalization")
    main(parser.parse_args(sys.argv[sys.argv.index('--')+1:]))
