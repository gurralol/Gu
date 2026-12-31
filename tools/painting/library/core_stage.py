# SPDX-License-Identifier: GPL-2.0-or-later
"""Copy a reviewed local candidate to a fresh asset directory. No distribution or ledger approval."""
import json
from pathlib import Path
import sys

from bl_operators import material_pack as pack

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core


def stage(root, evidence, output):
    if output.exists() or output.is_symlink() or root in output.parents:
        raise ValueError("Choose a fresh output directory outside the working pack")
    review = json.loads((evidence/'review.json').read_text(encoding='utf-8'))
    pressure = json.loads((evidence/'brush-replay.json').read_text(encoding='utf-8'))
    index = pack.file_digest(root/'pack.json')
    if pressure['index_sha256'] != index or review['index_sha256'] != index:
        raise ValueError("Pack changed. Re-run core_review.py and core_brush_replay.py")
    if review['similarity']['rejected']:
        raise ValueError("Resolve rejected matches before staging")
    expected = {row['id']: row['kind'] for row in core.rows()}
    if expected.keys() != review['items'].keys() or len(expected) != 114:
        raise ValueError("Review must cover all 114 working items in the offline ledger")
    brushes = {uid for uid, kind in expected.items() if kind == 'brush'}
    if pressure['items'].keys() != brushes or any(
            row[editor] <= 10 for row in pressure['items'].values() for editor in ('2D', '3D')):
        raise ValueError("Re-run pressure and undo checks in both editors")
    with pack.stage_pack(root, output.parent) as (checked, report):
        if index != pack.file_digest(checked/'pack.json'):
            raise ValueError("Pack changed during validation")
        if expected != {row['id']: row['kind'] for row in report['items']}:
            raise ValueError("Material IDs or types differ from the ledger")
        size = sum(path.stat().st_size for path in checked.rglob('*') if path.is_file())
        if output.exists():
            raise FileExistsError(output)
        checked.rename(output)
    print("Local core staged", report['counts'], size, "bytes", output)


if __name__ == '__main__':
    source, review, dest = (Path(arg).expanduser() for arg in sys.argv[sys.argv.index('--')+1:])
    stage(source.resolve(), review.resolve(), dest.absolute())
