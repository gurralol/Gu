# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise every native paint command, including tools that no panel offers yet.

See docs/plans/PAINTING_AUDIT.md for the commands that still need controls.
"""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from bl_operators.material_native import BUILTIN, RANGES
from bl_operators.surface_patterns import KINDS, UV_KINDS
from bl_ui.properties_material import _NATIVE_FILTERS, _NATIVE_GENERATORS

SHELF_MASKS = ('RUNOFF', 'CHIPS', 'EXPOSE', 'SCRATCH', 'PORES', 'WOOD', 'EDGE', 'RECESS', 'SLOPE',
               'ELEVATION', 'EDGE_BREAK', 'STREAKS', 'WEAR', 'DIRT', 'DUST', 'OXIDE', 'SEAM', 'HIGHLIGHT')


def scene():
    """Four square faces in a row across one UV tile."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("Strip")
    mesh.from_pydata([(x, y, 0.) for y in range(2) for x in range(5)], [],
                     [(x, x+1, x+6, x+5) for x in range(4)])
    obj = bpy.data.objects.new("Strip", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    uv = mesh.uv_layers.new()
    for loop in mesh.loops:
        x, y = mesh.vertices[loop.vertex_index].co[:2]
        uv.uv[loop.index].vector = x*.25, y
    mesh.materials.append(bpy.data.materials.new("Strip"))
    assert bpy.ops.material.native_start(resolution=64) == {'FINISHED'}
    bpy.context.view_layer.update()
    return obj.active_material.native_paint


def edit(**settings):
    assert bpy.ops.paint.native_layer(**settings) == {'FINISHED'}


def record(**settings):
    assert bpy.ops.paint.native_record(**settings) == {'FINISHED'}


def layer(stack):
    entry = stack.entries[stack.active_uid]
    while entry.kind != 'LAYER':
        entry = stack.entries[entry.parent_uid]
    return entry


def fill():
    stack = scene()
    edit(action='FILL', name="Fill", color=(.2, .5, .8, 1))
    return stack, layer(stack)


def coverage(stack):
    return np.array(stack.entries[stack.active_uid].image.pixels[3::4]).reshape(64, 64)


def channel(stack, owner, role):
    return next(e for e in stack.entries if e.kind == 'CHANNEL' and e.parent_uid == owner.uid and e.role == role)


def image(name, value=None):
    """Packed float image. Without a value it holds a horizontal ramp."""
    result = bpy.data.images.new(name, 64, 64, alpha=True, float_buffer=True)
    result.colorspace_settings.name = 'Non-Color'
    result.alpha_mode = 'CHANNEL_PACKED'
    pixels = np.ones((64, 64, 4), np.float32)
    pixels[..., :3] = np.linspace(0, 1, 64)[None, :, None] if value is None else value
    result.pixels.foreach_set(pixels.ravel())
    result.pack()
    return result


def handles(*points):
    return [dict(name="Handle", location=(x, y, 0), is_start=True, mouse=(0, 0), mouse_event=(0, 0),
                 pressure=1, size=1, x_tilt=0, y_tilt=0, time=0) for x, y in points]


def panel_commands():
    for kind in _NATIVE_GENERATORS:
        stack, item = fill()
        edit(action='GENERATOR', uid=item.uid, effect=kind)
        assert evaluate('color')[..., 3].std() > .01, kind
    for kind in _NATIVE_FILTERS:
        for role in ('MASK', 'color', 'roughness'):
            stack, item = fill()
            edit(action='FILTER', uid=item.uid, channel=role, effect=kind)
            evaluate('color')
            evaluate('roughness')
    print("PASS procedural masks and filters", flush=True)
    for kind, _, _ in KINDS:
        if kind in {'IMAGE', 'NONE'}:
            continue
        stack = scene()
        edit(action='PATTERN_LAYER', name=kind, effect='SURFACE.' + kind)
        pattern = next(e for e in stack.entries if e.role == 'SURFACE.' + kind)
        for mapping in ('OBJECT', 'TRIPLANAR', 'UV'):
            edit(action='BIND_SURFACE', uid=pattern.uid, mapping=mapping)
            assert evaluate('color').std() > .001, (kind, mapping)
    for kind, _, _ in UV_KINDS:
        stack, item = fill()
        roughness = channel(stack, item, 'roughness')
        roughness.locked = False
        roughness.factor = .9
        edit(action='PATTERN', uid=item.uid, channel='roughness', effect=kind)
        assert evaluate('roughness')[..., 0].std() > .01, kind
    print("PASS pattern layers, mappings and channel patterns", flush=True)
    for key, desc in BUILTIN.items():
        stack, item = fill()
        role = 'tangent_normal' if key == 'normal' else key
        edit(action='OUTPUT', uid=item.uid, channel=role, name=desc.label, range_max=RANGES.get(key, 1.))
        next(e for e in stack.entries if e.role == 'OUTPUT.' + role).shader_output = True
        assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}, key
    print("PASS", len(BUILTIN), "optional shader channels", flush=True)


def masked_fill():
    """One recorded gesture on a fill mask changes every enabled channel."""
    stack, item = fill()
    for role, value in (('roughness', .9), ('metallic', .7)):
        entry = channel(stack, item, role)
        entry.locked = False
        entry.factor = value
    assert bpy.ops.material.native_target(uid=item.uid, channel='mask') == {'FINISHED'}
    record(action='DRAW', region_face=0, region_mode='FACE', region_uv=(.1, .5), erase=True)
    for role in ('color', 'roughness', 'metallic'):
        alpha = evaluate(role)[..., 3]
        assert alpha[32, 8] == 0 and alpha[32, 40] == 1, role
    print("PASS one mask controls several channels", flush=True)


def engine_commands():
    for mode, covered in (('FACE', .25), ('ELEMENT', 1), ('ISLAND', 1), ('MATERIAL', 1)):
        stack = scene()
        record(action='DRAW', region_face=0, region_mode=mode, region_uv=(.1, .5), color=(1, 0, 0))
        assert coverage(stack).mean() == covered, mode
    stack = scene()
    record(action='DRAW', region_face=0, region_mode='FACE', region_uv=(.1, .5), color=(1, 0, 0))
    record(action='EDIT', index=0, strength=.5)
    np.testing.assert_allclose(coverage(stack).max(), .5, atol=1/255)
    record(action='DRAW', region_face=0, region_mode='FACE', region_uv=(.1, .5), erase=True)
    assert not coverage(stack).any()
    print("PASS polygon fills, subtraction and recorded stroke strength", flush=True)

    path = handles((.4, .4), (1.6, .5), (2.6, .6), (3.6, .5))
    view = (.5, 0, 0, -1, 0, 2, 0, -1, 0, 0, -1, 0, 0, 0, 0, 1)
    for tool, points, settings in (
            ('RIBBON', path, dict(path_width=.3)),
            ('STITCHES', path, dict(path_width=.2, path_spacing=.3)),
            ('TRAILS', path[:1], dict(path_width=.08, path_field=(1, 0, 0), path_trail='DRIP')),
            ('DECAL', path[1:2], dict(path_width=1, path_depth=.5)),
            ('PROJECTION', [], dict(path_matrix=view, path_center=(.5, .5), path_viewport=(800, 200)))):
        stack = scene()
        if tool in {'DECAL', 'PROJECTION'}:
            settings['path_image'] = image("Decal", (1, 0, 0)).session_uid
        record(action='DRAW', path_tool=tool, region_face=0, stroke=points, color=(1, 0, 0), **settings)
        painted = coverage(stack)
        assert painted.max() == 1 and painted.mean() > .002, (tool, painted.max(), painted.mean())
    print("PASS ribbon, stitches, trails, decal and projection", flush=True)

    stack = scene()
    record(action='DRAW', path_tool='STAMP', region_face=0, stroke=path[:2], path_width=.4, path_mark='BOLT')
    item = layer(stack)
    painted = {e.role for e in stack.entries if e.parent_uid == item.uid and e.kind == 'CHANNEL' and
               any(t.parent_uid == e.uid and t.image for t in stack.entries)}
    assert painted == {'color', 'roughness', 'metallic', 'height', 'tangent_normal'}, painted
    stack = scene()
    record(action='DRAW', region_face=0, region_mode='FACE', region_uv=(.1, .5), color=(1, 0, 0))
    source = layer(stack)
    record(action='DRAW', path_tool='CLONE', region_face=0, stroke=handles((.5, .5), (2.5, .5)),
           path_width=.3, path_source_layer=source.uid, path_source_uid=source.uid)
    assert layer(stack) != source and coverage(stack).any()
    print("PASS material stamp and aligned clone across channels", flush=True)

    def shelf(action, effect):
        maps = [image(role, value).session_uid for role, value in (
            ('CURVATURE', None), ('CAVITY', None), ('AO', None), ('NORMAL', (.5, .5, 1)), ('POSITION', None))]
        edit(action=action, uid=layer(stack).uid, effect=effect, shelf_maps=maps, extent=(4, 1, 1),
             reference_size=4, scale=.16)
        evaluate('color')

    for index in range(2, 7):
        stack = scene()
        shelf('SHELF_MATERIAL', f'offline-smart-00{index}')
        assert sum(e.kind == 'LAYER' for e in stack.entries) == 5
    for kind in SHELF_MASKS:
        stack, item = fill()
        shelf('SHELF_MASK', kind)
        assert any(e.role == 'MASK.' + kind for e in stack.entries)
    print("PASS", len(SHELF_MASKS), "smart masks and five smart materials", flush=True)


if __name__ == '__main__':
    panel_commands()
    masked_fill()
    engine_commands()
