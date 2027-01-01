# SPDX-License-Identifier: GPL-2.0-or-later
"""Disposable material caches. Account for retained payloads separately from scratch buffers."""
from collections import OrderedDict
from hashlib import blake2b
import os
from pathlib import Path
import struct
import tempfile

MIB = 1024**2
VERSION = 1


def color_config():
    import bpy
    scene = bpy.context.scene
    view = scene.view_settings
    return (os.environ.get("OCIO"), scene.display_settings.display_device,
            view.view_transform, view.look, view.exposure, view.gamma)


class Budget:
    """A least-recently-used store with a hard limit on retained payload bytes."""

    def __init__(self, limit=0, evict=None):
        self.items = OrderedDict()
        self.limit = limit
        self.evict = evict
        self.used = self.peak = 0
        self.hits = self.misses = self.evictions = 0

    def get(self, key, *, stamp=None):
        if key in self.items:
            value = self.items[key][1]
            if stamp is None or value[0] == stamp:
                self.hits += 1
                self.items.move_to_end(key)
                return value
        self.misses += 1
        return None

    def discard(self, key):
        if key in self.items:
            size, _ = self.items.pop(key)
            self.used -= size

    def put(self, key, value, size):
        if size < 0:
            raise ValueError("Invalid cache size")
        self.discard(key)
        if not self.limit or size > self.limit:
            return False
        self._trim(size)
        self.items[key] = size, value
        self.used += size
        self.peak = max(self.peak, self.used)
        return True

    def _trim(self, additional=0):
        while self.items and self.used + additional > self.limit:
            key, (size, value) = self.items.popitem(last=False)
            self.used -= size
            self.evictions += 1
            if self.evict:
                self.evict(key, value)

    def resize(self, limit):
        if limit < 0:
            raise ValueError("Invalid cache budget")
        self.limit = limit
        self._trim()

    def clear(self):
        self.items.clear()
        self.used = 0


_HEADER = struct.Struct("<8sI24sIII16s")


class Spill(Budget):
    """Private, session-local float tiles. No saved data or user-selected file is a cache entry."""

    def __init__(self, directory=None):
        super().__init__(evict=self._remove)
        self.directory = directory
        self._temp = None
        self.failures = 0

    def _remove(self, address, record):
        try:
            record[1].unlink(missing_ok=True)
        except OSError:
            # A disconnected device may prevent cleanup. Stop adding files there.
            self.failures += 1
            self.limit = 0

    def discard(self, address):
        if address in self.items:
            self._remove(address, self.items[address][1])
        super().discard(address)

    def clear(self):
        super().clear()
        if self._temp:
            try:
                self._temp.cleanup()
            except OSError:
                self.failures += 1
            self._temp = None

    def store(self, address, entry):
        key, values, alpha = entry
        count = _HEADER.size + values.nbytes + alpha.nbytes
        if count > self.limit:
            return False
        self.discard(address)
        self._trim(count)
        if not self.limit:
            return False
        temp = None
        try:
            import numpy as np
            if not self._temp or not Path(self._temp.name).is_dir():
                self.clear()
                self._temp = tempfile.TemporaryDirectory(prefix="material-tiles-", dir=self.directory)
            data = np.ascontiguousarray(np.concatenate((values, alpha), axis=2), dtype='<f4')
            header = _HEADER.pack(b'GU-TILES', VERSION, key, *values.shape, blake2b(data, digest_size=16).digest())
            with tempfile.NamedTemporaryFile(dir=self._temp.name, delete=False) as file:
                temp = Path(file.name)
                file.write(header)
                file.write(data)
            path = temp.with_suffix('.tile')
            temp.replace(path)
            return self.put(address, (key, path), count)
        except (OSError, MemoryError):
            self.failures += 1
            if temp is not None:
                self._remove(address, (key, temp))
            return False

    def restore(self, address, key, shape):
        if not self.limit:
            return None
        record = self.get(address, stamp=key)
        if record is None:
            return None
        import numpy as np
        path = record[1]
        try:
            with path.open('rb') as file:
                magic, version, stamp, h, w, n, digest = _HEADER.unpack(file.read(_HEADER.size))
                if (magic, version, stamp, (h, w, n)) != (b'GU-TILES', VERSION, key, shape):
                    raise ValueError("Material cache version or dimensions changed")
                length = h*w*(n+1)*4
                data = file.read(length+1)
                if len(data) != length or blake2b(data, digest_size=16).digest() != digest:
                    raise ValueError("Damaged material cache tile")
                image = np.frombuffer(data, dtype='<f4').reshape(h, w, n+1)
                return key, image[..., :n].copy(), image[..., n:].copy()
        except (OSError, ValueError, struct.error, MemoryError):
            self.failures += 1
            self.discard(address)
            return None
