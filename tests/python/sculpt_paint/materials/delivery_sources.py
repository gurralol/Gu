# SPDX-License-Identifier: GPL-2.0-or-later
"""Separate material evaluation, paint and Cycles bake, including real neutral-light readback."""
from pathlib import Path
import tempfile
import sys

import bpy
import numpy as np
from bl_operators import material_delivery as delivery, material_delivery_sources as sources, paint_stack

sys.path.insert(0, str(Path(__file__).parent))
from delivery_templates import make, read


def neutral(path):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 8
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.seed = 731
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = scene.render.resolution_y = 72
    scene.render.filepath = str(path)
    scene.world = bpy.data.worlds.new("Neutral")
    scene.world.color = (.8, .8, .8)
    bpy.data.objects['Light'].hide_render = True
    assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    return read(path)


def reimport(stack, directory):
    mat = bpy.data.materials.new("Delivery")
    tree = mat.node_tree
    shader = paint_stack.principled(mat)
    for item in stack.template.maps:
        tex = tree.nodes.new('ShaderNodeTexImage')
        tex.image = bpy.data.images.load(str(directory/delivery.filename(stack, item, 1001)))
        tex.image.colorspace_settings.name = 'Non-Color'
        tree.links.new(tex.outputs['Color'], shader.inputs[item.name])
    return mat


def test(folder):
    ctx = bpy.context
    stack = make()
    mat = stack.id_data
    stack.active.height = 0.
    delivery.add(stack.template, 'Base Color', fmt='EXR')
    for role in ('roughness', 'metallic'):
        delivery.add(stack.template, role.title(), (role,)*3+(1.,), fmt='EXR')
    paint = delivery.inputs(stack, 1001)
    assert paint['alpha'][2, 2, 0] == 0.
    stack.template.source = 'MATERIAL'
    bases, _, _ = sources.principled_bases(stack)
    out, warnings = delivery.export(stack, folder)
    assert not warnings
    fields = delivery.inputs(stack, 1001)
    assert fields['alpha'].min() == 1
    for role, item in zip(('color', 'roughness', 'metallic'), stack.template.maps):
        expected = (1-paint['alpha'])*np.asarray(bases[role])+paint['alpha']*paint[role]
        np.testing.assert_allclose(fields[role], expected, atol=.0001)
        result = read(out/delivery.filename(stack, item, 1001))
        np.testing.assert_allclose(result[..., :expected.shape[-1]], expected, atol=.0001)
    direct = neutral(folder/"before.png")
    ctx.object.active_material = reimport(stack, out)
    after = neutral(folder/"after.png")
    ctx.object.active_material = mat
    difference = abs(direct-after)
    print("Neutral error", difference.mean(), np.quantile(difference, .99), flush=True)
    assert direct[..., :3].std() > .02 and difference.mean() < .01 and np.quantile(difference, .99) < .06
    tree = mat.node_tree
    shader = paint_stack.principled(mat)
    mix = shader.inputs['Base Color'].links[0].from_node
    noise = tree.nodes.new("ShaderNodeTexNoise")
    tree.links.new(noise.outputs['Color'], mix.inputs[6])
    try:
        sources.preflight(stack)
        raise AssertionError("Skipped unsupported links")
    except ValueError as error:
        assert noise.name in str(error) and 'Base Color' in str(error)
    stack.template.source = 'BAKE'
    stack.template.pass_type = 'EMIT'
    assert bpy.ops.material.export_template(directory=str(folder)) == {'CANCELLED'}
    assert bpy.ops.material.export_preset(preset='UNLIT') == {'FINISHED'}
    item = stack.template.maps[0]
    item.format, item.encoding = 'EXR', 'LINEAR'
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.inputs['Color'].default_value = (.61, .095, .43, 1.)
    surface = tree.get_output_node('ALL').inputs['Surface']
    tree.links.new(emission.outputs[0], surface)
    db = (bpy.data.worlds, bpy.data.scenes, bpy.data.images, bpy.data.materials, bpy.data.meshes)
    counts = tuple(map(len, db))
    for mode in ('EMIT', 'COMBINED'):
        stack.template.pass_type = mode
        path, warnings = delivery.export(stack, folder)
        assert not warnings
        actual = read(path/delivery.filename(stack, item, 1001))
        print(mode, actual.max((0,1)), actual.mean((0,1)),flush=True)
        np.testing.assert_allclose(actual[..., :3].max((0, 1)), [.61, .095, .43], atol=.002)
    for loop in ctx.object.data.uv_layers.active.uv:
        loop.vector.x += 2
        loop.vector.y += 1
    shifted = sources.bake(ctx, stack, 1013)
    np.testing.assert_allclose(shifted['color'], actual[..., :3], atol=1e-5)
    assert tuple(map(len, db)) == counts and surface.links[0].from_node == emission
    print("PASS material evaluation, direct/reimport neutral render, unsupported links, EMIT and COMBINED")


def live(ctx, window, shot, key, folder):
    stack = make()
    assert bpy.ops.material.export_preset(preset='PBR') == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Material")
    stack.template.source = 'BAKE'
    stack.template.pass_type = 'EMIT'
    assert bpy.ops.material.export_template(directory=str(folder)) == {'CANCELLED'}
    assert bpy.ops.material.export_preset('EXEC_DEFAULT', True, preset='UNLIT') == {'FINISHED'}
    for factor in (1., 1.25):
        ctx.preferences.view.ui_scale = factor
        yield .45
        with window('VIEW_3D'):
            bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='MATERIAL_PT_export_template', keep_open=True)
        yield .45
        shot(str(factor))
        key('ESC')
        yield .35
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .45
    assert len(ctx.object.active_material.paint_stack.template.maps) == 5


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
