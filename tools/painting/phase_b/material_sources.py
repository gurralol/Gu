# SPDX-License-Identifier: GPL-2.0-or-later
"""Typed Material Designer sources. Coordinates start at bottom-left pixel centers."""

import numpy as np

from .material_nodes import operation, param


SCALAR = ('SCALAR', 0.)
COLOR = ('COLOR', (0., 0., 0., 1.))
MASK = ('MASK', 1.)
VECTOR = ('VECTOR', (0., 0., 0.))


def reserve(ctx, permanent, scratch=0):
    """Estimate working bytes per pixel, returning a safe stripe height for local temporaries."""
    available = ctx.budget - permanent * ctx.width * ctx.height
    if available < ctx.width * scratch:
        raise ValueError("Insufficient memory budget. Reduce the graph resolution or raise the evaluation budget")
    return min(ctx.height, 128, available // (ctx.width * scratch)) if scratch else ctx.height


def stripes(ctx, permanent, scratch):
    batch = reserve(ctx, permanent, scratch)
    for start in range(0, ctx.height, batch):
        yield slice(start, min(start + batch, ctx.height))


def finite(value):
    arr = np.asarray(value, dtype=np.float32)
    if not np.isfinite(arr).all():
        raise ValueError("Expected finite input and output values")
    return arr


def constant(ctx, value):
    data = finite(value).reshape(-1)
    return np.broadcast_to(data, (ctx.height, ctx.width, len(data)))


@operation('CONSTANT', "Constant", "Sources", outputs={'Value': 'SCALAR'}, params={'Value': 0.},
           description="Set a constant signed value over the whole graph")
def number(ctx, inputs, params):
    return {'Value': constant(ctx, params['Value'])}


@operation('COLOR', "Uniform Color", "Sources", outputs={'Color': 'COLOR'},
           params={'R': 1., 'G': 1., 'B': 1., 'A': param(1., 0., 1.)},
           description="Set a linear RGB color and separate alpha")
def color(ctx, inputs, params):
    return {'Color': constant(ctx, [params[key] for key in 'RGBA'])}


def _image(ctx, image, message, *, nearest=False):
    if image is None:
        raise ValueError(message)
    data = finite(image)
    if data.ndim != 3 or data.shape[2] != 4 or not min(data.shape[:2]):
        raise ValueError("Expected RGBA data")
    if data.shape[:2] == (ctx.height, ctx.width):
        return data
    reserve(ctx, 16, 300)
    result = np.empty((ctx.height, ctx.width, 4), dtype=np.float32)
    u = (np.arange(ctx.width, dtype=np.float32)+.5)/ctx.width
    for rows in stripes(ctx, 16, 300):
        v = (np.arange(rows.start, rows.stop, dtype=np.float32)[:, None]+.5)/ctx.height
        result[rows] = sample(data, np.stack(np.broadcast_arrays(u, v), axis=-1), ctx.wrap, nearest)
    return result


@operation('IMAGE', "Image", "Sources", outputs={'Color': 'COLOR'},
           description="Read this node's image in linear color at the graph resolution")
def image(ctx, inputs, params):
    return {'Color': _image(ctx, ctx.image, "Choose an image for this node")}


@operation('SOURCE', "Source Image", "Sources", outputs={'Color': 'COLOR'},
           description="Use the current paint input when the graph acts as a filter")
def source(ctx, inputs, params):
    return {'Color': _image(ctx, ctx.source, "Supply the source image or apply this graph as a filter")}


@operation('UV', "UV", "Sources", outputs={'UV': 'VECTOR'},
           description="U and V at pixel centers, with zero Z")
def uv(ctx, inputs, params):
    result = np.zeros((ctx.height, ctx.width, 3), np.float32)
    result[..., :2] = ctx.uv()
    return {'UV': result}


@operation('COORDINATES', "Coordinates", "Sources", outputs={'Position': 'VECTOR'},
           params={'Space': ('PHYSICAL', 'PIXEL', 'CENTERED')},
           description="Pixel centers, centered UV or meters measured from the lower left")
def coordinates(ctx, inputs, params):
    position = uv(ctx, inputs, params)['UV']
    plane = position[..., :2]
    match params['Space']:
        case 'PHYSICAL':
            plane *= (ctx.size, ctx.size*ctx.height/ctx.width)
        case 'PIXEL':
            plane *= (ctx.width, ctx.height)
        case 'CENTERED':
            plane -= .5
    return {'Position': finite(position)}


_MAPS = ('AO', 'CURVATURE', 'CAVITY', 'COVERAGE', 'POSITION', 'NORMAL', 'WORLD_NORMAL',
         'BENT_NORMAL', 'THICKNESS', 'HEIGHT', 'DISPLACEMENT', 'MATERIAL_ID', 'OBJECT_ID',
         'ATTRIBUTE', 'SCULPT_MASK', 'SCULPT_RELIEF', 'SCULPT_COLOR', 'LIGHT')


@operation('MESH_MAP', "Mesh Map", "Sources", outputs={'Color': 'COLOR', 'Value': 'SCALAR'},
           params={'Role': _MAPS}, description="Read a mesh bake. Value returns the first channel")
def mesh_map(ctx, inputs, params):
    role = params['Role']
    data = _image(ctx, ctx.maps.get(role), f"Bake or bind the {role} map for this graph",
                  nearest=role in {'OBJECT_ID', 'MATERIAL_ID'})
    return {'Color': data, 'Value': data[..., :1]}


@operation('REMAP', "Remap", "Math", inputs={'Value': SCALAR}, outputs={'Value': 'SCALAR'},
           params={'FromMin': 0., 'FromMax': 1., 'ToMin': 0., 'ToMax': 1., 'Clamp': True},
           description="Change a numeric range, including reversed endpoints")
def remap(ctx, inputs, params):
    width = params['FromMax']-params['FromMin']
    if width == 0:
        raise ValueError("Set distinct From Min and From Max values")
    value = (finite(inputs['Value'])-params['FromMin'])/width
    if params['Clamp']:
        np.clip(value, 0, 1, out=value)
    return {'Value': finite(params['ToMin'] + value*(params['ToMax']-params['ToMin']))}


@operation('CLAMP', "Clamp", "Math", inputs={'Value': SCALAR}, outputs={'Value': 'SCALAR'},
           params={'Min': 0., 'Max': 1.}, description="Limit a value to the selected interval")
def clamp(ctx, inputs, params):
    if params['Max'] < params['Min']:
        raise ValueError("Maximum must be at least the minimum")
    return {'Value': np.clip(finite(inputs['Value']), params['Min'], params['Max'])}


_BINARY = {'ADD': np.add, 'SUBTRACT': np.subtract, 'MULTIPLY': np.multiply, 'DIVIDE': np.divide,
           'POWER': np.power, 'MIN': np.minimum, 'MAX': np.maximum, 'MODULO': np.remainder}
_UNARY = {'FRACT': lambda a: a - np.floor(a), 'ABS': np.abs, 'SIN': np.sin, 'COS': np.cos, 'SQRT': np.sqrt,
          'FLOOR': np.floor, 'CEIL': np.ceil}


@operation('MATH', "Math", "Math", inputs={'A': SCALAR, 'B': ('SCALAR', 1.)}, outputs={'Value': 'SCALAR'},
           params={'Operation': (*_BINARY, *_UNARY)}, description="Combine two numbers or apply a function to A")
def math_node(ctx, inputs, params):
    op = params['Operation']
    a, b = finite(inputs['A']), finite(inputs['B'])
    try:
        with np.errstate(divide='raise', invalid='raise', over='raise'):
            value = _UNARY[op](a) if op in _UNARY else _BINARY[op](a, b)
    except FloatingPointError as error:
        if op in {'DIVIDE', 'MODULO'} and np.any(b == 0):
            raise ValueError("B contains zero. Choose a nonzero divisor") from error
        raise ValueError(f"Check the domain and magnitude of the {op} operands") from error
    return {'Value': finite(value)}


@operation('VECTOR_MATH', "Vector Math", "Math", inputs={'A': VECTOR, 'B': VECTOR},
           outputs={'Vector': 'VECTOR', 'Value': 'SCALAR'},
           params={'Operation': ('ADD', 'SUBTRACT', 'MULTIPLY', 'CROSS', 'DOT', 'NORMALIZE', 'LENGTH')},
           description="Value returns the vector length, or the dot product in Dot mode")
def vector_math(ctx, inputs, params):
    a, b = finite(inputs['A']), finite(inputs['B'])
    op = params['Operation']
    vector = _BINARY[op](a, b) if op in _BINARY else np.cross(a, b) if op == 'CROSS' else a
    if op == 'DOT':
        value = np.sum(a*b, axis=-1, keepdims=True)
    else:
        value = np.linalg.norm(vector, axis=-1, keepdims=True)
        if op == 'NORMALIZE':
            vector = np.divide(vector, value, out=np.zeros_like(vector), where=value > 0)
    return {'Vector': finite(vector), 'Value': finite(value)}


@operation('COMPARE', "Compare", "Math", inputs={'A': SCALAR, 'B': ('SCALAR', .5)}, outputs={'Mask': 'MASK'},
           params={'Operation': ('GREATER', 'LESS', 'EQUAL', 'NOT_EQUAL'), 'Tolerance': param(.00001, 0., 1.)},
           description="Compare two values to make a binary mask")
def compare(ctx, inputs, params):
    a, b = finite(inputs['A']), finite(inputs['B'])
    op = params['Operation']
    if op in {'GREATER', 'LESS'}:
        mask = a > b if op == 'GREATER' else a < b
    else:
        mask = np.abs(a-b) <= params['Tolerance']
        if op == 'NOT_EQUAL':
            mask = ~mask
    return {'Mask': mask.astype(np.float32)}


@operation('SWITCH', "Switch", "Math", inputs={'False': SCALAR, 'True': ('SCALAR', 1.)},
           outputs={'Value': 'SCALAR'}, params={'Switch': False},
           description="Choose one of two scalar inputs for the whole graph")
def switch(ctx, inputs, params):
    return {'Value': finite(inputs['True' if params['Switch'] else 'False'])}

# Register related operation families after the shared helpers above are defined.
from . import material_shapes  # noqa: E402, F401
from .material_transforms import sample  # noqa: E402, F401
from .material_noise import channel_pattern  # noqa: E402, F401
from . import material_distribution  # noqa: E402, F401
from . import material_tone  # noqa: E402, F401
from . import material_motifs  # noqa: E402, F401
