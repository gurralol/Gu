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
