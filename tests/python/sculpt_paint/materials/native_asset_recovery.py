# SPDX-License-Identifier: GPL-2.0-or-later
"""Fresh-process recovery of mixed surface recordings and library settings."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_surface_mesh as surf, material_surface_tools as tools, paint_library
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate

SEED = 17419


def material():
    return bpy.context.object.active_material


def history():
    stack = material().native_paint
    return stack.entries[stack.active_uid].image['_gu_native_dabs']


def metadata(item):
    return [item.uid, item.name, item.kind, item.role, item.parent_uid, item.source_uid,
            list(item.value), item.opacity, item.hidden, item.locked, item.clip, item.invert,
            item.paint_rgb, item.fill, item.blend]


def checkpoint(root, key, *, save=False):
    stack = material().native_paint
    assert stack.is_valid
    info = dict(active=stack.active_uid, entries=[metadata(e) for e in stack.entries],
                baseline=None if key == 'source' else material()['_gu_native_asset_v1'].to_dict())
    arrays = {}
    for entry in stack.entries:
        image = entry.image
        if not image:
            continue
        if key != 'source':
            assert image.packed_file
        arrays[entry.uid] = np.array(image.pixels[:], dtype=np.float32).reshape(64, 64, 4)
        if '_gu_native_dabs' in image:
            records = image['_gu_native_dabs']
            assert records['version'] == 3
            arrays['base'] = np.array(records['base'].pixels[:], dtype=np.float32).reshape(64, 64, 4)
            for name in sorted(records.keys()):
                if name != 'base':
                    arrays['history-' + name] = np.asarray(records[name])
            assert bpy.ops.paint.native_record(action='VERIFY', material=material().name,
                                               uid=entry.uid) == {'FINISHED'}
    for role in ('color', 'roughness'):
        arrays[role] = evaluate(role)
    path = root / (key + '.json')
    if save:
        path.write_text(json.dumps(info))
        np.savez(root / (key + '.npz'), **arrays)
        return
    assert info == json.loads(path.read_text()), key
    with np.load(root / (key + '.npz')) as expected:
        assert set(expected.files) == set(arrays)
        for name, actual in arrays.items():
            previous = expected[name]
            assert previous.shape == actual.shape, (key, name, actual.shape, previous.shape)
            if not np.array_equal(previous, actual):
                first = tuple(np.argwhere(previous != actual)[0])
                raise AssertionError((key, name, first, previous[first], actual[first]))


def child(root, stage):
    file = root/'project.blend'
    if stage == 'asset':
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.mesh.primitive_plane_add()
        obj = bpy.context.object
        obj.data.materials.append(bpy.data.materials.new("Paint"))
        material().node_tree.nodes.clear()
        op = bpy.ops.paint.native_layer
        assert op(action='START', resolution=64) == {'FINISHED'}
        stack = material().native_paint
        uid = stack.active_uid
        owner = stack.entries[stack.entries[uid].parent_uid].parent_uid
        stack.entries[owner].hidden = True
        assert op(action='FILL') == {'FINISHED'}
        fill = stack.active_uid
        assert op(action='PATTERN', uid=fill, effect='SURFACE.WOOD') == {'FINISHED'}
        effect = next(e for e in stack.entries if e.role == 'SURFACE.WOOD')
        effect.value[1] = SEED
        assert op(action='PATTERN', uid=fill, channel='roughness', source_uid=effect.uid,
                  pattern_mask=True) == {'FINISHED'}
        for e in stack.entries:
            if e.parent_uid == fill and e.kind == 'CHANNEL':
                e.locked = False
        stack.entries[fill].opacity = .43
        stack.select(uid)
        bpy.context.view_layer.update()
        surface = surf.Surface(obj, obj.data)
        opt = bpy.context.scene.material_surface
        opt.width, opt.spacing, opt.field = .17, .24, (.8, .2, 0)
        opt.seed, opt.trail = SEED, 'DRIP'
        rng = np.random.default_rng(SEED)
        for index in range(9):
            tool = ('RIBBON', 'STITCHES', 'TRAILS')[index % 3]
            opt.native_tool = tool
            controls = rng.uniform(-.6, .6, size=(1 if tool == 'TRAILS' else 3, 2))
            points = [surface.anchor(surface.bvh.find_nearest(Vector((x, y, 0)))) for x, y in controls]
            tools.paint_path(bpy.context, tool, points)
            assert bpy.ops.paint.native_record(region_face=0, strength=.1, erase=True) == {'FINISHED'}
            with (root/'operations.log').open('a') as log:
                print(index, tool, controls.tolist(), 'erase .1', file=log)
        checkpoint(root, "source", save=True)
        asset = paint_library.write_asset(material(), root, revision=3)
        asset.rename(root/'standalone.blend')
        return
    if stage == 'append':
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.mesh.primitive_plane_add()
        with bpy.data.libraries.load(str(root/'standalone.blend'), assets_only=True) as (available, dest):
            dest.materials = available.materials
        bpy.context.object.data.materials.append(dest.materials[0])
        checkpoint(root, 'source')
        assert history()['count'] == 18
        checkpoint(root, 'first', save=True)
        assert bpy.ops.wm.save_as_mainfile(filepath=str(file), compress=True) == {'FINISHED'}
        return
    if stage == 'backup':
        file = Path(str(file) + '1')
    assert bpy.ops.wm.open_mainfile(filepath=str(file), load_ui=False) == {'FINISHED'}
    checkpoint(root, 'first' if stage in ('resume', 'backup') else 'last')
    if stage == 'resume':
        stack = material().native_paint
        stack.entries[0].hidden = False
        assert bpy.ops.material.surface_settings(load=True, path_index=4) == {'FINISHED'}
        bpy.context.scene.material_surface.width = .24
        assert bpy.ops.material.surface_settings(load=False, path_index=4) == {'FINISHED'}
        assert bpy.ops.paint.native_record(action='TOGGLE', index=7) == {'FINISHED'}
        next(e for e in stack.entries if e.role == 'SURFACE.WOOD').value[0] = .37
        checkpoint(root, 'last', save=True)
        bpy.context.preferences.filepaths.save_version = 1
        assert bpy.ops.wm.save_mainfile(compress=False) == {'FINISHED'}
    if stage == 'corrupt':
        history()['1'][10] = 100
        try:
            bpy.ops.paint.native_record(action='TOGGLE', index=0)
        except RuntimeError as err:
            assert 'region' in str(err)
        else:
            raise AssertionError("Corrupt interval accepted")
        # Never save the damaged copy.


def run():
    root = Path(tempfile.mkdtemp(prefix='gu-asset-recovery-'))
    print("Asset recovery seed", SEED, "checkpoints", root, flush=True)
    for stage in ('asset', 'append', 'resume', 'corrupt', 'current', 'backup'):
        profile = root / stage
        profile.mkdir()
        if stage == 'resume':
            (root/'standalone.blend').rename(root/'disconnected.blend')
        with (root/'operations.log').open('a') as output:
            print(stage, file=output)
        with (root/(stage + '.log')).open('wb') as log:
            result = subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode',
                                     '--disable-autoexec', '-t', '2', '-noaudio', '--python-exit-code', '1',
                                     '-P', str(Path(__file__).resolve()), '--', 'child', str(root), stage],
                                    cwd=root, env={**os.environ, 'BLENDER_USER_CONFIG': str(profile)},
                                    stdout=log, stderr=subprocess.STDOUT, timeout=100)
        assert result.returncode == 0, (stage, (root/(stage + '.log')).read_text()[-1800:])
    shutil.rmtree(root)
    print("PASS six cold processes, mixed histories, offline revision, corruption refusal and backup")


if '--' in sys.argv and sys.argv[sys.argv.index('--') + 1:][:1] == ['child']:
    child(Path(sys.argv[-2]), sys.argv[-1])
else:
    run()
