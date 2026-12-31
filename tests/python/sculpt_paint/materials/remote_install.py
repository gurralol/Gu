# SPDX-License-Identifier: GPL-2.0-or-later
"""Fresh-profile hosted install and offline restart. Optionally -- ARCHIVE.zip REPORT.json."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
from time import perf_counter
import zipfile

import bpy
from bl_operators import material_browser, material_remote_ui, material_shelf, material_pack

sys.path.insert(0, str(Path(__file__).parent))
from remote_fixture import catalog, make, link, loopback, isolated, allow_only_loopback


def archive(path):
    with zipfile.ZipFile(path) as package:
        raw = package.read('pack.json')
        info = json.loads(raw)
        image = package.read('assets/'+info['items'][0]['id']+'/detail.png')
    data = {'preview.png': image, 'archive.zip': path.read_bytes()}
    return dict(id=info['id'], version=info['version'], title=path.stem.title(), tags=['Gu'],
                resolution=1024, preview=link('preview.png', image), archive=link('archive.zip', data['archive.zip']),
                manifest_sha256=hashlib.sha256(raw).hexdigest()), data, len(info['items'])


def install(folder):
    assert Path(bpy.utils.user_resource('CONFIG')).resolve() == (folder/'profile').resolve()
    library = folder/'library'
    assert not library.exists()
    source = folder/'source.txt'
    if source.is_file():
        entry, files, count = archive(Path(source.read_text()))
    else:
        entry, files = make(folder)
        count = 1
    files.update(catalog(1, entry))
    state = bpy.context.window_manager.material_browser
    with loopback(files) as (address, requests):
        index = material_browser.catalog()
        assert not state.hosted_url and not index.entries and not requests
        state.hosted_url, state.location = address, str(library)
        assert not requests
        action = bpy.ops.material.hosted_library
        assert action(action='REFRESH') == {'FINISHED'}
        assert requests == ['_asset-library-meta.json', 'gu.json']
        assert not index.entries and not library.exists()
        started = perf_counter()
        assert action(action='INSTALL', uid=entry['id'], token=entry['archive']['sha256']) == {'FINISHED'}
        duration = perf_counter()-started
        assert requests.count(entry['archive']['path']) == 1 and entry['preview']['path'] not in requests
        assert len(index.entries) == count
        active = material_pack.current(entry['id'], library)
        assert all(e.installed and e.root == active for e in index.entries.values())
        assert not list(library.glob('.gu-hosted-*'))
        report = dict(id=entry['id'], bytes=entry['archive']['bytes'], sha256=entry['archive']['sha256'],
                      count=count, seconds=round(duration, 3), requests=requests, host="127.0.0.1")
        (folder/'report.json').write_text(json.dumps(report, indent=2))
    print("PASS clean requested online install", count, "items", round(duration, 3), "seconds")


def offline(folder):
    state = bpy.context.window_manager.material_browser
    assert not state.hosted_url and not state.hosted and material_remote_ui._busy is None
    data = json.loads((folder/'report.json').read_text())
    root = material_pack.current(data['id'], folder/'library')
    material_shelf.register_library(bpy.context, root)
    index = material_browser.catalog()
    assert len(index.entries) == data['count']
    assert len(index.search('Installed')) == data['count']
    assert bpy.ops.material.hosted_library(action='REFRESH') == {'CANCELLED'}
    data['offline_restart'] = True
    (folder/'report.json').write_text(json.dumps(data, indent=2)+'\n')
    print("PASS offline factory startup and local discovery without a server")


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[-2] == 'fixture':
        allow_only_loopback()
        (install if bpy.app.online_access else offline)(Path(sys.argv[-1]))
    else:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = '--' in sys.argv and len(sys.argv[sys.argv.index('--')+1:]) == 2
            if source:
                (folder/'source.txt').write_text(str(Path(sys.argv[-2]).resolve()))
            for online in (True, False):
                isolated(Path(__file__).resolve(), folder, online=online)
            if source:
                Path(sys.argv[-1]).write_text((folder/'report.json').read_text())
