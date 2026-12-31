# SPDX-License-Identifier: GPL-2.0-or-later
"""Stage themed ZIPs from isolated builds. Run Blender with -- Stage5 theme [theme ...]."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

from bl_operators import material_pack as pack

sys.path.insert(0, str(Path(__file__).parent))
from launch_orders import PACKS, rows


def evidence(root):
    records = {}
    for filename in sorted((root / 'Review').glob('L7.*/report.json')):
        report = json.loads(filename.read_text())
        items = report['items']
        entries = items.items() if isinstance(items, dict) else ((it['id'], it) for it in items)
        for uid, item in entries:
            if uid in records:
                raise ValueError(f"{uid} appears in multiple orders")
            records[uid] = item['sha256']
    return records


def write_archive(source, path):
    with zipfile.ZipFile(path, 'x') as out:
        for entry in sorted(f for f in source.rglob('*') if f.is_file()):
            # Fixed member dates, modes and ordering. Media and native blocks are compressed already.
            member = zipfile.ZipInfo(entry.relative_to(source).as_posix())
            member.external_attr = 0o100644 << 16
            with entry.open('rb') as src, out.open(member, 'w') as dst:
                shutil.copyfileobj(src, dst)
    with zipfile.ZipFile(path) as check:
        if check.testzip() is not None:
            raise ValueError("Offline archive verification failed")


def assemble(root, theme):
    if theme not in PACKS:
        raise ValueError("Unknown pack")
    folder = root / 'Packs'
    folder.mkdir(exist_ok=True)
    target = folder / theme
    archive = folder / (theme + '.zip')
    if target.exists() or archive.exists():
        raise ValueError("Use a fresh destination")
    spec = {row['id']: row for row in rows() if row['pack'] == theme}
    records = evidence(root)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        stage = Path(temp) / theme
        shutil.copytree(root / 'Build' / theme, stage, symlinks=True)
        pack.build_pack(stage, uid='paint-' + theme)
        report = pack.validate_pack(stage, inspect=True)
        if {item['id'] for item in report['items']} != spec.keys():
            raise ValueError("Incomplete pack or unplanned item")
        for item in report['items']:
            uid = item['id']
            row = spec[uid]
            if (item['kind'] != row['kind'] or item['title'] != row['brief'] or
                    item['version'] != int(row['revision']) or records[uid] != item['sha256']):
                raise ValueError(f"{uid} differs from reviewed ledger entry")
        write_archive(stage, Path(temp) / archive.name)
        stage.rename(target)
        (Path(temp) / archive.name).rename(archive)
    print("PASS", theme, len(spec), report['counts'], archive.stat().st_size, pack.file_digest(archive))


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    for name in args[1:]:
        assemble(Path(args[0]), name)
