# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline recovery across factory processes. Pass -- --quick to skip render and export."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_export import export, verify
from native_publish import publish, outputs, render
from steel_test import view, samples, activate, paint, pixels

tiles = (1001, 1002)
roles = ('color', 'roughness', 'metallic', 'height')
size = 128


def setup():
    obj = bpy.context.object
    mesh = bpy.data.meshes.new("Adjacent UV panels")
    mesh.from_pydata([(x, 0, z) for z in (-1, 1) for x in (-1, 0, 1)], [],
                     [(0, 1, 4, 3), (1, 2, 5, 4)])
    uv = mesh.uv_layers.new()
    for i, loop in enumerate(mesh.loops):
        x, _, z = mesh.vertices[loop.vertex_index].co
        uv.uv[i].vector = (x + 1, .5 + .375*z)
    obj.data = mesh
    camera = bpy.context.scene.camera
    camera.location = (0, -4.5, 0)
    camera.rotation_euler = (math.pi / 2, 0, 0)
    bpy.data.objects['Light'].location = (0, -3, 2)
    for index in range(2):
        mat = bpy.data.materials.new(f"Panel {index}")
        mesh.materials.append(mat)
        mesh.polygons[index].material_index = index
        obj.active_material_index = index
        bpy.context.view_layer.update()
        stack = mat.native_paint
        stack.initialize(resolution=size)
        layer = stack.add('LAYER', name="Scratches")
        layer.paint_rgb = True
        color = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
        for role, value in zip(roles[1:], (.15, .41, -.18), strict=True):
            ch = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
            ch.value = (value, value, value, 1)
        image = bpy.data.images.new("Scratches", size, size, alpha=True, tiled=True)
        image.filepath_raw = f"//missing/panel{index}.<UDIM>.png"
        image.generated_color = (0, 0, 0, 0)
        with bpy.context.temp_override(edit_image=image):
            assert bpy.ops.image.tile_add(number=1002, width=size, height=size, fill=True,
                                           alpha=True, color=(0, 0, 0, 0)) == {'FINISHED'}
        image.pixels[0] = 0
        image.update()
        stack.select(stack.add('TARGET', image=image, parent_uid=color.uid).uid)
        assert publish(live=True) == {'FINISHED'}
    obj.active_material_index = 0


def each():
    obj = bpy.context.object
    for index, mat in enumerate(obj.data.materials):
        obj.active_material_index = index
        yield index, mat.native_paint
    obj.active_material_index = 0


def canvases():
    return np.array([[pixels(tile) for tile in mat.native_paint.entries[mat.native_paint.active_uid].image.tiles]
                     for mat in bpy.context.object.data.materials])


def stroke(path, erase=False):
    ctx = view()
    with bpy.context.temp_override(**ctx):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    assert bpy.ops.paint.texture_paint_toggle() == {'FINISHED'}
    for _, stack in each():
        stack.select(stack.active_uid)
    ctx = view()
    brush = activate(ctx, 'Gouache')
    brush.use_alpha = True
    brush.use_unified_color = False
    brush.color = (1, .06, .01)
    bpy.context.tool_settings.image_paint.unified_paint_settings.color = brush.color
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), path, 44 if erase else 96)
    bpy.ops.ed.undo_push(message="Checkpoint")
    before = canvases()
    if erase:
        with bpy.context.temp_override(**ctx):
            assert bpy.ops.paint.image_paint(stroke=events, mode='INVERT') == {'FINISHED'}
    else:
        paint(ctx, events)
    after = canvases()
    for i in range(2):
        delta = after[i, i, 3::4] - before[i, i, 3::4]
        assert np.count_nonzero(delta < 0 if erase else delta > 0) > 40
        np.testing.assert_array_equal(before[i, 1-i], after[i, 1-i])
    assert bpy.ops.ed.undo() == {'FINISHED'}
    np.testing.assert_array_equal(before, canvases())
    assert bpy.ops.ed.redo() == {'FINISHED'}
    np.testing.assert_array_equal(after, canvases())
    assert bpy.ops.paint.texture_paint_toggle() == {'FINISHED'}


def digest(data):
    return hashlib.sha256(data.tobytes()).hexdigest()


def inspect(hidden):
    result = []
    for index, stack in each():
        assert stack.is_valid and stack.entries[0].hidden == hidden
        assert bpy.ops.paint.native_check_sources() == {'FINISHED'}
        entries = []
        for e in stack.entries:
            hashes = []
            if e.image:
                assert len(e.image.packed_files) == 2
                hashes = [(t.number, digest(pixels(t))) for t in e.image.tiles]
            entries.append([e.uid, e.parent_uid, e.kind, e.role, e.name, e.hidden, e.opacity,
                            e.locked, list(e.value), hashes])
        pigment = next(e.image for e in stack.entries if e.kind == 'TARGET')
        mask = next(e.image for e in stack.entries if e.kind == 'MASK')
        alpha = {}
        for paint_tile, mask_tile in zip(pigment.tiles, mask.tiles, strict=True):
            assert paint_tile.number == mask_tile.number
            value = pixels(paint_tile)[3::4] * pixels(mask_tile)[3::4]
            alpha[paint_tile.number] = value.reshape(size, size) * float(not hidden)
        live = outputs()
        assert set(live) == {1, 2, 3, 4}
        maps = []
        for key, role in enumerate(roles, 1):
            for number, tile in zip(tiles, live[key].tiles, strict=True):
                assert tile.number == number
                reference = evaluate(role, 17, tile=number)
                actual = pixels(tile).reshape(size, size, 4)
                if key != 1:
                    actual[..., :3] *= actual[..., 3:]
                # Check the authored coverage independently of the compositor and renderer.
                np.testing.assert_allclose(reference[..., 3], alpha[number], rtol=0, atol=1e-6)
                if key != 1:
                    weight = (.15, .41, -.18)[key - 2]
                    np.testing.assert_allclose(reference[..., 0], alpha[number]*weight, rtol=0, atol=1e-6)
                np.testing.assert_allclose(actual, reference, rtol=0, atol=1e-6)
                assert bool(np.any(reference[..., 3])) == (not hidden and number == tiles[index])
                maps.append(digest(reference))
        result.append([stack.active_uid, entries, maps])
    return json.loads(json.dumps(result))


def child(folder, mode):
    path = folder / 'painting.blend'
    copy = folder / 'snapshot.blend'
    if mode == 'alternate':
        # The files share all layer and canvas IDs. A cache keyed only by ID
        # can silently show another revision after opening the next file.
        revisions = ((copy, 'snapshot'), (path, 'edited'), (folder / 'painting.blend1', 'hidden'))
        for source, revision in (*revisions, *reversed(revisions)):
            assert bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False) == {'FINISHED'}
            expected = json.loads((folder / f'{revision}.json').read_text())
            assert inspect(revision == 'hidden') == expected, revision
        return
    if mode == 'paint':
        setup()
        stroke('line')
        for _, stack in each():
            assert bpy.ops.paint.native_layer(action='MASK', uid=stack.entries[0].uid) == {'FINISHED'}
        stroke('line', erase=True)
        for _, stack in each():
            stack.entries[0].hidden = True
        assert bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True) == {'FINISHED'}
        (folder / 'hidden.json').write_text(json.dumps(inspect(True)))
        return
    if mode == 'backup':
        path = folder / 'painting.blend1'
    assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
    assert not (folder / 'missing').exists()
    hidden = mode != 'check'
    stored = folder / ('hidden.json' if hidden else 'edited.json')
    assert inspect(hidden) == json.loads(stored.read_text())
    if mode == 'resume':
        for _, stack in each():
            stack.entries[0].hidden = False
            stack.select(next(e.uid for e in stack.entries if e.kind == 'TARGET'))
        snapshot = inspect(False)
        assert bpy.ops.wm.save_as_mainfile(filepath=str(copy), copy=True, compress=True) == {'FINISHED'}
        assert Path(bpy.data.filepath) == path
        assert inspect(False) == snapshot
        (folder / 'snapshot.json').write_text(json.dumps(snapshot))
        stroke('curve')
        bpy.context.preferences.filepaths.save_version = 1
        assert bpy.ops.wm.save_mainfile(compress=False) == {'FINISHED'}
        edited = inspect(False)
        for before, after in zip(snapshot, edited, strict=True):
            assert before[2] != after[2], "Resumed stroke did not change the published maps"
        (folder / 'edited.json').write_text(json.dumps(edited))
    else:
        for index, _ in each():
            maps = folder / f'{mode}-{index}'
            export(maps)
            verify(maps, tiles)
        center = render(folder, 'CYCLES', mode)
        np.save(folder / (mode + '.npy'), center)


def run(folder, quick):
    modes = ('paint', 'resume', 'alternate') if quick else ('paint', 'resume', 'check', 'backup', 'alternate')
    for mode in modes:
        profile = folder / mode
        profile.mkdir()
        command = [bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode',
                   '--disable-autoexec', '-t', '2', '-noaudio', '--python-exit-code', '1',
                   '-P', str(Path(__file__).resolve()), '--', 'child', str(folder), mode]
        result = subprocess.run(command, env={**os.environ, 'BLENDER_USER_CONFIG': str(profile)},
                                cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=100)
        assert result.returncode == 0, (mode, result.returncode, result.stdout[-2400:])
        print("PASS fresh process", mode, flush=True)
    if quick:
        return
    visible = np.load(folder / "check.npy")
    hidden = np.load(folder / "backup.npy")
    assert np.max(abs(visible-hidden)) > .01, (visible, hidden)
    print("PASS hidden masks and color, resumed strokes, two materials, UDIMs, EXR, render and backup")


if '--' in sys.argv and sys.argv[sys.argv.index('--') + 1:][:1] == ['child']:
    child(Path(sys.argv[-2]), sys.argv[-1])
else:
    with tempfile.TemporaryDirectory(prefix='gu-recovery-') as tmp:
        run(Path(tmp), quick="--quick" in sys.argv)
