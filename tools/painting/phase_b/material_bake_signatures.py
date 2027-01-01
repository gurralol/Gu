# SPDX-License-Identifier: GPL-2.0-or-later
"""Per-role fingerprints for explicit bake jobs and independently bound generator inputs."""
from hashlib import blake2b

import numpy as np

from . import paint_maps


def _tag(digest, *values):
    digest.update(repr(values).encode('utf-8'))


def _geometry(context, source, digest, roles, options, *, target=None, contribute=True):
    from .material_bake import evaluated
    from .material_bake_surface import Surface, sculpt_values
    _tag(digest, source.label, source.obj.name_full)
    digest.update(np.asarray(source.matrix, np.float32).tobytes())
    with evaluated(context, source.obj, target.uv if target else None) as mesh:
        digest.update(paint_maps.fingerprint(mesh, target.slots if target else (), 0, include_uv=bool(target)).encode())
        if not contribute:
            return
        surface = None
        for role, extra in roles.items():
            if role == 'OBJECT_ID':
                _tag(extra, source.obj.pass_index)
            elif role == 'MATERIAL_ID':
                _tag(extra, [s.material.pass_index if s.material else 0 for s in source.obj.material_slots])
            elif role == 'ATTRIBUTE' or role.startswith('SCULPT_'):
                surface = surface or Surface(source, mesh)
                try:
                    if role == 'ATTRIBUTE':
                        domain, values, discrete = surface.attribute(options.attribute)
                    else:
                        domain, values, discrete = sculpt_values(surface, role, options)
                except ValueError:
                    _tag(extra, 'missing')
                else:
                    _tag(extra, domain, discrete)
                    extra.update(values.tobytes())


def signatures(context, target, options, selected, *, automatic=False, tile=1001):
    """Hash evaluated geometry once for each contributing surface. No session-only identifiers."""
    from .material_bake import Source, sources, instances
    high = sources(target, options)
    base = blake2b(digest_size=24)
    _tag(base, target.size, target.uv, tile, options.supersample, options.padding)
    fields = {role: blake2b(digest_size=24) for role in selected}
    if high:
        fields['RAY_ERRORS'] = blake2b(digest_size=24)
    low = Source(target.obj, target.obj.matrix_world, target.obj.name)
    _geometry(context, low, base, fields, options, target=target, contribute=not high)
    for source in high:
        _geometry(context, source, base, fields, options)
    if high:
        _tag(base, options.front, options.rear, options.extrusion)
        if options.cage:
            cage = Source(options.cage, options.cage.matrix_world, options.cage.name)
            _geometry(context, cage, base, fields, options, contribute=False)
    occlusion = None
    if options.occluders and {'AO', 'BENT_NORMAL'} & fields.keys():
        occlusion = blake2b(digest_size=24)
        for source in instances(options.occluders):
            _geometry(context, source, occlusion, fields, options, contribute=False)
    result = {}
    for role, extra in fields.items():
        digest = base.copy()
        _tag(digest, role, extra.hexdigest())
        if role in {'AO', 'BENT_NORMAL'}:
            _tag(digest, options.samples, options.self_occlusion, occlusion and occlusion.hexdigest())
        if role in {'AO', 'BENT_NORMAL', 'THICKNESS'}:
            _tag(digest, options.distance)
        if role == 'TANGENT_NORMAL':
            _tag(digest, target.mat.paint_stack.normal_convention)
        if role in {'CURVATURE', 'CAVITY'}:
            _tag(digest, options.curvature_source, options.radius_space, options.radius)
            if options.curvature_source == 'GEOMETRY':
                _tag(digest, 'connected-creases-v1')
                if role == 'CURVATURE':
                    _tag(digest, 'rim-junction-v2')
            if role == 'CAVITY':
                _tag(digest, 'inward-only-v1')
        if role == 'ATTRIBUTE':
            _tag(digest, options.attribute)
        if role == 'SCULPT_MASK':
            _tag(digest, options.sculpt_layer)
        if role == 'SCULPT_COLOR':
            _tag(digest, options.color)
        result[role] = ('GEN3/' if automatic else 'MB3/') + digest.hexdigest()
    return result


def validate(context, stack, legacy):
    """Keep earlier maps compatible and distinguish generator defaults from panel choices."""
    from .material_bake import Target, configuration
    obj = context.object
    slots = frozenset(i for i, slot in enumerate(obj.material_slots) if slot.material == stack.id_data)
    name = stack.uv_map if stack.version == 2 else getattr(obj.data.uv_layers.active, 'name', '')
    target = Target(obj, stack.id_data, slots, name, stack.resolution)
    groups = {}
    for entry in stack.maps:
        if not entry.image or not entry.signature.startswith(('GEN3/', 'MB3/')):
            prefix = paint_maps.CREASE_SIGNATURES.get(entry.name, '')
            entry.stale = not entry.image or entry.signature not in {legacy, prefix + legacy}
            continue
        role, _, suffix = entry.name.partition('.')
        try:
            tile = int(suffix or '1001')
        except ValueError:
            entry.stale = True
            continue
        settings = entry.image.get('bake_settings', '')
        groups.setdefault((entry.signature.startswith('GEN3/'), tile, settings), {})[role] = entry
    from .material_bake_queue import restore_options
    for (automatic, tile, settings), entries in groups.items():
        try:
            options = configuration(context, ()) if automatic else restore_options(context, settings)
            current = signatures(context, target, options, entries, automatic=automatic, tile=tile)
        except (RuntimeError, ValueError):
            current = {}
        for role, entry in entries.items():
            entry.stale = current.get(role) != entry.signature
