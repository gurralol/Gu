# SPDX-License-Identifier: GPL-2.0-or-later
"""Native material generators. Dependencies bind to the destination and never own hand paint."""
from typing import NamedTuple

import numpy as np
from . import material_recipe as recipe, material_stack_v2 as v2, material_eval_masks


class Generator(NamedTuple):
    label: str
    maps: tuple
    sample: object
    optional: tuple = ()
    outputs: tuple = ('mask',)
    threshold: float = .5
    width: float = .15
    noise: float = 0.


def _edge(g):
    return g.field('CURVATURE')


GENERATORS = {'EDGE': Generator("Edge Band", ('CURVATURE',), _edge, threshold=.59, width=.075)}
PRESETS = {'offline-generator-001': 'EDGE'}
SMART = {}


def issues(stack, effect):
    spec = GENERATORS.get(effect.generator)
    if not spec:
        yield f"{effect.name}: unavailable generator {effect.generator}"
        return
    for role in spec.maps:
        item = stack.maps.get(role)
        if not item or not item.image or item.stale:
            yield f"{effect.name}: rebake {role.replace('_', ' ').title()}"


def bind(context, stack, required):
    required = tuple(dict.fromkeys(required))
    if not required:
        return
    if all(key in (*recipe.MAPS, 'NORMAL', 'POSITION', 'COVERAGE') for key in required):
        if recipe.bind_maps(context, stack, required):
            recipe.refresh(stack)
    else:
        from .material_bake import bake_roles
        bake_roles(context, required)


class Samples:
    def __init__(self, inputs, effect):
        self.inputs = inputs
        self.effect = effect
        self.obj = inputs.obj
        self.size = inputs.size
        self.tile = inputs.tile
        self.valid = None
        self.fields = {}
        # Map frequency to the object's longest physical dimension, retaining UV tiling.
        self.frequency = min(4096, max(self.obj.dimensions) / effect.size * effect.scale / 8.)

    def field(self, role, *, vector=False, fallback=None):
        if role not in self.fields:
            from .paint_maps import map_values
            key = role if self.tile == 1001 else f"{role}.{self.tile}"
            entry = self.inputs.stack.maps.get(key)
            if fallback is not None and (not entry or entry.stale or not entry.image):
                return fallback
            data = map_values(self.inputs.stack, key)
            if data.shape != (self.size, self.size, 4):
                raise ValueError(f"{role}: rebake at the texture set resolution")
            valid = data[:, :, 3]
            self.valid = valid if self.valid is None else np.minimum(self.valid, valid)
            self.fields[role] = data
        return self.fields[role][..., :3] if vector else self.fields[role][..., 0]

    def noise(self, factor=1., delta=0):
        return .5 + material_eval_masks._breakup(self.size, self.tile, self.frequency*factor,
                                                   (self.effect.seed + delta) % 16777216)

    def coordinates(self):
        y, x = np.ogrid[:self.size, :self.size]
        return tuple(((v.astype(np.float32) + .5)/self.size + off) * self.frequency for v, off in
                     ((x, (self.tile-1001) % 10), (y, (self.tile-1001) // 10)))


def evaluate(inputs, effect):
    reason = next(issues(inputs.stack, effect), None)
    if reason:
        raise ValueError(reason)
    fields = Samples(inputs, effect)
    value = GENERATORS[effect.generator].sample(fields)
    if value.shape != (inputs.size, inputs.size) or not np.isfinite(value).all():
        raise ValueError("Invalid generator output: " + effect.name)
    return material_eval_masks.mask(effect, value.astype(np.float32), inputs.tile, fields.valid)


def attach(layer, key, *, seed=7, size=.1, **values):
    spec = GENERATORS[key]
    options = dict(kind='GENERATOR', generator=key, size=size, seed=seed, threshold=spec.threshold,
                   width=spec.width, noise=spec.noise)
    options.update(values)
    return v2.add_effect(layer, spec.label, **options)


def roles(kind, preset):
    if kind == 'smart':
        return recipe.MAPS if preset == 'offline-smart-001' else tuple(dict.fromkeys(
            role for row in SMART[preset][1] for key in row[4] for role in GENERATORS[key].maps))
    return GENERATORS[PRESETS.get(preset, preset)].maps


def make(context, kind, preset, *, insert=True, resolution=1024):
    if kind == 'smart':
        if preset == 'offline-smart-001':
            return recipe.apply_steel(context, insert=insert, resolution=resolution)
        raise ValueError("Unsupported smart material")
    key = PRESETS.get(preset, preset)
    if key not in GENERATORS or kind not in {'mask', 'generator'}:
        raise ValueError("Choose a supported mask or generator")
    current = recipe.target(context).active_material
    if not current or not current.paint_stack.active:
        raise ValueError("Select the target layer for this mask")
    with recipe.destination(context, current.name, True, current.paint_stack.resolution) as mat:
        stack = mat.paint_stack
        bind(context, stack, GENERATORS[key].maps)
        attach(stack.active, key)
        recipe.sync_effects(stack.active)
    return mat
