# SPDX-License-Identifier: GPL-2.0-or-later
"""blender -b --factory-startup --python-exit-code 1 -P tools/painting/brushes.py -- OUTPUT.blend"""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from tips import masks, newer

# Made by thumbnails.py.
THUMBNAILS = Path(__file__).parent / 'thumbnails'


CATALOGS = {
    "Paint": "c3607201-bd4e-5c05-94d5-7e79e00da504",
    "Line": "5b77541b-0ddd-5bcb-b492-8556a7fa1556",
    "Texture": "5c8552c8-b41b-5de1-bdbd-5018ec5d19ea",
    "Blend": "ac7182e0-150f-5a46-88e3-39d2828aeb09",
    "Erase": "0b6a5d1e-7c44-4e0b-9d52-3f1f6a0c8e21",
    "Basic": "5d2f8c70-1b9a-4f63-8a37-c4e9d0b7125f",
    "Tools": "c81e47b3-60d5-4a2c-b7f8-92a3de5f1064",
    "Pixel Art": "e3940a6c-2f7d-4b58-95c1-08d6b47fa93e",
    "Earlier Versions": "9ba61e36-1945-4bd4-91d7-b4a50ee9c6a0",
}

# The library in the order of the plan, with what each brush is for. Soft Blender is
# still the first version, which the tables below CURRENT describe.
LIBRARY = {
    "Paint": {
        'Gouache': "Block in flat, solid color",
        'Oil Paint': "Paint streaky color with visible bristles",
        'Filbert': "Model soft, rounded forms",
        'Palette Knife': "Lay hard, angular planes with a crisp edge",
        'Dry Brush': "Drag broken color over the paint below",
        'Watercolor': "Wash thin color that gathers at the edges",
        'Soft Glaze': "Tint and shade in smooth, see-through layers",
    },
    "Line": {
        'Ink': "Draw solid lines that get thinner with less pressure",
        'Chisel': "Draw calligraphic lines, thick one way and thin the other",
        'Pencil': "Sketch with a grainy line",
        'Edge Highlight': "Pick out edges with a thin, broken highlight",
    },
    "Texture": {
        'Chalk': "Shade with a dusty, grainy stroke",
        'Spatter': "Scatter drops of paint. Press harder for larger ones",
        'Hatching': "Shade with a row of thin strokes. Cross them for a darker tone",
        'Sponge': "Dab on blotchy texture for stone, rust and plaster",
    },
    "Blend": {
        'Soft Blender': "Soften the border between colors",
        'Bristle Blender': "Drag colors into each other in streaks",
        'Wet Paint': "Add color that mixes with the paint below",
        'Smear': "Push colors smoothly along the stroke",
        'Blur': "Soften what is already painted",
    },
    "Erase": {
        'Soft Eraser': "Fade paint out softly",
        'Dry Eraser': "Scratch paint away in streaks",
        'Erase Hard': "Erase cleanly with an even stroke",
        'Erase Hard Pressure': "Erase cleanly, wider with more pressure",
    },
    "Basic": {
        'Paint Soft': "Paint with a soft edge, stronger with more pressure",
        'Paint Soft Pressure': "Paint with a soft edge, stronger and wider with more pressure",
        'Paint Hard': "Paint solid, even strokes",
        'Paint Hard Pressure': "Paint solid strokes, wider with more pressure",
        'Airbrush': "Spray soft color that builds up while you hold still",
    },
    "Tools": {
        'Fill': "Fill the surface with the current color",
        'Clone': "Copy paint from the place of the 3D cursor",
        'Mask': "Protect parts of the surface from other brushes",
    },
    "Pixel Art": {
        'Paint Pixel Art': "Paint exact pixels in the Image Editor",
        'Erase Pixel Art': "Erase exact pixels in the Image Editor",
    },
}

# Brushes of Blender that keep their name and purpose. The originals stay in a file of their own.
STOCK = Path(__file__).resolve().parents[2] / 'assets/brushes/essentials_brushes-mesh_texture.blend'
STANDARD = {
    'Paint Soft': dict(spacing=3, flow=.5, use_opacity_pressure=True, use_build_up=True),
    'Paint Soft Pressure': dict(spacing=3, flow=.5, use_opacity_pressure=True, use_build_up=True),
    'Paint Hard': dict(spacing=4),
    'Paint Hard Pressure': dict(spacing=3),
    'Airbrush': dict(spacing=4, flow=.12, use_flow_pressure=True, use_build_up=True),
    'Erase Hard': dict(spacing=4),
    'Erase Hard Pressure': dict(spacing=3),
    # These have no flow, and pixels need their exact edge.
    'Smear': None, 'Blur': None, 'Fill': None, 'Clone': None, 'Mask': None,
    'Paint Pixel Art': None, 'Erase Pixel Art': None,
}
BLUR = 12
GROUP = {name: group for group, brushes in LIBRARY.items() for name in brushes}


def brush(size, spacing, flow=1, opacity=1, *, kind='DRAW', size_pressure=False, flow_pressure=True, build_up=False,
          rake=False, random=False, strength=1, jitter=0, blend='MIX', **settings):
    return dict(size=size, spacing=spacing, flow=flow, opacity=opacity, kind=kind, size_pressure=size_pressure,
                flow_pressure=flow_pressure, build_up=build_up, rake=rake, random=random, strength=strength,
                jitter=jitter, blend=blend, settings=settings)


CURRENT = {
    'Gouache': brush(48, 4, .92, .97, build_up=True, size_jitter=.05,
                     grain_mapping='CANVAS', grain_strength=.12, grain_scale=.12),
    'Filbert': brush(44, 3, .42, .92, size_pressure=True, build_up=True, rake=True, direction_smoothing=.16,
                     tilt_influence=.18),
    'Dry Brush': brush(60, 4, .96, .96, rake=True, direction_smoothing=.1,
                       grain_mapping='CANVAS', grain_strength=.62, grain_scale=.07, grain_contrast=.70),
    'Oil Paint': brush(56, 5, .97, .97, size_pressure=True, rake=True, direction_smoothing=.13, flow_jitter=.05),
    'Palette Knife': brush(64, 2, size_pressure=True, flow_pressure=False, rake=True, direction_smoothing=.25),
    'Watercolor': brush(76, 6, .30, .62, build_up=True, size_jitter=.10, wet_edges=.85,
                        grain_mapping='CANVAS', grain_strength=.45, grain_scale=.9),
    'Soft Glaze': brush(80, 6, .22, .55, build_up=True),
    'Ink': brush(12, 3, size_pressure=True, flow_pressure=False, start_taper=.05, end_taper=.07, speed_size=.09),
    'Chisel': brush(36, 2, flow_pressure=False, tilt_influence=.32),
    'Pencil': brush(9, 8, .62, .95, build_up=True, tilt_influence=.2, size_jitter=.12,
                    grain_mapping='CANVAS', grain_strength=1, grain_scale=.04, grain_contrast=.68),
    'Edge Highlight': brush(22, 4, .95, .95, size_pressure=True, rake=True, direction_smoothing=.09,
                            grain_mapping='CANVAS', grain_strength=.95, grain_scale=.12, grain_contrast=.75),
    'Chalk': brush(46, 9, .36, .94, build_up=True, size_jitter=.08,
                   grain_mapping='CANVAS', grain_strength=1, grain_scale=.08, grain_contrast=.70),
    'Spatter': brush(84, 34, size_pressure=True, flow_pressure=False, random=True, jitter=.16, size_jitter=.35),
    'Hatching': brush(52, 19, .95, .95, rake=True, direction_smoothing=.4, size_jitter=.10, flow_jitter=.25),
    'Sponge': brush(72, 35, .96, .96, random=True, size_jitter=.22, jitter=.08),
    'Bristle Blender': brush(52, 5, kind='SMEAR', size_pressure=True, rake=True, strength=.85),
    'Wet Paint': brush(54, 7, .20, kind='MIXER', size_pressure=True, rake=True, strength=.8, wet_mix=.72,
                       wet_persistence=.80, wet_paint_radius_factor=.45, grain_mapping='CANVAS',
                       grain_strength=.10, grain_scale=.12),
    'Soft Eraser': brush(64, 6, .22, 1, build_up=True, blend='ERASE_ALPHA'),
    'Dry Eraser': brush(60, 5, .95, .95, rake=True, blend='ERASE_ALPHA', direction_smoothing=.1,
                        grain_mapping='CANVAS', grain_strength=.5, grain_scale=.07, grain_contrast=.7),
}

# What each brush of the first version is called now. Files that use one keep finding it here.
EARLIER = {
    'Flat Bristle': 'Oil Paint',
    'Dry Scumble': 'Dry Brush',
    'Tapered Ink': 'Ink',
    'Crosshatch': 'Hatching',
    'Stipple': 'Spatter',
    'Speckle': 'Spatter',
    'Textured Smudge': 'Bristle Blender',
    'Wet Filbert': 'Wet Paint',
    'Loaded Bristle': 'Wet Paint',
    **{name: name for name in ('Gouache', 'Oil Paint', 'Filbert', 'Palette Knife', 'Dry Brush', 'Watercolor',
                               'Soft Glaze', 'Chisel', 'Edge Highlight', 'Chalk')},
}


def earlier_name(name):
    return name + " (Earlier)" if name in GROUP else name


# Diameter, spacing, strength, pressure size, pressure strength, rake, buildup, description.
PRESETS = {
    'Gouache': (48, 12, .94, False, True, False, False, "Block in opaque color with a broken edge"),
    'Flat Bristle': (55, 9, .88, True, True, True, False, "Turn a broad bristle tip along the stroke"),
    'Dry Brush': (58, 18, .78, False, True, True, False, "Drag separated fibers over underlying color"),
    'Filbert': (42, 7, .82, True, True, True, False, "Model soft forms with a rounded flat tip"),
    'Palette Knife': (64, 15, 1, True, False, False, False, "Cut angular planes with an asymmetric blade"),
    'Soft Glaze': (77, 9, .12, False, True, False, True, "Build translucent gradients with repeated passes"),
    'Chalk': (39, 21, .71, False, True, False, False, "Shade with a grainy powder edge"),
    'Oil Paint': (52, 11, .83, True, True, True, False, "Leave uneven streaks along forms"),
    'Watercolor': (74, 16, .29, False, True, False, False, "Layer translucent broken washes"),
    'Chisel': (35, 7, 1, True, False, False, False, "Draw crisp angled calligraphic strokes"),
    'Tapered Ink': (11, 5, 1, True, False, False, False, "Use pen pressure to taper an opaque line"),
    'Edge Highlight': (24, 6, .86, True, True, True, False, "Pick out a narrow broken highlight"),
    'Crosshatch': (46, 85, .83, True, True, False, False, "Stamp diagonal groups of lines"),
    'Stipple': (48, 47, .86, False, True, False, True, "Build tonal patches from scattered dots"),
    'Speckle': (82, 62, .94, False, True, False, True, "Scatter fine flecks of wear"),
    'Soft Blender': (62, 7, .38, False, True, False, False, "Feather boundaries with a soft round footprint"),
    'Wet Filbert': (52, 9, .65, True, True, True, False, "Pull a long ribbon of wet paint around a form"),
    'Loaded Bristle': (55, 11, .77, True, True, True, False, "Work fresh color into a wet edge with visible fibers"),
    'Dry Scumble': (48, 19, .68, False, True, False, False, "Break a dry layer of color over underlying paint"),
    'Textured Smudge': (44, 8, .63, True, True, True, False, "Drag color through separated fibers"),
}


# Surface pickup, persistence, sample radius, dry pigment, grain strength, scale.
MIXERS = {
    'Soft Blender': (.48, .12, .38, 0, 0, .1),
    'Wet Filbert': (.82, .89, .43, .06, .06, .25),
    'Loaded Bristle': (.56, .64, .5, .42, .16, .08),
    'Dry Scumble': (.24, .26, .33, .77, .68, .035),
}


# Flow, stroke opacity, pressure flow, buildup. Discrete and smear tips retain legacy behavior.
DEPOSITION = {
    'Gouache': (.82, .96, True, True),
    'Flat Bristle': (.76, .93, True, False),
    'Dry Brush': (.93, .78, True, False),
    'Filbert': (.34, .87, True, True),
    'Palette Knife': (1.0, 1.0, False, False),
    'Soft Glaze': (.075, .32, True, True),
    'Chalk': (.74, .78, True, False),
    'Oil Paint': (.65, .92, True, True),
    'Watercolor': (.16, .37, True, True),
    'Chisel': (1.0, 1.0, False, False),
    'Tapered Ink': (1.0, 1.0, False, False),
    'Edge Highlight': (.57, .90, True, True),
}


# Restrained variation preserves the distinct silhouette of each hand-authored tip.
DYNAMICS = {
    'Gouache': dict(size_jitter=.06, flow_jitter=.08, grain_strength=.17, grain_scale=.04),
    'Flat Bristle': dict(direction_smoothing=.11),
    'Dry Brush': dict(direction_smoothing=.07, flow_jitter=.16, grain_strength=.22,
                      grain_scale=.025, grain_mapping='CANVAS'),
    'Filbert': dict(direction_smoothing=.16, tilt_influence=.18, use_tip_pressure=True,
                    tip_flattening=.12),
    'Palette Knife': dict(size_jitter=.045, tip_jitter=.045),
    'Soft Glaze': dict(use_flow_jitter_pressure=True, flow_jitter=.025),
    'Chalk': dict(grain_mapping='CANVAS', grain_strength=.45, grain_scale=.05, size_jitter=.09),
    'Oil Paint': dict(direction_smoothing=.13, flow_jitter=.11, use_flow_jitter_pressure=True),
    'Watercolor': dict(flow_jitter=.16, grain_strength=.19, grain_scale=.21),
    'Chisel': dict(tilt_influence=.32),
    'Tapered Ink': dict(start_taper=.07, end_taper=.09, speed_size=.09),
    'Edge Highlight': dict(direction_smoothing=.09, flow_jitter=.06),
}


def tip_texture(brush, tip, *, rake, random):
    name = brush.name
    image = bpy.data.images.new(name + " Tip", tip.shape[1], tip.shape[0], alpha=False)
    image.colorspace_settings.name = 'Non-Color'
    rgba = np.ones((*tip.shape, 4), dtype=np.float32)
    rgba[:, :, :3] = tip[:, :, None]
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    image.pack()
    image.filepath_raw = "//" + name + " Tip.png"
    texture = bpy.data.textures.new(name + " Mask", type='IMAGE')
    texture.image = image
    texture.extension = 'CLIP'
    texture.use_alpha = False
    brush.mask_texture = texture
    slot = brush.mask_texture_slot
    slot.mask_map_mode = 'VIEW_PLANE'
    slot.use_rake = rake
    if rake:
        # Blender rake adds a quarter turn. These masks run along local X.
        slot.angle = 1.5 * np.pi
    if random:
        slot.use_random = True
        slot.random_angle = np.pi if random is True else random


def publish(brush, group, description):
    brush.asset_mark()
    brush.asset_data.description = description
    brush.asset_data.catalog_id = CATALOGS[group]
    slot = brush.mask_texture_slot
    rotation = "Round" if brush.name in STANDARD else "Rake" if slot.use_rake else "Random" if slot.use_random else "Fixed"
    for tag in ("Stylized Painting", group, rotation):
        brush.asset_data.tags.new(tag)
    picture = THUMBNAILS / (brush.name + ".png")
    if picture.is_file():
        image = bpy.data.images.load(str(picture))
        image.alpha_mode = 'CHANNEL_PACKED'
        assert image.size[:] == (256, 256), picture
        preview = brush.preview_ensure()
        preview.image_size = (256, 256)
        pixels = np.empty(256*256*4, dtype=np.float32)
        image.pixels.foreach_get(pixels)
        preview.image_pixels_float[:] = pixels
        bpy.data.images.remove(image)


def new_brush(name, kind, size, spacing, strength, size_pressure, strength_pressure):
    brush = bpy.data.brushes.new(name, mode='TEXTURE_PAINT')
    brush.image_brush_type = kind
    brush.size = size
    brush.spacing = spacing
    brush.strength = strength
    brush.use_pressure_size = size_pressure
    brush.use_pressure_strength = strength_pressure
    brush.curve_distance_falloff_preset = 'CONSTANT'
    brush.stroke_method = 'SPACE'
    return brush


def make_brush(name, tip):
    options = CURRENT[name]
    mixer = options['kind'] == 'MIXER'
    smear = mixer or options['kind'] == 'SMEAR'
    brush = new_brush(name, 'SMEAR' if smear else 'DRAW', options['size'], options['spacing'], options['strength'],
                      options['size_pressure'], smear or options['flow_pressure'])
    brush.blend = options['blend']
    brush.jitter = options['jitter']
    settings = brush.texture_paint_settings
    settings.use_deposition = mixer or not smear
    if mixer:
        brush.flow = options['flow']
    elif not smear:
        settings.flow, settings.opacity = options['flow'], options['opacity']
        settings.use_flow_pressure = options['flow_pressure']
        settings.use_build_up = settings.use_spacing_compensation = options['build_up']
    for key, value in options['settings'].items():
        setattr(brush if key.startswith('wet_') and key != 'wet_edges' else settings, key, value)
    tip_texture(brush, tip, rake=options['rake'], random=options['random'])
    publish(brush, GROUP[name], LIBRARY[GROUP[name]][name])
    return brush


def make_first(name, tip):
    """A brush as it was in the first version of the library."""
    diameter, spacing, strength, size_pressure, alpha_pressure, rake, buildup, description = PRESETS[name]
    earlier = name in EARLIER
    brush = new_brush(earlier_name(name) if earlier else name,
                      'SMEAR' if name in MIXERS or name == 'Textured Smudge' else 'DRAW',
                      diameter, spacing, strength, size_pressure, alpha_pressure)
    brush.use_accumulate = buildup
    if name in DEPOSITION:
        dep = brush.texture_paint_settings
        dep.use_deposition = True
        dep.flow, dep.opacity, dep.use_flow_pressure, dep.use_build_up = DEPOSITION[name]
        dep.use_spacing_compensation = dep.use_build_up
        for key, value in DYNAMICS[name].items():
            setattr(dep, key, value)
    if name in MIXERS:
        dep = brush.texture_paint_settings
        dep.use_deposition = True
        (brush.wet_mix, brush.wet_persistence, brush.wet_paint_radius_factor,
         brush.flow, dep.grain_strength, dep.grain_scale) = MIXERS[name]
        dep.grain_mapping = 'CANVAS'
    if name in {'Stipple', 'Speckle'}:
        brush.jitter = .23 if name == 'Speckle' else .08
    tip_texture(brush, tip, rake=rake, random=name in {'Stipple', 'Speckle'})
    if earlier:
        publish(brush, "Earlier Versions", "Earlier version of " + EARLIER[name] + ". " + description)
    else:
        publish(brush, GROUP[name], LIBRARY[GROUP[name]][name])
    return brush


def make_standard():
    with bpy.data.libraries.load(str(STOCK)) as (_, target):
        target.brushes = list(STANDARD)
    for name, brush in zip(STANDARD, target.brushes):
        assert brush.name == name, brush.name
        brush.asset_clear()
        if name == 'Blur':
            brush.blur_kernel_radius = BLUR
        if options := STANDARD[name]:
            options = dict(flow=1, opacity=1, use_flow_pressure=False, use_opacity_pressure=False,
                           use_build_up=False) | options
            brush.spacing = options.pop('spacing')
            settings = brush.texture_paint_settings
            settings.use_deposition = True
            settings.use_spacing_compensation = options['use_build_up']
            for key, value in options.items():
                setattr(settings, key, value)
        publish(brush, GROUP[name], LIBRARY[GROUP[name]][name])
    return set(target.brushes)


def write(path):
    brushes = make_standard()
    brushes |= {make_first(name, tip) for name, tip in masks()}
    brushes |= {make_brush(name, tip) for name, tip in masks(newer)}
    groups = {brush.name: next(key for key, uid in CATALOGS.items() if uid == brush.asset_data.catalog_id)
              for brush in brushes}
    assert {name for name, group in groups.items() if group in LIBRARY} == GROUP.keys()
    assert all(groups[name] == group for name, group in GROUP.items())
    assert {earlier_name(name) for name in EARLIER} == groups.keys() - GROUP.keys()
    bpy.data.libraries.write(str(path), brushes, fake_user=True, compress=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(path), assets_only=True) as (source, target):
        assert set(source.brushes) == groups.keys(), source.brushes
        target.brushes = source.brushes
    for brush in target.brushes:
        assert brush.use_paint_image and brush.asset_data.catalog_id == CATALOGS[groups[brush.name]]
        assert groups[brush.name] in brush.asset_data.tags
        if brush.name in CURRENT:
            options = CURRENT[brush.name]
            assert brush.blend == options['blend'] and brush.size == options['size']
            for key, value in options['settings'].items():
                owner = brush if key.startswith('wet_') and key != 'wet_edges' else brush.texture_paint_settings
                actual = getattr(owner, key)
                assert actual == value if isinstance(value, str) else np.isclose(actual, value), (brush.name, key)
        if (THUMBNAILS / (brush.name + ".png")).is_file():
            assert brush.preview.image_size[:] == (256, 256)
        else:
            print("No thumbnail:", brush.name)
        if brush.name in STANDARD:
            assert brush.texture_paint_settings.use_deposition == bool(STANDARD[brush.name])
            assert not brush.mask_texture and brush.texture_paint_settings.grain_strength == 0, brush.name
            continue
        if brush.mask_texture_slot.use_rake:
            assert np.isclose(brush.mask_texture_slot.angle, 1.5 * np.pi)
        image = brush.mask_texture.image
        assert image.packed_file and image.size[:] == (256, 256)
        values = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(values)
        assert np.ptp(values[::4]) > .7, brush.name


if __name__ == '__main__':
    write(Path(sys.argv[sys.argv.index('--')+1]).resolve())
