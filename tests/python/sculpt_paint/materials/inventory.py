# SPDX-License-Identifier: GPL-2.0-or-later
"""Inventory installed Essentials and painting definitions without a user library.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
    -P tests/python/sculpt_paint/materials/inventory.py -- REPORT.json [EXAMPLE.blend ...]

With no arguments, validate in memory. Supply additional trusted example or portable
asset files explicitly. The report describes provenance, not distribution rights.
"""

import hashlib
import json
from pathlib import Path
import sys

import bpy
from bl_operators import paint_library, paint_stack, paint_style, surface_patterns


ROOT = Path(__file__).resolve().parents[4]
STYLIZED = ROOT / 'tests/python/sculpt_paint/stylized'
ESSENTIALS = Path(bpy.utils.system_resource('DATAFILES', path='assets'))
BRUSH_FILE = 'brushes/blendphys_stylized.blend'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def source(path, origin):
    return {'path': str(path), 'origin': origin, 'sha256': digest(path), 'bytes': path.stat().st_size}


def definitions():
    """The preset keys identify entries within a hashed installed module."""
    patterns = surface_patterns
    tables = [
        ('pattern', patterns, patterns.KINDS, 'Sculpt, brush and material signal'),
        ('uv_motif', patterns, patterns.UV_KINDS, 'UV channel signal'),
        ('stamp', patterns, [(k, *v) for k, v in patterns.STAMPS.items()], 'Generated brush mask'),
        ('material_preset', paint_stack, [(k, *v) for k, v in paint_stack.PRESETS.items()],
         'Base color, roughness, metallic and signed height'),
        ('style_preset', paint_style, [(k, *v) for k, v in paint_style.STYLES.items()], 'Style filter'),
    ]
    for kind, module, entries, use in tables:
        path = Path(module.__file__)
        record = source(path, 'BlendPhys installed script')
        record['checkout_matches'] = record['sha256'] == digest(ROOT / 'scripts/startup/bl_operators' / path.name)
        record.update(type=kind, capability=use)
        record['entries'] = [
            {'key': key, 'name': name, 'definition': values}
            for key, name, *values in entries if key not in {'NONE', 'IMAGE'}
        ]
        yield record


def brush_info(brush, catalogs):
    metadata = brush.asset_data
    item = {'name': brush.name, 'catalog': catalogs.get(metadata.catalog_id),
            'tags': sorted(tag.name for tag in metadata.tags), 'missing': []}
    if not item['catalog'] and metadata.catalog_id != '00000000-0000-0000-0000-000000000000':
        item['missing'].append('catalog ' + metadata.catalog_id)
    if brush.use_paint_image:
        item['tool'] = brush.image_brush_type
    for role, texture in [('tip', brush.texture), ('mask', brush.mask_texture)]:
        if texture and texture.type == 'IMAGE':
            image = texture.image
            if image and image.packed_file:
                item[role] = hashlib.sha256(image.packed_file.data).hexdigest()
            else:
                item['missing'].append('packed ' + role)
    return item


def library(path, catalogs, *, example=False):
    """Append data into a disposable Main. Never open a scene or run its scripts."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    record = source(path, 'Explicit example (test only)' if example else 'Installed Essentials')
    with bpy.data.libraries.load(str(path), assets_only=not example) as (src, dst):
        dst.materials = sorted(src.materials)
        dst.brushes = sorted(src.brushes)
    record['brushes'] = [brush_info(brush, catalogs) for brush in dst.brushes if brush and brush.asset_data]
    record['materials'] = []
    for mat in dst.materials:
        if mat and (mat.asset_data or mat.paint_stack.version):
            stack = mat.paint_stack
            # V1 audit expects a canvas even on procedural layers with no pixel source.
            audit = paint_library.audit(mat) if stack.version else []
            issues = []
            try:
                paint_library.check_dependencies(mat)
            except ValueError as error:
                issues.append(str(error))
            record['materials'].append({'name': mat.name, 'asset': bool(mat.asset_data),
                                        'layers': len(stack.layers), 'audit': audit,
                                        'live': [layer.name for layer in stack.layers if layer.pattern.kind != 'NONE'],
                                        'portability_issues': issues})
    record['missing'] = sorted(db.name for group in (bpy.data.libraries, bpy.data.images, bpy.data.node_groups,
                                                    bpy.data.materials, bpy.data.brushes, bpy.data.textures)
                               for db in group if db.is_missing)
    return record


def collect(examples):
    catalog_path = ESSENTIALS / 'blender_assets.cats.txt'
    catalogs = {}
    for line in catalog_path.read_text(encoding='utf-8').splitlines():
        if line.count(':') >= 2 and not line.startswith('#'):
            uid, label, _ = line.split(':', 2)
            catalogs[uid] = label
    libraries = [library(path, catalogs) for path in sorted(ESSENTIALS.rglob('*.blend'))]
    custom, = [lib for lib in libraries if lib['path'] == str(ESSENTIALS / BRUSH_FILE)]
    custom['origin'] = 'BlendPhys • tools/painting/brushes.py'
    custom['checkout_matches'] = custom['sha256'] == digest(ROOT / 'assets' / BRUSH_FILE)
    records = list(definitions())
    references = [source(path, 'Painting test reference') for folder in ('baseline', 'studies')
                  for path in sorted((STYLIZED / folder).glob('*.png'))]
    additional = [library(path.resolve(), catalogs, example=True) for path in examples]
    totals = {item['type']: len(item['entries']) for item in records}
    totals.update(brushes=sum(len(lib['brushes']) for lib in libraries),
                  stylized=len(custom['brushes']),
                  texture_brushes=sum('tool' in b for lib in libraries for b in lib['brushes']),
                  installed_materials=sum(len(lib['materials']) for lib in libraries),
                  reference_images=len(references), examples=len(additional))
    report = {
        'build': bpy.app.build_hash.decode(), 'counts': totals,
        'scope': 'Installed Essentials brushes and marked materials, painting presets, test references '
                 'and explicit examples. No user library scan. Source hashes are file hashes. '
                 'Packed brush tip and mask hashes are payload hashes. No release approval implied.',
        'catalog': source(catalog_path, 'Installed Essentials'),
        'libraries': libraries, 'definitions': records, 'references': references, 'examples': additional,
    }
    return report, custom


def main():
    args = [Path(arg) for arg in sys.argv[sys.argv.index('--') + 1:]] if '--' in sys.argv else []
    if args and args[0].suffix.lower() != '.json':
        raise ValueError('Specify an output .json file before any example files')
    report, custom = collect(args[1:])
    if args:
        path = args[0]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(report['counts'])
    # Mirror stylized/assets_test.py and reject an out-of-date installation.
    assert custom['checkout_matches'] and len(custom['brushes']) == 20
    assert all(b.get('mask') and b.get('tool') and not b['missing'] for b in custom['brushes'])
    assert all(item['entries'] and item['checkout_matches'] for item in report['definitions'])


if __name__ == '__main__':
    main()
