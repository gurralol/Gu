# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline transport fixture for requested search, resolution, archive and preview."""
from pathlib import Path
import sys
import tempfile
from urllib.error import HTTPError

from bl_operators import material_remote as remote

sys.path.insert(0, str(Path(__file__).parent))
from remote_fixture import catalog, make, mock
from remote_metadata import rejects


def test(folder):
    entry, data = make(folder)
    other, second = make(folder, size=512)
    data.update(second)
    data.update(catalog(1, entry, other))
    with mock(folder, data) as (host, client):
        result = client.refresh()
        requested = ['_asset-library-meta.json', 'gu.json']
        assert host.requests == requested and remote.cached(client.folder) == result
        match, = remote.search(result, 'HAMMER metal', resolution=512)
        assert not list(remote.search(result, 'linen'))
        assert host.requests == requested and match == other
        thumb = client.preview(match)
        assert thumb.is_file() and client.preview(match) == thumb
        target = folder/'requested.zip'
        client.transfer(match, target)
        assert target.read_bytes() == second['copper-512.zip']
        assert host.requests == requested+['copper-512.png', 'copper-512.zip']
        assert any(call.args[0] > 0 for call in client.stop.wait.call_args_list)
        data['gu.json'] += b' '
        rejects(client.refresh)
        assert remote.cached(client.folder) == result
        data.update(catalog(1, entry))
        rejects(client.refresh)
        host.failure = HTTPError('', 429, '', {'Retry-After': '8'}, None)
        rejects(client.refresh)
        requests = len(host.requests)
        rejects(client.refresh)
        assert len(host.requests) == requests and remote.cached(client.folder) == result
        assert remote.retry_delay("bad") == 60
        print("PASS requested resolution, preview cache, bounded transfer, stale index and Retry-After")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
