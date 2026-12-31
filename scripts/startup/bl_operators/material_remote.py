# SPDX-License-Identifier: GPL-2.0-or-later
"""Hosted material packs. No access on registration, file load, redraw or search."""
import hashlib
import json
from pathlib import Path
import re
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
    folder = parts.path.removesuffix('_asset-library-meta.json').strip('/')
    if folder:
        relative(folder)
    return urlunsplit((parts.scheme, parts.netloc.lower(), '/'+folder if folder else '', '', ''))


def relative(path):
    if not isinstance(path, str) or not path or len(path) > 1024 or any(
            not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9._-]*', part) for part in path.split('/')):
        raise ValueError("Expected a relative hosted file path")
    return path


def cache_folder(parent, address):
    return Path(parent) / 'hosted' / hashlib.sha256(endpoint(address).encode()).hexdigest()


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
