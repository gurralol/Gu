# SPDX-License-Identifier: GPL-2.0-or-later
"""What the viewport shows while painting: a channel, a layer, the checker or a mesh map, and neutral light."""
import os
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import paint_view

SIZE = 64


def scene():
    bpy.ops.wm.read_factory_settings(use_empty=False)
    obj = bpy.context.object
    obj.data.materials.clear()
    obj.data.materials.append(bpy.data.materials.new("Paint"))
    assert bpy.ops.material.native_start(resolution=SIZE) == {'FINISHED'}
    return obj.active_material


def choices():
    """Every channel the shader can read has an entry, and names match the stored positions."""
    scene()
    paint = bpy.context.tool_settings.image_paint
    items = paint.bl_rna.properties['view'].enum_items
    assert paint.view == 'MATERIAL'
    assert items['color'].value == 1 and items['height'].value == 4
    assert items['LAYER_MASK'].value == 1000 and items['CHECKER'].value == 1002
    assert items['AO'].value == 1100
    assert len({i.value for i in items}) == len(items) == len({i.identifier for i in items})
    from bl_operators.paint_bake import LABELS
    assert set(LABELS) <= {i.identifier for i in items}, set(LABELS) - {i.identifier for i in items}


def saved():
    """The choice is stored with the scene, and a file without one shows the material."""
    scene()
    path = os.path.join(tempfile.mkdtemp(), "view.blend")
    for view in ('roughness', 'LAYER', 'MATERIAL'):
        bpy.context.tool_settings.image_paint.view = view
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        assert bpy.context.tool_settings.image_paint.view == view


def harmless():
    """Choosing a view changes no node, image or render."""
    mat = scene()
    scene_ = bpy.context.scene
    scene_.render.engine = 'CYCLES'
    scene_.cycles.samples = 1
    scene_.render.resolution_x = scene_.render.resolution_y = 32

    def state():
        path = os.path.join(tempfile.mkdtemp(), "render.png")
        scene_.render.filepath = path
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(path)
        values = np.array(image.pixels)
        bpy.data.images.remove(image)
        nodes = [(n.name, n.bl_idname) for n in mat.node_tree.nodes]
        links = [(k.from_node.name, k.to_node.name, k.to_socket.name) for k in mat.node_tree.links]
        return values, nodes, links, sorted(i.name for i in bpy.data.images if i.type != 'RENDER_RESULT')

    before = state()
    for view in ('roughness', 'LAYER_MASK', 'CHECKER'):
        bpy.context.tool_settings.image_paint.view = view
        after = state()
        assert np.array_equal(before[0], after[0]), view
        assert before[1:] == after[1:], view


def light():
    """Neutral light turns on and off and brings back every setting."""
    scene()
    space = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D').spaces.active
    shading = space.shading
    for kind in ('SOLID', 'RENDERED', 'MATERIAL'):
        shading.type = 'MATERIAL'
        shading.use_scene_lights = kind == 'MATERIAL'
        shading.use_scene_world = False
        shading.studio_light = 'forest.exr'
        shading.studiolight_rotate_z = .5
        shading.type = kind
        assert not paint_view.neutral(space)
        before = paint_view.store(shading)
        assert shading.type == kind
        assert bpy.ops.material.paint_neutral_light() == {'FINISHED'}
        assert paint_view.neutral(space) and shading.studio_light == 'neutral.exr'
        assert bpy.ops.material.paint_neutral_light() == {'FINISHED'}
        assert shading.type == kind and paint_view.store(shading) == before, (kind, before)
    # Without a remembered state, for example in a reopened file, the scene lights it again.
    bpy.ops.material.paint_neutral_light()
    paint_view.forget(None)
    bpy.ops.material.paint_neutral_light()
    assert not paint_view.neutral(space) and shading.type == 'MATERIAL' and shading.use_scene_lights


if __name__ == "__main__":
    chosen = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    for check in (choices, saved, harmless, light):
        if not chosen or check.__name__ in chosen:
            check()
            print("PASS", check.__name__, flush=True)
