# SPDX-License-Identifier: GPL-2.0-or-later
"""Rebuild the stored previews from pinned Designer sources in Blender. Pass -- Stage5 Core theme."""
import hashlib
import json
from pathlib import Path
import sys
import time

import bpy
import numpy as np
from bl_operators import material_designer as md, material_pack as pack
from bl_operators import material_publish_graph as graphs, material_shelf_preview as views


def rebuild(root, core, theme):
    folder = core if theme == 'offline' else root / 'Packs' / theme
    index = pack.validate_pack(folder, app_version=bpy.app.version, inspect=True)
    records = {}
    out = root / 'Regression' / graphs.FEATURE / theme
    out.mkdir(exist_ok=True, parents=True)
    for it in index['items']:
        schemas = [f for f in it['features'] if f.startswith('material-designer-')]
        if not schemas:
            continue
        if schemas != [graphs.FEATURE]:
            raise ValueError(f"{it['id']} needs a schema adapter")
        start = time.perf_counter()
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(str(folder / it['path']), assets_only=True) as (_, target):
            target.node_groups = [it['title']]
        tree, = target.node_groups
        md.validate(tree)
        assert sorted(md.required_maps(tree)) == it['required_maps']
        assert list(md.outputs(tree)) == it['outputs']
        checks = graphs.check_controls(tree)
        pixels = graphs.render(graphs.evaluate(tree, 1024))
        rebuilt = views.encode_png(pixels)
        uid = it['id']
        digest = hashlib.sha256(rebuilt).hexdigest()
        path = out / (uid + '.png')
        if path.exists() and digest != pack.file_digest(path):
            raise ValueError(f"{uid} would overwrite an earlier regression")
        path.write_bytes(rebuilt)
        diff = 0.
        reference = it['preview']['detail']['sha256']
        if digest != reference:
            image = bpy.data.images.load(str((folder / it['path']).with_name('detail.png')))
            image.colorspace_settings.name = 'Non-Color'
            actual = np.empty(1024 * 1024 * 4, np.float32)
            image.pixels.foreach_get(actual)
            diff = float(np.abs(pixels - actual.reshape(1024, 1024, 4)[..., :3]).max())
            if diff > 1.5 / 255:
                raise ValueError(f"{uid} changed by {diff} from pinned detail")
        records[uid] = dict(version=it['version'], payload=it['sha256'], reference=reference, rebuilt=digest,
                            max_error=diff, controls=checks, seconds=round(time.perf_counter() - start, 3))
        print("Verified", uid, diff, flush=True)
    assert records
    report = dict(schema=graphs.FEATURE, pack=pack.file_digest(folder / 'pack.json'),
                  build=bpy.app.build_hash.decode(), items=records)
    (out / 'rebuild.json').write_text(json.dumps(report, indent=2))
    print("PASS", theme, len(records), "pinned Designer graphs")


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    for name in args[2:]:
        rebuild(Path(args[0]), Path(args[1]), name)
