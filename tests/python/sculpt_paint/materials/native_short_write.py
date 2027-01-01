# SPDX-License-Identifier: GPL-2.0-or-later
"""Run manually in background Gu on Linux. Add -- --faults for strace rename failures.

Only disposable child processes have resource limits or injected filesystem errors.
"""
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

import bpy
import numpy as np


def sources():
    stack = bpy.context.object.active_material.native_paint
    assert stack.is_valid
    state = [stack.active_uid, stack.resolution]
    for item in stack.entries:
        image = item.image
        pixel_hash = None
        if image:
            assert image.packed_file
            data = np.empty(len(image.pixels), np.float32)
            image.pixels.foreach_get(data)
            pixel_hash = hashlib.sha256(data.tobytes()).hexdigest()
        state.append([item.kind, item.uid, item.parent_uid, item.source_uid, item.name,
                      item.role, item.hidden, item.opacity, list(item.value), pixel_hash])
    return state


def child(folder, mode, compress):
    import resource
    path = folder / 'painting.blend'
    prefs = bpy.context.preferences.filepaths
    prefs.save_version = 1
    prefs.use_auto_save_temporary_files = False
    if mode == 'prepare':
        mat = bpy.context.object.active_material
        mat.node_tree.nodes.clear()
        stack = mat.native_paint
        stack.initialize(resolution=256)
        assert bpy.ops.paint.native_layer() == {'FINISHED'}
        assert bpy.ops.paint.native_layer() == {'FINISHED'}
        stack.entries[0].hidden = True
        for revision in range(2):
            for index, item in enumerate(stack.entries):
                if item.image:
                    samples = np.random.default_rng(revision * 100 + index)
                    item.image.pixels.foreach_set(samples.random(len(item.image.pixels), dtype=np.float32))
                    item.image.update()
            stack.entries[0].opacity = .125 + revision * .25
            assert bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=compress) == {'FINISHED'}
            (folder / f'{revision}.json').write_text(json.dumps(sources()))
        return
    if mode == 'inspect':
        assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
        assert sources() == json.loads((folder / 'staged.json').read_text())
        assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'painting.blend@'), load_ui=False) == {'FINISHED'}
        assert sources() == json.loads((folder / '1.json').read_text())
        return
    if mode == 'retry':
        # The previous save failed to rotate backups. The complete @ must survive a retry.
        recovery = folder / 'painting.blend@'
        assert bpy.ops.wm.open_mainfile(filepath=str(recovery), load_ui=False) == {'FINISHED'}
        assert sources() == json.loads((folder / 'staged.json').read_text())
        assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
        data = bpy.context.object.active_material.native_paint
        data.entries[0].opacity = .75
        expected = sources()
        assert bpy.ops.wm.save_mainfile(compress=compress) == {'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
        assert sources() == expected
        assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'painting.blend1'), load_ui=False) == {'FINISHED'}
        assert sources() == json.loads((folder / '1.json').read_text())
        return
    if mode == 'check':
        for name, revision in [('painting.blend', 1), ('painting.blend1', 0)]:
            assert bpy.ops.wm.open_mainfile(filepath=str(folder / name), load_ui=False) == {'FINISHED'}
            assert sources() == json.loads((folder / f'{revision}.json').read_text())
        return
    assert mode in ('short', 'interrupt', 'footer', 'backup', 'fallback', 'exchange', 'prepare_exit', 'denied')
    assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
    stack = bpy.context.object.active_material.native_paint
    original = sources()
    stack.entries[0].opacity = .875
    for item in stack.entries:
        if item.image:
            item.image.pixels[3] = 1 - item.image.pixels[3]
            item.image.update()
    current = sources()
    assert original != current
    if mode == 'prepare_exit':
        # Staging a noisy 2K PNG takes substantially longer than the CPU timer.
        # Only arm after save_pre is reached. Verify the phase in the parent.
        mat = bpy.data.materials.new('Packing')
        mat.use_fake_user = True
        data = mat.native_paint
        data.initialize(resolution=2048)
        layer = data.add('LAYER')
        channel = data.add('CHANNEL', role='color', parent_uid=layer.uid)
        image = bpy.data.images.new('Checkpoint', 2048, 2048, alpha=True)
        data.add('TARGET', image=image, parent_uid=channel.uid)
        image.pixels.foreach_set(np.random.default_rng(815).random(len(image.pixels), dtype=np.float32))
        image.update()
        assert image.is_dirty
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        signal.signal(signal.SIGPROF, signal.SIG_DFL)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGPROF])

        def arm(*args):
            (folder / 'preparing').touch()
            signal.setitimer(signal.ITIMER_PROF, .12)

        bpy.app.handlers.save_pre.append(arm)
        bpy.ops.wm.save_mainfile(compress=compress)
        signal.setitimer(signal.ITIMER_PROF, 0)
        raise AssertionError('Save finished before the interruption')
    if mode == 'denied':
        permissions = folder.stat().st_mode & 0o777
        try:
            folder.chmod(0o500)
            try:
                status = bpy.ops.wm.save_mainfile(compress=compress)
            except RuntimeError as err:
                assert 'permission' in str(err).lower() or 'writable' in str(err).lower(), err
            else:
                assert status == {'CANCELLED'}, status
        finally:
            folder.chmod(permissions)
        assert sources() == current and all(e.image.is_dirty for e in stack.entries if e.image)
        return
    if mode in ('backup', 'fallback', 'exchange'):
        if mode == 'backup':
            prefs.save_version = 2
        (folder / 'staged.json').write_text(json.dumps(current))
        try:
            result = bpy.ops.wm.save_mainfile(compress=compress)
        except RuntimeError as err:
            assert ('backup' if mode == 'backup' else 'cannot change old file') in str(err).lower(), err
        else:
            assert result == {'CANCELLED'}, result
        assert sources() == current and all(e.image.is_dirty for e in stack.entries if e.image)
        return
    limit = 65536
    assert path.stat().st_size > limit
    if mode == 'footer':
        # Repeated exports of the same state and path have an identical seek table.
        assert compress
        path = folder / 'footer.blend'
        assert bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True, compress=True) == {'FINISHED'}
        complete = path.read_bytes()
        assert complete[-4:] == bytes.fromhex("b1ea928f")
        limit = len(complete) - 1
    # Keep disk, preferences, and the parent process untouched. Only this process
    # encounters a real EFBIG from the OS. An unhandled SIGXFSZ simulates sudden exit.
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL if mode == 'interrupt' else signal.SIG_IGN)
    signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGXFSZ])
    limits = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limits[1]))
    try:
        try:
            if mode == 'footer':
                result = bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True, compress=True)
            else:
                result = bpy.ops.wm.save_mainfile(compress=compress)
        except RuntimeError as err:
            assert os.strerror(errno.EFBIG) in str(err), err
            print("Expected save error", err)
        else:
            assert result == {'CANCELLED'}, result
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limits)
    assert mode != 'interrupt'
    if mode == 'footer':
        assert path.read_bytes() == complete
    assert sources() == current and all(e.image.is_dirty for e in stack.entries if e.image)
    assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'recovered.blend'), copy=True,
                                     compress=compress) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'recovered.blend'), load_ui=False) == {'FINISHED'}
    assert sources() == current


def run(folder, compress):
    def invoke(mode):
        command = [bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode',
                   '--disable-autoexec', '-t', '2', '-noaudio', '--python-exit-code', '1',
                   '-P', str(Path(__file__).resolve()), '--', 'child', str(folder), mode, str(int(compress))]
        if mode in ('fallback', 'exchange'):
            trace = folder / 'rename.log'
            command = ['strace', '-qq', '-o', str(trace), '-e', 'trace=rename,renameat2'] + command
            if mode == 'fallback':
                # Reject atomic exchange, then fail publication after the backup rename.
                command[1:1] = ['-e', 'inject=renameat2:error=EOPNOTSUPP:when=1',
                                '-e', 'inject=rename:error=ENOSPC:when=2']
            else:
                # Exit after exchange, as the previous project is about to become .blend1.
                command[1:1] = ['-e', 'inject=rename:error=ENOSPC:signal=SIGKILL:when=1']
        result = subprocess.run(command, env={**os.environ, 'TMPDIR': str(folder),
                                'BLENDER_USER_CONFIG': str(folder / 'config')}, cwd=folder,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
        expected = {'interrupt': -signal.SIGXFSZ, 'prepare_exit': -signal.SIGPROF}.get(mode, 0)
        if mode in ('fallback', 'exchange'):
            log = trace.read_text()
            assert 'RENAME_EXCHANGE' in log, log
            if mode == 'fallback':
                assert 'ENOSPC' in log and 'INJECTED' in log, log
                assert 'EOPNOTSUPP' in log and 'RENAME_NOREPLACE' in log, log
            else:
                assert 'RENAME_EXCHANGE) = 0' in log and 'killed by SIGKILL' in log, log
                expected = -signal.SIGKILL
        assert result.returncode == expected, (mode, result.returncode, result.stdout[-2000:])

    invoke('prepare')
    checkpoints = {name: (folder / name).read_bytes() for name in ('painting.blend', 'painting.blend1')}
    # A prior recovery file or a link to the original must never be truncated in place.
    staging = folder / 'painting.blend@'
    os.link(folder / 'painting.blend', staging)
    invoke('short')
    assert (folder / 'painting.blend').read_bytes() == checkpoints['painting.blend']
    assert staging.read_bytes() == checkpoints['painting.blend']
    staging.unlink()
    invoke('check')
    print("PASS aliased staging file", compress, flush=True)
    modes = ['prepare_exit', 'short', 'interrupt']
    if os.geteuid() != 0:
        modes.insert(0, 'denied')
    else:
        print("SKIP read-only directory under root", flush=True)
    if compress:
        modes.append('footer')
    for mode in modes:
        invoke(mode)
        if mode == 'prepare_exit':
            assert (folder / 'preparing').exists()
            assert not list(folder.glob('painting.blend*@')), 'Process exited after file creation'
        for name, data in checkpoints.items():
            assert (folder / name).read_bytes() == data, (mode, name)
        invoke('check')
        print("PASS clean process recovery", mode, "compressed", compress, flush=True)
    # Force a real filesystem error while rotating the backup after a complete write.
    staging.unlink(missing_ok=True)
    blocked = folder / 'painting.blend2'
    blocked.mkdir()
    (blocked / 'keep').write_text('occupied')
    invoke('backup')
    for name, data in checkpoints.items():
        assert (folder / name).read_bytes() == data
    invoke('check')
    staged = staging.read_bytes()
    invoke('retry')
    assert staging.read_bytes() == staged
    assert (blocked / 'keep').read_text() == 'occupied'
    print("PASS failed backup, independent recovery and retry", compress, flush=True)
    if '--faults' in sys.argv:
        assert shutil.which('strace')
        staging.unlink()
        invoke('prepare')
        original = (folder / 'painting.blend').read_bytes()
        invoke('fallback')
        assert (folder / 'painting.blend').read_bytes() == original
        assert staging.is_file()
        staging.unlink()
        invoke('exchange')
        assert staging.read_bytes() == original
        invoke('inspect')
        print("PASS ENOSPC during fallback and exit after atomic exchange", compress, flush=True)


if '--' in sys.argv and sys.argv[sys.argv.index('--') + 1:][:1] == ['child']:
    child(Path(sys.argv[-3]), sys.argv[-2], bool(int(sys.argv[-1])))
elif sys.platform.startswith("linux") and bpy.app.background:
    for compress in (False, True):
        with tempfile.TemporaryDirectory(prefix='gu-write-') as tmp:
            run(Path(tmp), compress)
else:
    print("SKIP needs background Gu and Linux file size limit support")
