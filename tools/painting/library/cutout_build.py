# SPDX-License-Identifier: GPL-2.0-or-later
"""Build original packed alpha and decal images in factory Blender, then read the native assets."""
import json
from pathlib import Path
import sys
import bpy
import numpy as np
from bl_operators import material_pack as pack, material_shelf_preview as views
sys.path.insert(0, str(Path(__file__).parent))
from core import packed, pixels, CATALOGS
from cutouts import orders
from vocabulary import tags_for


def build(root, key, row):
    uid, title, kind = (row[k] for k in ("id", "brief", "kind"))
    stamp = kind == 'stamp'
    image = bpy.data.images.load(str(root/'Cutouts'/(uid+".png")), check_existing=False)
    image.colorspace_settings.name = 'Non-Color'
    data = pixels(image)
    bpy.data.images.remove(image)
    alpha = data[..., 0 if stamp else 3]
    assert data.shape == (1024, 1024, 4) and np.isfinite(data).all()
    assert np.count_nonzero(alpha > .12) > 4000 and np.ptp(alpha) > .42
    assert not (alpha[:2].any() or alpha[-2:].any() or alpha[:, :2].any() or alpha[:, -2:].any()), uid
    rgb = np.full_like(data[..., :3], .96) if stamp else data[..., :3]
    if not stamp:
        # Keep the cutout in sRGB byte storage. The source vector rasterizer covers opaque interiors.
        data[..., :3] = np.where(rgb <= .04045, rgb/12.92, ((rgb+.055)/1.055)**2.4)
    block = packed(title, alpha if stamp else data, color=not stamp)
    assert block.name == title
    shown = views.composite(rgb if stamp else pixels(block)[..., :3]**(1/2.2), alpha)
    info = views.catalog_views(block, shown, "Brush alpha" if stamp else "Cutout")
    path = root/'Build'/row['pack']
    record = 'tools/painting/library/studies/'+key.replace('.', '_')+'.py'
    source = dict(origin='original', author=None, record=record, permissions=[], acquired=None,
                  license=None, credit=None, evidence=None)
    item = pack.write_asset(path, uid, kind, block, 'Material Paint/'+row['pack'].title()+'/'+CATALOGS[kind],
                            tags=sorted({row['pack'], *tags_for(kind, title)}), mapping='View plane',
                            outputs=['mask'] if stamp else ['color', 'alpha'], source=source,
                            style="Stylized" if row['pack'] == "stylized" else "Studio", **info)
    bpy.data.images.remove(block)
    with bpy.data.libraries.load(str(path/item["path"]), assets_only=True) as (_, dest):
        dest.images = [title]
    copy, = dest.images
    assert copy.packed_file and copy.preview.image_size[0] == 256
    np.testing.assert_allclose(pixels(copy)[..., 0 if stamp else 3], alpha, atol=1/255)
    bpy.data.images.remove(copy)
    return dict(id=uid, sha256=item["sha256"], bytes=item["bytes"], coverage=float(alpha.mean()),
                preview=item['preview']['sha256'])


def main(root, keys):
    for key, batch in orders():
        if key not in keys:
            continue
        result = []
        for row in batch:
            print("BUILD", row["id"], flush=True)
            result.append(build(root, key, row))
        assert len({r["preview"] for r in result}) == len(batch)
        folder = root/'Review'/key
        folder.mkdir(parents=True, exist_ok=True)
        (folder/'report.json').write_text(json.dumps(dict(order=key, items=result), indent=2))
        print("PASS", key, len(batch), flush=True)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index('--')+1:]
    main(Path(args[0]), args[1:])
