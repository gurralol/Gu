# SPDX-License-Identifier: GPL-2.0-or-later
"""Pick, fill and place marks with the surface tools of the toolbar."""
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_reach import scene, image
from native_brush import view, activate, paint, pixels, samples
from bl_operators import paint_surface as tools
from bl_operators.paint_maps import packed_map
from bl_ui.space_toolsystem_common import ToolSelectPanelHelper

ROLES = ('color', 'roughness', 'metallic', 'height')


def stack():
    return bpy.context.object.active_material.native_paint


def options(**settings):
    opt = bpy.context.scene.paint_surface
    for key, value in settings.items():
        setattr(opt, key, value)
    return opt


def value(role, u, v=.5):
    result = evaluate(role)
    size = int(round((result.size//4)**.5))
    return result.reshape(size, size, 4)[int(v*size), int(u*size)]


def at(x, y=.5):
    """Handle on the strip, which spans four units."""
    return dict(face=int(x), point=[x, y, 0], uv=[x/4, y])


def color(rgb):
    brush = bpy.context.tool_settings.image_paint
    brush.unified_paint_settings.color = rgb
    if brush.brush and not brush.brush.use_unified_color:
        brush.brush.color = rgb


def layers():
    return [e for e in stack().entries if e.kind == 'LAYER']


def toolbar():
    for space, mode, count in (('VIEW_3D', 'PAINT_TEXTURE', 8), ('IMAGE_EDITOR', 'PAINT', 7)):
        cls = ToolSelectPanelHelper._tool_class_from_space_type(space)
        flat = ToolSelectPanelHelper._tools_flatten(cls._tools[mode])
        found = [t for t in flat if t and not callable(t) and t.idname.startswith("builtin.paint_")]
        assert len(found) == count, [t.idname for t in found]
        for tool in found:
            assert tool.keymap and tool.icon, tool.idname
    print("PASS toolbar entries in both editors", flush=True)


def picking():
    scene()
    ctx = view()
    with bpy.context.temp_override(**{k: ctx[k] for k in ('window', 'area', 'region')}):
        bpy.ops.view3d.view_axis(type='TOP')
        bpy.ops.view3d.view_selected()
        region, space = ctx['region'], ctx['area'].spaces.active
        space.region_3d.update()
        from bpy_extras.view3d_utils import location_3d_to_region_2d
        surface = tools.Surface(bpy.context)
        for x in (.5, 1.25, 3.8):
            mouse = location_3d_to_region_2d(region, space.region_3d, Vector((x, .3, 0)))
            hit = surface.pick(bpy.context, region, mouse)
            assert hit['face'] == int(x)
            np.testing.assert_allclose(hit['uv'], (x/4, .3), atol=.01)
            np.testing.assert_allclose(hit['point'], (x, .3, 0), atol=.02)
        bpy.context.object.data.polygons[1].hide = True
        surface = tools.Surface(bpy.context)
        mouse = location_3d_to_region_2d(region, space.region_3d, Vector((1.25, .3, 0)))
        try:
            surface.pick(bpy.context, region, mouse)
        except ValueError:
            pass
        else:
            raise AssertionError("A hidden face was picked")
    obj, mesh = surface.evaluated(bpy.context)
    hit = surface.pick_uv(obj, mesh, (.9, .25))
    assert hit['face'] == 3
    np.testing.assert_allclose(hit['point'], (3.6, .25, 0), atol=1e-5)
    print("PASS pick in the viewport and by UV, skipping hidden faces", flush=True)


def fills():
    for region, faces in (('FACE', {1}), ('ELEMENT', {0, 1, 2, 3}), ('ISLAND', {0, 1, 2, 3}),
                          ('MATERIAL', {0, 1, 2, 3})):
        scene()
        options(region=region)
        color((.2, .4, .6))
        tools.fill_region(bpy.context, at(1.5))
        for face in range(4):
            expected = (.2, .4, .6, 1) if face in faces else (0, 0, 0, 0)
            np.testing.assert_allclose(value('color', (face+.5)/4), expected, atol=.005, err_msg=region)
    options(region='FACE')
    tools.fill_region(bpy.context, at(1.5), erase=True)
    assert value('color', .375)[3] == 0 and value('color', .6)[3] == 1
    color((1, 0, 0))
    options(coverage='REPLACE')
    tools.fill_region(bpy.context, at(3.5))
    assert value('color', .6)[3] == 0
    np.testing.assert_allclose(value('color', .875), (1, 0, 0, 1), atol=.005)
    print("PASS fill, erase and replace every region", flush=True)


def value_fills():
    layer = scene() and next(e for e in stack().entries if e.kind == 'LAYER').uid
    for role, number, expected in (('roughness', .3, .3), ('metallic', .9, .9), ('height', .25, -.5)):
        assert bpy.ops.material.native_target(uid=layer, channel=role) == {'FINISHED'}
        bpy.context.object.active_material.paint_value = number
        tools.fill_region(bpy.context, at(.5))
        np.testing.assert_allclose(value(role, .125)[[0, 3]], (expected, 1), atol=.005, err_msg=role)
        assert value(role, .6)[3] == 0
    assert value('color', .125)[3] == 0
    assert bpy.ops.material.native_target(uid=layer, channel='mask') == {'FINISHED'}
    tools.fill_region(bpy.context, at(.5), erase=True)
    print("PASS fill roughness, metallic, height and a mask", flush=True)


def channel_fills():
    scene()
    channels = bpy.context.tool_settings.image_paint.channels
    ctx = view()
    with bpy.context.temp_override(**ctx):
        activate(ctx, 'Gouache')
    channels.use_channels = True
    channels.use_color = channels.use_roughness = channels.use_metallic = channels.use_height = True
    channels.roughness, channels.metallic, channels.height = .3, .9, .7
    color((.2, .4, .6))
    active = stack().active_uid
    tools.fill_region(bpy.context, at(2.5))
    assert stack().active_uid == active
    np.testing.assert_allclose(value('color', .625), (.2, .4, .6, 1), atol=.005)
    for role, expected in (('roughness', .3), ('metallic', .9), ('height', .4)):
        np.testing.assert_allclose(value(role, .625)[0], expected, atol=.005, err_msg=role)
    count = len(layers())
    options(width=.3)
    tools.place(bpy.context, 'RIBBON', [at(.3), at(3.7)])
    assert len(layers()) == count+1
    assert len(tools.path_targets(stack(), 0)) == 4
    for role, expected in (('roughness', .3), ('metallic', .9), ('height', .4)):
        np.testing.assert_allclose(value(role, .2)[[0, 3]], (expected, 1), atol=.005, err_msg=role)
    print("PASS fill and ribbon across four channels", flush=True)


def mixed():
    """Brush strokes between fills must not block the next fill, and nothing is lost."""
    scene()
    ctx = view()
    with bpy.context.temp_override(**ctx):
        bpy.ops.view3d.view_axis(type='TOP')
        bpy.ops.view3d.view_selected()
    options(region='FACE')
    color((.2, .4, .6))
    tools.fill_region(bpy.context, at(.5))
    with bpy.context.temp_override(**ctx):
        activate(ctx, 'Gouache')
        color((0, 1, 0))
        region = ctx['region']
        paint(ctx, samples(lambda x, y: (x*region.width, y*region.height), 'line', 60))
    before = evaluate('color').reshape(-1, 4).copy()
    green = before[:, 1] > .9
    assert green.any()
    color((1, 0, 0))
    tools.fill_region(bpy.context, at(3.5))
    after = evaluate('color').reshape(-1, 4)
    left = (np.arange(len(after)) % 64) < 47
    np.testing.assert_allclose(after[left], before[left], atol=1/255)
    np.testing.assert_allclose(value('color', .875), (1, 0, 0, 1), atol=.005)
    tools.fill_region(bpy.context, at(2.5))
    print("PASS fills between brush strokes", flush=True)


def marks():
    scene()
    options(width=.3, smooth=False)
    color((1, 0, 0))
    opt = bpy.context.scene.paint_surface
    for tool, points in (('RIBBON', [at(.5), at(3.5)]), ('STITCHES', [at(.5), at(3.5)]), ('TRAILS', [at(2)]),
                         ('DECAL', [at(1.5)])):
        if tool == 'DECAL':
            opt.image = image("Decal", (1, 0, 0))
        names = {e.uid for e in layers()}
        tools.place(bpy.context, tool, points)
        created = [e for e in layers() if e.uid not in names]
        assert [e.name for e in created] == [tools.LABELS[tool]]
        assert list(tools.editable(stack())) == [(tools.LABELS[tool], 0)]
        kind, saved, values, key = tools.saved_mark(stack(), 0)
        assert kind == tool and len(saved) == len(points) and abs(values['width']-.3) < 1e-6
        restored = [tools.Surface(bpy.context).restore(bpy.context, p) for p in saved]
        for point, original in zip(restored, points):
            np.testing.assert_allclose(point['point'], original['point'], atol=1e-4)
        before = evaluate('color').copy()
        for point in restored:
            point['point'][1] = .25
        tools.place(bpy.context, tool, restored, key)
        assert np.any(evaluate('color') != before), tool
        assert len(layers()) == len(names)+1
    for tool, points in (('STAMP', [at(1), at(3)]), ('CLONE', [at(.5), at(2.5)])):
        count = len(layers())
        opt.source_layer = "Ribbon"
        tools.place(bpy.context, tool, points)
        assert len(layers()) == count+1
        kind, saved, values, key = tools.saved_mark(stack(), -1)
        assert kind == tool and len(saved) == len(points)
        previous = tools.paint_layer(stack())
        restored = [dict(tools.Surface(bpy.context).restore(bpy.context, p), pressure=p.get('pressure', 1))
                    for p in saved]
        tools.place(bpy.context, tool, restored, key)
        assert previous.hidden and len(layers()) == count+2
    print("PASS place and edit ribbon, stitches, trails, decal, stamp and clone", flush=True)


def baked_ids():
    """Two ID colors split the strip in halves that do not follow the polygons."""
    scene()
    ids = np.ones((64, 64, 4), np.float32)
    ids[:, :40, :3] = (1, 0, 0)
    ids[:, 40:, :3] = (0, 1, 0)
    for role in ('MATERIAL_ID', 'OBJECT_ID'):
        baked = packed_map(role, ids, channel_packed=True)
        assert bpy.ops.material.bind_native_map(role=role, image=baked.name) == {'FINISHED'}
    for role, place, inside, outside in (('MATERIAL_ID', .5, .55, .7), ('OBJECT_ID', 3.5, .7, .55)):
        options(region='ID', id_map=role, coverage='REPLACE')
        color((.2, .4, .6))
        tools.fill_region(bpy.context, at(place))
        np.testing.assert_allclose(value('color', inside), (.2, .4, .6, 1), atol=.005, err_msg=role)
        assert value('color', outside)[3] == 0, role
    print("PASS fill by baked material and object ID", flush=True)


def patterns():
    """Every stamp and trail paints, and no two look the same."""
    for tool, field, kinds in (('STAMP', 'mark', tools.STAMPS), ('TRAILS', 'trail', tools.TRAILS)):
        results = {}
        for kind, _, _ in kinds:
            scene()
            options(width=.6 if tool == 'STAMP' else .1, field=(1, 0, 0), **{field: kind})
            color((1, 0, 0))
            tools.place(bpy.context, tool, [at(1.5)])
            results[kind] = np.concatenate([evaluate(role).ravel() for role in (ROLES if tool == 'STAMP'
                                                                                else ROLES[:1])])
            assert evaluate('color')[..., 3].max() > .5, kind
            assert tools.saved_mark(stack(), 0 if tool == 'TRAILS' else -1)[2][field] == kind
        names = list(results)
        for i, first in enumerate(names):
            for second in names[i+1:]:
                assert np.any(results[first] != results[second]), (first, second)
    print("PASS bolt, scar, seam, panel, rain, drips, cracks and impact", flush=True)


def stencil():
    """A stencil paints the brush color where the image is bright. Without it the image itself is painted."""
    matrix = ((.5, 0, 0, -1), (0, 2, 0, -1), (0, 0, -.1, 0), (0, 0, 0, 1))
    point = dict(matrix=matrix, size=(800, 200), center=(.5, .5))
    results = {}
    for name, settings in (('image', {}), ('stencil', dict(stencil=True)), ('inverted', dict(stencil=True, invert=True))):
        scene()
        opt = options(scale=4, **settings)
        opt.image = image("Ramp")
        color((1, 0, 0))
        tools.place(bpy.context, 'PROJECTION', [point])
        results[name] = np.array([value('color', u) for u in (.1, .9)])
    dark, bright = results['image']
    assert dark[3] == bright[3] == 1 and dark[1] < bright[1]-.5, results
    dark, bright = results['stencil']
    assert dark[3] < .2 and bright[3] > .8 and bright[1] < .01, results
    dark, bright = results['inverted']
    assert dark[3] > .8 and bright[3] < .2 and dark[1] < .01, results
    print("PASS projection as image, stencil and inverted stencil", flush=True)


def refusals():
    scene()
    count = len(stack().entries)
    opt = options()
    opt.image = None
    for action in (lambda: tools.place(bpy.context, 'DECAL', [at(1)]),
                   lambda: tools.place(bpy.context, 'RIBBON', [at(1)]),
                   lambda: tools.place(bpy.context, 'RIBBON', [])):
        try:
            action()
        except (RuntimeError, ValueError):
            pass
        else:
            raise AssertionError("An invalid mark was accepted")
        assert len(stack().entries) == count
    modifier = bpy.context.object.modifiers.new("Subdivision", 'SUBSURF')
    try:
        tools.Surface(bpy.context)
    except ValueError as error:
        assert "modifiers" in str(error)
    else:
        raise AssertionError("A changed topology was accepted")
    bpy.context.object.modifiers.remove(modifier)
    print("PASS invalid marks leave the layers alone", flush=True)


if __name__ == '__main__':
    toolbar()
    picking()
    fills()
    value_fills()
    channel_fills()
    mixed()
    marks()
    baked_ids()
    patterns()
    stencil()
    refusals()
