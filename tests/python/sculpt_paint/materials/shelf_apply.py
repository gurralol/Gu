# SPDX-License-Identifier: GPL-2.0-or-later
"""Real local shelf assets, action routing, blocked targets and reversible preview."""
from pathlib import Path
import sys
import tempfile

import bpy
from bl_operators import material_pack, material_shelf as shelf
from bl_operators import material_shelf_io as io

sys.path.insert(0, str(Path(__file__).parent))
from shelf import reference


def build(root):
    items = {}
    base = bpy.data.materials.new("Plain Steel")
    bsdf = base.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Roughness'].default_value = .25
    bsdf.inputs['Metallic'].default_value = 1.
    items['base'] = material_pack.write_asset(root, 'test-steel', 'base', base, 'Paint/Bases')
    items['smart'] = io.write_steel(root, 'test-smart', base, dict(
        color=(.21, .29, .12), wear=.6, dirt=.35, scale=8., seed=7))
    items['mask'] = material_pack.write_asset(
        root, 'test-wear', 'mask', base, 'Paint/Masks', features=[io.EDGE],
        inputs=io.controls(wear=.35, scale=5., seed=9, noise=.2))
    texture = bpy.data.images.new("Test stipple", width=16, height=8)
    texture.pixels[:] = [.35, .35, .35, 1.] * 128
    texture.update()
    texture.pack()
    items['stamp'] = material_pack.write_asset(root, 'test-stamp', 'stamp', texture, 'Paint/Alphas')
    world = bpy.data.worlds.new("Test Sky")
    world.node_tree.nodes.new('ShaderNodeTexEnvironment').image = texture
    items['environment'] = material_pack.write_asset(root, 'test-sky', 'environment', world, 'Paint/Lights')
    material_pack.build_pack(root, uid='paint-targets')
    return items


def check(root):
    context = bpy.context
    items = build(root)
    library = shelf.register_library(context, root)

    def apply(kind, action='INSERT'):
        return bpy.ops.material.paint_asset('EXEC_DEFAULT', True, action=action, **reference(library, items[kind]))

    obj = context.object
    mat = obj.active_material
    mat.paint_stack.resolution = 128
    bpy.ops.material.paint_stack_setup()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_stack_select()
    layer = mat.paint_stack.active
    assert shelf.target_label(context, 'mask', False) == 'Attach to ' + layer.name
    assert shelf.target_label(context, 'base', True) == 'Replace ' + mat.name + ' on ' + obj.name
    layer.lock_color = layer.lock_roughness = layer.lock_metallic = layer.lock_height = True
    assert apply('mask') == {'CANCELLED'}
    layer.lock_color = layer.lock_roughness = layer.lock_metallic = layer.lock_height = False
    layer.visible = False
    assert apply('mask') == {'CANCELLED'}
    layer.visible = True
    original = set(bpy.data.user_map())
    base = io.base_values(root / items['base']['path'], items['base'])
    assert base['roughness'] == .25 and base['metallic'] == 1.
    assert original == set(bpy.data.user_map())
    area = next(a for a in context.screen.areas if a.type == 'VIEW_3D')
    shading = area.spaces.active.shading
    before = shading.type, shading.use_scene_world, context.scene.world, len(context.preferences.studio_lights)
    with context.temp_override(area=area):
        item = items['environment']
        preview = io.LightPreview(context, root / item['path'], item)
        assert not shading.use_scene_world and shading.studio_light == preview.light.name
        assert context.scene.world == before[2]
        preview.restore()
    assert before == (shading.type, shading.use_scene_world, context.scene.world, len(context.preferences.studio_lights))
    assert original == set(bpy.data.user_map())
    brush = context.tool_settings.image_paint.brush
    old_brush = brush.name
    bpy.ops.ed.undo_push(message="Before alpha")
    assert apply('stamp') == {'FINISHED'}
    assert not brush.mask_texture
    brush = context.tool_settings.image_paint.brush
    assert not brush.library
    assert brush.mask_texture.image.packed_file and not brush.mask_texture.image.asset_data
    assert set(bpy.data.user_map()) - original == {brush, brush.mask_texture, brush.mask_texture.image}
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert context.tool_settings.image_paint.brush.name == old_brush
    assert bpy.ops.ed.redo() == {'FINISHED'}
    assert context.tool_settings.image_paint.brush.mask_texture.image.packed_file
    print('PASS reversible environment preview, alpha and blocked mask targets')
    mat = context.object.active_material
    before = len(mat.paint_stack.layers)
    old_material = mat.name
    target = mat.node_tree.nodes.active.image.name
    bpy.ops.ed.undo_push(message="Before steel")
    assert apply('smart') == {'FINISHED'}
    stack = context.object.active_material.paint_stack
    assert len(stack.layers) == before + 6
    assert stack.layers[before].recipe_role == 'base'
    assert stack.active.recipe_role == 'scratch'
    assert all(stack.maps[role].image.packed_file for role in ('CURVATURE', 'CAVITY', 'AO'))
    assert bpy.ops.ed.undo() == {'FINISHED'}
    mat = context.object.active_material
    assert mat.name == old_material and len(mat.paint_stack.layers) == before
    assert mat.node_tree.nodes.active.image.name == target
    assert apply('base') == {'FINISHED'}
    stack = context.object.active_material.paint_stack
    assert len(stack.layers) == before + 1 and stack.active.roughness == .25
    assert apply('mask') == {'FINISHED'}
    stack = context.object.active_material.paint_stack
    assert stack.active.effects[-1].seed == 9
    assert apply('base', 'REPLACE') == {'FINISHED'}
    assert len(context.object.active_material.paint_stack.layers) == 1
    print("PASS insert above selection, replace, mask attach, missing maps and one-step undo")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve())
