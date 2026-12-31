# SPDX-License-Identifier: GPL-2.0-or-later
"""Extract a native catalog sheet. Run Blender with -- Stage5 Core theme [theme ...]."""
import hashlib
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from bl_operators import material_pack as pack
from bl_operators.material_shelf_preview import encode_png

sys.path.insert(0, str(Path(__file__).parent))
from quality import graph_signature, impression

COLLECTIONS = dict(MATERIAL='materials', BRUSH='brushes', NODETREE='node_groups', IMAGE='images', WORLD='worlds')


def read(folder, item):
    attr = COLLECTIONS[item['type']]
    with bpy.data.libraries.load(str(folder / item['path']), assets_only=True) as (_, dst):
        setattr(dst, attr, [item['title']])
    block, = getattr(dst, attr)
    preview = block.preview
    if not preview or tuple(preview.image_size) != (256, 256):
        raise ValueError(f"{item['id']} needs a 256 px thumbnail")
    raw = np.asarray(preview.image_pixels[:], dtype='<i4')
    if hashlib.sha256(raw.tobytes()).hexdigest() != item['preview']['sha256']:
        raise ValueError(f"{item['id']} thumbnail content mismatch")
    pixels = raw.view('u1').reshape(256, 256, 4)[..., :3] / np.float32(255)
    if np.ptp(pixels, axis=(0, 1)).max() < .005:
        raise ValueError(f"{item['id']} blank thumbnail")
    tree = block if attr == 'node_groups' else getattr(block, 'node_tree', None)
    return pixels, graph_signature(tree)


def sheet(root, core, theme):
    folder = core if theme == 'offline' else root / 'Packs' / theme
    report = pack.validate_pack(folder, app_version=bpy.app.version, inspect=True)
    records = report['items']
    out = root / 'Sheets'
    out.mkdir(exist_ok=True)
    signatures = {}
    manifest = {}
    columns = 15
    step = 260
    size = ((len(records) + columns - 1) // columns * step, columns * step, 3)
    card = np.full(size, .12, np.float32)
    for i, item in enumerate(records):
        if i % 16 == 0:
            bpy.ops.wm.read_factory_settings(use_empty=True)
        pixels, graph = read(folder, item)
        uid = item['id']
        row, column = divmod(i, columns)
        top = len(card) - row * step - 2
        left = column * step + 2
        card[top-256:top, left:left+256] = pixels
        signatures[uid] = impression(pixels)
        manifest[uid] = dict(row=row + 1, column=column + 1, title=item['title'],
                             sha256=item['preview']['sha256'], graph=graph)
    for scale, suffix in ((1, ''), (4, '-index')):
        image = card.reshape(size[0]//scale, scale, size[1]//scale, scale, 3).mean(axis=(1, 3))
        with (out / (theme + suffix + '.png')).open('xb') as f:
            f.write(encode_png(image))
    with (out / (theme + '.json')).open('x') as f:
        json.dump(manifest, f, indent=2)
    with (out / (theme + '.npz')).open('xb') as f:
        np.savez_compressed(f, **signatures)
    print("PASS", theme, len(records), "native thumbnails", size[1], size[0])


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    for name in args[2:]:
        sheet(Path(args[0]), Path(args[1]), name)
