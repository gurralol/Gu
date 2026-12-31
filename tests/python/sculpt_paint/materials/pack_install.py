# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise trusted generated packs and rejection of unsupported native payloads."""
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'scripts/startup/bl_operators'))
import material_pack as pack


def make(root):
    image = bpy.data.images.new("Dirt", 16, 16, alpha=True)
    image.pixels[0] = 1
    image.pack()
    item = pack.write_asset(root, 'grunge', 'grunge', image, 'Pilot/Grunge')
    mat = bpy.context.object.active_material
    mat.name = 'Pilot'
    mat.node_tree.nodes.new('ShaderNodeTexImage').image = image
    pin = {key: item[key] for key in ('id', 'version', 'sha256')}
    pack.write_asset(root, 'steel', 'base', mat, 'Pilot/Steel', dependencies=[pin])
    return pack.build_pack(root)


def test_stage(parent):
    root = parent / 'new'
    expected = make(root)
    with pack.stage_pack(root, parent) as (stage, report):
        assert report == expected and stage != root
    assert not stage.exists()


def test_rejection(parent):
    # Model an unknown author who recomputed checksums around a prohibited driver.
    mat = bpy.data.materials.new('Driver test')
    root = parent / 'driver'
    item = pack.write_asset(root, 'bad', 'base', mat, 'Pilot/Steel')
    mat.driver_add('roughness')
    path = root / item['path']
    path.unlink()
    pack._export(path, mat, item['id'], item['kind'], item['catalog_id'], [])
    item.update(sha256=pack.file_digest(path), bytes=path.stat().st_size)
    pack._write_json(path.with_name('manifest.json'), item)
    pack.build_pack(root)
    try:
        with pack.stage_pack(root, parent):
            raise AssertionError("Unexpected install")
    except ValueError as ex:
        assert 'drivers' in str(ex), ex


with tempfile.TemporaryDirectory() as folder:
    test_stage(Path(folder))
    test_rejection(Path(folder))
print("PASS isolated pack staging and content inspection")
