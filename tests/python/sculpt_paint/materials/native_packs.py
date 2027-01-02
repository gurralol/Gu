# SPDX-License-Identifier: GPL-2.0-or-later
"""Add, check, repair and remove packs of ready-made materials from the material panel."""
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

import bpy
from bl_operators import material_pack as packs, paint_packs


class Library:
    """A private place for installed packs, so a test can never touch the user's library."""

    def __enter__(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.location = paint_packs.location
        paint_packs.location = lambda: self.root / 'installed'
        bpy.ops.wm.read_factory_settings(use_empty=False)
        for library in list(paint_packs.libraries(bpy.context)):
            bpy.context.preferences.filepaths.asset_libraries.remove(library[0])
        return self

    def __exit__(self, *_args):
        for library, _, _ in paint_packs.libraries(bpy.context):
            bpy.context.preferences.filepaths.asset_libraries.remove(library)
        paint_packs.location = self.location
        paint_packs._known.clear()
        self.temp.cleanup()

    def pack(self, uid='paint-metal', version=1, folder=None):
        root = self.root / (folder or 'source') / uid
        image = bpy.data.images.new("Dirt", 16, 16, alpha=True)
        image.pixels[0] = 1
        image.pack()
        packs.write_asset(root, uid + '-dirt', 'grunge', image, 'Material Paint/Grunge')
        mat = bpy.data.materials.new("Steel")
        packs.write_asset(root, uid + '-steel', 'base', mat, 'Material Paint/Materials')
        packs.build_pack(root, uid=uid, version=version)
        return root


def names():
    return [uid for _, _, uid in paint_packs.libraries(bpy.context)]


def cancelled(call, **args):
    """True when the button reports a problem instead of finishing."""
    try:
        return call(**args) == {'CANCELLED'}
    except RuntimeError:
        return True


def add():
    """A folder with several packs is added at once, and adding it again changes nothing."""
    with Library() as lib:
        lib.pack()
        source = lib.pack('paint-wood').parent
        assert bpy.ops.material.pack_add(directory=str(source)) == {'FINISHED'}
        assert names() == ['paint-metal', 'paint-wood']
        library, root, _ = paint_packs.libraries(bpy.context)[0]
        assert library.name == "Metal Materials" and library.enabled
        assert paint_packs.status(root) == (2, "")
        assert bpy.ops.material.pack_check() == {'FINISHED'}
        # The copies do not need the original.
        before = [row[1] for row in paint_packs.libraries(bpy.context)]
        assert bpy.ops.material.pack_add(directory=str(source / 'paint-wood')) == {'FINISHED'}
        assert [row[1] for row in paint_packs.libraries(bpy.context)] == before
        shutil.rmtree(source)
        assert bpy.ops.material.pack_check() == {'FINISHED'}
        empty = lib.root / 'empty'
        empty.mkdir()
        assert cancelled(bpy.ops.material.pack_add, directory=str(empty))
        assert len(names()) == 2


def archive():
    """ZIP files work, and ones with unexpected files are refused without leaving anything."""
    with Library() as lib:
        root = lib.pack()
        folder = lib.root / 'zips'
        folder.mkdir()
        with zipfile.ZipFile(folder / 'metal.zip', 'w') as out:
            for path in root.rglob('*'):
                out.write(path, path.relative_to(root))
        for name, inside in (('script.zip', 'assets/run.py'), ('escape.zip', '../escape')):
            shutil.copy(folder / 'metal.zip', folder / name)
            with zipfile.ZipFile(folder / name, 'a') as out:
                out.writestr(inside, "bad")
            assert cancelled(bpy.ops.material.pack_add, directory=str(folder), files=[dict(name=name)])
            assert not names() and not (lib.root / 'escape').exists()
            assert not list(paint_packs.location().iterdir())
        assert bpy.ops.material.pack_add(directory=str(folder), files=[dict(name='metal.zip')]) == {'FINISHED'}
        assert names() == ['paint-metal']


def repair():
    """A damaged pack is named, and one click copies it again into the same library."""
    with Library() as lib:
        source = lib.pack()
        assert bpy.ops.material.pack_add(directory=str(source)) == {'FINISHED'}
        library, root, _ = paint_packs.libraries(bpy.context)[0]
        (root / 'assets/paint-metal-dirt/asset.blend').write_bytes(b"broken")
        assert paint_packs.status(root) == (2, "")
        bpy.ops.material.pack_check()
        count, error = paint_packs.status(root)
        assert count == 2 and error
        assert bpy.ops.material.pack_add('INVOKE_DEFAULT', repair='paint-metal') == {'FINISHED'}
        (library, fixed, _), = paint_packs.libraries(bpy.context)
        assert fixed != root and paint_packs.status(fixed) == (2, "") and library.name == "Metal Materials"
        assert packs.current('paint-metal', paint_packs.location()) == fixed


def remove():
    """Removing keeps the files, adding again brings the same ones back, and older versions are refused."""
    with Library() as lib:
        old = lib.pack()
        new = lib.pack(version=2, folder='newer')
        assert bpy.ops.material.pack_add(directory=str(old)) == {'FINISHED'}
        assert bpy.ops.material.pack_add(directory=str(new)) == {'FINISHED'}
        (_, root, _), = paint_packs.libraries(bpy.context)
        assert cancelled(bpy.ops.material.pack_add, directory=str(old))
        assert paint_packs.libraries(bpy.context)[0][1] == root
        assert bpy.ops.material.pack_remove(uid='paint-metal') == {'FINISHED'}
        assert not names() and (root / 'pack.json').is_file()
        assert bpy.ops.material.pack_add(directory=str(new)) == {'FINISHED'}
        assert paint_packs.libraries(bpy.context)[0][1] == root


if __name__ == '__main__':
    tests = dict(add=add, archive=archive, repair=repair, remove=remove)
    for name in sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else tests:
        tests[name]()
        print("PASS", name)
