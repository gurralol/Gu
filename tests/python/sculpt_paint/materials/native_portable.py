# SPDX-License-Identifier: GPL-2.0-or-later
"""A copy for another computer contains what the painted model needs."""
from pathlib import Path
import shutil
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_eval import evaluate
from bl_operators import portable_copy

SIZE = 64
SAVE = bpy.ops.wm.save_portable_copy


def picture(path, color):
    image = bpy.data.images.new("Temporary", 16, 16)
    image.pixels[:] = [*color, 1]*256
    image.filepath_raw, image.file_format = str(path), 'PNG'
    image.save()
    bpy.data.images.remove(image)


def cancelled(**settings):
    try:
        return SAVE(**settings) == {'CANCELLED'}
    except RuntimeError:
        return True


with tempfile.TemporaryDirectory() as root:
    here, there = Path(root)/'here', Path(root)/'Ünï there'
    (here/'images').mkdir(parents=True)
    there.mkdir()
    picture(here/'images/wood.png', (.5, .25, .1))
    picture(here/'images/other.png', (0, 1, 0))
    # A linked object whose material has its own image.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    bpy.context.object.name = "Prop"
    bpy.ops.wm.save_as_mainfile(filepath=str(here/'library.blend'))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    project = here/'project.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(project))
    bpy.ops.wm.link(directory=str(here/'library.blend/Object'), filename="Prop", relative_path=True)
    bpy.ops.mesh.primitive_plane_add()
    mat = bpy.data.materials.new("Painted")
    bpy.context.object.data.materials.append(mat)
    assert bpy.ops.material.native_start(resolution=SIZE) == {'FINISHED'}
    canvas = next(e.image for e in mat.native_paint.entries if e.kind == 'TARGET' and e.image)
    values = np.random.default_rng(3).random((SIZE, SIZE, 4), np.float32)
    canvas.pixels.foreach_set(values.ravel())
    canvas.update()
    wood = bpy.data.images.load(str(here/'images/wood.png'))
    wood.filepath = bpy.path.relpath(wood.filepath)
    node = mat.node_tree.nodes.new('ShaderNodeTexImage')
    node.image, node.name = wood, "Wood"
    painted = evaluate('color')
    paths = [image.filepath for image in bpy.data.images]

    assert cancelled(filepath=str(here/'missing folder/copy.blend'))
    assert not portable_copy.Path(here/'missing folder').exists()
    copy = there/'copy.blend'
    assert SAVE(filepath=str(there/'copy')) == {'FINISHED'}
    assert [p.name for p in there.iterdir()] == ['copy.blend']
    # The open project did not change.
    assert bpy.data.filepath == str(project) and not wood.packed_files and not bpy.data.libraries[0].packed_file
    assert [image.filepath for image in bpy.data.images] == paths and canvas.is_dirty
    np.testing.assert_array_equal(evaluate('color'), painted)
    bpy.ops.wm.save_mainfile()
    assert cancelled(filepath=str(project))

    # The other computer has none of the files.
    here.rename(Path(root)/'gone')
    bpy.ops.wm.open_mainfile(filepath=str(copy))
    assert not portable_copy.outside(), portable_copy.outside()
    obj = next(o for o in bpy.data.objects if o.data.materials)
    bpy.context.view_layer.objects.active = obj
    np.testing.assert_allclose(evaluate('color'), painted, atol=.005)
    wood = obj.active_material.node_tree.nodes["Wood"].image
    np.testing.assert_allclose(wood.pixels[:3], (.5, .25, .1), atol=.005)
    assert "Prop" in bpy.data.objects and not bpy.data.objects["Prop"].is_missing

    # Files that are missing are listed, and the rest is still packed.
    (Path(root)/'gone').rename(here)
    bpy.ops.wm.open_mainfile(filepath=str(project))
    other = bpy.data.images.load(str(here/'images/other.png'))
    other.use_fake_user = True
    (here/'images/other.png').unlink()
    assert SAVE(filepath=str(there/'second.blend')) == {'FINISHED'}
    assert portable_copy.save(there/'third.blend') == [str(here/'images/other.png')]
    shutil.rmtree(here)
    bpy.ops.wm.open_mainfile(filepath=str(there/'second.blend'))
    assert next(i for i in bpy.data.images if i.name.startswith("wood")).packed_files
print("PASS the copy is complete, the project stays as it is and missing files are listed")
