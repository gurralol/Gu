# SPDX-License-Identifier: GPL-2.0-or-later
"""The optional companion link must not break the native Blender remote catalog."""
import json
from _bpy_internal.assets.remote_library import blender_asset_library_openapi as api, json_parsing
from bl_operators import material_remote as remote


def rejects(function, *args):
    try:
        function(*args)
        raise AssertionError(args)
    except ValueError:
        pass


def test():
    link = dict(url='_v1/asset-index.json', hash='SHA256:'+'5'*64)
    top = dict(name='Original', contact=dict(name='Studio'), api_versions=dict(v1=link))
    rejects(remote.companion, json.dumps(top).encode())
    top['gu_materials'] = dict(url='gu/index.json', hash='SHA256:'+'a'*64)
    raw = json.dumps(top).encode()
    native = json_parsing.ValidatingParser().parse_and_validate(api.AssetLibraryMeta, raw)
    assert native.api_versions['v1'].url == link['url']
    assert remote.companion(raw) == ('gu/index.json', 'a'*64)
    rejects(remote.companion, raw.replace(b'gu/index.json', b'../other.json'))
    rejects(remote.companion, raw.replace(b'gu/index.json', b'https://elsewhere.invalid/index.json'))
    for addr in ('file:///tmp', 'http://example.org', 'https://a:b@host', 'https://host/path?token=bad',
                 'https://host:99999', 'https://host/../', 'https://host/path#bad'):
        rejects(remote.endpoint, addr)
    a = 'https://Host/path/_asset-library-meta.json'
    assert remote.endpoint(a) == 'https://host/path'
    assert remote.cache_folder('.', a) == remote.cache_folder('.', 'https://host/path/')
    rejects(remote.require_access)
    print("PASS native top metadata, isolated host caching, offline access and URL checks")


if __name__ == '__main__':
    test()
