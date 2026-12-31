# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
import tempfile
import unittest

from launch_freeze import FILES, freeze, pack, verify_files, write


class Snapshot(unittest.TestCase):
    def test_change_and_omission(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for name in FILES:
                (folder / name).write_text(name)
            digests = {name: pack.file_digest(folder / name) for name in FILES}
            write(folder / 'Checksums.json', digests)
            verify_files(folder)
            (folder / 'Notes.md').write_text('changed')
            with self.assertRaisesRegex(ValueError, "changed"):
                verify_files(folder)
            del digests['Notes.md']
            write(folder / 'Checksums.json', digests)
            with self.assertRaisesRegex(ValueError, "changed"):
                verify_files(folder)

    def test_existing_freeze(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / 'ReleaseCandidate/Freeze').mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "earlier snapshot"):
                freeze(root)


class PilotCorrections(unittest.TestCase):
    def test_scoped_audit(self):
        from copy import deepcopy
        from pilot_revisions import REVISED, reconcile
        holds = ['awaiting review', 'local-only native schema']
        before = dict(groups=dict(ledger=dict(proposed=6)), blockers={}, approved=0,
                      items={uid: dict(version=2, ledger='proposed', sha256='unchanged',
                                       blockers=holds + ['review ledger revision differs from local revision'])
                             for uid in REVISED})
        after = deepcopy(before)
        for row in after['items'].values():
            row.update(ledger='authored', blockers=holds)
        reconcile(before, after)
        for change in (dict(version=3), dict(blockers=[]), dict(sha256='changed'), dict(ledger='reviewed')):
            changed = deepcopy(after)
            changed['items']['offline-base-001'].update(change)
            with self.assertRaises(ValueError):
                reconcile(before, changed)
        with self.assertRaises(ValueError):
            reconcile(before, dict(after, approved=1))
