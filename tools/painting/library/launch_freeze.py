# SPDX-License-Identifier: GPL-2.0-or-later
"""Freeze or verify a local material candidate. No release or upload operation."""
import json
from pathlib import Path
import shutil
import sys
import tempfile

from launch_report import HERE, pack, report

FILES = {'Manifest.json', 'Dependencies.json', 'Evidence.json', 'Acknowledgments.md',
         'Build.md', 'Notes.md', 'Sizes.md', 'CrossPack.md'}


def write(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + '\n', encoding='utf-8')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def evidence(root):
    artifacts = [root / name for name in ('Storage.json', 'CrossPack.json', 'ReleaseCandidate/inventory.json',
                                         'ReleaseCandidate/Inventory.md', 'Install/Hosted.json',
                                         'Install/Migration.blend', 'Install/Migration.json')]
    artifacts.extend((root.parent / 'Stage4/OfflineReview').glob('*.json'))
    for folder in ('Review', 'Install', 'BrushReview', 'Regression', 'Sheets', 'Examples', 'Probes'):
        artifacts.extend(p for p in (root / folder).rglob('*') if p.suffix in {'.json', '.png', '.blend', '.npz'})
    if len(list((root / 'Review').glob('*/report.json'))) != 105:
        raise ValueError("Check all work-order evidence")
    if len(list((root / 'Probes').glob('*.json'))) != 4:
        raise ValueError("Check all demonstration scenes")
    return {f.relative_to(root.parent).as_posix(): pack.file_digest(f) for f in sorted(set(artifacts))}


def check(root, data):
    if data != read(root / 'ReleaseCandidate/inventory.json'):
        raise ValueError("Candidate inventory changed")
    hosted = read(root / 'Install/Hosted.json')
    if not hosted['offline_restart'] or hosted['sha256'] != data['archives']['stylized']['sha256']:
        raise ValueError("Hosted install differs from local archive")
    review = read(root / 'CrossPack.json')
    if review['rejected'] or review['duplicates'] or review['registrations'] != 120:
        raise ValueError("Unresolved comparison or registration issue")
    if data['candidates'] != 970 or data['missing_ids'] or data['unresolved_dependencies']:
        raise ValueError("Incomplete launch candidate")
    if any(row['missing'] for row in data['items'].values()):
        raise ValueError("Missing preview")
    for path in (root / 'Regression').glob('*/*/rebuild.json'):
        regression = read(path)
        if regression['pack'] != data['archives'][path.parent.name]['index']:
            raise ValueError("Regression index changed")
        for uid, record in regression['items'].items():
            if record['payload'] != data['items'][uid]['sha256']:
                raise ValueError(f"{uid} needs a new regression")


def verify_files(folder):
    expected = read(folder / 'Checksums.json')
    if set(expected) != FILES or any(pack.file_digest(folder / name) != checksum
                                     for name, checksum in expected.items()):
        raise ValueError("Frozen review files changed")


def verify(root):
    folder = root / 'ReleaseCandidate/Freeze'
    verify_files(folder)
    data = read(folder / 'Manifest.json')
    check(root, data)
    if read(folder / 'Evidence.json') != evidence(root):
        raise ValueError("Supporting evidence changed")
    current = report(root)
    if current != data:
        from pilot_revisions import audit, reconcile
        reconcile(data, current)
        audit(root, current)
    print("VERIFIED LOCAL ONLY", data['candidates'], data['approved'], pack.file_digest(folder / 'Checksums.json'))


def freeze(root):
    destination = root / 'ReleaseCandidate/Freeze'
    if destination.exists():
        raise ValueError("Do not replace an earlier snapshot")
    data = report(root)
    check(root, data)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        folder = Path(work) / 'Freeze'
        folder.mkdir()
        write(folder / 'Manifest.json', data)
        write(folder / 'Evidence.json', evidence(root))
        write(folder / 'Dependencies.json', {uid: row['dependencies'] for uid, row in data['items'].items()})
        shutil.copyfile(HERE / 'studies/REBUILD.md', folder / 'Build.md')
        shutil.copyfile(HERE / 'studies/CROSS_PACK.md', folder / 'CrossPack.md')
        credits = ["# Source acknowledgments pending", "",
                   "The candidate includes original Gu studies and earlier brush and pattern assets.",
                   "Verify authors, credits, permissions and licenses before any external use.",
                   "See the manifest for per-item origin and source records.", "",
                   "| Source record | Candidate items |", "| --- | ---: |"]
        records = [row['record'] for row in data['items'].values()]
        for key in sorted(set(records)):
            credits.append(f"| `{key}` | {records.count(key)} |")
        (folder / 'Acknowledgments.md').write_text('\n'.join(credits) + '\n')
        rows = ["# File sizes in bytes", "", "| Pack | Revision | Items | ZIP | Installed |",
                "| --- | ---: | ---: | ---: | ---: |"]
        for name, entry in data['archives'].items():
            rows.append(f"| {name} | {entry['version']} | {entry['count']} | "
                        f"{entry['bytes']:,} | {entry['installed']:,} |")
        (folder / 'Sizes.md').write_text('\n'.join(rows) + '\n')
        (folder / 'Notes.md').write_text(
            "# Gu 5.3.1 local material candidate\n\n"
            "Core v2 and four themed v1 archives contain 970 editable or reusable local items. "
            "Install the ZIPs individually. Earlier projects retain their local sources. "
            "Migrate the pilot by installing Core, checking previous copies and retiring the pilot. "
            "The themed packs add 850 items including 80 brushes and 210 Designer graphs. "
            "This snapshot has no distribution approval. Review rights, art quality and the "
            "source records before release. See Inventory.md for all blockers.\n")
        write(folder / 'Checksums.json', {name: pack.file_digest(folder / name) for name in FILES})
        verify_files(folder)
        folder.rename(destination)
    verify(root)


if __name__ == '__main__':
    command, path = sys.argv[1:]
    {'freeze': freeze, 'verify': verify}[command](Path(path).resolve())
