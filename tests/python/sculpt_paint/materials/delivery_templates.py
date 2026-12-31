# SPDX-License-Identifier: GPL-2.0-or-later
"""Native editable texture templates with independent readback."""
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bl_operators import material_delivery as delivery, material_recipe, material_graph


def make():
    mat = material_recipe.apply_base(bpy.context, resolution=32)
    mat.name = "Cobalt A"
    stack = mat.paint_stack
    layer = stack.active
    layer.color = (.18, .5, .15)
    layer.roughness, layer.metallic, layer.height = .27, .824, -.6
    layer.fill = False
    alpha = np.zeros((32, 32, 4), np.float32)
    alpha[4:26, 4:19] = 1.
    alpha[6:10, 4:19] = .5
    layer.coverage.pixels.foreach_set(alpha.ravel())
    layer.coverage.update()
    layer.coverage.pack()
    return stack


def read(path):
    img = bpy.data.images.load(str(path), check_existing=False)
    img.colorspace_settings.name = 'Non-Color'
    img.alpha_mode = 'CHANNEL_PACKED'
    try:
        return material_graph.pixels(img)
    finally:
        bpy.data.images.remove(img)


def test(folder):
    stack = make()
    template = stack.template
    template.pattern = '{object}-{set}-{map}-{udim}'
    template.padding = 2
    delivery.add(template, 'Base', encoding='SRGB', fmt='PNG8')
    delivery.add(template, 'Data', (1., 'roughness', 'metallic', '!roughness'), fmt='TGA')
    delivery.add(template, 'Depth', ('height', 'height', 'height', 'coverage'), fmt='EXR')
    delivery.add(template, 'Warn', ('height', 'bias', 1.56, .75), fmt='PNG16')
    delivery.add(template, 'Coat', alpha='PREMUL', fmt='EXR')
    template.convention = 'DIRECTX'
    path = str(folder/'custom.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    stack = bpy.context.object.active_material.paint_stack
    out, warnings = delivery.export(stack, folder)
    assert len(warnings) == 1 and 'Warn' in warnings[0] and 'clipped' in warnings[0], warnings
    assert len(list(out.iterdir())) == 6 and (out/"manifest.json").is_file()
    pixels = {}
    for item in stack.template.maps:
        name = delivery.filename(stack, item, 1001)
        assert name.startswith(f"Cube-Cobalt_A-{item.name}-1001.")
        pixels[item.name] = read(out/name)
    np.testing.assert_allclose(pixels['Data'][13, 9], (1., .27, .824, .73), atol=1/255)
    np.testing.assert_allclose(pixels['Depth'][13, 9], (-.6, -.6, -.6, 1.), atol=1e-5)
    np.testing.assert_allclose(pixels['Warn'][13, 9], (0., .2, 1., .75), atol=2/65535)
    np.testing.assert_allclose(pixels['Coat'][7, 9, :3], np.array([.18, .5, .15])*128/255, atol=1e-5)
    expected = 1.055*np.array([.18, .5, .15])**(1/2.4)-.055
    np.testing.assert_allclose(pixels['Base'][13, 3, :3], expected, atol=1/255)
    assert pixels['Base'][13, 3, 3] == 0 and pixels['Base'][13, 1, 0] == 0
    assert pixels['Base'][7, 9, 3] != pixels['Base'][-8, 9, 3]
    assert np.min(pixels['Data'][0, 0, 1:3]) == 0
    for template in ('../map', '{set.name}', 'CON', '{missing}', ''):
        stack.template.pattern = template
        try:
            delivery.filename(stack, stack.template.maps[0], 1001)
            raise AssertionError(template)
        except ValueError:
            pass
    print("PASS file tokens, independent RGBA routing, padding, inversion, PNG8/16, TGA and EXR")


def live(ctx, window, shot, key, folder):
    stack = make()
    assert bpy.ops.material.export_template(directory=str(folder)) == {'CANCELLED'}
    with window('VIEW_3D'):
        bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='MATERIAL_PT_export_template', keep_open=True)
    yield .45
    shot("empty")
    key('ESC')
    yield .35
    bpy.ops.ed.undo_push(message="Before output")
    assert bpy.ops.material.template_map('EXEC_DEFAULT', True) == {'FINISHED'}
    item = stack.template.maps[0]
    item.name = 'MetalSmooth'
    item.format = 'TGA'
    item.encoding = 'LINEAR'
    for i, route in enumerate(item.routes):
        route.source = ('metallic', 'constant', 'constant', 'roughness')[i]
        route.invert = i == 3
    for factor in (1., 1.25):
        ctx.preferences.view.ui_scale = factor
        yield .45
        with window('VIEW_3D'):
            bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='MATERIAL_PT_export_template', keep_open=True)
        yield .45
        shot(str(factor))
        key('ESC')
        yield .35
    with tempfile.TemporaryDirectory() as output:
        assert bpy.ops.material.export_template(directory=output) == {'FINISHED'}
        assert len(list(Path(output).glob('*/*.tga'))) == 1
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .45
    assert not ctx.object.active_material.paint_stack.template.maps


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
