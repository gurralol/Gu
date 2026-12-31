# SPDX-License-Identifier: GPL-2.0-or-later
"""Fixed-offset material clone from a packed, immutable source snapshot."""
from collections import defaultdict

from mathutils import Vector
import numpy as np

from . import material_channels, material_flatten, paint_stack
from . import material_surface_mesh as surf, material_surface_paths as paths


def tangent_frame(surface, tri):
    """Orthonormal UV frame retaining the sign of a mirrored island."""
    uv = surf.uv_points(surface.mesh, tri)
    a, b, c = (np.array(surface.coords[i]) for i in tri.vertices)
    tangent = np.array((uv[1]-uv[0], uv[2]-uv[0]))
    if abs(np.linalg.det(tangent)) < 1e-10:
        raise ValueError("Restore a nondegenerate UV mapping for normal transfer")
    du, dv = np.linalg.solve(tangent, (b-a, c-a))
    n = paths.unit(np.cross(b-a, c-a))
    u = paths.unit(du)
    v = np.cross(n, u)
    return np.array((u, v if dv @ v > 0 else -v, n))


def snapshot(stack, name, layer):
    if layer and layer.get('gu_clone_name') == name:
        return {key[9:]: layer[key] for key in layer.keys()
                if key.startswith("gu_clone_") and key != 'gu_clone_name'}, False
    matches = [l for l in stack.layers if l.name == name] if name else [stack.active]
    if len(matches) != 1 or matches[0] == layer:
        raise ValueError("Choose one uniquely named source layer other than the clone")
    original = matches[0]
    images, _ = material_flatten.raster_images(stack, original)
    item = original.material_outputs.get('normal')
    if item and item.enabled:
        normals = paint_stack.new_canvas(stack, original.name + " Normal Snapshot", floating=True)
        for tile in paint_stack.tile_numbers(stack):
            field = np.ones((stack.resolution, stack.resolution, 4), np.float32)
            field[..., :3] = material_channels._source(item, stack, tile)*.5+.5
            field[..., 3] = item.amount
            paint_stack.tile_buffer(normals, tile).pixels.foreach_set(field.ravel())
        normals.update()
        normals.pack()
        images['normal'] = normals
    return images, True


def sweep(surface, dest, stack, tile, opts):
    if len(dest) > 1:
        path, length = paths.curve(surface, dest, dict(opts, smooth=False, closed=False))
        return paths.ribbons(surface, path, length, stack, tile,
                             dict(opts, closed=False, profile='CONSTANT', cap='ROUND', spacing=1., taper=0., stripe=False))
    origin = paths.position(surface, dest[0])
    point = paths.anchor(surface, dest[0])
    radius = opts['width']*.5
    output = np.zeros((stack.resolution, stack.resolution), np.float32)
    for y, x, pos, normal, _ in paths.fragments(surface, stack, tile, (origin-radius, origin+radius)):
        if normal @ point['normal'] > .05:
            output[y, x] = np.clip((1-np.linalg.norm(pos-origin, axis=1)/radius)*10, 0., 1.)
    return output


def paint_clone(surface, stack, tile, handles, options):
    if len(handles) < 2:
        raise ValueError("Pick a source point, then a destination")
    first = paths.anchor(surface, handles[0])
    second = paths.anchor(surface, handles[1])
    origin, target = np.array(first['point']), np.array(second['point'])
    turn = Vector(second['normal']).rotation_difference(Vector(first['normal']))
    rotation = np.array(turn.to_matrix())
    footprint = sweep(surface, handles[1:], stack, tile, options)
    size = footprint.shape
    snapshot = options['_snapshot']
    fields = {key: np.zeros((*size, 4), np.float32) for key in snapshot}
    if 'normal' in fields:
        fields['normal'][..., :3] = (.5, .5, 1.)
    samples = {}
    for y, x, pos, normal, dest in paths.fragments(surface, stack, tile):
        use = footprint[y, x] > 0
        if not use.any():
            continue
        coords = origin + (pos[use]-target) @ rotation.T
        row, col = y[use], x[use]
        grouped = defaultdict(list)
        for i, co in enumerate(coords):
            point, _, index, _ = surface.bvh.find_nearest(Vector(co), options['width']*.5)
            if point is not None:
                grouped[index].append((i, point[:]))
        for index, hits in grouped.items():
            src = surface.triangles[index]
            a, b, c = (np.array(surface.coords[i]) for i in src.vertices)
            indices, points = zip(*hits)
            indices = list(indices)
            uv = surf.uv_points(surface.mesh, src)
            t = (np.asarray(points)-a) @ np.linalg.pinv(np.array((b-a, c-a)))
            p = uv[0] + t @ (uv[1:]-uv[0])
            nums = 1001 + np.floor(p[:, 0]).astype(int) + 10*np.floor(p[:, 1]).astype(int)
            for number in np.unique(nums):
                if number not in paint_stack.tile_numbers(stack):
                    continue
                if number not in samples:
                    samples[number] = {key: surf.pixels(image, int(number)) for key, image in snapshot.items()}
                data = samples[number]
                select = nums == number
                px, py = ((p[select] % 1.)*len(data['color'])).astype(int).T
                rs, cs = row[indices][select], col[indices][select]
                for key, pixels in data.items():
                    value = pixels[py, px]
                    if key == 'normal':
                        # Source tangent → world → destination world → destination tangent.
                        basis = tangent_frame(surface, src) @ rotation @ tangent_frame(surface, dest).T
                        value[:, :3] = ((value[:, :3]*2-1) @ basis)*.5+.5
                    fields[key][rs, cs] = value
    signal = fields['signal'][..., 3]
    for key in paint_stack.CHANNELS:
        weight = fields[key][..., 3]
        np.divide(weight, signal, out=weight, where=signal > 0)
    fields['coverage'] = signal*footprint
    fields['signal'][..., 3] = 1.
    return fields
