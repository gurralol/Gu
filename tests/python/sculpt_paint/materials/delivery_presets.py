# SPDX-License-Identifier: GPL-2.0-or-later
"""Decode all delivered presets and verify the configured target channel layouts."""
from pathlib import Path
import tempfile
import sys

import bpy
import numpy as np
from bl_operators import material_delivery as delivery, material_delivery_presets as presets

sys.path.insert(0, str(Path(__file__).parent))
from delivery_templates import make, read


def test(folder):
    stack = make()
    stack.template.pattern = '{set}-{map}'
    images = {}
    counts = dict(PBR=5, GLTF=3, UNREAL=3, UNITY=4, UNLIT=1, DISPLACEMENT=1)
    for name, *_ in presets.PRESETS:
        assert bpy.ops.material.export_preset(preset=name) == {'FINISHED'}
        directory, warnings = delivery.export(stack, folder)
        assert not warnings and len(stack.template.maps) == counts[name]
        assert stack.template.pattern == '{set}-{map}'
        images[name] = {m.name: read(directory/delivery.filename(stack, m, 1001)) for m in stack.template.maps}
        if name != 'DISPLACEMENT':
            expected = 1.055*np.array([.18, .5, .15])**(1/2.4)-.055
            np.testing.assert_allclose(images[name]['BaseColor'][7, 9], [*expected, 128/255], atol=1/255)
    for name, expected in [('Roughness', .27), ('Metallic', .824), ('Occlusion', 1.)]:
        np.testing.assert_allclose(images['PBR'][name][12, 8], [expected]*3+[1.], atol=1/65535)
    for name in ('GLTF', 'UNREAL'):
        np.testing.assert_allclose(images[name]['ORM'][12, 8], [1., .27, .824, 1.], atol=1/255)
    normal = images['GLTF']['Normal']
    assert np.ptp(normal[..., 1]) > .05
    np.testing.assert_allclose(images['UNITY']['Normal'], normal)
    normal[..., 1] = 1 - normal[..., 1]
    np.testing.assert_allclose(images['UNREAL']['Normal'], normal, atol=1.01/255)
    np.testing.assert_allclose(images['UNITY']['MetallicSmoothness'][12, 8], [.824, 0., 0., .73], atol=1/255)
    np.testing.assert_allclose(images['DISPLACEMENT']['Displacement'][12, 8], [-.6]*3+[1.], atol=1e-5)
    print("PASS six editable output presets, ORM, smoothness, signed displacement and normal conventions")


def live(ctx, window, shot, key, folder):
    stack = make()
    assert bpy.ops.material.export_preset(preset='PBR') == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Separate PBR")
    with window('VIEW_3D'):
        bpy.ops.material.export_preset('INVOKE_DEFAULT', preset='GLTF')
    yield .45
    key('ESC')
    yield .3
    assert len(stack.template.maps) == 5
    assert bpy.ops.material.export_preset('EXEC_DEFAULT', True, preset='UNITY') == {'FINISHED'}
    stack.template.index = 2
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
