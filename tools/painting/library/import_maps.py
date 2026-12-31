# SPDX-License-Identifier: GPL-2.0-or-later
"""Prepare original PBR maps for a local asset. Run with Blender -b -P import_maps.py -- --help."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

import bpy
import numpy as np


ALIASES = {
    'color': ('basecolor', 'base_color', 'albedo', 'diffuse', 'diff', 'color', 'colour'),
    'roughness': ('roughness', 'rough'), 'metallic': ('metalness', 'metallic', 'metal'),
    'ao': ('ao', 'occlusion', 'ambient_occlusion', 'ambientocclusion'),
    'opacity': ('opacity', 'alpha'), 'height': ('height', 'displacement', 'disp'),
    'emission': ('emission', 'emissive'),
    'normal_gl': ('normalgl', 'normal_gl', 'opengl', 'normal_opengl', 'nor_gl'),
    'normal_dx': ('normaldx', 'normal_dx', 'directx', 'normal_directx', 'nor_dx'),
    'orm': ('orm', 'arm', 'occlusionroughnessmetallic'),
    'rma': ('rma',), 'mra': ('mra',),
}
PACKED = {'orm': ('ao', 'roughness', 'metallic'), 'rma': ('roughness', 'metallic', 'ao'),
          'mra': ('metallic', 'roughness', 'ao')}


def identify(path, confirmed=None):
    """Treat an unqualified normal, generic mask or unknown packed order as ambiguous."""
    parts = re.split(r'[._\s-]+', Path(path).stem.lower())
    tile = int(parts.pop()) if re.fullmatch(r'1\d{3}|2000', parts[-1]) else 1001
    if not 1001 <= tile <= 2000:
        raise ValueError(f"{path.name} has an invalid tile number")
    name = '_' + '_'.join(parts)
    found = {role for role, aliases in ALIASES.items() if any(name.endswith('_'+s) for s in aliases)}
    if confirmed is not None:
        if confirmed not in ALIASES:
            raise ValueError("Choose a map role from " + ', '.join(ALIASES))
        return confirmed, tile
    # A sequence of channel labels may describe a packed map in an unknown order.
    previous = {role for role, aliases in ALIASES.items() if len(parts) > 1 and parts[-2] in aliases}
    if len(found) != 1 or previous - found:
        raise ValueError(f"Confirm the role of {path.name} with --confirm '{path.name}=ROLE'. "
                         "Choose from " + ', '.join(ALIASES))
    return found.pop(), tile


def load_pixels(path, role, source_space=None):
    """Blender performs the one color conversion to the active scene-linear space."""
    source = bpy.data.images.load(str(path), check_existing=False)
    scene = bpy.data.scenes.new("Map conversion")
    try:
        if role not in {'color', 'emission'}:
            source.colorspace_settings.name = 'Non-Color'
            source.alpha_mode = 'CHANNEL_PACKED'
        elif source_space:
            source.colorspace_settings.name = source_space
        space = source.colorspace_settings.name
        output = scene.render.image_settings
        output.file_format = 'OPEN_EXR'
        output.color_depth = '32'
        output.color_mode = 'RGBA'
        with tempfile.TemporaryDirectory() as work:
            temp = str(Path(work) / 'linear.exr')
            source.save_render(temp, scene=scene)
            linear = bpy.data.images.load(temp, check_existing=False)
            try:
                w, h = linear.size
                if not w or not h:
                    raise ValueError("Empty map " + path.name)
                rgba = np.empty(w*h*4, dtype=np.float32)
                linear.pixels.foreach_get(rgba)
                rgba = rgba.reshape(h, w, 4)
            finally:
                bpy.data.images.remove(linear)
        if role in {'color', 'emission'}:
            alpha = rgba[:, :, 3:]
            np.divide(rgba[:, :, :3], alpha, out=rgba[:, :, :3], where=alpha > 1e-8)
        return rgba, space
    finally:
        bpy.data.scenes.remove(scene)
        bpy.data.images.remove(source)


def split(role, pixels):
    if role in PACKED:
        return {key: pixels[:, :, i] for i, key in enumerate(PACKED[role])}
    if role in {'normal_gl', 'normal_dx'}:
        n = 2*pixels[:, :, :3] - 1
        if role == 'normal_dx':
            n[:, :, 1] *= -1
        length = np.linalg.norm(n, axis=2, keepdims=True)
        if np.any(length < .01):
            raise ValueError("Normal map has undefined zero vectors")
        return {'normal': .5 + .5*n/length}
    if role in {'color', 'emission'}:
        return {role: pixels}
    return {role: pixels[:, :, 0]}


def read(paths, confirmed=None, source_space=None):
    assignments, records, maps = [], [], {}
    for path in paths:
        path = Path(path)
        key, tile = identify(path, (confirmed or {}).get(path.name))
        for role in PACKED.get(key, ('normal' if key.startswith('normal_') else key,)):
            if (role, tile) in assignments:
                raise ValueError(f"Conflicting {role} maps for tile {tile}. Select one source")
            assignments.append((role, tile))
        records.append(dict(path=path, role=key, tile=tile))
    for record in records:
        path = record.pop('path')
        image, space = load_pixels(path, record['role'], source_space)
        for key, pixels in split(record['role'], image).items():
            maps[key, record['tile']] = pixels
        record.update(source=path.name, color_space=space, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    return maps, records


def prepare(args):
    from quality import audit
    source = [Path(p).resolve() for p in args.maps]
    dest = Path(args.output).resolve()
    if dest.exists():
        raise FileExistsError("Choose a fresh output directory")
    confirmed = {}
    for entry in args.confirm:
        name, sep, role = entry.rpartition('=')
        if not sep or name in confirmed or name not in {p.name for p in source}:
            raise ValueError("Confirm each ambiguous filename once using filename=role")
        confirmed[name] = role
    maps, records = read(source, confirmed, args.color_space)
    review = audit(maps, tiles=getattr(args, 'tiles', None))
    if review['errors']:
        raise ValueError("Check maps before import. " + " / ".join(review['errors']))
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        stage = Path(temp) / 'maps'
        stage.mkdir()
        for (role, tile), array in sorted(maps.items()):
            np.save(stage / f'{role}.{tile}.npy', array, allow_pickle=False)
        settings = dict(inputs=records, color_space='scene-linear', normal='OPENGL', alpha='STRAIGHT', audit=review)
        (stage/'sources.json').write_text(json.dumps(settings, indent=2), encoding='utf-8')
        stage.rename(dest)
    print(f"Imported {len(maps)} channel maps to {dest}")


if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).parent))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('maps', nargs='+')
    parser.add_argument('--output', required=True, help="Fresh working directory for normalized float32 arrays")
    parser.add_argument('--color-space', help="Blender input space for color and emission (default from file)")
    parser.add_argument('--tiles', nargs='+', type=int, help="Expected UDIM set, for example 1001 1011")
    parser.add_argument('--confirm', action='append', default=[], metavar='filename=role',
                        help="Resolve ambiguous channels, for example wall_normal.png=normal_dx")
    prepare(parser.parse_args(sys.argv[sys.argv.index('--')+1:]))
