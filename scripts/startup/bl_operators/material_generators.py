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
        if recipe.bind_maps(context, stack, required) and stack.layers:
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
        return make_smart(context, preset, insert, resolution)
    key = PRESETS.get(preset, preset)
    if key not in GENERATORS or kind not in {'mask', 'generator'}:
        raise ValueError("Choose a supported mask or generator")
    current = recipe.target(context).active_material
    if not current or not current.paint_stack.active:
        raise ValueError("Select the target layer for this mask")
    with recipe.destination(context, current.name, True, current.paint_stack.resolution) as mat:
        stack = mat.paint_stack
        bind(context, stack, GENERATORS[key].maps)
        if not stack.active.visible or all(getattr(stack.active, 'lock_'+role) for role in v2.ROLES):
            raise ValueError("Show the layer and unlock a channel before applying a mask")
        attach(stack.active, key)
        recipe.sync_effects(stack.active)
    return mat


def directional(normal, direction, transform=None):
    """Signed cosine using inverse-transpose normals. Non-uniform and mirrored scale matter."""
    axis = np.asarray(direction, np.float32)
    if np.linalg.norm(axis) <= 1e-8:
        raise ValueError("Choose a nonzero direction")
    axis = axis / np.linalg.norm(axis)
    if transform is not None:
        matrix = np.asarray(transform, np.float32)[:3, :3]
        try:
            normal = normal @ np.linalg.inv(matrix)
        except np.linalg.LinAlgError as error:
            raise ValueError("The object has a zero scale axis") from error
    length = np.maximum(1e-8, np.linalg.norm(normal, axis=-1))
    return np.clip(normal @ axis / length, -1, 1)


def slope(g):
    matrix = g.obj.matrix_world if g.effect.world else None
    normal = 2*g.field('NORMAL', vector=True) - 1
    return .5 + .5 * directional(normal, g.effect.direction, matrix)


def elevation(g):
    # The position map contains normalized bounding-box coordinates.
    p = g.field('POSITION', vector=True)
    axis = np.asarray(g.effect.direction, np.float32)
    if g.effect.world:
        axis = np.asarray(g.obj.matrix_world, np.float32)[:3, :3].T @ axis
    extent = np.asarray(g.obj.bound_box[6]) - np.asarray(g.obj.bound_box[0])
    axis = axis * np.abs(extent)
    length = np.abs(axis).sum()
    return .5 + (p - .5) @ (axis / max(1e-8, length))


def selection(g):
    return (g.field('MATERIAL_ID') == g.effect.selection).astype(np.float32)


def recess(g):
    return np.sqrt(np.clip(g.field('CAVITY'), 0, 1))


def streaks(g):
    # Project onto planes along gravity. The same 3D position has the same stripe across UV cuts.
    axis = np.array(g.effect.direction, dtype=np.float32)
    if g.effect.world:
        axis = np.asarray(g.obj.matrix_world.inverted_safe(), np.float32)[:3, :3] @ axis
    axis /= max(np.linalg.norm(axis), 1e-8)
    base = np.eye(3, dtype=np.float32)[np.argmin(np.abs(axis))]
    side = np.cross(axis, base)
    cross = np.cross(axis, side)
    p = g.field('POSITION', vector=True)
    x = p @ (side + cross*.37)
    y = p @ axis
    phase = x * g.frequency * np.pi * 2 + g.effect.seed
    return (.5 + .19*np.sin(phase + np.sin(y*4)) + .2*np.sin(phase * 2.37)
            + .09*np.cos(phase * 4.14 + 3*y)).astype(np.float32)


GENERATORS.update({
    'RECESS': Generator("Recess Depth", ('CAVITY',), recess, threshold=.16),
    'SLOPE': Generator("Slope", ('NORMAL',), slope, threshold=.78, width=.42),
    'ELEVATION': Generator("Elevation", ('POSITION',), elevation, width=.8),
    'EDGE_BREAK': Generator("Curvature Breakup", ('CURVATURE',),
                            lambda g: _edge(g) + .32*(g.noise()-.5), threshold=.57, width=.09),
    'STREAKS': Generator("Directional Streaks", ('POSITION',), streaks, threshold=.7, width=.3),
    'MATERIAL_ID': Generator("Material ID", ('MATERIAL_ID',), selection, width=0.),
    'THICKNESS': Generator("Thickness", ('THICKNESS',), lambda g: g.field('THICKNESS')),
    'DIRECTIONAL': Generator("Directional Falloff", ('NORMAL',),
                             lambda g: np.maximum(2*slope(g)-1, 0), width=1.),
})
PRESETS.update({f"offline-generator-{i:03d}": key for i, key in enumerate(
    ('EDGE', 'RECESS', 'SLOPE', 'ELEVATION', 'EDGE_BREAK', 'STREAKS'), 1)})


def scratches(g):
    x, y = g.coordinates()
    offset = g.effect.seed * .312
    line = np.abs(np.sin((y + .24*x)*np.pi + offset))
    stops = np.sin(x*.76 + offset) * np.sin(y*4.32)
    return np.clip(1 - line * 7, 0, 1) * np.clip(stops * 2.4, 0, 1)


def chips(g):
    return .34 + (_edge(g) - .5) * 1.25 + (g.noise()-.5)*.8 + (g.noise(4, 13)-.5)*.34


def oxidation(g):
    return g.noise(.43) * .75 + recess(g)*.42 + g.noise(2.5, 37)*.25


def exposure(g):
    return np.maximum(chips(g), scratches(g))


GENERATORS.update({
    'WEAR': Generator("Convex Wear", ('CURVATURE',), _edge, threshold=.56, width=.05, noise=.16),
    'DIRT': Generator("Cavity Dirt", ('CAVITY',), recess, threshold=.14, width=.28, noise=.18),
    'CHIPS': Generator("Paint Chips", ('CURVATURE',), chips, threshold=.59, width=.035),
    'SCRATCH': Generator("Scratches", (), scratches, threshold=.28, width=.3),
    'EXPOSE': Generator("Metal Exposure", ('CURVATURE',), exposure, threshold=.61, width=.12),
    'OXIDE': Generator("Patchy Oxidation", ('CAVITY',), oxidation, threshold=.56, width=.17),
})
PRESETS.update({'offline-mask-001': 'WEAR', 'offline-mask-002': 'DIRT', 'offline-mask-004': 'OXIDE'})

# Each finish lists editable layers in build order. The channel constants are linear.
SMART['offline-smart-002'] = ("Tarnished Brass", (
    ("Burnished brass", (.76, .46, .125), .29, 1., (), 0.),
    ("Verdigris", (.047, .21, .155), .88, .04, ('OXIDE',), .043),
    ("Dark deposits", (.042, .018, .008), .73, .1, ('DIRT',), .025),
    ("Polished edges", (.93, .69, .25), .2, 1., ('EXPOSE',), -.03),
))


def make_smart(context, preset, insert, resolution):
    if preset not in SMART:
        raise ValueError("Unavailable material recipe")
    name, rows = SMART[preset]
    with recipe.destination(context, name, insert, resolution) as mat:
        stack = mat.paint_stack
        bind(context, stack, roles('smart', preset))
        group = recipe.new_group(stack, name)
        group.recipe = preset
        for index, (label, color, roughness, metallic, keys, height) in enumerate(rows):
            layer = recipe.insert_layer(mat, label, group=group.name)
            layer.color = color
            layer.roughness, layer.metallic, layer.height = roughness, metallic, height
            for key in keys:
                attach(layer, key, seed=7+index*17, size=max(.00001, max(context.object.dimensions)/25))
            if keys:
                recipe.sync_effects(layer)
        mat.diffuse_color = (*rows[0][1], 1)
    return mat


def accumulation(g, kind):
    """Gravity, local occlusion and independent coarse and fine breakup."""
    up = slope(g)
    occlusion = 1 - g.field('AO', fallback=1.)
    fine = g.noise(1.7)
    if kind == 'DUST':
        return up*.73 + occlusion*.23 + fine*.27
    if kind == 'SNOW':
        return up + (fine-.5)*.24 + occlusion*.08
    if kind == 'RUNOFF':
        wall = 1 - np.abs(2*up-1)
        return streaks(g)*(.42 + wall*.58) + occlusion*.18
    broad = g.noise(.38, 51)
    low = 1-elevation(g)
    if kind == 'MUD':
        return low*.76 + .32*(broad-.5) + .21*fine + .16*occlusion
    return .23*low + .22*up + .34*broad + .18*fine + .23*occlusion


for key, label, cutoff, width in (
        ('DUST', "Upward Dust", .73, .38), ('SNOW', "Fresh Snow", .83, .09),
        ('RUNOFF', "Runoff", .62, .2), ('MUD', "Splashed Mud", .69, .14),
        ('MOSS', "Moss", .5, .15)):
    required = ('NORMAL',) if key in {'DUST', 'SNOW'} else ('NORMAL', 'POSITION')
    GENERATORS[key] = Generator(label, required, lambda g, k=key: accumulation(g, k),
                                optional=('AO',), threshold=cutoff, width=width)

PRESETS['offline-mask-003'] = 'DUST'
SMART['offline-smart-004'] = ("Dusty Stone", (
    ("Limestone", (.38, .32, .24), .76, 0., (), 0.),
    ("Mineral veins", (.19, .145, .092), .61, 0., ('STREAKS',), -.014),
    ("Deposits", (.14, .096, .049), .87, 0., ('DIRT',), .01),
    ("Chalk dust", (.69, .59, .43), .94, 0., ('DUST',), .027),
))
