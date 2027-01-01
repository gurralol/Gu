# SPDX-License-Identifier: GPL-2.0-or-later
"""Editable filter graphs built from the same treatments as Paint Style."""

from math import degrees, radians

import numpy as np

from . import paint_style as style
from .material_nodes import operation, param
from .material_sources import reserve


_COLOR = ('COLOR', (.18, .18, .18, 1.))
_OUTPUT = {'Color': 'COLOR'}
_ORIGINAL = ('COLOR', None)
_ANGLE = param(25., -180., 180., "°")
_SEED = param(17, 0, 1000000)
_CATEGORY = "Painterly"


def intensity(n):
    return param(float(n), 0., 1.)


def parts(inputs):
    rgba = inputs['Color']
    return rgba[..., :3], rgba[..., 3:]


def result(rgb, alpha):
    return {'Color': np.concatenate((rgb, alpha), axis=-1, dtype=np.float32)}


@operation('PAINT_TONES', "Simplify Tones", _CATEGORY, inputs={'Color': _COLOR}, outputs=_OUTPUT,
           params={'Contrast': param(1.1, 0., 3.), 'Simplify': intensity(.35), 'Bands': param(12, 2, 64)})
def tones(ctx, inputs, p):
    """Adjust contrast around middle gray and simplify similar colors into perceptual bands."""
    reserve(ctx, 112)
    rgb, alpha = parts(inputs)
    paint = np.maximum(0., .18 + (rgb-.18)*p['Contrast'])
    if p['Simplify']:
        paint += p['Simplify']*(style.simplify(paint, alpha, p['Bands'])-paint)
    return result(paint, alpha)


@operation('PAINT_MARKS', "Bristle Marks", _CATEGORY, inputs={'Color': _COLOR, 'Original': _ORIGINAL},
           outputs=_OUTPUT, params={'Amount': intensity(.65), 'Width': param(9, 2, 96, "px"),
                                    'Direction': _ANGLE, 'Seed': _SEED})
def marks(ctx, inputs, p):
    """Lay broken strokes along the original image's contours with a fallback angle in flat areas."""
    reserve(ctx, 104)
    rgb, alpha = parts(inputs)
    if not p['Amount']:
        return result(rgb, alpha)
    guide = inputs['Original'] if inputs['Original'] is not None else inputs['Color']
    angle = radians(p['Direction'])
    if min(ctx.height, ctx.width) < 2:
        angles = np.full((ctx.height, ctx.width), angle, np.float32)
    else:
        angles = style.orientation(guide[..., :3], guide[..., 3:], angle)
    strokes = style.brushwork(rgb, alpha, angles, p['Width'], ctx.seed+p['Seed'])
    return result(rgb+p['Amount']*(strokes-rgb), alpha)


@operation('PAINT_DETAIL', "Restore Detail", _CATEGORY, inputs={'Color': _COLOR, 'Original': _ORIGINAL},
           outputs=_OUTPUT, params={'Protect': intensity(.7)})
def detail(ctx, inputs, p):
    """Bring back narrow lines and silhouette detail from the original image."""
    reserve(ctx, 112)
    rgb, alpha = parts(inputs)
    source = inputs['Original']
    if source is None:
        raise ValueError("Connect the image to preserve to Original")
    if p['Protect']:
        mask = style.detail_mask(source[..., :3], source[..., 3:])
        rgb = rgb+p['Protect']*mask*(source[..., :3]-rgb)
    return result(rgb, alpha)


@operation('PAINT_PALETTE', "Three-Tone Palette", _CATEGORY, outputs=_OUTPUT,
           inputs={'Color': _COLOR, 'Shadows': ('COLOR', (.02, .03, .08, 1.)),
                   'Midtones': ('COLOR', (.42, .18, .09, 1.)), 'Lights': ('COLOR', (1., .84, .5, 1.))},
           params={'Amount': intensity(.75)})
def palette(ctx, inputs, p):
    """Recolor perceptual luminance with three editable colors or textures."""
    reserve(ctx, 96)
    rgb, alpha = parts(inputs)
    if p['Amount']:
        colors = (inputs[name][..., :3] for name in ('Shadows', 'Midtones', 'Lights'))
        rgb = rgb+p['Amount']*(style.palette_map(rgb, *colors)-rgb)
    return result(rgb, alpha)


@operation('PAINT_FINISH', "Paper and Canvas", _CATEGORY, outputs=_OUTPUT, inputs={'Color': _COLOR},
           params={'Grain': intensity(.45), 'Weave': intensity(.1), 'Seed': _SEED})
def finish(ctx, inputs, p):
    """Add paper tooth and woven threads without changing the coverage."""
    reserve(ctx, 72)
    rgb, alpha = parts(inputs)
    return result(style.surface(rgb, ctx.seed+p['Seed'], p['Grain'], p['Weave']), alpha)


@operation('PAINT_FIBERS', "Directional Grain", _CATEGORY, outputs=_OUTPUT, inputs={'Color': _COLOR},
           params={'Strength': intensity(.42), 'Angle': _ANGLE, 'Pitch': param(6., 1., 64., 'px'), 'Seed': _SEED})
def fibers(ctx, inputs, p):
    """Paint broken fibers at a chosen angle in texture space."""
    reserve(ctx, 72)
    rgb, alpha = parts(inputs)
    angle = radians(p['Angle'])
    rows, cols = np.ogrid[:ctx.height, :ctx.width]
    u, v = cols.astype(np.float32)/p['Pitch'], rows.astype(np.float32)/p['Pitch']
    c, s = np.float32(np.cos(angle)), np.float32(np.sin(angle))
    along, across = u*c+v*s, v*c-u*s
    phase = np.random.default_rng(ctx.seed+p['Seed']).uniform(-np.pi, np.pi, 3).astype(np.float32)
    threads = np.cos(6.283*across+phase[0]+.65*np.sin(along*.33+phase[1]))
    breaks = .55+.45*np.cos(.78*along+phase[2]+2.9*across)
    return result(rgb*(1.+.32*p['Strength']*threads*breaks)[..., None], alpha)


@operation('PAINT_LIGHT', "Baked Highlights", _CATEGORY, outputs=_OUTPUT,
           inputs={'Color': _COLOR, 'Light': ('COLOR', (1., 1., 1., 1.)),
                   'Curvature': ('COLOR', (.5, .5, .5, 1.)), 'Shade': ('COLOR', (.3, .37, .6, 1.))},
           params={'LightMix': intensity(.45), 'Edge': intensity(.22), 'Cavity': intensity(.4),
                   'Highlights': intensity(.32), 'Threshold': intensity(.77)})
def highlights(ctx, inputs, p):
    """Tint baked light and curvature with controlled shadow, rim and highlight accents."""
    reserve(ctx, 96)
    rgb, alpha = parts(inputs)
    light = inputs['Light']
    rgb = style.relief(rgb, inputs['Curvature'], p['Edge'], p['Cavity'])
    rgb = style.lit_color(rgb, light, inputs['Shade'][..., :3], p['LightMix'])
    shine = np.clip((light[..., :1]-p['Threshold'])/.12, 0., 1.)*light[..., 3:]
    return result(rgb+p['Highlights']*shine*np.maximum(1.-rgb, 0.), alpha)


SHELF_FILTERS = ('CONTRAST', 'PALETTE', 'EDGE', 'BANDS', 'GRAIN', 'RAKE')


@operation('PAINT_PRESET', "Shelf Filter", _CATEGORY, outputs=_OUTPUT, inputs={'Color': _COLOR},
           params={'Treatment': param(SHELF_FILTERS), 'Amount': intensity(1.), 'Seed': _SEED})
def shelf_filter(ctx, inputs, p):
    """Treat covered paint with a core shelf filter and preserve its alpha."""
    from .material_shelf_core import filter_color
    reserve(ctx, 96)
    rgb, alpha = parts(inputs)
    return result(filter_color(SHELF_FILTERS.index(p['Treatment'])+1, rgb, alpha, p['Amount'],
                               ctx.seed+p['Seed']), alpha)


LIGHT = 'ILLUSTRATION'
TEMPLATES = tuple((name, title, "Editable Paint Style filter for painted color", 'BRUSH_DATA', i)
                  for i, (name, (title, _)) in enumerate(style.STYLES.items(), 8)) + (
    (LIGHT, "Lit Gouache", "Gouache with baked lighting, curvature and directional grain", 'LIGHT_SUN', 14),)
KEYS = {item[0] for item in TEMPLATES}


def build(md, tree, template):
    from .paint_stack import PaintStyle
    preset = style.STYLES['GOUACHE' if template == LIGHT else template][1]

    def value(key):
        if key in preset:
            return preset[key]
        prop = PaintStyle.bl_rna.properties[key]
        return tuple(prop.default_array) if prop.is_array else prop.default

    tree.wrap = False
    source = md.add(tree, 'SOURCE', x=-240, y=-330)
    tone = md.add(tree, 'PAINT_TONES', Contrast=value('contrast'), Simplify=value('simplify'), Bands=value('levels'))
    brush = md.add(tree, 'PAINT_MARKS', x=240, Amount=value('strokes'), Width=value('size'),
                   Direction=degrees(value('direction')), Seed=value('seed'))
    protect = md.add(tree, 'PAINT_DETAIL', x=480, Protect=value('protect'))
    colors = md.add(tree, 'PAINT_PALETTE', x=720, Amount=value('palette'), Shadows=(*value('shadow'), 1.),
                    Midtones=(*value('middle'), 1.), Lights=(*value('light'), 1.))
    paper = md.add(tree, 'PAINT_FINISH', x=960, Grain=value('finish'), Weave=value('weave'), Seed=value('seed'))
    for dest in (brush, protect):
        md.link(tree, source, 'Color', dest, 'Original')
    chain = [source, tone, brush, protect, colors, paper]

    def expose(node, key, label, group):
        md.expose(node, key, name=label, group=group, description=node.bl_description)

    expose(tone, 'Bands', "Tone Bands", "Color")
    expose(tone, 'Simplify', "Simplify", "Color")
    expose(colors, 'Amount', "Palette Influence", "Color")
    expose(brush, 'Amount', "Brushwork", "Marks")
    expose(brush, 'Width', "Stroke Width", "Marks")
    expose(protect, 'Protect', "Protect Detail", "Marks")
    expose(paper, 'Grain', "Paper Grain", "Finish")
    expose(paper, 'Weave', "Weave", "Finish")
    if template == LIGHT:
        light = md.add(tree, 'PAINT_LIGHT', x=1200)
        grain = md.add(tree, 'PAINT_FIBERS', x=1440)
        for role, y in (('LIGHT', -300), ('CURVATURE', -480)):
            mesh = md.add(tree, 'MESH_MAP', Role=role, x=960, y=y)
            md.link(tree, mesh, 'Color', light, role.title())
        expose(light, 'Highlights', "Highlights", "Light")
        expose(light, 'LightMix', "Shadow Tint", "Light")
        expose(grain, 'Angle', "Grain Angle", "Finish")
        expose(grain, 'Strength', "Fiber Strength", "Finish")
        chain.extend((light, grain))
    for src, dst in zip(chain, chain[1:]):
        md.link(tree, src, 'Color', dst, 'Color')
    md.output(tree, chain[-1], 'Color', 'color')
