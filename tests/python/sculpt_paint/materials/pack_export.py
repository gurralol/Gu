# SPDX-License-Identifier: GPL-2.0-or-later
"""Export marked assets and append them in an independent, offline factory process."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'scripts/startup/bl_operators'))
import material_pack as pack

CATALOG_ID = 'e1749c35-54f8-44b3-bfb3-6681d88ca1dd'


def append_and_check(folder):
    report = pack.validate_pack(folder)
    assert report['counts'] == {'base': 1, 'brush': 1} and report['payload_bytes'] > 0
    for group in ('materials', 'brushes'):
        path = folder / 'assets' / group / 'asset.blend'
        manifest = pack.validate_item(pack._load(path.with_name('manifest.json')))
        with bpy.data.libraries.load(str(path), assets_only=True) as (src, dest):
            assert getattr(src, group) == [manifest['title']]
            setattr(dest, group, getattr(src, group))
        block, = getattr(dest, group)
        meta = block.asset_data
        assert meta.catalog_id == CATALOG_ID
        assert meta['material_paint_uid'] == group
        assert meta['material_paint_kind'] == manifest['kind']
        assert sorted(tag.name for tag in meta.tags) == ['Original', 'Studio']
        assert block.name == manifest['title'] and not block.library
        if group == 'materials':
            assert abs(block.roughness - .34) < 1e-5
        else:
            assert block.image_brush_type == 'DRAW'



def export_and_move(parent):
    bpy.ops.wm.read_factory_settings(use_empty=False)
    old = parent / 'original'
    mat = bpy.context.object.active_material
    mat.name = "Steel"
    mat.roughness = .34
    brush = bpy.data.brushes.new("Steel Draw", mode='TEXTURE_PAINT')
    for uid, kind, block in (('materials', 'base', mat), ('brushes', 'brush', brush)):
        block.asset_mark()
        meta = block.asset_data
        meta.catalog_id = CATALOG_ID
        meta.tags.new("Original")
        pack.write_asset(old, uid, kind, block, "Studio/Metal", tags=['Studio'])
        assert meta.catalog_id == CATALOG_ID
        assert [tag.name for tag in meta.tags] == ['Original']
        assert 'material_paint_uid' not in meta
    pack.build_pack(old)
    new = parent / 'moved'
    old.rename(new)
    env = dict(os.environ, BLENDER_USER_CONFIG=str(parent / 'empty'))
    subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode',
                    '--disable-autoexec', '-t', '2', '-noaudio', '--python-exit-code', '1',
                    '-P', str(Path(__file__).resolve()), '--', str(new)], env=env, check=True, timeout=60)
    return [{k: v for k, v in item.items() if k not in ('sha256', 'bytes')}
            for item in pack.validate_pack(new)['items']]


if __name__ == '__main__':
    if '--' in sys.argv:
        append_and_check(Path(sys.argv[sys.argv.index('--') + 1]))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            reports = [export_and_move(Path(tmp) / str(i)) for i in range(2)]
            assert reports[0] == reports[1]
        print("PASS isolated material and brush assets")
