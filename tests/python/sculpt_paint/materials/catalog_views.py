# SPDX-License-Identifier: GPL-2.0-or-later
"""Validate native shelf and supplemental images from a clean Blender profile."""
import hashlib
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bl_operators import material_pack as pack, material_shelf_preview as views


def build(root):
    y, x = np.mgrid[-1:1:1024j, -1:1:1024j]
    alpha = np.clip((.7-x*x-y*y)*100, 0, 1)
    for i, brightness in enumerate((.015, .95)):
        obj = bpy.data.materials.new(f'Contrast {i}')
        rgb = np.full((1024, 1024, 3), brightness, dtype=np.float32)
        rgb[:, :, 0] += .04*y
        display = views.composite(rgb, alpha)
        images = views.catalog_views(obj, display, 'Mask', example=1-display)
        entry = pack.write_asset(root, f'card-{i}', 'base', obj, 'Examples', **images)
        thumbnail = np.array(obj.preview.image_pixels_float[:]).reshape(256, 256, 4)
        assert thumbnail[::5, ::5, :3].std() > .2
        bpy.data.materials.remove(obj)
        path = root / entry['path']
        for view in ('detail', 'example'):
            image = bpy.data.images.load(str(path.with_name(view+'.png')))
            assert image.size[:] == (1024, 1024)
            pixels = np.empty(1024**2*4, dtype=np.float32)
            image.pixels.foreach_get(pixels)
            expected = display if view == 'detail' else 1-display
            np.testing.assert_allclose(pixels.reshape(1024, 1024, 4)[:, :, :3], np.clip(expected, 0, 1), atol=.002)
            bpy.data.images.remove(image)
        with bpy.data.libraries.load(str(path)) as (_, dest):
            dest.materials = [entry['title']]
        stored = np.array(dest.materials[0].preview.image_pixels[:], dtype='<i4')
        assert hashlib.sha256(stored.tobytes()).hexdigest() == entry['preview']['sha256']
    info = pack.build_pack(root)
    assert pack.validate_pack(root, inspect=True) == info
    path = (root / info['items'][0]['path']).with_name('detail.png')
    path.write_bytes(b'changed')
    try:
        pack.validate_pack(root)
    except ValueError as exc:
        assert 'detail' in str(exc)
    else:
        raise AssertionError("A changed detail was accepted")
    print("PASS dark and light shelf cards, 1024 detail and example, tamper rejection")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as work:
        build(Path(work))
