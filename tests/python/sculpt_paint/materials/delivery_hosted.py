# SPDX-License-Identifier: GPL-2.0-or-later
"""Interactive hosted library from Layout, under the isolated local fixture server."""
from pathlib import Path
import tempfile

import bpy
from bl_operators import material_browser, material_remote_ui as ui
from remote_fixture import catalog, make, loopback


def wait():
    for _ in range(100):
        yield .12
        if not ui._busy:
            break
    assert not ui._busy


def live(ctx, window, shot, key, folder):
    assert bpy.app.online_access
    state = ctx.window_manager.material_browser
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        entry, files = make(root)
        files.update(catalog(1, entry))
        target = dict(uid=entry['id'], token=entry['archive']['sha256'])
        with loopback(files) as (address, requests):
            state.hosted_url = address
            state.location = str(root/'installed')
            state.hosted = True
            assert not requests
            with window('VIEW_3D'):
                bpy.ops.material.hosted_library('INVOKE_DEFAULT', action='REFRESH')
            yield from wait()
            assert state.hosted_status == 'Listing refreshed', state.hosted_status
            state.hosted_query = 'copper'
            with window('VIEW_3D'):
                bpy.ops.material.hosted_library('INVOKE_DEFAULT', action='PREVIEW', **target)
            yield from wait()
            assert state.hosted_status == 'Preview ready', state.hosted_status
            for factor in (1., 1.25):
                ctx.preferences.view.ui_scale = factor
                yield .4
                with window('VIEW_3D'):
                    bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='VIEW3D_PT_material_browser', keep_open=True)
                yield .5
                shot(str(factor))
                key('ESC')
                yield .3
                with window('VIEW_3D'):
                    bpy.ops.material.hosted_library('INVOKE_DEFAULT', action='INSTALL', **target)
                yield .35
                shot('confirm-'+str(factor))
                key('ESC' if factor == 1. else 'RET')
                yield .35
                yield from wait()
                if factor == 1.:
                    assert not (root/'installed').exists() and len(requests) == 3
            assert state.hosted_status == 'Installed Hammered Copper', state.hosted_status
            assert len(material_browser.catalog().entries) == 1
            assert requests.count('copper-256.zip') == 1 and state.hosted_query == 'copper'
        assert bpy.ops.material.hosted_library(action='REFRESH') == {'CANCELLED'}
        assert ui.installed(entry, root/'installed')['version'] == 1
        assert ui.cached(state, material_browser.catalog())[0]['packs'] == [entry]
        assert len(material_browser.catalog().entries) == 1
        with window('VIEW_3D'):
            bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='VIEW3D_PT_material_browser', keep_open=True)
        yield .45
        shot("unavailable")
        key('ESC')
        yield .3
