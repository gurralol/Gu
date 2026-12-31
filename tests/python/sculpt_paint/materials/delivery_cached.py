# SPDX-License-Identifier: GPL-2.0-or-later
"""Fully offline hosted search and recovery from a saved listing."""
import time

import bpy
from bl_operators import material_browser, material_remote as remote, material_remote_ui as ui
from remote_fixture import catalog, make
from pathlib import Path
import tempfile


def live(ctx, window, shot, key, folder):
    assert not bpy.app.online_access
    state = ctx.window_manager.material_browser
    with tempfile.TemporaryDirectory() as tmp:
        entry, files = make(Path(tmp))
        state.hosted_url = 'https://gu.invalid/catalog'
        state.hosted = True
        index = material_browser.catalog()
        directory = remote.cache_folder(index.directory, state.hosted_url)
        remote.store(directory/'index.json', catalog(1, entry)['gu.json'])
        link = entry['preview']
        remote.store(directory/(link['sha256']+'.png'), files[link['path']])
        stamp = time.time_ns()-2*86400*10**9
        assert ui.age(stamp) == '2 days ago'
        assert bpy.ops.material.hosted_library(action='REFRESH') == {'CANCELLED'}
        assert not index.entries
        for factor in (1., 1.25):
            ctx.preferences.view.ui_scale = factor
            yield .45
            with window('VIEW_3D'):
                bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='VIEW3D_PT_material_browser', keep_open=True)
            yield .45
            shot(str(factor))
            key('ESC')
            yield .35
        state.hosted = False
        assert not index.entries and ui.cached(state, index)[0]['packs'] == [entry]
