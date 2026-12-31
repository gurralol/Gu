# SPDX-License-Identifier: GPL-2.0-or-later
"""Atomic multi-set delivery and preflight tests, including cancel and a partial write."""
from pathlib import Path
import errno
import hashlib
import json
import tempfile
import sys
from unittest.mock import patch

import bpy
from bl_operators import material_delivery as delivery, material_delivery_batch as batch

sys.path.insert(0, str(Path(__file__).parent))
from delivery_sets import panels


def setup():
    stacks = panels()
    assert bpy.ops.material.export_preset(preset='PBR') == {'FINISHED'}
    assert bpy.ops.material.set_batch(action='COPY') == {'FINISHED'}
    for stack in stacks:
        stack.active.fill = True
    return stacks


def test(folder):
    ctx = bpy.context
    first, second, _ = setup()
    before = ctx.object.active_material
    for item in second.template.maps:
        item.enabled = False
    errors = batch.plan(ctx, folder, 'OBJECT').errors
    assert errors == [f"{second.id_data.name}: Enable a map in Output Template"], errors
    assert not batch.plan(ctx, folder, 'ACTIVE').errors
    second.template.maps.clear()
    errors = batch.plan(ctx, folder, 'OBJECT').errors
    assert errors == [f"{second.id_data.name}: Apply a preset or add a map in Output Template"], errors
    assert not second.template.maps and len(first.template.maps) == 5
    assert bpy.ops.material.set_batch(action='COPY') == {'FINISHED'}
    first.id_data.name, second.id_data.name = 'Mix #1', 'mix_1'
    assert any("Duplicate" in text for text in batch.plan(ctx, folder, 'OBJECT').errors)
    second.id_data.name = 'Fabric'
    entry = first.maps.add()
    entry.name, entry.stale = 'AO', True
    assert "stale" in batch.plan(ctx, folder).errors[0]
    first.maps.clear()
    second.delivery.overrides.add().role = 'normal'
    assert "normal" in batch.plan(ctx, folder, 'SELECTED').errors[0]
    second.delivery.overrides.clear()
    jobs = batch.plan(ctx, folder, 'OBJECT')
    assert not jobs.errors and jobs.size == 5*(128**2+256**2)*8
    worker = batch.stage(ctx, jobs)
    for _ in range(6):
        next(worker)
    assert ctx.object.active_material == before and not jobs.destination.exists()
    worker.close()
    assert not list(folder.iterdir())
    first_version, warnings = batch.publish(ctx, folder, 'OBJECT')
    manifest = json.loads((first_version/'manifest.json').read_text())
    assert len(manifest['files']) == 10 and not warnings and first_version.name == 'Textures-v001'
    for entry in manifest['files']:
        assert hashlib.sha256((first_version/entry['file']).read_bytes()).hexdigest() == entry['sha256']
    assert batch.plan(ctx, folder, 'ACTIVE', version=1).errors
    write = delivery.write

    def exhausted(path, item, rgba):
        if path.name.startswith('Fabric'):
            path.write_bytes(b'partial')
            raise OSError(errno.ENOSPC, "Disk full")
        return write(path, item, rgba)

    with patch.object(delivery, 'write', exhausted):
        try:
            batch.publish(ctx, folder, 'OBJECT')
            raise AssertionError("Unexpected success with full disk")
        except OSError as error:
            assert error.errno == errno.ENOSPC
    assert ctx.object.active_material == before and list(folder.iterdir()) == [first_version]
    worker = batch.stage(ctx, batch.plan(ctx, folder))
    next(worker)
    occupied = folder/'Textures-v002'
    occupied.mkdir()
    (occupied/'keep').write_bytes(b'unchanged')
    try:
        list(worker)
        raise AssertionError("Overwrote simultaneous delivery")
    except ValueError as error:
        assert 'exists' in str(error)
    assert (occupied/'keep').read_bytes() == b'unchanged'
    with patch.object(delivery, 'write', lambda path, item, rgba: write(path, item, 1-rgba)):
        try:
            batch.publish(ctx, folder)
            raise AssertionError("Accepted damaged data")
        except ValueError as error:
            assert 'readback differs' in str(error)
    assert not list(folder.glob('.textures-*'))
    print("PASS preview, collision checks, disk error, cancellation, readback and publication")


def live(ctx, window, shot, key, folder):
    setup()
    with tempfile.TemporaryDirectory() as output:
        for factor in (1., 1.25):
            ctx.preferences.view.ui_scale = factor
            yield .45
            with window('VIEW_3D'):
                bpy.ops.material.export_template('INVOKE_DEFAULT', directory=output, scope='OBJECT')
            yield .45
            shot(str(factor))
            key('RET')
            yield .17
            if factor == 1.:
                assert list(Path(output).glob('.textures-*/*'))
                key('ESC')
                yield .4
                assert not list(Path(output).iterdir())
            else:
                yield 1.8
                assert len(list(Path(output).glob('Textures-v001/*.png'))) == 10
        assert bpy.ops.material.export_template(directory=output, version=1) == {'CANCELLED'}


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
