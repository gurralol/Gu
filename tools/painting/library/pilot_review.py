# SPDX-License-Identifier: GPL-2.0-or-later
"""Review the actual native shelf assets and render independent, offline editable projects.

Run after pilot.py with -- <pilot-pack> <scenes-dir> <new-review-dir>.
Use the box and helmet fixtures created by tests/python/sculpt_paint/materials/scenes.py.
"""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from time import perf_counter

import bpy
import numpy as np
from bl_operators import material_pack, material_recipe, material_shelf

SIZE = 512


def check_item(root, item):
    start = perf_counter()
    group = dict(MATERIAL='materials', IMAGE='images', BRUSH='brushes')[item['type']]
    with bpy.data.libraries.load(str(root / item['path']), assets_only=True) as (_, dst):
        setattr(dst, group, [item['title']])
    block, = getattr(dst, group)
    preview = block.preview
    assert preview and preview.image_size[:] == (256, 256), item['title']
    digest = hashlib.sha256(np.asarray(preview.image_pixels[:], dtype='<i4').tobytes()).hexdigest()
    assert digest == item['preview']['sha256']
    pixels = np.asarray(preview.image_pixels_float[:]).reshape(256, 256, 4)
    assert np.isfinite(pixels).all() and pixels[:, :, :3].std() > .02
    assert block.asset_data['material_paint_uid'] == item['id']
    resources = material_pack.dependencies(block)
    assert not resources['bindings'] and resources['images'] == item['images']
    return round((perf_counter() - start)*1000, 3)


def fingerprint(stack):
    entry = stack.maps['CURVATURE']
    assert entry.image.packed_file and not entry.stale
    pixels = np.empty(SIZE*SIZE*4, dtype=np.float32)
    entry.image.pixels.foreach_get(pixels)
    assert np.isfinite(pixels).all()
    return hashlib.sha256(pixels.tobytes()).hexdigest()


def prepare(scenes, name):
    source = name if name != 'sphere' else 'helmet'
    bpy.ops.wm.open_mainfile(filepath=str(scenes / (source + '.blend')))
    if name == 'sphere':
        for obj in list(bpy.context.scene.objects):
            if obj.type == 'MESH':
                bpy.data.objects.remove(obj, do_unlink=True)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1.15, segments=96, ring_count=64)
        bpy.ops.object.shade_smooth()
    return bpy.context.object


def review(pack, scenes, output):
    if not bpy.app.background or bpy.data.filepath:
        raise ValueError("Use a new --factory-startup background session")
    output.mkdir()
    report = dict(review_ms={}, projects={})
    with tempfile.TemporaryDirectory() as temp:
        root = shutil.copytree(pack, Path(temp) / 'source')
        manifest = material_pack.validate_pack(root, inspect=True)
        for item in manifest['items']:
            bpy.ops.wm.read_factory_settings(use_empty=True)
            report['review_ms'][item['kind']] = check_item(root, item)
        for name in ('sphere', 'box', 'helmet'):
            target = prepare(scenes, name)
            if name != 'helmet':
                asset = root / next(i['path'] for i in manifest['items'] if i['kind'] == 'smart')
            start = perf_counter()
            mat = material_shelf.apply_recipe(bpy.context, asset, resolution=SIZE)
            record = report['projects'][name] = dict(apply_ms=round((perf_counter()-start)*1000, 3))
            assert mat.paint_stack.source_object == target
            record['curvature'] = fingerprint(mat.paint_stack)
            record['inputs'] = material_recipe.read_steel(mat.paint_stack)
            if name == 'box':
                asset = material_shelf.save_recipe(bpy.context, temp)
            if name == 'helmet':
                assert record['inputs'] == report['projects']['box']['inputs']
            scene = bpy.context.scene
            scene.render.engine = 'CYCLES'
            scene.cycles.device = 'CPU'
            scene.cycles.samples = 16
            scene.render.resolution_percentage = 75
            scene.render.filepath = '//' + name + '.png'
            scene.render.image_settings.file_format = 'PNG'
            bpy.ops.wm.save_as_mainfile(filepath=str(output / (name + '.blend')), relative_remap=False)
    assert not root.exists() and not asset.exists()
    assert len({r['curvature'] for r in report['projects'].values()}) == 3
    for name, record in report['projects'].items():
        bpy.ops.wm.open_mainfile(filepath=str(output / (name + '.blend')))
        target = bpy.context.object
        stack = target.active_material.paint_stack
        assert stack.source_object == target and stack.active.recipe_role == 'scratch'
        assert material_recipe.read_steel(stack) == record['inputs']
        assert fingerprint(stack) == record['curvature']
        assert not bpy.data.libraries
        start = perf_counter()
        assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
        record['render_ms'] = round((perf_counter()-start)*1000, 3)
        assert (output / (name + '.png')).is_file()
    (output / 'review.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print("PASS six native previews and offline steel on sphere, box and helmet")


if __name__ == '__main__':
    review(*(Path(p).resolve() for p in sys.argv[sys.argv.index('--')+1:]))
