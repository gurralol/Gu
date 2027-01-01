# SPDX-License-Identifier: GPL-2.0-or-later
"""One projected stroke across three native canvases with different pixel densities."""
from pathlib import Path
import sys
import bpy
import numpy as np
from bl_operators import material_sets, material_output

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stylized'))
from strokes import pixels, samples, paint, set_view3d_context_override


def panels():
    ctx = bpy.context
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    mesh = bpy.data.meshes.new("Three strips")
    mesh.from_pydata([(x, 0, z) for z in (-1, 1) for x in (-1.5, -.5, .5, 1.5)], [],
                     [(i, i+1, i+5, i+4) for i in range(3)])
    uv = mesh.uv_layers.new()
    for i, loop in enumerate(mesh.loops):
        x, _, z = mesh.vertices[loop.vertex_index].co
        uv.uv[i].vector = (x + 1.5 - i//4, .5 + .375*z)
    obj = bpy.data.objects.new("Three strips", mesh)
    ctx.collection.objects.link(obj)
    ctx.view_layer.objects.active = obj
    obj.select_set(True)
    sizes = [128, 256, 64]
    for i, size in enumerate(sizes):
        mat = bpy.data.materials.new(('Skin', 'Fabric', 'Metal')[i])
        mesh.materials.append(mat)
        mesh.polygons[i].material_index = i
        mat.paint_stack.resolution = size
    ctx.view_layer.update()
    assert bpy.ops.material.set_batch(action='LEGACY') == {'FINISHED'}
    first, second, third = stacks = [s for _, _, s in material_sets.sets(ctx)]
    assert [s.resolution for s in stacks] == sizes
    assert obj.active_material == first.id_data
    first.export_preset = 'ORM'
    third.delivery.enabled = False
    assert bpy.ops.material.set_batch(action='COPY') == {'FINISHED'}
    assert second.export_preset == 'ORM' and third.export_preset == 'SEPARATE'
    third.delivery.locked = True
    second.active.locked = True
    for cmd in ('LOCK', 'UNLOCK'):
        assert bpy.ops.material.set_batch(action=cmd) == {'FINISHED'}
    assert second.active.locked and second.active.coverage['_gu_paint_lock']
    second.active.locked = False
    for i, stack in enumerate(stacks):
        stack.active.color = ((.77, .25, .08), (.10, .45, .76), (.14, .26, .38))[i]
    return stacks


def stroke(stacks):
    ctx = bpy.context
    ctx.preferences.experimental.use_3d_texture_paint = False
    override = ctx.copy()
    set_view3d_context_override(override)
    with ctx.temp_override(**override):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    assert bpy.ops.material.paint_all_slots() == {'FINISHED'}
    override = ctx.copy()
    set_view3d_context_override(override)
    region = override['region']
    with ctx.temp_override(**override):
        assert bpy.ops.brush.asset_activate(asset_library_type='ESSENTIALS', relative_asset_identifier=
            "brushes/essentials_brushes-mesh_texture.blend/Brush/Paint Hard") == {'FINISHED'}
        ctx.tool_settings.image_paint.brush.use_alpha = True
    events = samples(lambda x, y: (region.width*x, region.height*y), 'line', 96)
    paint(override, events)
    changed = [int(np.count_nonzero(pixels(s.active.coverage)[3::4])) for s in stacks]
    print('Stroke counts', changed, flush=True)
    assert changed[1] > changed[0] > 28 and not changed[2]


def overrides(stack):
    assert bpy.ops.material.set_override(role='roughness') == {'FINISHED'}
    assert bpy.ops.material.set_override(role='roughness') == {'CANCELLED'}
    try:
        material_output.evaluate_tile(stack, 1001)
        raise AssertionError('Missing source accepted')
    except ValueError as ex:
        assert 'override' in str(ex)
    override = stack.delivery.overrides[0]
    image = override.image = bpy.data.images.new("Damp", 7, 5, alpha=True, float_buffer=True)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set(np.full(7*5*4, .26, np.float32))
    image.update()
    image.pack()
    normal = material_output.evaluate_tile(stack, 1001)
    np.testing.assert_allclose(normal['roughness'][0], .26)
    override.enabled = False
    assert np.min(material_output.evaluate_tile(stack, 1001)['roughness'][0]) < .02
    assert bpy.ops.material.set_override(remove=0) == {'FINISHED'}


def live(ctx, window, shot, key, folder):
    panels()
    with window('VIEW_3D'):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    yield .45
    for factor in (1., 1.25):
        ctx.preferences.view.ui_scale = factor
        yield .45
        with window('VIEW_3D'):
            bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='MATERIAL_PT_texture_sets', keep_open=True)
        yield .45
        shot(str(factor))
        key('ESC')
        yield .4
    overrides(ctx.object.active_material.paint_stack)
    bpy.ops.ed.undo_push(message="Before locking paint")
    bpy.ops.material.set_batch('EXEC_DEFAULT', True, action='LOCK')
    assert ctx.object.active_material.paint_stack.delivery.locked
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .4
    assert not ctx.object.active_material.paint_stack.delivery.locked


if __name__ == '__main__':
    stacks = panels()
    overrides(stacks[0])
    stroke(stacks)
    print("PASS per-set resolution, native projection, locks and independent output overrides")
