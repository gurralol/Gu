# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify interrupted transfers, stale revisions, unsupported content and disk limits offline."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from bl_operators import material_remote as remote, material_pack as packs

sys.path.insert(0, str(Path(__file__).parent))
from remote_fixture import Response, catalog, make, mock
from remote_metadata import rejects


def test(folder):
    entry, data = make(folder)
    data.update(catalog(1, entry))
    target = folder/'destination'
    with mock(folder, data) as (host, client):
        name = entry['archive']['path']
        part = client.folder/(entry['archive']['sha256']+'.part')
        raw = data[name]
        cut = len(raw)//3
        first = host.open

        def interrupted(request, timeout):
            response = first(request, timeout)
            if request.full_url.endswith('.zip'):
                response.headers['ETag'] = '"abc"'
                response.truncate(cut)
            return response

        host.open = interrupted
        try:
            client.stage(entry, target)
            raise AssertionError("Partial install")
        except OSError:
            assert part.stat().st_size == cut and not list(target.iterdir())

        def resume(request, timeout):
            if request.full_url.endswith('.zip'):
                assert request.get_header("Range") == f"bytes={cut}-"
                assert request.get_header("If-range") == '"abc"'
                response = Response(name, raw[cut:])
                response.status = 206
                response.headers['ETag'] = '"abc"'
                response.headers['Content-Range'] = f'bytes {cut}-{len(raw)-1}/{len(raw)}'
                return response
            return first(request, timeout)

        host.open = resume
        with client.stage(entry, target) as path:
            assert packs.validate_pack(path)['id'] == 'copper-256'
        assert not part.exists() and not list(target.iterdir())
        host.open = first
        with patch.object(remote.shutil, 'disk_usage', return_value=SimpleNamespace(free=0)):
            try:
                client.stage(entry, target)
                raise AssertionError("Accepted full disk")
            except OSError as error:
                assert "space" in str(error)
        with patch.object(remote.shutil, 'disk_usage', side_effect=[
                SimpleNamespace(free=2**32), SimpleNamespace(free=1)]):
            try:
                client.stage(entry, target)
                raise AssertionError("Skipped staging space check")
            except OSError as error:
                assert "stage" in str(error)
        assert not list(target.iterdir()) and not part.exists()
        data[name] = bytes(len(raw))
        rejects(client.stage, entry, target)
        assert not list(target.iterdir()) and not part.exists()
        data[name] = raw
        bad = dict(entry, manifest_sha256='0'*64)
        data.update(catalog(2, bad))
        rejects(client.stage, bad, target)
        data.update(catalog(3, entry))

        def changed(request, timeout):
            if request.full_url.endswith('.zip'):
                data.update(catalog(4, dict(entry, version=2)))
            return first(request, timeout)

        host.open = changed
        rejects(client.stage, entry, target)
        assert not list(target.iterdir())
        for archive in ('a.py', 'a.blend', 'a.tar', 'a.zip?x', '../a.zip'):
            raw_index = catalog(4, dict(entry, archive=dict(entry['archive'], path=archive)))['gu.json']
            rejects(remote.listing, raw_index)

        def mismatched(request, timeout):
            response = first(request, timeout)
            response.headers.replace_header('Content-Type', 'text/html')
            return response

        host.open = mismatched
        rejects(client.refresh)
        client.stop.set()
        try:
            client.refresh()
            raise AssertionError("Ignored cancellation")
        except InterruptedError:
            pass
    print("PASS strong-ETag resume, length, free space, content type, pack digest, stale version and cancel")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
