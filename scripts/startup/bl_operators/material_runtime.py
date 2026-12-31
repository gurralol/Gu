# SPDX-License-Identifier: GPL-2.0-or-later
"""Cooperative main-thread material work. Queue identities, never live RNA objects."""
from dataclasses import dataclass, replace
from time import perf_counter

BRUSH, VISIBLE, BACKGROUND = range(3)
REFINE_DELAY = .18


@dataclass(frozen=True)
class Job:
    material: int
    owner: int
    stack: str
    layer: str
    priority: int
    generation: int
    due: float
    mip: int

    @property
    def key(self):
        return self.material, self.layer


class Scheduler:
    """Coalesce slider updates, schedule visible work first, then refine after idle."""

    def __init__(self):
        self.pending = {}
        self.generation = 0

    def submit(self, material, owner, stack, layer, *, brush=False, mip=0, now=None):
        self.generation += 1
        priority = BRUSH if brush else VISIBLE
        job = Job(material, owner, stack, layer, priority, self.generation,
                  perf_counter() if now is None else now, mip)
        self.pending[job.key] = job
        return job

    def cancel(self, job):
        if self.current(job):
            del self.pending[job.key]

    def current(self, job):
        return self.pending.get(job.key) == job

    def reset(self):
        self.pending.clear()

    def next(self, active, *, now=None, force=False):
        now = perf_counter() if now is None else now

        def rank(job):
            return job.priority if job.owner == active else BACKGROUND, job.generation

        ready = (job for job in self.pending.values() if force or job.due <= now)
        return min(ready, key=rank, default=None)

    def complete(self, job, *, preview, now=None):
        if not self.current(job):
            return
        if preview:
            now = perf_counter() if now is None else now
            self.pending[job.key] = replace(job, mip=0, due=now+REFINE_DELAY)
        else:
            self.cancel(job)


def preview_mip(stack, layer):
    """Use a reduced map only when every ordered source supports that sampling scale."""
    if stack.resolution <= 512 or not layer.effects:
        return 0
    for effect in layer.effects:
        if (getattr(effect, 'kind', 'SOURCE') != 'SOURCE' or not effect.map_role or
                effect.frozen or effect.anchor_uid or effect.edge_width or effect.get('mix') is not None):
            return 0
    return (stack.resolution - 1).bit_length() - 9


def resolve(job):
    import bpy
    mat = next((m for m in bpy.data.materials if m.session_uid == job.material), None)
    if not mat or not mat.is_editable:
        return None
    stack = mat.paint_stack
    obj = stack.source_object
    if stack.version != 2 or stack.uid != job.stack or not obj or obj.session_uid != job.owner:
        return None
    return next((layer for layer in stack.layers if layer.uid == job.layer), None)
