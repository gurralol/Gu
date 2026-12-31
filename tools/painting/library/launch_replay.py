# SPDX-License-Identifier: GPL-2.0-or-later
"""Run Blender with an isolated user profile and -- Stage5 theme [theme ...]."""
import json
from pathlib import Path
import shutil
import sys
import tempfile

from bl_operators import material_pack as pack

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'tests/python/sculpt_paint/materials'))
from core_brush_replay import replay


def run(root, theme):
    expected = dict(industrial=15, nature=15, character=25, stylized=25)[theme]
    review = root / 'BrushReview'
    review.mkdir(exist_ok=True)
    file = review / (theme + '.json')
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for brush in sorted((root / 'Build' / theme / 'assets').glob('*-brush-*')):
            shutil.copytree(brush, folder / 'assets' / brush.name)
        pack.build_pack(folder, uid='paint-' + theme)
        report = replay(folder, file, expected=expected)
    with file.open('x') as out:
        json.dump(report, out, indent=2)
    print("PASS", theme, expected, "native brush pressure and undo")


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    for name in args[1:]:
        run(Path(args[0]).resolve(), name)
