# SPDX-License-Identifier: GPL-2.0-or-later
"""Material graph typing and compilation."""
from collections import Counter
from hashlib import blake2b
from time import perf_counter
from types import SimpleNamespace
from .material_cache import Budget
from dataclasses import replace
import math
import numpy as np
from .material_parameters import local_settings, node_settings, migrate
from .material_nodes import Context, OPERATIONS, COMPONENTS


NUMERIC = {'SCALAR', 'HEIGHT', 'MASK'}


def origin(socket):
    visited = set()
    while socket.is_linked:
        port = socket.links[0].from_socket
        if port.node.bl_idname != 'NodeReroute':
            return port
        if port.node in visited:
            raise ValueError("Cycle through reroutes")
        visited.add(port.node)
        socket = port.node.inputs[0]
    return None


def connection(socket):
    src = origin(socket)
    if src:
        a, b = src.kind, socket.kind
        if not (a == b or b == 'ANY' or a in NUMERIC and b in NUMERIC | {'COLOR'}):
            raise ValueError(f"{socket.node.name} · {socket.name} needs {b.title()}, got {a.title()}")
    return src


def convert(data, a, b):
    """No implicit luminance, color space conversion, vector packing or normal decoding."""
    if a == b or b == 'ANY':
        return data
    if a in NUMERIC:
        if b in NUMERIC:
            return np.clip(data, 0, 1) if b == 'MASK' else data
        if b == 'COLOR':
            return np.concatenate((data, data, data, np.ones_like(data)), axis=-1)
    raise ValueError(f"Incompatible {a} and {b} sockets")


def _outputs(tree, selected=None):
    sinks = {}
    for node in tree.nodes:
        if node.bl_idname != 'MaterialDesignerOutput':
            continue
        name = node.channel.strip().lower()
        if selected is not None and name not in selected:
            continue
        if not name or name in sinks:
            raise ValueError(f"{node.name} needs a unique output channel")
        src = connection(node.inputs[0])
        if not src:
            raise ValueError(f"Connect a result to {name}")
        sinks[name] = src
    if selected and set(selected) - sinks.keys():
        raise ValueError("Missing output " + ", ".join(sorted(set(selected) - sinks.keys())))
    if not sinks:
        raise ValueError("Add and connect a Material Output")
    return sinks


def outputs(tree):
    return {name: port.kind for name, port in _outputs(tree).items()}

def _fingerprint(hasher, value):
    if isinstance(value, dict):
        for key, field in sorted(value.items()):
            hasher.update(key.encode())
            _fingerprint(hasher, field)
    elif value is None:
        hasher.update(b"None")
    else:
        hasher.update(repr((value.shape, value.dtype.str)).encode())
        # Preserve strides on tiled constants. Never expand a 4K constant just to hash it.
        hasher.update(np.ascontiguousarray(value[:1, :1] if value.strides[:2] == (0, 0) else value))


def _bytes(value):
    return sum(map(_bytes, value.values())) if isinstance(value, dict) else value.nbytes


class Cancelled(RuntimeError):
    pass


class Profile:
    """One view's CPU cache. Only store numeric data, never Blender objects."""

    def __init__(self, budget=64 << 20):
        self.cache = Budget(budget)
        self.timings = {}

    def operation(self, spec, ctx, data, params, compute):
        info = (spec.key, ctx.width, ctx.height, ctx.size, ctx.seed, ctx.wrap, ctx.budget, params)
        digest = blake2b(repr(info).encode(), digest_size=24)
        _fingerprint(digest, data)
        if spec.key == 'IMAGE':
            _fingerprint(digest, ctx.image)
        if spec.key == 'SOURCE':
            _fingerprint(digest, ctx.source)
        if spec.key == 'MESH_MAP':
            _fingerprint(digest, ctx.maps.get(params["Role"]))
        key = digest.digest()
        cached = self.cache.get(key)
        if cached is not None:
            return cached, True
        result = compute()
        self.cache.put(key, result, _bytes(result))
        return result, False


# Instruction order follows BKE_material_designer.hh. Compile socket links once,
# then evaluate all requested ports together without allocating per-node images.
_OP = {name: index for index, name in enumerate("""
    CONSTANT UV ADD SUBTRACT MULTIPLY DIVIDE POWER MIN MAX MODULO FRACT ABS SIN COS SQRT FLOOR CEIL
    CLAMP REMAP GREATER LESS EQUAL NOT_EQUAL VECTOR_ADD VECTOR_SUBTRACT VECTOR_MULTIPLY CROSS DOT
    NORMALIZE LENGTH SCALAR_PORT
    NOISE DIRECTIONAL FRACTAL CLOUDS GRUNGE CELLS CELL_EDGE CELL_ID PATTERN
    GRAY RAMP CURVE GRADIENT SELECT_COLOR SWATCH HUE ADJUST IMAGE
    COMPONENT COMBINE SET_ALPHA BLEND MASK_COMBINE HEIGHT_WEIGHT CROSSFADE WEATHER_WEIGHT WEATHER AFFINE POLAR MAPPED NORMAL_BLEND SHAPE SHAPE_MASK MOTIF EDGE_DETECT RELIEF HEIGHT_NORMAL CURVATURE HEIGHT_AO
    GAUSSIAN_BLUR SHARPEN HIGH_PASS CAVITY DIRECTIONAL_BLUR SLOPE_BLUR
    WARP DIRECTIONAL_WARP VECTOR_WARP DISPLACE SWIRL
    DISTANCE INSIDE OUTSIDE DILATE ERODE OUTLINE BEVEL COMPONENTS FLOOD_FILL
    ISLAND_RANDOM ISLAND_BOUNDS ISLAND_CENTROID ISLAND_GRADIENT ISLAND_COLOR HISTOGRAM GRID
    PAINT_TONES PAINT_MARKS PAINT_DETAIL PAINT_PALETTE PAINT_FINISH PAINT_FIBERS PAINT_LIGHT PAINT_PRESET
""".split())}
_NOISE = {'NOISE', 'DIRECTIONAL', 'FRACTAL', 'CLOUDS', 'GRUNGE', 'CELLS', 'PATTERN'}
_TONE = {'LEVELS', 'SCAN', 'RANGE_SELECT', 'CURVES', 'GRADIENT_MAP', 'PALETTE', 'COLOR_ADJUST'}
_COMPOSITE = {'SPLIT', 'COMBINE', 'ALPHA', 'BLEND', 'MASK_COMBINE'}
_BUNDLES = {'PACK_ORM', 'BUNDLE', 'HEIGHT_BLEND', 'OVERRIDE', 'UNPACK', 'WEATHER'}
_DERIVATIVES = {'EDGE_DETECT', 'RELIEF', 'HEIGHT_NORMAL', 'CURVATURE', 'HEIGHT_AO'}
_DISTORT = {'WARP', 'DIRECTIONAL_WARP', 'VECTOR_WARP', 'DISPLACE', 'SWIRL'}
_FILTERS = _DISTORT | {'GAUSSIAN_BLUR', 'SHARPEN', 'HIGH_PASS', 'DIRECTIONAL_BLUR', 'SLOPE_BLUR'}
_MORPHOLOGY = {'DISTANCE', 'DILATE', 'ERODE', 'OUTLINE', 'BEVEL'}
_LABELS = {'COMPONENTS', 'FLOOD_FILL'}
_NEIGHBORHOOD = _LABELS | _MORPHOLOGY | _FILTERS | {key + '_COLOR' for key in _FILTERS} | {'CAVITY'}
_ISLANDS = {'ISLAND_RANDOM', 'ISLAND_BOUNDS', 'ISLAND_CENTROID', 'ISLAND_GRADIENT', 'ISLAND_COLOR'}
_GRID = {'BRICK', 'TILE_GENERATOR', 'TILE_SAMPLER', 'WEAVE', 'SPLATTER'}
_STYLE = set('PAINT_TONES PAINT_MARKS PAINT_DETAIL PAINT_PALETTE PAINT_FINISH PAINT_FIBERS PAINT_LIGHT PAINT_PRESET'.split())
_SPATIAL = _STYLE | _GRID | {'HISTOGRAM'} | _ISLANDS | _NEIGHBORHOOD | _DERIVATIVES | {'TRANSFORM', 'MIRROR', 'CROP', 'REPEAT', 'POLAR'}
_NATIVE = {'NORMAL_BLEND', 'SHAPE', 'SDF', 'MOTIF'} | _BUNDLES | _TONE | _NOISE | _COMPOSITE | {'IMAGE', 'SOURCE', 'MESH_MAP', 'CONSTANT', 'COLOR', 'UV', 'COORDINATES', 'MATH', 'VECTOR_MATH', 'COMPARE', 'SWITCH',
           'REMAP', 'CLAMP'}


def native_fields(plan, ctx, overrides, *, external=None):
    if (len(plan.sinks) > 256 or len(plan.steps) > 1024 or
            any((getattr(node, 'op', '') not in _NATIVE and
                 (external is None or getattr(node, 'op', '') not in _SPATIAL)) or
                OPERATIONS[node.op].fn.__module__ not in {__package__ + '.material_sources',
                                                          __package__ + '.material_noise',
                                                          __package__ + '.material_shapes',
                                                          __package__ + '.material_motifs',
                                                          __package__ + '.material_style_nodes',
                                                          __package__ + '.material_distribution',
                                                          __package__ + '.material_tone',
                                                          __package__ + '.material_transforms',
                                                          __package__ + '.material_filters_nodes'}
                for node in plan.steps)):
        return None
    from _bpy import _material_program
    code = []
    inputs = {}
    registers = {}

    def emit(op, a=-1, b=-1, c=-1, params=()):
        code.append((_OP[op], a, b, c, *params, *(0.,)*(4-len(params))))
        return len(code)-1

    def input_field(key, field):
        inputs[key] = (len(inputs), np.ascontiguousarray(field, dtype=np.float32))
        return emit('IMAGE', params=(inputs[key][0],))

    def bundle(node, args, p):
        # A material port is a sparse mapping of channel names to registers.
        # Only the requested final channels need full-sized output allocations.
        from .material_filters_nodes import _CHANNELS
        data = {port.name: value for port, value in zip(node.inputs, args) if value is not None}
        material = data.pop('Material', {})
        if node.op == 'PACK_ORM':
            channels = []
            for name in ('AO', 'Roughness', 'Metallic'):
                field = data.get(name, material.get(name.lower()))
                if field is None:
                    field = emit('CONSTANT', params=_CHANNELS[name][1])
                channels.append(emit('CLAMP', field, params=(0, 1)))
            return emit('COMBINE', *channels)
        if node.op == 'BUNDLE':
            if not data:
                raise ValueError(f"{node.name} · Connect at least one channel")
            return {key.lower(): value for key, value in data.items()}
        if node.op == 'HEIGHT_BLEND':
            base, top, weight = data.get('Base'), data.get('Top'), data['Mask']
            if not base or not top:
                raise ValueError(f"{node.name} · Connect a material bundle to Base and Top")
            shared = base.keys() & top.keys()
            if 'height' in shared:
                weight = emit('HEIGHT_WEIGHT', base['height'], top['height'], weight,
                              params=(p['Influence'], p['Bias']))
            else:
                weight = emit('CLAMP', weight, params=(0, 1))
            result = base | top
            for key in sorted(shared):
                result[key] = emit('CROSSFADE', base[key], top[key], weight, params=(key == 'normal',))
            return result
        if not material:
            raise ValueError(f"{node.name} · Connect a material bundle to Material")
        if node.op == 'UNPACK':
            for port in node.outputs:
                value = material.get(port.name.lower())
                registers[port] = value if value is not None else emit('CONSTANT', params=_CHANNELS[port.name][1])
            return registers[node.outputs[0]]
        if node.op == 'OVERRIDE':
            return material | {key.lower(): value for key, value in data.items()}
        result = material.copy()
        weight = emit('WEATHER_WEIGHT', data['Mask'], data['Tint'], params=(p['Strength'],))
        for key in ('color', 'roughness', 'metallic'):
            if key in material:
                value = data['Tint'] if key == 'color' else emit('CONSTANT', params=(p[key.title()],))
                result[key] = emit('WEATHER', material[key], value, weight)
        return result

    def operand(socket, parent):
        if parent:
            if external is not None:
                # The mixed graph scheduler already converted this socket to its
                # destination type. Preserve scalar/vector widths at the C++ boundary.
                field = external[socket.name]
                if isinstance(field, dict):
                    return {name: input_field((socket, name), data) for name, data in field.items()}
                return input_field(socket, field)
            if parent.kind in NUMERIC and socket.kind == 'MASK' and parent.kind != 'MASK':
                return emit('CLAMP', registers[parent], params=(0, 1))
            if parent.kind in NUMERIC and socket.kind == 'COLOR':
                return emit('GRAY', registers[parent])
            return registers[parent]
        if not socket.has_default:
            if socket.node.op in _BUNDLES:
                return None
            raise ValueError(f"{socket.node.name} · Connect {socket.name}")
        value = socket.default_value
        return emit('CONSTANT', params=tuple(value) if socket.kind in {'VECTOR', 'COLOR', 'NORMAL'} else (value,))

    for node, ports in plan.steps.items():
        p = node_settings(node, overrides)
        op = node.op
        if op in _STYLE:
            from .material_sources import reserve
            reserve(ctx, 112 if op in {'PAINT_DETAIL', 'PAINT_TONES'} else
                    104 if op == 'PAINT_MARKS' else 96 if op in {'PAINT_PALETTE', 'PAINT_LIGHT'} else 72)
            for socket in ports:
                field = external[socket.name]
                if field is None:
                    if op != 'PAINT_MARKS':
                        raise ValueError("Connect the image to preserve to Original")
                    field = external['Color']
                inputs[socket] = (len(inputs), np.ascontiguousarray(field, dtype=np.float32))
            extra = ()
            # Preserve the saved graph's NumPy random stream. The kernel consumes
            # those samples in a fixed order independently of its worker count.
            if 'Seed' in p:
                rng = np.random.default_rng(ctx.seed + p['Seed'])
            if op == 'PAINT_PRESET':
                from .material_style_nodes import SHELF_FILTERS
                mode = SHELF_FILTERS.index(p['Treatment'])
                args = mode, p['Amount'], p['Seed'] + ctx.seed
                if mode == 4:
                    inputs[node] = (len(inputs), rng.random((ctx.height, ctx.width, 1), dtype=np.float32))
            elif op == 'PAINT_TONES':
                args = p['Contrast'], p['Simplify'], p['Bands']
            elif op == 'PAINT_DETAIL':
                args = (p['Protect'],)
            elif op == 'PAINT_PALETTE':
                args = (p['Amount'],)
            elif op == 'PAINT_LIGHT':
                args = p['LightMix'], p['Edge'], p['Cavity']
                extra = p['Highlights'], p['Threshold']
            elif op == 'PAINT_FINISH':
                args = p['Grain'], p['Weave']
                inputs[node] = (len(inputs), rng.random((ctx.height, ctx.width, 1), dtype=np.float32))
            elif op == 'PAINT_FIBERS':
                angle = math.radians(p['Angle'])
                args = p['Strength'], p['Pitch'], math.cos(angle)
                extra = math.sin(angle), *rng.uniform(-np.pi, np.pi, 3)
            else:
                size = p['Width']
                args = p['Amount'], size, math.radians(p['Direction'])
                rows, cols = (ctx.height+size-1)//size, (ctx.width+size-1)//size
                cells = np.empty((rows, cols, 4), dtype=np.float32)
                for axis, grid, bound in ((1, np.arange(rows)[:, None], ctx.height),
                                          (0, np.arange(cols), ctx.width)):
                    centers = (grid + rng.uniform(.18, .82, (rows, cols))) * size
                    cells[..., axis] = np.minimum(np.floor(centers), bound-1)
                cells[..., 2] = rng.normal(0, .13, (rows, cols))
                cells[..., 3] = rng.uniform(.94, 1.06, (rows, cols))
                inputs[node] = (len(inputs), cells)
            emit('CONSTANT', params=extra)
            registers[node.outputs[0]] = emit(op, params=(0, *args))
            continue
        if op in _GRID:
            for name in ('Density', 'Mask', 'Pattern'):
                if name in external:
                    if external[name] is None:
                        raise ValueError(f"{node.name} · Connect a grayscale source to {name}")
                    inputs[name] = (len(inputs), np.ascontiguousarray(external[name], dtype=np.float32))
            seed = int(ctx.seed) + p['Seed']
            shape = ('RECTANGLE', 'ELLIPSE', 'HEXAGON', 'STAR', 'CAPSULE', 'SCALE').index(p.get('Shape', 'RECTANGLE'))
            emit('CONSTANT', params=(p['Columns'], p['Rows'], p['Scale'], p['Offset']))
            emit('CONSTANT', params=(p['Scatter'], p['Rotation'], p['RotationJitter'], p['ScaleJitter']))
            emit('CONSTANT', params=(shape, p.get('Radius', 0), p.get('Bevel', 0), p.get('Twill', 1)))
            emit('CONSTANT', params=(seed & 65535, (seed >> 16) & 65535, p['Order'] == 'RANDOM'))
            kind = 1 if op == 'TILE_SAMPLER' else 2 if op == 'WEAVE' else 0
            index = emit('GRID', params=(0, ctx.wrap, kind))
            for port in node.outputs:
                registers[port] = index
            continue
        if op == 'HISTOGRAM':
            inputs[node] = (0, np.ascontiguousarray(external['Value'], dtype=np.float32))
            mode = ('EQUALIZE', 'NORMALIZE', 'ORIGINAL').index(p['Mode'])
            index = emit(op, params=(0, 0, p['Bins'], mode))
            for port in node.outputs:
                registers[port] = index
            continue
        if op in _ISLANDS:
            if external['ID'] is None:
                raise ValueError(f"{node.name} · Connect integer island IDs")
            inputs['ID'] = (0, np.ascontiguousarray(external['ID'], dtype=np.uint32))
            if external.get('Color') is not None:
                inputs['Color'] = (1, np.ascontiguousarray(external['Color'], dtype=np.float32))
            seed = int(ctx.seed) + p.get('Seed', 0)
            key = emit('CONSTANT', params=(seed & 65535, (seed >> 16) & 65535))
            index = emit(op, key, params=(0, p.get('Repeat', False), math.radians(p.get('Angle', 0)),
                                          p.get('Variation', 0)))
            for port in node.outputs:
                registers[port] = index
            continue
        if op in _NEIGHBORHOOD:
            for key, field in external.items():
                if field is None:
                    raise ValueError(f"{node.name} · Connect a {key} source")
                inputs[key] = (len(inputs), np.ascontiguousarray(field, dtype=np.float32))
            kind = op.removesuffix('_COLOR')
            if kind in _LABELS:
                seed = ()
                if kind == 'FLOOD_FILL':
                    seed = (min(ctx.width-1, int(p['SeedX']*ctx.width)),
                            min(ctx.height-1, int(p['SeedY']*ctx.height)))
                index = emit(kind, *seed, params=(0, p['Repeat'], p['Threshold'], p['Connectivity'] == 'EIGHT'))
                for port in node.outputs:
                    registers[port] = index
                continue
            if kind in _MORPHOLOGY:
                unit = ctx.size / ctx.width if p['Units'] == 'METERS' else 1
                scale = unit if kind == 'DISTANCE' else p['Width'] / unit
                mode = p.get('Mode', 'SIGNED')
                result = emit(kind if mode == 'SIGNED' else mode, params=(0, ctx.wrap, p['Threshold'], scale))
                registers[node.outputs[0]] = result
                continue
            if kind in _DISTORT:
                center = -1
                strength = p['Strength']
                if kind == 'SWIRL':
                    strength = math.radians(strength)
                    center = emit('CONSTANT', params=(p['CenterX']*ctx.width-.5, p['CenterY']*ctx.height-.5,
                                                      p['Radius']*min(ctx.width, ctx.height)))
                registers[node.outputs[0]] = emit(kind, center, params=(0, ctx.wrap, strength, p.get('Angle', 0)))
                continue
            value = p.get('Strength', 1)
            if p.get('Units') == 'METERS':
                value *= ctx.width / ctx.size
            if 'Mode' in p:
                value = ('MEAN', 'MIN', 'MAX').index(p['Mode'])
            elif 'Angle' in p:
                value = math.radians(p['Angle'])
            registers[node.outputs[0]] = emit(op.removesuffix('_COLOR'), params=(0, ctx.wrap, p['Radius'], value))
            continue
        if op in _DERIVATIVES:
            field = next(iter(external.values()))
            inputs[node] = (len(inputs), np.ascontiguousarray(field, dtype=np.float32))
            strength = p['Strength'] * (ctx.width / ctx.size if p.get('Units') == 'METERS' else 1)
            other = p.get('Radius', -1 if p.get('Format') == 'DIRECTX' else 1)
            if op == 'RELIEF':
                angle = math.radians(p['Angle'])
                strength, other = strength*math.cos(angle), strength*math.sin(angle)
            registers[node.outputs[0]] = emit(op, params=(inputs[node][0], ctx.wrap, strength, other))
            continue
        if op in _SPATIAL:
            # Spatial reads need the complete preceding field, supplied by the mixed scheduler.
            field = external['Color']
            inputs[node] = (len(inputs), np.ascontiguousarray(field, dtype=np.float32))
            w, h = ctx.width, ctx.height
            wrap, nearest = ctx.wrap, p.get('Filter') == 'NEAREST'
            if op == 'TRANSFORM':
                if not p['ScaleX'] or not p['ScaleY']:
                    raise ValueError("Use a nonzero scale on both axes")
                angle = math.radians(p['Rotation'])
                offset = emit('CONSTANT', params=(p['OffsetX'], p['OffsetY'], p['ScaleX']*w, p['ScaleY']*h))
                extent = emit('CONSTANT', params=(w, h))
                uv = emit('AFFINE', offset, extent, params=(math.cos(angle), math.sin(angle), p['Shear']))
            elif op == 'POLAR':
                uv = emit('POLAR', params=(w, h, min(w, h)*p['Radius'], p['Mode'] == 'UNWRAP'))
            elif op == 'CROP':
                x, y = p['Right'] - p['Left'], p['Top'] - p['Bottom']
                if min(x, y) <= 0:
                    raise ValueError("Set the right and top crop edges above the left and bottom edges")
                uv = emit('UV', params=(x, y, p['Left'], p['Bottom']))
                wrap = False
            elif op == 'MIRROR':
                x, y = int(p['Axis'] != 'Y'), int(p['Axis'] != 'X')
                uv = emit('UV', params=(1-2*x, 1-2*y, x, y))
                nearest = True
            else:
                uv = emit('UV', params=(p['Columns'], p['Rows']))
                wrap = True
            registers[node.outputs[0]] = emit('MAPPED', uv, params=(inputs[node][0], wrap, nearest))
            continue
        args = [operand(socket, parent) for socket, parent in ports.items()]
        if op in {'IMAGE', 'SOURCE', 'MESH_MAP'}:
            role = p.get('Role', '')
            key = (op, node.image if op == 'IMAGE' else role)
            if key not in inputs:
                if op == 'IMAGE':
                    if not node.image:
                        raise ValueError(f"{node.name} · Choose an image for this node")
                    field = ctx.image if external is not None else pixels(node.image)
                elif op == 'SOURCE':
                    if ctx.source is None:
                        raise ValueError(f"{node.name} · Supply a source image for this graph")
                    field = ctx.source
                else:
                    if role not in ctx.maps:
                        raise ValueError(f"{node.name} · Bake or bind the {role} map for this graph")
                    field = ctx.maps[role]
                if field.ndim != 3 or field.shape[2] != 4:
                    raise ValueError(f"{node.name} · Expected an RGBA field")
                inputs[key] = (len(inputs), np.ascontiguousarray(field, dtype=np.float32))
            result = emit('IMAGE', params=(inputs[key][0], ctx.wrap, role.endswith('_ID')))
            if op == 'MESH_MAP':
                registers[node.outputs[1]] = result
        elif op in _BUNDLES:
            result = bundle(node, args, p)
        elif op == 'SPLIT':
            for index, port in enumerate(node.outputs):
                registers[port] = emit('COMPONENT', args[0], params=(index,))
            continue
        elif op == 'COMBINE':
            result = emit('SET_ALPHA', emit('COMBINE', *args[:3]), args[3])
        elif op in {'BLEND', 'ALPHA'}:
            modes = ('MIX', 'MULTIPLY', 'SCREEN', 'OVERLAY', 'ADD', 'SUBTRACT', 'MIN', 'MAX', 'DIFFERENCE')
            result = emit('BLEND', *args, params=(modes.index(p.get('Mode', 'MIX')), p['Opacity']))
        elif op == 'MOTIF':
            from .material_motifs import PROFILES
            direction = ('HORIZONTAL', 'VERTICAL', 'RISING', 'FALLING').index(p['Direction'])
            controls = emit('CONSTANT', params=(p['Bend'], p['Twist'], p['Stagger'], direction))
            result = emit(op, args[0], controls, params=(p['Columns'], p['Rows'], p['Width'],
                                                         PROFILES.index(p['Profile'])))
        elif op in {'SHAPE', 'SDF'}:
            unit = min(ctx.width, ctx.height)
            if op == 'SHAPE':
                kind = ('RECTANGLE', 'ELLIPSE', 'POLYGON', 'STAR', 'CAPSULE').index(p['Shape'])
                w, h = p['Width']*ctx.width*.5, p['Height']*ctx.height*.5
                angle = math.radians(p['Rotation'])
                c, s = math.cos(angle), math.sin(angle)
                control = emit('CONSTANT', params=(c, s, p['Radius']*unit, p['Sides']))

                def copies(center, size, extent):
                    yield center
                    if ctx.wrap and center < extent:
                        yield center + size
                    if ctx.wrap and center + extent > size:
                        yield center - size

                distance = None
                for tx in copies(p['CenterX']*ctx.width, ctx.width, abs(c)*w + abs(s)*h + p['Feather']):
                    for ty in copies(p['CenterY']*ctx.height, ctx.height, abs(s)*w + abs(c)*h + p['Feather']):
                        box = emit('CONSTANT', params=(.5-tx, .5-ty, w, h))
                        d = emit('SHAPE', box, control, params=(kind, p['Inner'], unit))
                        distance = d if distance is None else emit('MIN', distance, d)
            else:
                a, b = args
                if p['Operation'] == 'DIFFERENCE':
                    b = emit('SUBTRACT', -1, b)
                distance = emit('MIN' if p['Operation'] == 'UNION' else 'MAX', a, b)
            registers[node.outputs[1]] = distance
            result = emit('SHAPE_MASK', distance, params=(unit / p['Feather'],))
        elif op == 'NORMAL_BLEND':
            result = emit(op, *args, params=(p['Strength'], -1 if p['Format'] == 'DIRECTX' else 1))
        elif op == 'MASK_COMBINE':
            modes = ('MULTIPLY', 'MAX', 'MIN', 'UNION', 'SUBTRACT', 'DIFFERENCE')
            result = emit(op, *args, params=(modes.index(p['Mode']), p['Opacity']))
        elif op == 'LEVELS':
            if p['InWhite'] <= p['InBlack']:
                raise ValueError(f"{node.name} · Set In White above In Black")
            result = emit('REMAP', *args, params=(p['InBlack'], p['InWhite']-p['InBlack'], 0, 1))
            result = emit('CLAMP', result, params=(0, 1))
            result = emit('POWER', result, emit('CONSTANT', params=(1/p['Gamma'],)))
            result = emit('REMAP', result, params=(0, 1, p['OutBlack'], p['OutWhite']-p['OutBlack']))
        elif op == 'SCAN':
            result = emit('RAMP', *args, params=(p['Position'], p['Width'], 1, p['Invert']))
        elif op == 'RANGE_SELECT':
            if p['High'] < p['Low']:
                raise ValueError(f"{node.name} · High must be at least Low")
            low = emit('RAMP', *args, params=(p['Low'], p['Width'], 1))
            high = emit('RAMP', *args, params=(-p['High'], p['Width'], -1))
            result = emit('MULTIPLY', low, high)
        elif op == 'CURVES':
            controls = emit('CONSTANT', params=tuple(p[k] for k in ('Black', 'Quarter', 'Midpoint', 'ThreeQuarter')))
            result = emit('CURVE', args[0], controls, params=(p['White'], p['Interpolation'] == 'SMOOTH'))
        elif op == 'GRADIENT_MAP':
            value, low, mid, high = args
            m = p['Midpoint']
            first = emit('GRADIENT', value, low, mid, params=(0, m, p['Smooth']))
            last = emit('GRADIENT', value, mid, high, params=(m, 1-m, p['Smooth']))
            result = emit('SELECT_COLOR', value, first, last, params=(m,))
        elif op == 'PALETTE':
            result = args[1]
            for swatch in args[2:p['Count']+1]:
                result = emit('SWATCH', args[0], result, swatch)
        elif op == 'COLOR_ADJUST':
            result = args[0]
            if p['Hue'] or p['Saturation'] != 1:
                angle = math.radians(p['Hue'])
                result = emit('HUE', result, params=(math.cos(angle), math.sin(angle), p['Saturation']))
            result = emit('ADJUST', result, params=(2.**p['Exposure'], p['Contrast'], p['Clamp']))
        elif op in _NOISE:
            seed = int(ctx.seed) + p['Seed']
            n = p['Scale']
            if op == 'PATTERN':
                mode = ('STRIPES', 'DOTS', 'CHECKER', 'WEAVE').index(p['Pattern'])
                result = emit(op, params=(mode, n*math.tau, (seed*31 % 1009)/1009, (seed*71 % 1013)/1013))
            else:
                key = emit('CONSTANT', params=(seed & 65535, (seed >> 16) & 65535))
                mode = ('HORIZONTAL', 'VERTICAL', 'RISING', 'FALLING').index(p.get('Direction', 'HORIZONTAL'))
                result = emit(op, key, params=(n, p.get('Octaves', p.get('Stretch', 1)),
                                              p.get('Persistence', mode),
                                              p.get('Jitter', p.get('Distortion', p.get('Contrast', 0)))))
                if op == 'CELLS':
                    registers[node.outputs[1]] = emit('CELL_EDGE', result)
                    registers[node.outputs[2]] = emit('CELL_ID', result)
        elif op == 'CONSTANT':
            result = emit(op, params=(p['Value'],))
        elif op == 'COLOR':
            result = emit('CONSTANT', params=tuple(p[k] for k in 'RGBA'))
        elif op in {'UV', 'COORDINATES'}:
            transform = {'PHYSICAL': (ctx.size, ctx.size*ctx.height/ctx.width),
                         'PIXEL': (ctx.width, ctx.height), 'CENTERED': (1, 1, -.5, -.5),
                         'UV': (1, 1)}[p.get('Space', 'UV')]
            result = emit('UV', params=transform)
        elif op == 'SWITCH':
            result = args[int(p['Switch'])]
        elif op == 'CLAMP':
            if p['Max'] < p['Min']:
                raise ValueError(f"{node.name} · Maximum must be at least the minimum")
            result = emit(op, *args, params=(p['Min'], p['Max']))
        elif op == 'REMAP':
            width = p['FromMax']-p['FromMin']
            if not width:
                raise ValueError(f"{node.name} · Set distinct From Min and From Max values")
            result = emit(op, *args, params=(p['FromMin'], width, p['ToMin'], p['ToMax']-p['ToMin']))
            if p['Clamp']:
                result = emit('CLAMP', result, params=tuple(sorted((p['ToMin'], p['ToMax']))))
        else:
            name = p['Operation']
            if op == 'VECTOR_MATH' and name in {'ADD', 'SUBTRACT', 'MULTIPLY'}:
                name = 'VECTOR_' + name
            result = emit(name, *args, params=(p.get('Tolerance', 0),))
            if op == 'VECTOR_MATH':
                registers[node.outputs[1]] = emit('SCALAR_PORT', result)
        registers[node.outputs[0]] = result
    if len(code) > 4096:
        return None
    fields = {}
    for name, port in plan.sinks.items():
        if port.kind == 'MATERIAL':
            from .material_filters_nodes import _CHANNELS
            for role, (kind, _) in _CHANNELS.items():
                key = role.lower()
                if key in registers[port]:
                    fields[name, key] = (registers[port][key], COMPONENTS[kind])
        else:
            fields[name, None] = (registers[port], COMPONENTS[port.kind])
    if len(fields) > 256 or len(inputs) > 256:
        return None
    buffers = _material_program(ctx.width, ctx.height, ctx.budget, tuple(code), tuple(fields.values()),
                                tuple(value for _, value in inputs.values()))
    result = {}
    for ((name, key), (_, components)), data in zip(fields.items(), buffers):
        field = np.frombuffer(data, np.float32).reshape(ctx.height, ctx.width, components)
        if key is not None:
            result.setdefault(name, {})[key] = field
        else:
            port = plan.sinks[name]
            if port.kind == 'ID':
                field = field.view(np.uint32) if port.node.op in _LABELS else field.astype(np.uint32)
            result[name] = field
    return result


class Plan:
    """Topological order and last-use counts for one set of requested graph sinks."""

    def __init__(self, tree, selected=None, parents=()):
        if tree in parents:
            raise ValueError(f"Nested group cycle at {tree.name}")
        self.tree = tree
        self.sinks = _outputs(tree, selected)
        self.steps = {}
        self.readers = Counter()
        self.groups = {}
        self.roles = set()
        self.dependencies = {tree.session_uid}
        visiting = set()
        wanted = {}

        def visit(port):
            node = port.node
            self.readers[port] += 1
            if node in visiting:
                raise ValueError(f"Cycle at {node.name}")
            if node.bl_idname == "MaterialDesignerGroup":
                wanted.setdefault(node, set()).add(port.name)
            if node in self.steps:
                return
            visiting.add(node)
            inputs = {}
            for socket in node.inputs:
                parent = connection(socket)
                if parent:
                    visit(parent)
                inputs[socket] = parent
            visiting.remove(node)
            self.steps[node] = inputs
            if getattr(node, 'op', '') == 'MESH_MAP':
                self.roles.add(node.p_Role)
            if getattr(node, 'image', None):
                self.dependencies.add(node.image.session_uid)

        for result in self.sinks.values():
            visit(result)
        for node, names in wanted.items():
            if not node.child:
                raise ValueError(f"Choose a graph in {node.name}")
            child = self.groups[node] = Plan(node.child, names, (*parents, tree))
            for name in names:
                if node.outputs[name].kind != child.sinks[name].kind:
                    raise ValueError(f"{node.name} · Reconnect changed output {name}")
            self.roles.update(child.roles)
            self.dependencies.update(child.dependencies)

    def run(self, parent, overrides, stats, profile=None, cancel=None, external=None):
        tree = self.tree
        if overrides:
            overrides, missing = migrate(tree, overrides)
            if missing:
                raise ValueError(f"{tree.name} · Unresolved controls " + ", ".join(sorted(missing)))
        if tree.sizing == 'RELATIVE':
            w, h = [max(1, round(d * 2.**tree.scale)) for d in (parent.width, parent.height)]
        else:
            w, h = tree.width_px, tree.height_px
        if max(w, h) > 8192 or w*h*4 > parent.budget:
            raise ValueError(f"{tree.name} · Reduce resolution or increase working memory")
        ctx = replace(parent, width=w, height=h)
        if not profile and not cancel:
            native = native_fields(self, ctx, overrides)
            if native is not None:
                if stats is not None:
                    for node in self.steps:
                        stats[node.name] = stats.get(node.name, 0) + 1
                return {name: resize(value, parent.width, parent.height, ctx.wrap, self.sinks[name].kind == 'ID')
                        for name, value in native.items()}
        ctx = replace(ctx, maps={k: resize(v, w, h, ctx.wrap, k.endswith('_ID'))
                                 for k, v in ctx.maps.items() if k in self.roles},
                      source=resize(ctx.source, w, h, ctx.wrap))
        readers = self.readers.copy()
        buffers = {}

        def read(src):
            readers[src] -= 1
            return buffers[src] if readers[src] else buffers.pop(src)

        for node, ports in self.steps.items():
            if cancel and cancel():
                raise Cancelled("Graph evaluation cancelled")
            start = perf_counter()
            hit = False
            data = {}
            for socket, src in ports.items():
                if src:
                    value = convert(read(src), src.kind, socket.kind)
                elif socket.has_default:
                    value = np.asarray(socket.default_value, np.float32).reshape(-1)
                    value = np.broadcast_to(value, (ctx.height, ctx.width, value.size))
                else:
                    value = None
                data[socket.name] = value
            try:
                if node.bl_idname == "MaterialDesignerInput":
                    if not external or external.get(node.port) is None:
                        raise ValueError(f"Connect group input {node.port} in the parent graph")
                    port = node.outputs[0]
                    result = {port.name: resize(external[node.port], w, h, ctx.wrap, port.kind == 'ID')}
                elif node in self.groups:
                    child = replace(ctx, seed=(ctx.seed + node.child.seed) & 0x7fffffff)
                    result = self.groups[node].run(child, local_settings(node, overrides), stats,
                                                   profile, cancel, data)
                else:
                    spec = OPERATIONS[node.op]
                    params = node_settings(node, overrides)
                    image = pixels(node.image) if node.op == 'IMAGE' and node.image else None
                    local = replace(ctx, image=resize(image, w, h, ctx.wrap))
                    def compute():
                        # Profiles need individual node timing, cache keys and cancellation
                        # boundaries. Use the same kernels for supported parts of mixed graphs.
                        if node.op in _NATIVE or node.op in _SPATIAL:
                            stage = SimpleNamespace(steps={node: ports},
                                                    sinks={port.name: port for port in node.outputs})
                            result = native_fields(stage, local, overrides, external=data)
                            if result is not None:
                                return result
                        return spec.fn(local, data, params)

                    if profile:
                        result, hit = profile.operation(spec, local, data, params, compute)
                    else:
                        result = compute()
            except (ValueError, ArithmeticError, MemoryError) as error:
                raise ValueError(f"{node.name} · {error}") from error
            if profile:
                profile.timings[node.name] = (1000*(perf_counter()-start), hit)
            if stats is not None and not hit:
                stats[node.name] = stats.get(node.name, 0) + 1
            for port in node.outputs:
                if port not in readers:
                    continue
                value = result[port.name]
                if port.kind != 'MATERIAL':
                    shape = (ctx.height, ctx.width, COMPONENTS[port.kind])
                    if value.shape != shape or not np.isfinite(value).all():
                        raise ValueError(f"{node.name} returned invalid {port.name} data")
                buffers[port] = value
            del result, data
        return {name: resize(read(port), parent.width, parent.height, ctx.wrap, port.kind == 'ID')
                for name, port in self.sinks.items()}


def resize(field, w, h, wrap=True, nearest=False):
    """Sample pixel centers bilinearly. IDs always use nearest samples, including on seams."""
    if field is None:
        return None
    if isinstance(field, dict):
        return {k: resize(v, w, h, wrap) for k, v in field.items()}
    if field.ndim != 3 or not min(field.shape):
        raise ValueError("Provide a nonempty image with a channel axis")
    if field.shape[:2] == (h, w):
        return field
    rows, cols, depth = field.shape
    x = (np.arange(w, dtype=np.float64) + .5) * (cols / w)
    y = (np.arange(h, dtype=np.float64) + .5) * (rows / h)
    if nearest:
        return field[y.astype(int)[:, None], x.astype(int)]

    def indices(pos, n):
        base = np.floor(pos-.5).astype(int)
        bound = lambda i: i % n if wrap else i.clip(0, n-1)
        return bound(base), bound(base+1), (pos-.5-base).astype(np.float32)

    x0, x1, fx = indices(x, cols)
    y0, y1, fy = indices(y, rows)
    out = np.empty((h, w, depth), np.float32)
    for start in range(0, h, 64):
        slab = slice(start, start+64)
        def row(index):
            j = index[slab, None]
            return field[j, x0]*(1-fx[:, None]) + field[j, x1]*fx[:, None]
        blend = fy[slab, None, None]
        out[slab] = row(y0)*(1-blend) + row(y1)*blend
    return out


def pixels(image):
    w, h = image.size
    if not w or not h or image.channels != 4:
        raise ValueError(f"Load a readable RGBA image for {image.name}")
    result = np.empty((h, w, 4), np.float32)
    image.pixels.foreach_get(result.ravel())
    return result


def required_maps(tree):
    return Plan(tree).roles


def validate(tree):
    Plan(tree)
    return True


def evaluate(tree, width=256, height=256, *, outputs=None, overrides=None, seed=None, size=None, wrap=None,
             maps=None, source=None, budget=None, stats=None, profile=None, cancel=None):
    if isinstance(outputs, str):
        outputs = (outputs,)
    size = tree.size if size is None else size
    seed = tree.seed if seed is None else seed
    budget = tree.budget_mib << 20 if budget is None else budget
    if not all(isinstance(d, int) and 1 <= d <= 8192 for d in (width, height)):
        raise ValueError("Choose dimensions from 1 to 8192")
    if not np.isfinite(size) or size <= 0 or budget < width*height*4:
        raise ValueError("Use positive tile width and enough memory for one channel")
    ctx = Context(width, height, seed, size, tree.wrap if wrap is None else wrap,
                  maps or {}, source=source, budget=budget)
    if profile:
        profile.timings.clear()
    result = Plan(tree, outputs).run(ctx, overrides or {}, stats, profile, cancel)
    if cancel and cancel():
        raise Cancelled("Graph evaluation cancelled")
    return result


def snapshot(tree, job, width, height, **kwargs):
    """Use Material Paint request/result semantics with a graph ID as the independent owner."""
    from .material_stack_v2 import Result
    if tree.session_uid != job.material_id:
        return None
    if job.tile != 1001 or job.mip < 0 or job.quality not in {'FINAL', 'PREVIEW'} or (
            job.quality == 'FINAL' and job.mip):
        raise ValueError("Choose tile 1001 and full resolution for final output")
    width, height = max(1, width >> job.mip), max(1, height >> job.mip)
    x, y, x1, y1 = job.rect or (0, 0, width, height)
    if not (0 <= x < x1 <= width and 0 <= y < y1 <= height):
        raise ValueError("Invalid graph region")
    selected = None if job.channel == 'ALL' else (job.channel,)
    plan = Plan(tree, selected)
    fields = evaluate(tree, width, height, outputs=selected, **kwargs)
    channels = {}
    for name, field in fields.items():
        if isinstance(field, dict):
            raise ValueError("Unpack material bundles before requesting flat channels")
        region = field[y:y1, x:x1]
        alpha = region[..., 3:] if field.shape[-1] == 4 else np.ones((*region.shape[:2], 1), np.float32)
        values = region[..., :3] * alpha if field.shape[-1] == 4 else region.view()
        values.flags.writeable = alpha.flags.writeable = False
        channels[name] = values, alpha
    return Result(job, channels, (), tuple(sorted(plan.dependencies)))
