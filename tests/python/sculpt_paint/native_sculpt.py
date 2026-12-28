# SPDX-License-Identifier: GPL-2.0-or-later
"""Native Gu sculpting. Run with factory startup on the isolated installation."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).parent))
import clay_compare
from modules.test_helpers import (AttributeType, BackendType, generate_monkey,
                                  get_attribute_data, set_view3d_context_override)


def activate(name):
    result = bpy.ops.brush.asset_activate(asset_library_type='ESSENTIALS',
                                         relative_asset_identifier='brushes/blendphys_sculpt.blend/Brush/' + name)
    assert result == {'FINISHED'}
    brush = bpy.context.tool_settings.sculpt.brush
    assert brush.name == name and brush.preview.image_size[:] == (256, 256), name
    return brush


def positions(mesh):
    result = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get("co", result.ravel())
    return result


def line(brush, ctx, scale=.38, spacing=.1, pen=False, y=0., invert=False, start=-.8, smooth=False,
         backtrack=False, override_location=True):
    with bpy.context.temp_override(**ctx):
        view = bpy.context.region_data
        matrix = bpy.context.object.matrix_world

        def project(p):
            return location_3d_to_region_2d(ctx["region"], view, matrix @ Vector(p))

        brush.use_unified_size = False
        brush.size = round(2 * (project((scale, 0, 0)) - project((0, 0, 0))).length)
        count = round(1.6 / (scale * spacing)) + 1
        points = [(x, y, 0.) for x in np.linspace(start, .8, count)]
        if backtrack:
            points.extend(points[-2::-1])
        stroke = [dict(name="dab", mouse_event=project(p), mouse=project(p), location=p,
                       is_start=i == 0, pressure=.12+.88*i/(len(points)-1) if pen else 1.,
                       size=brush.size, time=i/120, x_tilt=.35 if pen else 0., y_tilt=.05)
                  for i, p in enumerate(points)]
        assert bpy.ops.sculpt.brush_stroke('EXEC_DEFAULT', True, stroke=stroke,
                                           override_location=override_location,
                                           mode='INVERT' if invert else 'NORMAL',
                                           brush_toggle='SMOOTH' if smooth else 'None') == {'FINISHED'}


def stroke(name, surface='flat', **options):
    mesh, basis, _, ctx = clay_compare.setup("Clay", surface, 129)
    brush = activate(name)
    line(brush, ctx, **options)
    delta = positions(mesh) - basis.reshape(-1, 3)
    assert np.all(np.isfinite(delta)) and np.any(delta), name
    if surface == 'masked':
        assert not delta[basis.reshape(-1, 3)[:, 0] < 0].any(), name
    print(name, surface, np.min(delta[:, 2]), np.max(delta[:, 2]), flush=True)
    return delta


def test_library():
    path = Path(bpy.utils.system_resource('DATAFILES')) / 'assets/brushes/blendphys_sculpt.blend'
    with bpy.data.libraries.load(str(path), assets_only=True) as (source, target):
        names = list(source.brushes)
    from bl_ui.sculpt_families import PRIMARY
    assert len(names) == 11 and set(names) == set(PRIMARY), names
    _, _, legacy, _ = clay_compare.setup("Clay", "flat", 33)
    assert legacy.sculpt_settings.profile == 'STANDARD' and legacy.sculpt_settings.clay_stroke_limit == 0
    assert activate("Crisp Strips").sculpt_settings.clay_stroke_limit == 0
    previews = set()
    for name in names:
        brush = activate(name)
        assert brush.asset_data.catalog_id == "5bdb5b9e-37d1-5a66-b0bd-f176574f1f1b"
        previews.add(np.array(brush.preview.image_pixels_float[:], dtype=np.float32).tobytes())
    assert len(previews) == 11
    print("Activated all", len(names), flush=True)


def test_sculptgl_defaults():
    clay_compare.setup("Clay", "flat", 33)
    brush = activate("SculptGL Clay")
    assert brush.auto_smooth_factor == 0 and not brush.use_smooth_pressure
    pressure = {prop.identifier for prop in brush.bl_rna.properties
                if prop.type == 'BOOLEAN' and prop.identifier.startswith('use_')
                and 'pressure' in prop.identifier and getattr(brush, prop.identifier)}
    assert pressure == {'use_pressure_size'}, pressure
    assert brush.use_pressure_masking == 'NONE'
    assert brush.direction == 'ADD' and brush.use_accumulate and not brush.use_frontface
    assert brush.stroke_method == 'SPACE' and brush.use_scene_spacing == 'VIEW'
    assert not brush.use_unified_input_samples and brush.input_samples == 1
    assert not brush.texture and not brush.mask_texture
    assert brush.falloff_shape == 'SPHERE'
    for name in ('use_smooth_stroke', 'use_space_attenuation', 'use_adaptive_space', 'jitter',
                 'stabilize_normal', 'stabilize_plane', 'clay_normal_limit', 'clay_pressure_smoothing',
                 'use_plane_trim', 'use_original_plane', 'use_original_normal', 'tilt_strength_factor',
                 'topology_rake_factor'):
        assert not getattr(brush, name), name
    for name in ('pressure_smoothing', 'heading_smoothing', 'position_smoothing', 'width_pressure',
                 'depth_pressure', 'tilt_aspect', 'tilt', 'entry_taper', 'exit_taper',
                 'speed_attenuation', 'clay_stroke_limit', 'use_clay_initial_dab'):
        assert not getattr(brush.sculpt_settings, name), name
    mask = brush.mesh_automasking_settings
    assert not any(getattr(mask, prop.identifier) for prop in mask.bl_rna.properties
                   if prop.identifier.startswith('use_automasking_'))
    # The reference picks the full sphere. Gu topology protection remains opt-in.
    result, _ = clay_compare.run("SculptGL Clay", "thin", "single", n=97, pressure=.5,
                                 library="blendphys_sculpt.blend")
    assert result["back_max"] > .001
    print("PASS SculptGL Clay size-only pressure and spherical selection", flush=True)


def sculptgl_dab(brush, ctx, pressure=.5, sign=1):
    with bpy.context.temp_override(**ctx):
        view = bpy.context.region_data

        def project(x):
            return location_3d_to_region_2d(
                ctx['region'], view, bpy.context.object.matrix_world @ Vector((x, 0, 0)))

        brush.size = round(2 * (project(.6) - project(0)).length)
        dab = dict(name="dab", mouse_event=project(0), mouse=project(0), location=(0, 0, 0),
                   is_start=True, pressure=pressure, size=brush.size, time=0, x_tilt=0, y_tilt=0)
        assert bpy.ops.sculpt.brush_stroke(stroke=[dab], mode='NORMAL' if sign > 0 else 'INVERT',
                                           override_location=False) == {'FINISHED'}
    return .5 * brush.unprojected_size * (.25 + 1.5 * pressure)


def test_sculptgl_stabilization():
    def run(enabled, tip=.35, pressure=False, invert=False, surface='relief', **changes):
        mesh, basis, _, ctx = clay_compare.setup("Clay", surface, 129)
        brush = activate("SculptGL Clay")
        brush.tip_roundness = tip
        brush.hardness = .95
        brush.use_pressure_strength = pressure
        settings = brush.sculpt_settings
        assert not settings.use_sculptgl_stabilization
        assert settings.use_sculptgl_strength_pressure
        np.testing.assert_allclose((settings.sculptgl_stabilize_normal, settings.sculptgl_stabilize_plane,
                                    settings.sculptgl_pressure_smoothing, settings.sculptgl_normal_limit),
                                   (.56, .43, .23, 1.14))
        settings.use_sculptgl_stabilization = True
        for key, value in changes.items():
            setattr(settings, key, value)
        settings.use_sculptgl_stabilization = enabled
        assert brush.use_pressure_strength == pressure and brush.use_pressure_size
        # Fix both radius and hit position for mirrored add/cut comparisons. Recasting
        # through a perspective camera changes both as the surface moves.
        if surface == 'flat':
            brush.use_locked_size = 'SCENE'
            brush.unprojected_size = .76
        line(brush, ctx, pen=True, spacing=.15, invert=invert, override_location=surface != 'flat')
        delta = positions(mesh) - basis.reshape(-1, 3)
        assert np.isfinite(delta).all() and np.any(delta)
        return delta

    stabilized = run(True)
    for key, value in (("sculptgl_stabilize_normal", 0), ("sculptgl_stabilize_plane", 0),
                       ("sculptgl_normal_limit", .18), ("sculptgl_pressure_smoothing", 0),
                       ("use_sculptgl_strength_pressure", False)):
        assert np.max(np.abs(stabilized - run(True, **{key: value}))) > 1e-5, key
    for tip in (0., .35, 1.):
        ref = run(False, tip)
        np.testing.assert_array_equal(ref, run(False, tip, sculptgl_stabilize_normal=1,
                                                use_sculptgl_strength_pressure=False))
        assert not np.array_equal(ref, run(False, tip, pressure=True))
    add = run(True, surface='flat')
    cut = run(True, surface='flat', invert=True)
    np.testing.assert_allclose(add[:, 2], -cut[:, 2], atol=2e-6)
    # The pen curve is the Clay Buildup asset's curve, independent of the radius curve.
    for pressure in (.2, .5, .8):
        mesh, _, _, ctx = clay_compare.setup("Clay", "flat", 129)
        curve = activate("Clay Buildup").curve_strength
        curve.initialize()
        strength = curve.evaluate(curve.curves[0], pressure)
        brush = activate("SculptGL Clay")
        brush.sculpt_settings.use_sculptgl_stabilization = True
        radius = sculptgl_dab(brush, ctx, pressure)
        np.testing.assert_allclose(positions(mesh)[:, 2].max(), .05 * radius * strength, atol=2e-6)
    print("PASS SculptGL Clay stabilization, pressure curve, inversion and bypass", flush=True)


def test_sculptgl_tip():
    def stamp(roundness=1., hardness=0., preset=None, sign=1):
        mesh, basis, _, ctx = clay_compare.setup("Clay", "flat", 193)
        brush = activate("SculptGL Clay")
        assert brush.tip_roundness == 1 and brush.hardness == 0
        assert not brush.sculpt_settings.use_sculptgl_brush_falloff
        brush.tip_roundness = roundness
        brush.hardness = hardness
        if preset:
            brush.sculpt_settings.use_sculptgl_brush_falloff = True
            brush.curve_distance_falloff_preset = preset
            if preset == 'CUSTOM':
                curve = brush.curve_distance_falloff
                curve.curves[0].points[2].location = (.5, .15)
                curve.update()
        radius = sculptgl_dab(brush, ctx, sign=sign)
        z = positions(mesh)[:, 2].reshape(193, 193) / (.05 * radius)
        return basis[:, :, :2] / radius, z

    xy, original = stamp()
    d = np.linalg.norm(xy, axis=2)
    _, square = stamp(0.)
    _, rounded = stamp(.5)
    _, hard = stamp(hardness=.5)
    _, solid = stamp(hardness=1.)
    _, linear = stamp(preset='LIN')
    _, custom = stamp(preset='CUSTOM')
    _, inverted = stamp(.5, .35, 'LIN', -1)
    _, positive = stamp(.5, .35, 'LIN')
    np.testing.assert_allclose(inverted, -positive, atol=1e-5)
    np.testing.assert_allclose(linear, np.maximum(1 - d, 0), atol=1e-5)
    np.testing.assert_allclose(solid, (d < 1).astype(float), atol=1e-5)
    np.testing.assert_allclose(hard[d < .5], 1, atol=1e-5)
    assert np.max(custom[abs(d - .5) < .01]) < .2
    assert np.all(hard[d >= 1] == 0) and hard.sum() > original.sum()
    # Corner radius changes the diagonal reach without widening the center on either axis.
    np.testing.assert_allclose(square[96], rounded[96], atol=2e-5)
    # The replay grid is aligned to the saved viewport quaternion. Its axes can differ
    # slightly from screen axes in the background projection.
    np.testing.assert_allclose(square[96], original[96], atol=2e-4)
    assert (square > 0).sum() > (rounded > 0).sum() > (original > 0).sum()
    assert square[d > 1.2].max() > .01 and rounded[d > 1.05].max() > .01
    print("PASS SculptGL roundness, hardness, presets, custom curve and inversion", flush=True)


def sculptgl_surface(surface, roundness, tilt, roll, angle):
    mesh, basis, _, ctx = clay_compare.setup("Clay", surface, 193)
    brush = activate("SculptGL Clay")
    brush.tip_roundness = roundness
    brush.hardness = .98
    brush.use_locked_size = 'SCENE'
    brush.unprojected_size = 1.2
    obj = bpy.context.object
    obj.rotation_quaternion = (obj.rotation_quaternion @ Quaternion((0, 0, 1), roll)
                               @ Quaternion((0, 1, 0), tilt))
    bpy.context.view_layer.update()
    # A small first dab establishes direction outside the measured footprint.
    x, y = -1.12 * np.cos(angle), -1.12 * np.sin(angle)
    z = np.sqrt(2.5**2 - x*x) - 2.5 if surface == 'cylinder' else 0
    with bpy.context.temp_override(**ctx):
        stroke = []
        for i, p in enumerate(((x, y, z), (0, 0, 0))):
            mouse = location_3d_to_region_2d(ctx['region'], bpy.context.region_data,
                                             obj.matrix_world @ Vector(p))
            stroke.append(dict(name="dab", mouse_event=mouse, mouse=mouse, location=p,
                               is_start=i == 0, pressure=.5*i, size=brush.size, time=i/100,
                               x_tilt=0, y_tilt=0))
        assert bpy.ops.sculpt.brush_stroke(stroke=stroke, override_location=False) == {'FINISHED'}
    delta = positions(mesh).reshape(basis.shape) - basis
    delta[np.linalg.norm(basis, axis=2) > .87] = 0
    return delta


def test_sculptgl_surface_alignment():
    # Rotate the surface relative to the camera, keeping object-space hits and radius fixed.
    for surface in ('flat', 'cylinder'):
        for roundness in (0., .45, 1.):
            straight = sculptgl_surface(surface, roundness, 0, 0, 0)
            diagonal = sculptgl_surface(surface, roundness, 0, 0, .55)
            tilted = sculptgl_surface(surface, roundness, .97, .68, .55)
            assert diagonal[:, :, 2].max() > .02
            np.testing.assert_allclose(tilted, diagonal, atol=2e-6)
            if roundness == 1:
                np.testing.assert_allclose(diagonal, straight, atol=2e-6)
            else:
                # A rotated heading must rotate the corners, independently of camera roll.
                assert np.max(abs(diagonal - straight)) > .01
    print("PASS SculptGL Clay tangent heading and tilted plane and cylinder", flush=True)


def test_sculptgl_clay():
    # Replay supplies already sampled dabs. Modal threshold and subdivision are tested in the UI.
    for surface, pressure, sign in (('flat', 0., 1), ('flat', .5, 1), ('flat', 1., -1),
                                    ('relief', .5, 1), ('relief', .5, -1)):
        mesh, basis, _, ctx = clay_compare.setup("Clay", surface, 129)
        brush = activate("SculptGL Clay")
        assert brush.sculpt_settings.profile == 'SCULPTGL_CLAY'
        assert brush.size == 100 and brush.strength == .5 and brush.use_accumulate
        assert brush.use_pressure_size and not brush.use_pressure_strength
        p = basis.reshape(-1, 3)
        normals = np.empty_like(p)
        mesh.vertices.foreach_get("normal", normals.ravel())
        weights = np.ones(len(p), dtype=np.float32)
        if surface == 'relief':
            weights[p[:, 0] < -.25] = 0
            weights[p[:, 1] > .1] *= .35
            mask = mesh.attributes.new('.sculpt_mask', 'FLOAT', 'POINT')
            mask.data.foreach_set("value", 1 - weights)
        radius = sculptgl_dab(brush, ctx, pressure, sign)
        d = np.linalg.norm(p, axis=1) / radius
        front = (d < 1) & (normals[:, 2] >= 0)
        center = np.average(p[front], axis=0, weights=weights[front])
        normal = np.average(normals[front], axis=0, weights=weights[front])
        normal /= np.linalg.norm(normal)
        plane = center + sign * .1 * radius * normal
        depth = sign * np.maximum(0, sign * ((plane - p) @ normal))
        falloff = np.where(d < 1, 1 - 4*d**3 + 3*d**4, 0)
        expected = p + (.5 * weights * depth * falloff)[:, None] * normal
        np.testing.assert_allclose(positions(mesh), expected, atol=2e-6)
    print("PASS SculptGL Clay signed plane, spherical falloff, mask and size pressure", flush=True)


def test_sculptgl_texture():
    for value in (0., 1.):
        mesh, _, _, ctx = clay_compare.setup("Clay", "flat", 97)
        # A local image cannot be assigned to a linked library brush.
        brush = activate("SculptGL Clay").copy()
        brush.name = "Textured Clay"
        if not brush.asset_data:
            brush.asset_mark()
        bpy.ops.brush.asset_activate(asset_library_type='LOCAL', relative_asset_identifier="Brush/" + brush.name)
        assert bpy.context.tool_settings.sculpt.brush == brush
        texture = bpy.data.textures.new("Constant", type='IMAGE')
        image = bpy.data.images.new("Constant", width=16, height=16, float_buffer=True)
        image.pixels[:] = [value] * (16 * 16 * 4)
        image.update()
        texture.image = image
        texture.use_alpha = True
        brush.texture = texture
        line(brush, ctx, scale=.27, spacing=.25)
        peak = positions(mesh)[:, 2].max()
        assert (peak > .01 if value else peak == 0)
    print("PASS SculptGL Clay texture modulation", flush=True)


def test_sculptgl_backends():
    for backend in ('Multires', 'Dyntopo'):
        _, _, _, ctx = clay_compare.setup("Clay", "flat", 65)
        if backend == 'Multires':
            subdivide_clay_fixture()
        else:
            bpy.ops.sculpt.dynamic_topology_toggle()
            sculpt = bpy.context.tool_settings.sculpt
            sculpt.detail_type_method = 'CONSTANT'
            sculpt.constant_detail_resolution = 18
        brush = activate("SculptGL Clay")
        for sign in (-1, 1):
            if sign > 0:
                brush.tip_roundness = .4
                brush.hardness = .45
                brush.sculpt_settings.use_sculptgl_brush_falloff = True
                brush.curve_distance_falloff_preset = 'LIN'
            line(brush, ctx, scale=.23, spacing=.25, y=.7 * sign, invert=sign < 0)
        if backend == 'Multires':
            bpy.ops.sculpt.sculptmode_toggle()
            bpy.ops.object.modifier_apply(modifier="Multires")
        else:
            bpy.ops.sculpt.dynamic_topology_toggle()
        xyz = positions(bpy.context.object.data)
        assert np.isfinite(xyz).all()
        for sign in (-1, 1):
            displacement = sign * xyz[abs(xyz[:, 1] - .7 * sign) < .15, 2]
            assert displacement.max() > .001 and displacement.min() >= -1e-5, (backend, sign)
        print("PASS SculptGL Clay addition and subtraction", backend, flush=True)


def test_depth_independent_of_size():
    for name in ("Soft Clay", "Clay Buildup", "Round Draw", "Fine Incision", "Form Inflate",
                 "Sculpt Crease", "Ribbon"):
        for invert in ((False, True) if name in {"Soft Clay", "Clay Buildup"} else (False,)):
            peaks, widths = [], []
            for scale in (.2, .6):
                mesh, _, _, ctx = clay_compare.setup("Clay", "flat", 193)
                line(activate(name), ctx, scale=scale, invert=invert)
                z = positions(mesh)[:, 2].reshape(193, 193)
                if invert:
                    assert z.min() < 0 and abs(z.min()) > z.max()
                # Compare peak displacement and the transverse footprint of the whole stroke.
                profile = np.max(abs(z), axis=1)
                peaks.append(profile.max())
                widths.append(np.count_nonzero(profile > profile.max() * .1))
            assert peaks[0] > 0 and widths[1] > widths[0], (name, widths)
            np.testing.assert_allclose(peaks[0], peaks[1], rtol=.1, err_msg=name)
            print(name, invert, "peak heights", peaks, "widths", widths, flush=True)


def test_forms():
    for name in ("Soft Clay", "Sculpt Crease", "Hair Clump", "Wrinkle", "Skin Pores", "Soft Tissue",
                 "Flesh Grab", "Fold", "Compress", "Gather", "Stretch", "Settle", "Ribbon"):
        delta = stroke(name, 'masked')
        if name == 'Soft Tissue':
            assert delta[:, 2].min() < 0 < delta[:, 2].max()
    for name in ("Volume Smooth", "Directional Smooth", "Edge Aware", "Planar Polish"):
        stroke(name, 'relief')
    coarse = stroke("Ribbon", spacing=.12)
    fine = stroke("Ribbon", spacing=.06)
    assert abs(np.sum(coarse[:, 2]) / np.sum(fine[:, 2]) - 1.) < .1
    pen = stroke("Ribbon", pen=True)
    assert not np.allclose(pen, stroke("Ribbon"))
    np.testing.assert_allclose(pen, stroke("Ribbon", pen=True), atol=1e-5)
    assert stroke("Chisel Cut", invert=True)[:, 2].max() > .001


def test_stack():
    mesh, _, _, ctx = clay_compare.setup('Clay', 'flat', 97)
    original = positions(mesh)
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='ADD', name="Jaw") == {'FINISHED'}
    brush = activate("Soft Clay")
    line(brush, ctx)
    first = positions(mesh)
    assert np.max(first[:, 2]) > .01
    edit(action='EDIT', influence=.5)
    np.testing.assert_allclose(positions(mesh), (first + original) * .5, atol=1e-6)
    edit(action='ADD', name="Lips")
    line(brush, ctx, y=.55)
    both = positions(mesh)
    edit(action='VISIBILITY')
    np.testing.assert_allclose(positions(mesh), (first + original) * .5, atol=1e-6)
    edit(action='VISIBILITY', layer=1)
    np.testing.assert_array_equal(positions(mesh), original)
    edit(action='VISIBILITY', layer=1)
    edit(action='VISIBILITY', layer=2)
    np.testing.assert_allclose(positions(mesh), both, atol=1e-6)
    assert mesh.shape_keys is None
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "sculpt.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        obj = bpy.context.object
        if obj.mode != 'SCULPT':
            bpy.ops.sculpt.sculptmode_toggle()
        mesh = obj.data
        np.testing.assert_allclose(positions(mesh), both, atol=1e-6)
        edit(action='MERGE')
        np.testing.assert_allclose(positions(mesh), both, atol=1e-6)
        edit(action='VISIBILITY')
        np.testing.assert_array_equal(positions(mesh), original)
        edit(action='VISIBILITY')
        edit(action='BAKE')
        np.testing.assert_allclose(positions(mesh), both, atol=1e-6)
        assert "_bp_sculpt_layers" not in mesh
    print("Sculpt layer composition, merge and reload passed", flush=True)


def test_backends():
    for backend in BackendType:
        for name in ('Sculpt Crease', 'Soft Tissue'):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            bpy.ops.ed.undo_push()
            generate_monkey(backend)
            bpy.ops.sculpt.sculptmode_toggle()
            before = get_attribute_data(backend, AttributeType.POSITION)
            ctx = bpy.context.copy()
            set_view3d_context_override(ctx)
            line(activate(name), ctx, scale=.6)
            after = get_attribute_data(backend, AttributeType.POSITION)
            assert np.isfinite(after).all() and np.any(before != after), (backend, name)
            print(backend, name, flush=True)


def test_masks_and_paint():
    mesh, basis, _, ctx = clay_compare.setup('Clay', 'relief', 33)
    op = bpy.ops.sculpt.surface_mask

    def mask():
        values = np.empty(len(mesh.vertices), np.float32)
        mesh.attributes[".sculpt_mask"].data.foreach_get("value", values)
        return values

    op(source='RIDGE')
    ridges = mask()
    assert ridges.max() > .1 and np.any(ridges == 0)
    op(source='STORE', name="Upper")
    op(source='CAVITY')
    assert not np.any(mask() * ridges)
    op(source='RESTORE', name="Upper", combine='UNION')
    assert np.all(mask() >= ridges)
    op(source='RESTORE', name="Upper")
    np.testing.assert_array_equal(mask(), ridges)
    op(source='DELETE', name="Upper")
    assert "Sculpt Mask Upper" not in mesh.attributes
    mesh, basis, _, ctx = clay_compare.setup('Clay', 'flat', 17)
    mat = bpy.data.materials.new("Transfer Test")
    mat.use_nodes = True
    mesh.materials.append(mat)
    stack = mat.paint_stack
    stack.resolution = 64
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    layer = stack.active
    layer.height = .5
    layer.fill = True
    transfer = bpy.ops.material.paint_sculpt_transfer
    assert transfer(mode='HEIGHT', scale=.2) == {'FINISHED'}
    np.testing.assert_allclose(positions(mesh)[:, 2], .1, atol=1e-5)
    assert transfer(mode='COVERAGE') == {'FINISHED'}
    np.testing.assert_allclose(mask(), 1)
    assert transfer(mode='MASK') == {'FINISHED'}
    assert layer.mask and layer.mask.pixels[3] > .99
    assert transfer(mode='RELIEF') == {'FINISHED'}
    image = bpy.data.images[mat.name + " Sculpt Relief"]
    assert abs(image.pixels[0] - .1) < 1e-5 and image.packed_file
    bpy.ops.sculpt.layer_edit(action='VISIBILITY')
    np.testing.assert_allclose(positions(mesh), basis.reshape(-1, 3), atol=1e-6)
    print("Surface masks and paint round trip passed", flush=True)


def test_copies():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24)
    bpy.ops.sculpt.sculptmode_toggle()
    mesh = bpy.context.object.data
    original = positions(mesh)
    edit = bpy.ops.sculpt.layer_edit
    height = mesh.attributes.new("Sample", 'FLOAT', 'POINT')
    height.data.foreach_set("value", np.maximum(original[:, 0], 0))
    edit(action='HEIGHT', name="Relief", attribute="Sample", height_scale=.1)
    first = positions(mesh)
    assert np.any(first != original)
    edit(action='EDIT', group="Face")
    edit(action='GROUP')
    np.testing.assert_allclose(positions(mesh), original)
    edit(action='GROUP')
    edit(action='MIRROR')
    assert positions(mesh)[:, 0].min() < original[:, 0].min()
    edit(action='MIRROR')
    assert not bpy.ops.object.voxel_remesh.poll()
    mesh.remesh_voxel_size = .12
    for action, name in [('COPY', 'Baked Sculpt'), ('KEYS', 'Sculpt Keys'), ('VOXEL', 'Remeshed Layers')]:
        assert edit(action=action) == {'FINISHED'}
        dest = bpy.data.objects[name].data
        assert dest != mesh and len(dest.vertices)
        if action == 'KEYS':
            assert len(dest.shape_keys.key_blocks) == 2
            assert dest.shape_keys.key_blocks[1].value == 1
        if action == 'COPY':
            np.testing.assert_allclose(positions(dest), first, atol=1e-6)
        assert ('_bp_sculpt_layers' in dest) == (action == 'VOXEL')
        np.testing.assert_allclose(positions(mesh), first, atol=1e-6)
    print("Layer groups, mirror, remesh, shape keys and baked copy passed", flush=True)


def test_grids():
    backend = BackendType.MULTIRES
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push()
    generate_monkey(backend)
    bpy.ops.sculpt.sculptmode_toggle()
    before = get_attribute_data(backend, AttributeType.POSITION)
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='ADD') == {'FINISHED'}
    assert bpy.context.object.data["_bp_sculpt_layers"]["grid_area"]
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    line(activate("Soft Clay"), ctx, scale=.6)
    after = get_attribute_data(backend, AttributeType.POSITION)
    assert np.any(abs(after-before) > 1e-5)
    edit(action='VISIBILITY')
    np.testing.assert_allclose(get_attribute_data(backend, AttributeType.POSITION), before, atol=2e-5)
    edit(action='VISIBILITY')
    np.testing.assert_allclose(get_attribute_data(backend, AttributeType.POSITION), after, atol=2e-5)
    print("Grid layer visibility passed", flush=True)


def test_dyntopo():
    mesh, basis, _, ctx = clay_compare.setup('Clay', 'flat', 65)
    bpy.ops.sculpt.dynamic_topology_toggle()
    assert bpy.context.object.use_dynamic_topology_sculpting
    assert not bpy.ops.sculpt.layer_edit.poll()
    for name in ("Ribbon", "Soft Tissue"):
        line(activate(name), ctx, spacing=.25)
    bpy.ops.sculpt.dynamic_topology_toggle()
    assert np.isfinite(positions(mesh)).all() and np.max(positions(mesh)[:, 2]) > .01
    print("BMesh strokes passed", flush=True)


def subdivide_clay_fixture():
    bpy.ops.sculpt.sculptmode_toggle()
    bpy.context.object.modifiers.new("Multires", 'MULTIRES')
    bpy.ops.object.multires_subdivide(modifier="Multires")
    bpy.ops.sculpt.sculptmode_toggle()


def test_clay_grid_isolation():
    lanes = (("Clay", -1, False), ("Clay Buildup", 0, False), ("Clay Buildup", 1, True))

    def replay(surface):
        _, _, _, ctx = clay_compare.setup("Clay", surface, 33, library="blendphys_sculpt.blend")
        subdivide_clay_fixture()
        for name, y, invert in lanes:
            line(activate(name), ctx, scale=.28, spacing=.2, y=y, invert=invert)
        bpy.ops.sculpt.sculptmode_toggle()
        bpy.ops.object.modifier_apply(modifier="Multires")
        xyz = positions(bpy.context.object.data)
        return [xyz[abs(xyz[:, 1] - y) < .45, 2] for _, y, _ in lanes]

    flat = replay('flat')
    assert flat[0].max() > .001 and flat[1].max() > .001 and flat[2].min() < -.04
    for front, both in zip(flat, replay('thin')):
        # A deep cut passes through the rear plane. Compare both surfaces without
        # relying on subdivision vertex order or separating the sheets by depth.
        expected = np.concatenate((front, np.full_like(front, -.04)))
        np.testing.assert_allclose(np.sort(both), np.sort(expected), atol=2e-5)
    print("Multires clay planes isolated from the rear sheet", flush=True)


def test_clay_backends():
    # Separate lanes keep both directions measurable after flushing grids or BMesh.
    lanes = (("Clay", -.625, 1.25), ("Clay Buildup", -1.25, 1.5))
    for backend, n, resolution in (("Multires", 33, 0), ("Split", 33, 18), ("Collapse", 129, 9)):
        _, _, _, ctx = clay_compare.setup("Clay", "flat", n, library="blendphys_sculpt.blend")
        if backend == "Multires":
            subdivide_clay_fixture()
        else:
            bpy.ops.sculpt.dynamic_topology_toggle()
            assert bpy.context.object.use_dynamic_topology_sculpting
            sculpt = bpy.context.tool_settings.sculpt
            sculpt.detail_type_method = 'CONSTANT'
            sculpt.constant_detail_resolution = resolution

        limits = {}
        for name, y, limit in lanes:
            brush = activate(name)
            settings = brush.sculpt_settings
            assert settings.profile == 'STANDARD' and settings.clay_stroke_limit == 0, name
            settings.clay_stroke_limit = limit
            for sign in (1, -1):
                # The limit must also hold on split or collapsed edges.
                if sign < 0:
                    settings.clay_stroke_limit = .5
                line(brush, ctx, scale=.28, spacing=.25, y=sign * y, invert=sign < 0, backtrack=True)
            # Convert the fixed 20 px depth to object space at the stroke location.
            limits[name] = 20 * brush.unprojected_size / brush.size * brush.strength * .5
        # A reversal without a lift must undo in one step.
        line(brush, ctx, scale=.28, spacing=.25, backtrack=True)
        with bpy.context.temp_override(area=ctx["area"], region=ctx["region"]):
            assert bpy.ops.ed.undo() == {'FINISHED'}
            assert bpy.ops.ed.redo() == {'FINISHED'}
            assert bpy.ops.ed.undo() == {'FINISHED'}
        if backend == "Multires":
            bpy.ops.sculpt.sculptmode_toggle()
            bpy.ops.object.modifier_apply(modifier="Multires")
        else:
            bpy.ops.sculpt.dynamic_topology_toggle()
        xyz = positions(bpy.context.object.data)
        assert np.isfinite(xyz).all(), backend
        assert (len(xyz) < n**2 if backend == "Collapse" else len(xyz) > n**2), backend
        np.testing.assert_allclose(xyz[abs(xyz[:, 1]) < .12, 2], 0, atol=1e-5)
        for name, y, _ in lanes:
            for sign in (1, -1):
                z = sign * xyz[abs(xyz[:, 1] - sign * y) < .12, 2]
                assert z.min() >= -1e-5 and .001 < z.max() < .28, (backend, name, sign)
                if sign < 0:
                    np.testing.assert_allclose(z.max(), limits[name], rtol=.08)
        print(backend, "clay backtracking, subtraction and undo passed", flush=True)


def test_protection():
    mesh, basis, _, ctx = clay_compare.setup("Clay", "flat", 65)
    original = positions(mesh)
    edit = bpy.ops.sculpt.layer_edit
    edit(action='ADD', name="Upper")
    brush = activate("Ribbon")
    line(brush, ctx)
    shaped = positions(mesh)
    edit(action='LOCK')
    try:
        line(brush, ctx)
        raise AssertionError("Locked layer accepted a stroke")
    except RuntimeError as error:
        assert "unlocked" in str(error)
    np.testing.assert_array_equal(shaped, positions(mesh))
    edit(action='LOCK')
    edit(action='DUPLICATE')
    edit(action='EDIT', replace=True)
    np.testing.assert_allclose(positions(mesh), shaped, atol=1e-6)
    edit(action='EDIT', replace=False, influence=-1.)
    np.testing.assert_allclose(positions(mesh), original, atol=1e-6)
    edit(action='REMOVE')
    np.testing.assert_allclose(positions(mesh), shaped, atol=1e-6)
    coverage = mesh.attributes.new(".sculpt_mask", 'FLOAT', 'POINT')
    right = original[:, 0] > 0
    coverage.data.foreach_set("value", right.astype(np.float32))
    edit(action='MASK')
    np.testing.assert_allclose(positions(mesh)[~right], original[~right], atol=1e-6)
    np.testing.assert_allclose(positions(mesh)[right], shaped[right], atol=1e-6)
    edit(action='UNMASK')
    edit(action='ERASE')
    np.testing.assert_allclose(positions(mesh)[right], original[right], atol=1e-6)
    np.testing.assert_allclose(positions(mesh)[~right], shaped[~right], atol=1e-6)
    try:
        bpy.ops.sculpt.dynamic_topology_toggle()
        raise AssertionError("Dyntopo accepted a layered source")
    except RuntimeError as error:
        assert "copy" in str(error)
    assert not bpy.context.object.use_dynamic_topology_sculpting
    print("Layer protection, replace, signed blend, erase and Dyntopo guard passed", flush=True)


def test_contact():
    mesh, basis, _, ctx = clay_compare.setup("Clay", "flat", 65)
    obj = bpy.context.object
    other = obj.copy()
    other.data = mesh.copy()
    bpy.context.collection.objects.link(other)
    other.location = obj.matrix_world.to_3x3() @ Vector((0, 0, -.09))
    other.select_set(False)
    bpy.context.view_layer.update()
    brush = activate("Contact")
    line(brush, ctx)
    np.testing.assert_allclose(positions(mesh), basis.reshape(-1, 3), atol=1e-6)
    other.select_set(True)
    bpy.context.view_layer.update()
    line(brush, ctx)
    assert positions(mesh)[:, 2].min() < -.001
    np.testing.assert_array_equal(positions(other.data), basis.reshape(-1, 3))
    print("Selected contact target passed", flush=True)


def test_isolation():
    for name in ('Ribbon', 'Soft Tissue', 'SculptGL Clay'):
        mesh, basis, _, ctx = clay_compare.setup("Clay", "flat", 65)
        obj = bpy.context.object
        bpy.ops.sculpt.sculptmode_toggle()
        rear = obj.copy()
        rear.data = mesh.copy()
        bpy.context.collection.objects.link(rear)
        rear.location = obj.matrix_world.to_3x3() @ Vector((0, 0, -.06))
        rear.select_set(True)
        bpy.context.view_layer.update()
        bpy.ops.object.join()
        bpy.ops.sculpt.sculptmode_toggle()
        mesh = obj.data
        before = positions(mesh)
        back = before[:, 2] < -.04
        assert np.count_nonzero(back) == 65*65
        ctx = bpy.context.copy()
        set_view3d_context_override(ctx)
        brush = activate(name)
        if name == 'SculptGL Clay':
            brush.mesh_automasking_settings.use_automasking_topology = True
        line(brush, ctx, scale=.22)
        after = positions(mesh)
        assert np.any(after[~back] != before[~back])
        np.testing.assert_array_equal(after[back], before[back])
    print("Disconnected sheets protected", flush=True)


def test_symmetry():
    for name in ("Ribbon", "SculptGL Clay"):
        mesh, basis, _, ctx = clay_compare.setup("Clay", "flat", 129)
        bpy.context.object.use_mesh_mirror_y = True
        line(activate(name), ctx, scale=.24, y=.55)
        relief = positions(mesh).reshape(129, 129, 3)[:, :, 2]
        assert relief.max() > .001
        np.testing.assert_allclose(relief, relief[::-1], atol=2e-5)
        print("Mirrored stroke passed", name, flush=True)


if __name__ == '__main__':
    test_library()
    test_sculptgl_defaults()
    test_sculptgl_clay()
    test_sculptgl_stabilization()
    test_sculptgl_tip()
    test_sculptgl_surface_alignment()
    test_sculptgl_texture()
    test_sculptgl_backends()
    test_depth_independent_of_size()
    test_forms()
    test_backends()
    test_stack()
    test_masks_and_paint()
    test_copies()
    test_grids()
    test_dyntopo()
    test_clay_backends()
    test_clay_grid_isolation()
    test_protection()
    test_contact()
    test_isolation()
    test_symmetry()
