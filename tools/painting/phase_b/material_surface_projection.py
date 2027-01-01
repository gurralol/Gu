# SPDX-License-Identifier: GPL-2.0-or-later
"""Physical decals and camera projections into a mesh's visible UV texels."""

import math

import numpy as np

from . import material_mapping, material_surface_mesh as surf, material_surface_paths as paths


def linear(image):
    if not image or image.is_missing or image.source == 'TILED':
        raise ValueError("Choose an available single source image")
    data = surf.pixels(image, 1001)
    rgb, alpha = data[..., :3], data[..., 3:]
    if not image.is_float and image.colorspace_settings.name == 'sRGB':
        rgb[:] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    elif image.is_float and image.alpha_mode == 'PREMUL':
        np.divide(rgb, alpha, out=rgb, where=alpha > 0)
    if not np.all(np.isfinite(data)):
        raise ValueError("Choose a finite image")
    return data


def sample(image, uv):
    select = ((uv >= 0.) & (uv <= 1.)).all(axis=1)
    values = material_mapping.sample(image, uv[select], 'CLAMP')
    return select, values


def axes(surface, handles, options):
    if not 1 <= len(handles) <= 2:
        raise ValueError("Pick a center and an optional right-edge handle")
    hit = paths.anchor(surface, handles[0])
    point, normal = np.array(hit['point']), np.array(hit['normal'])
    width = options['width']
    u, v = paths.frame(normal)
    if len(handles) > 1:
        delta = paths.position(surface, handles[1])-point
        tangent = delta - delta.dot(normal)*normal
        u = paths.unit(tangent)
        v = np.cross(normal, u)
        width = 2*np.linalg.norm(tangent)
    angle = options['rotation']
    u = math.cos(angle)*u+math.sin(angle)*v
    return point, u, np.cross(normal, u), normal, width


def paint_decal(surface, stack, tile, handles, options):
    image = options['_pixels']
    origin, u, v, normal, width = axes(surface, handles, options)
    width *= options['scale']
    height = width * image.shape[0] / image.shape[1]
    extent = math.hypot(width, height)*.5 + options['depth']
    bounds = origin-extent, origin+extent
    result = np.zeros((stack.resolution, stack.resolution, 4), np.float32)
    for y, x, pos, face, tri in paths.fragments(surface, stack, tile, bounds):
        dot = face.dot(normal)
        if dot < math.cos(options['angle']):
            continue
        rel = pos-origin
        depth = rel @ normal
        select = np.abs(depth) <= options['depth']
        if not select.any():
            continue
        rel = rel[select].copy()
        if options['wrap'] and .001 < dot < .99999:
            # Approximate the arc along the bend while retaining cylindrical axial distances.
            direction = paths.unit(face-dot*normal)
            theta = math.acos(dot)
            rel += np.outer(rel @ direction, direction)*(theta/math.sin(theta)-1)
        uv = np.column_stack((rel @ u/width, rel @ v/height))+.5
        use, values = sample(image, uv)
        row, col = y[select][use], x[select][use]
        result[row, col] = values
    return {'coverage': result[..., 3], 'pigment': result[..., :3]}


def projection_plane(image_size, view, opts):
    width, height = view['size']
    x, y = image_size
    scale = min(width, height)*opts['scale']/max(x, y)
    c, s = math.cos(opts['rotation']), math.sin(opts['rotation'])
    axes = np.array(((c, -s), (s, c))) @ np.diag((x*scale, y*scale))
    if opts['flip_x']:
        axes[:, 0] *= -1
    if opts['flip_y']:
        axes[:, 1] *= -1
    return np.asarray(view['center'])*view['size'], axes


def paint_projection(surface, stack, tile, handles, options):
    from mathutils import Vector
    if len(handles) != 1 or 'matrix' not in handles[0]:
        raise ValueError("Position the projector in a 3D View")
    view = handles[0]
    matrix = np.asarray(view['matrix'])
    inverse = np.linalg.inv(matrix)
    image = options['_pixels']
    center, axes = projection_plane((image.shape[1], image.shape[0]), view, options)
    transform = np.linalg.inv(axes).T
    output = np.zeros((stack.resolution, stack.resolution, 4), np.float32)
    for y, x, pos, face, tri in paths.fragments(surface, stack, tile):
        clip = pos @ matrix[:, :3].T + matrix[:, 3]
        valid = (clip[:, 3] > 1e-8) & (np.abs(clip[:, :3]) <= clip[:, 3:]).all(axis=1)
        if not valid.any():
            continue
        ndc = clip[valid, :3]/clip[valid, 3:]
        screen = (ndc[:, :2]+1.)*np.asarray(view['size'])*.5
        use, values = sample(image, (screen-center) @ transform+.5)
        if not len(values):
            continue
        # Reject backfaces and texels occluded by this same texture set.
        origins = ndc[use, :2] @ inverse[:, :2].T - inverse[:, 2] + inverse[:, 3]
        origins = origins[:, :3] / origins[:, 3:]
        rays = origins - pos[valid][use]
        front = rays @ face > 0
        for i in np.flatnonzero(front):
            ray = Vector(rays[i])
            distance = ray.length
            ray.normalize()
            offset = max(distance*1e-6, 1e-6)
            point = Vector(origins[i]) - ray*(distance-offset)
            if surface.bvh.ray_cast(point, ray, distance)[0] is not None:
                front[i] = False
        output[y[valid][use][front], x[valid][use][front]] = values[front]
    if options['stencil']:
        alpha = np.clip(output[..., :3] @ np.array((.2126, .7152, .0722), np.float32), 0., 1.)
        if options['invert']:
            alpha = 1-alpha
        return {'coverage': output[..., 3]*alpha}
    return {'coverage': output[..., 3], 'pigment': output[..., :3]}
