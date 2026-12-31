# SPDX-License-Identifier: GPL-2.0-or-later
"""Original generated Gu pack, HTTP in-memory responses and a loopback-only fixture host."""
from contextlib import contextmanager
from email.message import Message
import hashlib
from io import BytesIO
import json
from unittest.mock import patch
import zipfile

import bpy
import numpy as np
from bl_operators import material_pack as packs, material_remote as remote, paint_export


def link(path, raw):
    return dict(path=path, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


def make(folder, version=1, size=256):
    root = folder/f'gen-{version}-{size}'
    mat = bpy.data.materials.new("Copper plate")
    shader = mat.node_tree.nodes['Principled BSDF']
    shader.inputs['Roughness'].default_value = .25*version
    shader.inputs['Metallic'].default_value = 1.
    shader.inputs['Base Color'].default_value = (.78, .305, .12, 1.)
    packs.write_asset(root, 'copper', 'base', mat, 'Studio/Metal', version=version)
    bpy.data.materials.remove(mat)
    uid = 'copper-'+str(size)
    packs.build_pack(root, uid=uid, version=version)
    payload = BytesIO()
    with zipfile.ZipFile(payload, 'w', compression=zipfile.ZIP_DEFLATED) as package:
        for path in root.rglob('*'):
            if path.is_file():
                package.write(path, path.relative_to(root))
    image = folder/(uid+'.png')
    if not image.exists():
        y, x = np.mgrid[-1:1:128j, -1:1:128j]
        z = np.sqrt(np.maximum(0, .8-x*x-y*y))
        rgb = (.21+.74*z-.35*x+.12*y)[..., None]*np.array([.92, .48, .25])
        rgb[z == 0] = .11
        paint_export.save_png(image, 'linear', rgb, np.ones((128, 128, 1)), bits=8)
    data = {image.name: image.read_bytes(), uid+'.zip': payload.getvalue()}
    entry = dict(id=uid, version=version, title="Hammered Copper", tags=['Copper', 'Metal'], resolution=size,
                 preview=link(image.name, data[image.name]), archive=link(uid+'.zip', payload.getvalue()),
                 manifest_sha256=packs.file_digest(root/'pack.json'))
    return entry, data


def catalog(version, *entries):
    raw = json.dumps(dict(schema=1, version=version, packs=list(entries))).encode()
    top = dict(name='Gu Fixture', contact=dict(name='Local'), api_versions={},
               gu_materials=dict(url='gu.json', hash='SHA256:'+hashlib.sha256(raw).hexdigest()))
    return {'gu.json': raw, '_asset-library-meta.json': json.dumps(top).encode()}


def content_type(path):
    return {'png': 'image/png', 'zip': 'application/zip', 'json': 'application/json'}[path.rsplit('.', 1)[-1]]


class Response(BytesIO):
    def __init__(self, path, raw):
        super().__init__(raw)
        self.status = 200
        self.headers = Message()
        self.headers['Content-Type'] = content_type(path)
        self.headers['Content-Length'] = str(len(raw))


class MockHost:
    def __init__(self, files):
        self.files = files
        self.requests = []
        self.failure = None

    def open(self, request, timeout):
        assert timeout == 8 and request.full_url.startswith('https://gu.invalid/')
        assert request.get_header('User-agent') == 'Gu-Material-Library/1'
        path = request.full_url.rsplit('/', 1)[-1]
        self.requests.append(path)
        if self.failure:
            raise self.failure
        return Response(path, self.files[path])


@contextmanager
def mock(folder, files):
    host = MockHost(files)
    # No socket, preference changes, network or material host access in offline tests.
    with patch.object(remote, 'build_opener', return_value=host), patch.object(remote, 'require_access'):
        client = remote.Hosted('https://gu.invalid', folder)
        with patch.object(client.stop, 'wait', return_value=False):
            yield host, client
    remote._retry.clear()
