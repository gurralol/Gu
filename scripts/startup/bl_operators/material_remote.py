# SPDX-License-Identifier: GPL-2.0-or-later
"""Hosted material packs. No access on registration, file load, redraw or search."""
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import struct
import tempfile
import threading
import time
import zipfile
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request
from urllib.parse import urlsplit, urlunsplit

from . import material_pack as packs


def require_access():
    import bpy
    if not bpy.app.online_access:
        raise ValueError("Offline. Enable Allow Online Access in Preferences to contact the host")


def endpoint(address):
    """Accept only a user-provided origin and library folder, never credentials."""
    if not address or not address.isascii() or not address.isprintable():
        raise ValueError("Enter an HTTPS library URL")
    parts = urlsplit(address)
    if not parts.hostname or parts.query or parts.fragment or parts.username is not None or (
            not re.fullmatch(r'[A-Za-z0-9._-]+(?::[0-9]+)?', parts.netloc) or parts.port == 0):
        raise ValueError("Enter a host and folder without tokens, credentials or query parameters")
    if parts.scheme != 'https' and (parts.scheme != 'http' or parts.hostname != '127.0.0.1'):
        raise ValueError("Use HTTPS for online libraries")
    folder = parts.path.removesuffix('/_asset-library-meta.json').strip('/')
    if folder:
        relative(folder)
    return urlunsplit((parts.scheme, parts.netloc.lower(), '/'+folder if folder else '', '', ''))


def relative(path):
    if not isinstance(path, str) or not path or len(path) > 1024 or any(
            not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9._-]*', part) for part in path.split('/')):
        raise ValueError("Expected a relative hosted file path")
    return path


def cache_folder(parent, address):
    folder = Path(parent) / 'hosted' / hashlib.sha256(endpoint(address).encode()).hexdigest()
    if any(p.is_symlink() or p.is_junction() for p in (folder, folder.parent)):
        raise ValueError("Choose a local material cache directory")
    return folder


def decode(raw):
    if len(raw) > packs.MAX_METADATA:
        raise ValueError("Material listing is too large")
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=packs._object)
    except RecursionError as exc:
        raise ValueError("Invalid nested metadata") from exc


def companion(raw):
    """Read the sidecar link from Blender's top-level asset library metadata."""
    data = decode(raw)
    if not isinstance(data, dict) or not isinstance(data.get('api_versions'), dict) or not (
            packs._text(data.get('name')) and isinstance(data.get('contact'), dict) and
            packs._text(data['contact'].get('name'))):
        raise ValueError("Expected Blender asset library metadata")
    if 'gu_materials' not in data:
        raise ValueError("This host has no Gu packs. Use the Asset Browser for standard Blender assets")
    link = data['gu_materials']
    packs._keys(link, "url hash")
    path = relative(link['url'])
    checksum = link['hash']
    if not path.endswith('.json') or not isinstance(checksum, str) or not checksum.startswith('SHA256:') or not (
            packs._digest(checksum[7:])):
        raise ValueError("Invalid material listing link")
    return path, checksum[7:]


def listing(raw):
    data = decode(raw)
    packs._keys(data, 'schema version packs')
    packs._check(type(data['schema']) is int and data['schema'] == 1 and packs._positive(data['version']),
                 "Unknown hosted index version")
    records = data['packs']
    packs._check(isinstance(records, list) and len(records) <= packs.MAX_ITEMS, "Invalid hosted pack count")
    ids = set()
    for item in records:
        packs._keys(item, "id title version tags resolution preview archive manifest_sha256")
        uid = packs._identifier(item['id'])
        packs._check(uid not in ids and packs._text(item['title']) and packs._strings(item['tags']) and
                     packs._positive(item['version']) and packs._positive(item['resolution']) and
                     item['resolution'] <= 16384 and packs._digest(item['manifest_sha256']),
                     f"{uid}: invalid hosted record")
        ids.add(uid)
        for key, suffix, limit in [('preview', '.png', packs.MAX_METADATA), ('archive', '.zip', packs.MAX_BYTES)]:
            link = item[key]
            packs._keys(link, "path sha256 bytes")
            packs._check(relative(link['path']).endswith(suffix) and packs._digest(link['sha256']) and
                         packs._positive(link['bytes']) and link['bytes'] <= limit, f"Invalid {key} for {uid}")
    return data


def search(index, query='', resolution=0):
    """No web requests while typing or changing resolution."""
    words = query.casefold().split()
    for item in index.get('packs', ()):
        if resolution and item['resolution'] != resolution:
            continue
        text = ' '.join((item['title'], *item['tags'], item['id'])).casefold()
        if all(word in text for word in words):
            yield item


def cached(folder):
    path = folder / 'index.json'
    if path.is_file() and not path.is_symlink() and path.stat().st_size <= packs.MAX_METADATA:
        return listing(path.read_bytes())
    return {}


def store(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp)/path.name
        staged.write_bytes(data)
        staged.replace(path)


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def retry_delay(header):
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = int(parsedate_to_datetime(header).timestamp()-time.time()) + 1
        except (ValueError, TypeError, OverflowError):
            seconds = 60
    return max(1, min(2**31, seconds))


_retry = {}
_recent = {}
_gate = threading.Lock()
_MIME = {'json': {'application/json'}, 'png': {'image/png'},
         'zip': {'application/zip', 'application/octet-stream', 'application/x-zip-compressed'}}


class Hosted:
    """One user-initiated task. Construct on the main thread with effective Blender permission."""

    def __init__(self, address, parent):
        require_access()
        self.address = endpoint(address)
        self.origin = urlsplit(self.address).netloc
        self.folder = cache_folder(parent, address)
        self.stop = threading.Event()
        self.progress = 0

    def check(self):
        if threading.current_thread() is threading.main_thread():
            require_access()
        if self.stop.is_set():
            raise InterruptedError("Cancelled")

    @contextmanager
    def request(self, path, headers=None):
        self.check()
        with _gate:
            delay = _retry.get(self.origin, 0) - time.monotonic()
            if delay > 0:
                raise ValueError(f"Host requested a pause. Retry after {int(delay)+1} seconds")
            self.stop.wait(max(0, _recent.get(self.origin, 0)+.25-time.monotonic()))
            self.check()
            _recent[self.origin] = time.monotonic()
        request = Request(self.address+'/'+relative(path), headers={
            'User-Agent': "Gu-Material-Library/1", 'Accept-Encoding': 'identity', **(headers or {})})
        opener = build_opener(DirectOnly(), *([ProxyHandler({})] if self.origin.startswith('127.0.0.1') else []))
        try:
            response = opener.open(request, timeout=8)
        except HTTPError as error:
            with error:
                if error.code in {429, 503}:
                    delay = retry_delay(error.headers.get('Retry-After', '60'))
                    _retry[self.origin] = time.monotonic()+delay
                    raise ValueError(f"Host busy. Retry after {delay} seconds") from None
                raise ValueError(f"Library server returned HTTP {error.code}") from None
        except (URLError, TimeoutError, ConnectionError):
            raise ValueError("Host unavailable. Use cached results or a local pack") from None
        with response:
            if response.headers.get_content_type() not in _MIME[path.rsplit('.', 1)[-1]] or (
                    response.headers.get('Content-Encoding', 'identity').lower() != 'identity'):
                raise ValueError("Unexpected content type from library")
            yield response

    def read(self, path, limit, checksum=None):
        with self.request(path) as response:
            if response.status != 200 or int(response.headers.get('Content-Length', 0)) > limit:
                raise ValueError("Unexpected hosted response size or status")
            deadline = time.monotonic()+30
            data = bytearray()
            while chunk := response.read1(min(65536, limit+1-len(data))):
                self.check()
                data.extend(chunk)
                if len(data) > limit or time.monotonic() > deadline:
                    raise ValueError("Hosted response too large or too slow")
            if len(data) != int(response.headers.get('Content-Length', len(data))):
                raise ValueError("Incomplete hosted response")
            if checksum and hashlib.sha256(data).hexdigest() != checksum:
                raise ValueError("Hosted file checksum mismatch")
            return bytes(data)

    def refresh(self):
        path, digest = companion(self.read('_asset-library-meta.json', packs.MAX_METADATA))
        raw = self.read(path, packs.MAX_METADATA, digest)
        data = listing(raw)
        index = self.folder/'index.json'
        try:
            old = cached(self.folder)
        except ValueError:
            old = {}
        if old and (data['version'] < old['version'] or data['version'] == old['version'] and data != old):
            raise ValueError("Hosted index changed without a newer revision")
        self.check()
        store(index, raw)
        return data

    def preview(self, record):
        link = record['preview']
        path = self.folder/(link['sha256']+'.png')
        if not path.is_symlink() and path.is_file() and path.stat().st_size == link['bytes'] and (
                packs.file_digest(path) == link['sha256']):
            return path
        raw = self.read(link['path'], link['bytes'], link['sha256'])
        if len(raw) != link['bytes'] or len(raw) < 33 or not raw.startswith(
                b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR') or not all(0 < n <= 1024 for n in struct.unpack('>II', raw[16:24])):
            raise ValueError("Expected a PNG thumbnail up to 1024 pixels")
        store(path, raw)
        return path

    def transfer(self, record, target):
        """Resume only when a strong ETag binds the missing suffix to the existing prefix."""
        link = record['archive']
        total = link['bytes']
        validator = target.with_suffix('.etag')
        headers = {}
        self.progress = 0
        if target.is_symlink() or validator.is_symlink():
            raise ValueError("Unsafe partial download path")
        if target.exists():
            info = target.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Invalid partial download")
            if info.st_size == total and packs.file_digest(target) == link['sha256']:
                self.progress = total
                return
            if (0 < info.st_size < total and validator.is_file() and validator.stat().st_size <= 256):
                etag = validator.read_text(encoding='ascii')
                if re.fullmatch(r'"[!#-~]+"', etag):
                    self.progress = info.st_size
                    headers = {'If-Range': etag, 'Range': f'bytes={self.progress}-'}
        with self.request(link['path'], headers) as response:
            etag = response.headers.get('ETag', '')
            if response.status == 206:
                expected = f"bytes {self.progress}-{total-1}/{total}"
                if not headers or headers['If-Range'] != etag or response.headers.get('Content-Range') != expected:
                    target.unlink(missing_ok=True)
                    raise ValueError("Remote file changed during resume")
            elif response.status == 200:
                self.progress = 0
                target.unlink(missing_ok=True)
                validator.unlink(missing_ok=True)
                if re.fullmatch(r'"[!#-~]{1,250}"', etag):
                    store(validator, etag.encode('ascii'))
            else:
                raise ValueError("Unexpected hosted response status")
            if int(response.headers.get('Content-Length', -1)) != total-self.progress:
                raise ValueError("Hosted pack length changed")
            deadline = time.monotonic()+1800
            with target.open('ab' if self.progress else 'xb') as file:
                while data := response.read1(256*1024):
                    self.check()
                    self.progress += len(data)
                    if self.progress > total or time.monotonic() > deadline:
                        raise ValueError("Unexpected pack transfer size or duration")
                    file.write(data)
        if self.progress != total:
            raise OSError("Transfer interrupted. Request the same version to resume")
        if packs.file_digest(target) != link['sha256']:
            target.unlink()
            raise ValueError("Pack checksum failed. Refresh the hosted listing")

    def confirm(self, record):
        current = next((r for r in self.refresh()['packs'] if r['id'] == record['id']), None)
        if current != record:
            raise ValueError("This pack changed or was retired. Check the refreshed listing")

    def stage(self, record, destination):
        """Only a checked working copy can be passed to the existing offline install path."""
        from .material_browser_io import unzip
        self.confirm(record)
        archive = record['archive']
        path = self.folder / (archive['sha256']+'.part')
        destination.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            raise ValueError("Unsafe partial download path")
        available = shutil.disk_usage(self.folder).free
        if available < archive['bytes']:
            raise OSError("Free more space for the download")
        self.transfer(record, path)
        work = tempfile.TemporaryDirectory(prefix='.gu-hosted-', dir=destination)
        try:
            with zipfile.ZipFile(path) as package:
                files = package.infolist()
                size = sum(f.file_size for f in files)
                if size > packs.MAX_BYTES or len(files) > packs.MAX_FILES + packs.MAX_ITEMS + 1:
                    raise ValueError("Pack exceeds installation limits")
                if shutil.disk_usage(destination).free < 2*size:
                    raise OSError("Free more space to stage and install this pack")
            self.check()
            root = Path(work.name)
            unzip(path, root)
            if packs.file_digest(root/'pack.json') != record['manifest_sha256']:
                raise ValueError("Unexpected pack manifest")
            report = packs.validate_pack(root)
            if report['id'] != record['id'] or report['version'] != record['version']:
                raise ValueError("Pack ID or version differs from the listing")
            self.confirm(record)
            self.check()
            return work
        except BaseException:
            work.cleanup()
            raise
        finally:
            path.unlink(missing_ok=True)
            path.with_suffix('.etag').unlink(missing_ok=True)
