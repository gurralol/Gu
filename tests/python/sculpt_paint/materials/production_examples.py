# SPDX-License-Identifier: GPL-2.0-or-later
"""Open Stage 5 projects offline under factory settings, with no sibling project files."""
from pathlib import Path
import shutil
import sys
import tempfile

import bpy
import numpy as np

from bl_operators import material_eval


def check(project):
    with tempfile.TemporaryDirectory() as tmp:
        path = shutil.copyfile(project, Path(tmp) / "Moved project.blend")
        assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
        # Bundled brushes are supplied by the clean installation.
        brushes = Path(bpy.utils.system_resource("DATAFILES")) / "assets" / "brushes"
        for lib in bpy.data.libraries:
            source = Path(bpy.path.abspath(lib.filepath))
            assert source.is_file() and source.parent == brushes and not lib.is_missing, (project, source)
        stacks = [mat.paint_stack for mat in bpy.data.materials if mat.paint_stack.layers]
        assert stacks, project
        for img in bpy.data.images:
            if img.source in {'FILE', 'TILED'} and img.filepath and img.users:
                assert img.packed_file or img.packed_files, (project, img.name)
        if project.parent.name == "Examples":
            assert bpy.context.scene.get('gu_catalog_examples')
            stack = bpy.context.object.active_material.paint_stack
            values = material_eval.evaluate(stack, 'color')[0]
            assert np.isfinite(values).all() and np.ptp(values) > .01, project
        print("PASS", project.name, len(stacks), "paint stacks", flush=True)


if __name__ == "__main__":
    root = Path(sys.argv[-1])
    for name in ('industrial', 'nature', 'character', 'stylized'):
        check(root / 'Examples' / (name + '.blend'))
    check(root / 'Delivery' / 'Character' / 'Pip.blend')
    for name in ('Sculpt Wrinkles', 'Shared Pattern', 'Sewn Panels', 'Recorded Slide', 'Pose Wrinkles', 'Lit Gouache'):
        check(root / 'Integrations' / (name + '.blend'))
