# SPDX-License-Identifier: GPL-2.0-or-later
"""Data-only catalog swatches. Production reviews use the actual material and Cycles."""
import hashlib

import numpy as np


def sphere(x, y, color, wear, dirt, scale, seed):
    z = np.sqrt(np.maximum(1 - x*x - y*y, 0))
    key = -.47*x + .75*y + .47*z
    reflection = np.abs(2 * key * z - .47)
    edge = np.abs(.31*x + .90*y + .31*z)
    ridge = np.maximum(0, 1 - np.abs(edge - .29) * 55)
    shadow = np.maximum(0, 1 - np.abs(edge - .26) * 25)
    steel = np.array([.36, .42, .48])
    noise = np.random.default_rng(seed).standard_normal(z.shape)
    mottling = (.5*np.sin(x*scale*3 + y*scale) * np.cos(y*scale*5) + noise)
    chips = wear * (.29 + .15*mottling) > np.minimum(np.abs(edge-.29)*4, z*.55)
    diffuse = np.where(chips[..., None], steel, color)
    diffuse *= (.24 + .86*np.maximum(key, 0) + .13*np.maximum(-key, 0))[..., None]
    diffuse *= (1 - .5*shadow - dirt*.06*np.clip(2+mottling, 0, 5))[..., None]
    specular = .07 + .42*np.exp(-((reflection-.78)*5)**2) + .1*ridge + .45*(1-z)**5
    diffuse += (specular * (.25 + .8*chips + .7*ridge))[..., None]
    return np.where((z > 0)[..., None], np.sqrt(diffuse), [.12, .13, .15])


def edges(x, y, mask):
    # Isometric reference box, highlighting convex edges in the mask.
    radius = np.maximum.reduce((np.abs(.866*x+.5*y), np.abs(.866*x-.5*y), np.abs(y)))
    spokes = np.minimum.reduce((np.where(y < 0, abs(x), 2),
                                np.where(x < 0, abs(.5*x+.866*y), 2),
                                np.where(x > 0, abs(.5*x-.866*y), 2)))
    distance = np.minimum(.88-radius, spokes)
    width = .048
    if mask:
        noise = np.random.default_rng(7).standard_normal(radius.shape)
        width = .05 * (1 + .5*noise + .65*np.sin(21*x - 7*y)*np.cos(8*y))
    signal = np.clip(.5 + (width-distance)*40, 0, 1)
    return np.where((radius > .88)[..., None], [.12, .13, .15], .04 + .92*signal[..., None])


def preview(kind, block, settings=None):
    """Install a native preview and record its actual quantized pixel hash."""
    size = 256
    coords = np.linspace(-1.11, 1.11, size)
    x, y = np.meshgrid(coords, coords)
    rgba = np.ones((size, size, 4), dtype=np.float32)
    if kind == 'brush':
        camera = 'Original brush preview'
    elif kind == 'grunge':
        camera = 'Flat texture'
        w, h = block.size
        pixels = np.empty(w*h*4, dtype=np.float32)
        block.pixels.foreach_get(pixels)
        rgba[:, :, :3] = pixels.reshape(h, w, 4)[::h//size, ::w//size, :3]
    elif kind in {'mask', 'generator'}:
        camera = 'Isometric edge sample'
        rgba[:, :, :3] = edges(x, y, kind == 'mask')
    else:
        camera = 'Analytic sphere'
        if kind == 'base':
            settings = dict(color=(.36, .42, .48), wear=0., dirt=0., scale=8., seed=7)
        rgba[:, :, :3] = sphere(x, y, **settings)
    native = block.preview_ensure()
    if kind != 'brush':
        native.image_size = (size, size)
        native.image_pixels_float[:] = np.clip(rgba, 0., 1.).ravel()
    digest = hashlib.sha256(np.asarray(native.image_pixels[:], dtype='<i4').tobytes()).hexdigest()
    return dict(camera=camera, rig='Local swatch', settings='256 px', seed=7, sha256=digest)


def encode_png(display):
    """Deterministic 8-bit RGB PNG from a Blender bottom-up, display-referred buffer."""
    import struct
    import zlib

    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))

    height, width, channels = display.shape
    if channels != 3 or not np.isfinite(display).all():
        raise ValueError("Provide a finite RGB preview")
    rgb = np.rint(np.clip(display[::-1], 0, 1) * 255).astype(np.uint8)
    # Sub filter reduces the size of smooth gradients without changing the sample transform.
    rgb[:, 1:] -= rgb[:, :-1]
    filtered = np.empty((height, width*3+1), dtype=np.uint8)
    filtered[:, 0] = 1
    filtered[:, 1:] = rgb.reshape(height, -1)
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'sRGB', b'\x00') +
            chunk(b'IDAT', zlib.compress(filtered.tobytes(), 4)) + chunk(b'IEND', b''))


def composite(rgb, alpha):
    """Contrast the artwork with a quiet neutral checker, keeping its original pixels untouched."""
    average = np.mean(rgb[alpha > .1]) if np.any(alpha > .1) else 0
    background = .63 if average < .42 else .19
    y, x = np.indices(alpha.shape)
    checker = background + ((x//64 + y//64) % 2)*.045
    return rgb*alpha[..., None] + checker[..., None]*(1-alpha[..., None])


def catalog_views(block, display, camera, *, example=None, seed=8173, transform='sRGB', width=.2):
    """Native 256 px thumbnail, exact detail and optionally a separate usage demonstration."""
    if display.shape != (1024, 1024, 3):
        raise ValueError("Provide a 1024 px square RGB view")
    card = np.ones((256, 256, 4), dtype=np.float32)
    card[:, :, :3] = display.reshape(256, 4, 256, 4, 3).mean(axis=(1, 3))
    native = block.preview_ensure()
    native.image_size = (256, 256)
    native.image_pixels_float[:] = np.clip(card, 0, 1).ravel()
    digest = hashlib.sha256(np.asarray(native.image_pixels[:], dtype='<i4').tobytes()).hexdigest()
    info = dict(camera=camera, rig='Material Paint review v1', seed=seed, sha256=digest,
                settings=f'{transform}, EV 0, {width:g} m reference, 1024 detail, 256 shelf')
    return dict(preview=info, detail=encode_png(display),
                example=encode_png(example) if example is not None else None)
