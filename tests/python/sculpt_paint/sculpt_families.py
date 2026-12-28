# SPDX-License-Identifier: GPL-2.0-or-later
"""Capture or compare installed sculpt assets with -- capture|compare FILE.npz."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from native_sculpt import activate, clay_compare, line, positions


def sample(name, select):
    surface = 'flat' if name == 'Contact' else 'relief'
    if name in {'Form Grab', 'Silhouette Grab', 'Elastic Move', 'Surface Move'}:
        surface = 'sphere'
    mesh, basis, _, ctx = clay_compare.setup("Clay", surface, 97)
    if name == 'Contact':
        obj = bpy.context.object
        target = obj.copy()
        target.data = mesh.copy()
        bpy.context.collection.objects.link(target)
        target.location = obj.matrix_world.to_3x3() @ Vector((0, 0, -.09))
        target.select_set(True)
        bpy.context.view_layer.update()
    brush = select(name)
    from bl_ui.sculpt_families import active
    assert active(bpy.context) == name and brush.preview.image_size[:] == (256, 256)
    frame = bpy.context.scene.frame_current
    line(brush, ctx, scale=.69, pen=True, start=.15 if name == "Silhouette Grab" else -.8)
    assert bpy.context.scene.frame_current == frame
    if name == 'Soft Mask':
        result = np.empty(len(mesh.vertices), np.float32)
        mesh.attributes[".sculpt_mask"].data.foreach_get("value", result)
    else:
        result = positions(mesh) - basis.reshape(-1, 3)
    assert np.isfinite(result).all() and abs(result).max() > 1e-7, name
    return result


def baseline(select=activate):
    path = Path(bpy.utils.system_resource('DATAFILES')) / 'assets/brushes/blendphys_sculpt.blend'
    from bl_ui.sculpt_families import BY_NAME, PRIMARY
    with bpy.data.libraries.load(str(path), assets_only=True) as (source, _):
        assert set(source.brushes) == set(PRIMARY)
    names = sorted(BY_NAME)
    assert len(names) == 53
    # Fingerprint the entire asset file, including inherited data, textures and previews.
    data = {'library': sha256(path.read_bytes()).hexdigest()}
    for name in names:
        data[name] = sample(name, select)
        print(name, float(abs(data[name]).max()), flush=True)
    return data


def compare(reference, actual):
    assert set(reference) == set(actual)
    assert reference['library'] == actual['library']
    for name in actual.keys() - {'library'}:
        np.testing.assert_allclose(actual[name], reference[name], atol=1e-6, rtol=1e-5, err_msg=name)
    print("PASS 53 sculpt variant stroke results", flush=True)


def choose(name):
    from bl_ui import sculpt_families as shelf
    assert bpy.ops.sculpt.choose_variant(variant=name) == {'FINISHED'}
    assert shelf.active(bpy.context) == name
    return bpy.context.tool_settings.sculpt.brush


def test_families():
    from bl_ui import sculpt_families as shelf
    assert len(shelf.PRIMARY) == 11
    assert sum(map(len, shelf.PRIMARY.values())) == 46
    assert sum(map(len, shelf.FAMILIES.values())) == len(shelf.BY_NAME) == 53
    clay_compare.setup("Clay", "flat", 33)
    ctx = bpy.context
    for family, variants in shelf.FAMILIES.items():
        assert bpy.ops.sculpt.choose_variant(family=family) == {'FINISHED'}
        assert shelf.active(ctx) == variants[0]
        for name in variants:
            choose(name)
        choose("Form Grab" if family == "Clay" else "Soft Clay")
        assert bpy.ops.sculpt.choose_variant(family=family) == {'FINISHED'}
        assert shelf.active(ctx) == variants[-1]
        choose(variants[0])
    original = choose("Ribbon")
    original.strength = .37
    original.use_unified_size = False
    original.size = 82
    choose("Surface Move")
    restored = choose("Ribbon")
    assert original == restored and abs(restored.strength - .37) < 1e-5 and restored.size == 82
    assert not restored.use_unified_size
    print("PASS family defaults, switching and edited brush settings", flush=True)


def test_shelf_recall():
    from bl_ui import sculpt_families as shelf
    clay_compare.setup("Clay", "flat", 33)
    assert bpy.types.VIEW3D_AST_brush_sculpt.bl_activate_operator == "SCULPT_OT_activate_shelf_brush"

    def click(family, expected):
        assert bpy.ops.sculpt.activate_shelf_brush(
            asset_library_type='ESSENTIALS',
            relative_asset_identifier=shelf.PREFIX + family) == {'FINISHED'}
        assert shelf.active(bpy.context) == expected
        return bpy.context.tool_settings.sculpt.brush

    click("SculptGL Clay", "SculptGL Clay")
    click("Pinch", "Pinch Edge")
    click("Crease", "Sculpt Crease")
    carve = choose("Carve")
    click("Clay", "Soft Clay")
    choose("Thumb Smear")
    assert click("Crease", "Carve") == carve
    choose("Sculpt Crease")
    click("Clay", "Thumb Smear")
    click("Crease", "Sculpt Crease")
    assert bpy.ops.sculpt.activate_shelf_brush(
        asset_library_type='ESSENTIALS',
        relative_asset_identifier="brushes/essentials_brushes-mesh_sculpt.blend/Brush/Draw") == {'FINISHED'}
    assert bpy.context.tool_settings.sculpt.brush.name == "Draw"


def test_preset_strokes():
    from bl_ui import sculpt_families as shelf
    for name in ("Carve", "Deflate"):
        mesh, basis, _, ctx = clay_compare.setup("Clay", "flat", 97)
        default = shelf.PRIMARY[shelf.BY_NAME[name]][0]
        parent = choose(default)
        assert name in parent.asset_data["sculpt_presets"]
        brush = choose(name)
        assert shelf.display_brush(bpy.context, brush) == parent
        line(brush, ctx, scale=.69)
        delta = positions(mesh) - basis.reshape(-1, 3)
        assert delta[:, 2].min() < -.01 and delta[:, 2].max() < 1e-6
        if name == "Carve":
            assert abs(delta[:, :2]).max() < 1e-6
        assert choose(default) == parent


def test_unified_shift():
    def smooth(name, mode, shared=None):
        mesh, basis, _, ctx = clay_compare.setup("Clay", "relief", 97)
        brush = choose(name)
        brush.sculpt_settings.shift_mode = mode
        scene = bpy.context.scene
        if shared:
            scene.use_unified_shift_smooth = True
            assert scene.unified_shift_smooth == mode
            scene.unified_shift_smooth = shared
        line(brush, ctx, scale=.69, smooth=True)
        scene.use_unified_shift_smooth = False
        assert brush.sculpt_settings.shift_mode == mode
        return positions(mesh) - basis.reshape(-1, 3)

    for name in ("Carve", "Soft Clay"):
        local = smooth(name, 'VOLUME')
        expected = smooth(name, 'MICRO')
        assert not np.allclose(local, expected)
        np.testing.assert_allclose(smooth(name, 'VOLUME', 'MICRO'), expected, atol=1e-6)


def test_file_settings():
    from bl_ui import sculpt_families as shelf
    with tempfile.TemporaryDirectory() as directory:
        for i in (1, 2):
            clay_compare.setup("Clay", "flat", 33)
            clay = choose("SculptGL Clay")
            assert not clay.use_smooth_pressure and clay.auto_smooth_factor == 0
            clay.size = 80 * i
            if i == 1:
                clay.sculpt_settings.use_sculptgl_stabilization = True
                clay.sculpt_settings.sculptgl_stabilize_plane = .625
                clay.sculpt_settings.use_sculptgl_stabilization = False
            if i == 2:
                clay.use_smooth_pressure = True
                clay.auto_smooth_factor = .25
                clay.tip_roundness = .375
                clay.hardness = .625
                clay.sculpt_settings.use_sculptgl_brush_falloff = True
                clay.use_pressure_strength = True
                settings = clay.sculpt_settings
                settings.use_sculptgl_stabilization = True
                settings.use_sculptgl_strength_pressure = False
                settings.sculptgl_stabilize_normal = .125
                settings.sculptgl_stabilize_plane = .25
                settings.sculptgl_pressure_smoothing = .375
                settings.sculptgl_normal_limit = .5
                clay.curve_distance_falloff_preset = 'CUSTOM'
                curve = clay.curve_distance_falloff
                curve.curves[0].points[2].location = (.5, .125)
                curve.update()
            choose("Thumb Smear").strength = .16 * i
            choose("Soft Clay").sculpt_settings.clay_stroke_limit = .5 * i
            choose("Clay Buildup").sculpt_settings.clay_stroke_limit = 0 if i == 1 else 2
            brush = choose("Carve")
            brush.use_unified_size = False
            brush.size = 62 * i
            brush.strength = .32 * i
            brush.spacing = 8 * i
            brush.sculpt_settings.shift_mode = 'VOLUME'
            bpy.context.scene.use_unified_shift_smooth = True
            bpy.context.scene.unified_shift_smooth = 'EDGE'
            bpy.ops.wm.save_as_mainfile(filepath=str(Path(directory) / f"{i}.blend"))

        for i in (1, 2, 1):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            bpy.ops.wm.open_mainfile(filepath=str(Path(directory) / f"{i}.blend"))
            brush = bpy.context.tool_settings.sculpt.brush
            assert shelf.active(bpy.context) == "Carve"
            assert shelf.remembered(bpy.context.workspace, "Crease") == "Carve"
            assert abs(brush.strength - .32 * i) < 1e-5
            assert brush.size == 62 * i and brush.spacing == 8 * i
            assert brush.sculpt_settings.shift_mode == 'VOLUME'
            assert bpy.context.scene.use_unified_shift_smooth
            assert bpy.context.scene.unified_shift_smooth == 'EDGE'
            clay = choose("SculptGL Clay")
            settings = clay.sculpt_settings
            assert settings.use_sculptgl_stabilization == (i == 2)
            assert settings.use_sculptgl_strength_pressure == (i == 1)
            assert clay.use_pressure_strength == (i == 2)
            np.testing.assert_allclose((settings.sculptgl_stabilize_normal, settings.sculptgl_stabilize_plane,
                                        settings.sculptgl_pressure_smoothing, settings.sculptgl_normal_limit),
                                       (.125, .25, .375, .5) if i == 2 else (.56, .625, .23, 1.14))
            assert clay.use_smooth_pressure == (i == 2)
            assert clay.auto_smooth_factor == (.25 if i == 2 else 0)
            assert clay.tip_roundness == (.375 if i == 2 else 1)
            assert clay.hardness == (.625 if i == 2 else 0)
            assert clay.sculpt_settings.use_sculptgl_brush_falloff == (i == 2)
            assert clay.curve_distance_falloff_preset == ('CUSTOM' if i == 2 else 'SMOOTH')
            point = clay.curve_distance_falloff.curves[0].points[2]
            assert point.location.y == (.125 if i == 2 else .6875)
            assert clay.size == 80 * i and clay.sculpt_settings.profile == 'SCULPTGL_CLAY'
            assert abs(choose("Thumb Smear").strength - .16 * i) < 1e-5
            assert choose("Soft Clay").sculpt_settings.clay_stroke_limit == .5 * i
            assert choose("Clay Buildup").sculpt_settings.clay_stroke_limit == (0 if i == 1 else 2)


def test_clay_curve_settings():
    from bl_ui import sculpt_preset_settings as presets

    def shape(mapping):
        return [[*point.location, point.handle_type] for point in mapping.curves[0].points]

    def edit(mapping, value, handle):
        points = mapping.curves[0].points
        while len(points) > 2:
            points.remove(points[1])
        points.new(.375, value).handle_type = handle
        mapping.update()

    def brushes():
        return choose("Soft Clay"), activate("Soft Clay"), choose("Clay Buildup")

    def snapshot(brush):
        return (brush.use_pressure_size, brush.use_pressure_strength, brush.use_offset_pressure,
                shape(brush.curve_size), shape(brush.curve_strength),
                shape(brush.curve_distance_falloff), brush.sculpt_settings.use_clay_initial_dab)

    def check_defaults(brush):
        assert brush.use_pressure_size and brush.use_pressure_strength
        assert not brush.use_offset_pressure
        assert brush.sculpt_settings.clay_stroke_limit == 0
        if brush.name == "Clay Buildup":
            assert brush.sculpt_settings.use_clay_initial_dab
            assert "curve_distance_falloff" not in json.loads(brush[presets.DEFAULTS])
        else:
            assert brush.curve_distance_falloff_preset == 'CUSTOM'
            points = shape(brush.curve_distance_falloff)
            np.testing.assert_allclose([p[:2] for p in points], [(0, .8), (.52, .8), (.64, 0), (1, 0)])
            assert all(p[2] == 'AUTO_CLAMPED' for p in points)
        for curve in (brush.curve_size, brush.curve_strength):
            curve.initialize()
            samples = [curve.evaluate(curve.curves[0], p) for p in np.linspace(0, 1, 257)]
            assert min(np.diff(samples)) >= -1e-6 and abs(samples[-1] - 1) < 1e-6
            if curve == brush.curve_size:
                assert 0 < samples[0] < .5
            else:
                assert samples[0] == 0

    with tempfile.TemporaryDirectory() as directory:
        paths = [str(Path(directory) / f"pressure-{i}.blend") for i in range(2)]
        expected = []
        for i, path in enumerate(paths):
            clay_compare.setup("Clay", "flat", 33)
            clay, alias, buildup = brushes()
            assert (clay.name, alias.name, buildup.name) == ("Clay", "Soft Clay", "Clay Buildup")
            assert snapshot(clay) == snapshot(alias)
            check_defaults(clay)
            check_defaults(buildup)
            if i == 0:
                clay.use_pressure_size = not clay.use_pressure_size
                clay.use_offset_pressure = True
                buildup.use_offset_pressure = True
                edit(clay.curve_size, .6875, 'VECTOR')
                edit(clay.curve_distance_falloff, .625, 'VECTOR')
                edit(alias.curve_strength, .25, 'AUTO_CLAMPED')
                edit(buildup.curve_strength, .75, 'AUTO')
                buildup.sculpt_settings.use_clay_initial_dab = False
            else:
                clay.use_pressure_strength = not clay.use_pressure_strength
                alias.use_offset_pressure = True
                edit(clay.curve_strength, .5, 'AUTO')
                edit(alias.curve_distance_falloff, .5, 'AUTO')
                edit(buildup.curve_size, .625, 'VECTOR')
            expected.append([snapshot(brush) for brush in (clay, alias, buildup)])
            bpy.ops.wm.save_as_mainfile(filepath=path)
            edits = json.loads(bpy.context.scene[presets.SETTINGS])
            assert set(edits["Clay"]) == ({"use_pressure_size", "use_offset_pressure",
                                           "curve_size", "curve_distance_falloff"}
                                          if i == 0 else {"use_pressure_strength", "curve_strength"})
            assert ("use_offset_pressure" in edits["Soft Clay"]) == (i == 1)
            assert ("use_offset_pressure" in edits["Clay Buildup"]) == (i == 0)
            assert ("curve_distance_falloff" in edits["Soft Clay"]) == (i == 1)
            assert ("sculpt_settings.use_clay_initial_dab" in edits["Clay Buildup"]) == (i == 0)

        # Switch directly between files, including unmodified curves on retained brushes.
        bpy.ops.wm.read_factory_settings(use_empty=True)
        for i in (0, 1, 0):
            bpy.ops.wm.open_mainfile(filepath=paths[i])
            assert [snapshot(brush) for brush in brushes()] == expected[i]

        clay, _, buildup = brushes()
        crisp = choose("Crisp Strips")
        original = json.loads(clay[presets.DEFAULTS])
        falloff = shape(buildup.curve_distance_falloff)
        unaffected = snapshot(crisp)
        # A bad last point must not leave the first points partially applied. Ignore
        # even well-formed edits to other curve roles or brushes without stamped curves.
        other = [[0, .625, 'VECTOR'], [1, .875, 'VECTOR']]
        bpy.context.scene[presets.SETTINGS] = json.dumps({
            "Clay": {"curve_size": [[0, .125, 'AUTO'], [1, 1, 'INVALID']],
                     "curve_strength": [[0, 0, 'AUTO'], [1, 2, 'VECTOR']],
                     "curve_distance_falloff": [[0, 1, 'AUTO'], [0, 0, 'AUTO']]},
            "Clay Buildup": {"curve_distance_falloff": other},
            "Crisp Strips": {"curve_size": other, "curve_distance_falloff": other},
        })
        presets.load_settings(None)
        assert shape(clay.curve_size) == original["curve_size"]
        assert shape(clay.curve_strength) == original["curve_strength"]
        assert shape(clay.curve_distance_falloff) == original["curve_distance_falloff"]
        assert shape(buildup.curve_distance_falloff) == falloff
        assert buildup.sculpt_settings.use_clay_initial_dab
        assert snapshot(crisp) == unaffected


def test_legacy_clay_settings():
    from bl_ui import sculpt_preset_settings as presets

    # Older scenes store only the controls changed from their bundled defaults.
    # In Step 2 there was no stroke limit. Step 3 had no contact or falloff edits.
    curve = [[0, .375, 'VECTOR'], [.5, .75, 'AUTO'], [1, 1, 'VECTOR']]
    limit_key = "sculpt_settings.clay_stroke_limit"
    previous = {"Clay": {"curve_size": curve}, "Soft Clay": {"strength": .375},
                "Clay Buildup": {"use_pressure_strength": False}}
    with tempfile.TemporaryDirectory() as directory:
        clay_compare.setup("Clay", "flat", 33)
        # A separately linked library may have the exact same basename and asset names.
        source = Path(bpy.utils.system_resource('DATAFILES')) / 'assets/brushes/blendphys_sculpt.blend'
        other = Path(directory) / source.name
        other.write_bytes(source.read_bytes())
        with bpy.data.libraries.load(str(other), link=True) as (_, target):
            target.brushes = ["Clay", "Clay Buildup"]
        linked_clay, linked_buildup = target.brushes
        assert not presets.bundled(linked_clay) and not presets.bundled(linked_buildup)
        local = linked_clay.copy()
        local.strength = .75
        assert not presets.bundled(local)

        for limit in (1.25, 0):
            edits = {key: values.copy() for key, values in previous.items()}
            if limit:
                edits["Clay"][limit_key] = limit
                edits["Clay Buildup"][limit_key] = 1.5
            bpy.context.scene[presets.SETTINGS] = json.dumps(edits)
            presets.load_settings(None)
            clay, alias, buildup = choose("Soft Clay"), activate("Soft Clay"), choose("Clay Buildup")
            assert presets._points(clay.curve_size) == curve
            assert clay.sculpt_settings.clay_stroke_limit == limit
            assert alias.strength == .375 and abs(clay.strength - .13) < 1e-5
            assert not buildup.use_pressure_strength and buildup.sculpt_settings.use_clay_initial_dab
            assert buildup.sculpt_settings.clay_stroke_limit == (1.5 if limit else 0)
            assert presets._points(linked_clay.curve_size) != curve and linked_buildup.use_pressure_strength
            assert local.strength == .75
            presets.save_settings(None)
            assert json.loads(bpy.context.scene[presets.SETTINGS]) == edits


def test_temporary_tools():
    from bl_ui import sculpt_families as shelf
    mesh, _, _, ctx = clay_compare.setup("Clay", "relief", 65)
    original = choose("Flesh Grab")
    original.use_unified_size = False
    original.size = 49
    toggle = bpy.ops.sculpt.toggle_shelf_mask
    assert toggle() == {'FINISHED'}
    mask = bpy.context.tool_settings.sculpt.brush
    assert shelf.active(bpy.context) == "Soft Mask"
    line(mask, ctx)
    tool = mask.mask_tool
    size = mask.size
    line(mask, ctx, smooth=True)
    assert mask.mask_tool == tool and mask.size == size
    assert shelf.active(bpy.context) == "Soft Mask"
    assert toggle() == {'FINISHED'}
    assert bpy.context.tool_settings.sculpt.brush == original and original.size == 49
    assert shelf.active(bpy.context) == "Flesh Grab"
    bpy.ops.brush.asset_activate(asset_library_type='ESSENTIALS',
                                 relative_asset_identifier="brushes/essentials_brushes-mesh_sculpt.blend/Brush/Draw")
    assert toggle() == {'FINISHED'} and bpy.context.tool_settings.sculpt.brush.name == "Mask"
    assert toggle() == {'FINISHED'} and bpy.context.tool_settings.sculpt.brush.name == "Draw"
    print("PASS mask smoothing and toggle restoration", flush=True)


def main():
    if '--' not in sys.argv or sys.argv[-1] == 'suite':
        test_families()
        test_shelf_recall()
        test_preset_strokes()
        test_unified_shift()
        test_file_settings()
        test_clay_curve_settings()
        test_legacy_clay_settings()
        test_temporary_tools()
        compare(baseline(), baseline(choose))
        return
    action, path = sys.argv[sys.argv.index('--') + 1:]
    if action == 'capture':
        np.savez_compressed(path, **baseline())
    else:
        assert action in {'compare', 'picker'}
        with np.load(path) as reference:
            compare(reference, baseline(choose if action == "picker" else activate))


if __name__ == '__main__':
    main()
