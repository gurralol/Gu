# SPDX-License-Identifier: GPL-2.0-or-later
"""Disposable material caches. Account for retained payloads separately from scratch buffers."""
from collections import OrderedDict
import os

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
        while self.used + additional > self.limit:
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
