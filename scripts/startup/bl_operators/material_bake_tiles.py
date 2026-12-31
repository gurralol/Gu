# SPDX-License-Identifier: GPL-2.0-or-later
"""Sparse tile filtering. Never wrap between rows or average separate ID values."""
import numpy as np


def numbers(target, options):
    from .paint_stack import tile_numbers
    bound = tuple(tile_numbers(target.mat.paint_stack))
    if not options.tiles.strip():
        return bound
    try:
        selected = tuple(sorted(int(v.strip()) for v in options.tiles.split(',')))
    except ValueError:
        raise ValueError("Enter tile numbers separated by commas") from None
    if len(set(selected)) != len(selected) or not set(selected).issubset(bound):
        raise ValueError(f"{target.mat.name}: choose distinct tiles from {', '.join(map(str, bound))}")
    return selected


def resolve(pixels, role, size):
    factor = pixels.shape[0] // size
    if factor == 1:
        return pixels
    # Keep a sample's own color at partial coverage. Premultiply only while resolving.
    samples = pixels.reshape(size, factor, size, factor, 4)
    alpha = samples[..., 3]
    result = np.empty((size, size, 4), np.float32)
    result[..., 3] = alpha.mean(axis=(1, 3))
    if role in {'MATERIAL_ID', 'OBJECT_ID', 'ATTRIBUTE', 'RAY_ERRORS'}:
        # Keep categorical data exact even at shared boundaries and fractional coverage.
        blocks = samples.transpose(0, 2, 1, 3, 4).reshape(size, size, factor*factor, 4)
        scores = blocks[..., 3]
        if role == 'RAY_ERRORS':
            scores = scores + blocks[..., :2].sum(axis=-1)
        result[..., :3] = np.take_along_axis(blocks, scores.argmax(axis=2)[..., None, None], 2)[..., 0, :3]
    else:
        color = np.einsum('ijkl,ijklm->ikm', alpha, samples[..., :3])
        result[..., :3] = color / np.maximum(alpha.sum(axis=(1, 3))[..., None], 1e-10)
        if role.endswith('NORMAL'):
            vectors = result[..., :3]*2-1
            length = np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-8)
            result[..., :3] = np.where(result[..., 3:] > 0, vectors/length*.5+.5, 0)
    return result


def halo(tiles, number, width):
    """Sample an exact border from present neighbors. Gaps remain unoccupied."""
    image = tiles[number]
    size = len(image)
    result = np.zeros((size+2*width, size+2*width, *image.shape[2:]), image.dtype)
    column = (number - 1001) % 10
    parts = [(slice(0, width), slice(-width, None)),
             (slice(width, width+size), slice(None)),
             (slice(width+size, None), slice(0, width))]
    for y, (dy, sy) in enumerate(parts):
        for x, (dx, sx) in enumerate(parts):
            if 0 <= column+x-1 < 10:
                source = tiles.get(number + (y-1)*10 + (x-1))
                if source is not None:
                    result[dy, dx] = source[sy, sx]
    return result


def dilate(tiles, number, width):
    """Extend one nearest island at a time, retaining the original UV coverage in alpha."""
    size = len(tiles[number])
    width = min(width, size)
    if not width:
        return tiles[number]
    work = halo(tiles, number, width)
    extend_islands(work[..., :3], work[..., 3] > 0, width)
    return work[width:-width, width:-width].copy()


def extend_islands(pixels, covered, width=2):
    """Pad a working copy without changing any occupied texel or wrapping at the border."""
    for _ in range(width):
        if covered.all():
            return
        expanded = covered.copy()
        for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            dst = np.s_[max(dy, 0):len(covered)+min(dy, 0), max(dx, 0):len(covered)+min(dx, 0)]
            src = np.s_[max(-dy, 0):len(covered)-max(dy, 0), max(-dx, 0):len(covered)-max(dx, 0)]
            take = covered[src] & ~expanded[dst]
            np.copyto(pixels[dst], pixels[src], where=take if pixels.ndim == 2 else take[..., None])
            expanded[dst] |= take
        covered = expanded


def filter_tiles(batches, options):
    if options.padding:
        for role in set().union(*(images.keys() for images in batches.values())) - {'COVERAGE', 'RAY_ERRORS'}:
            tiles = {number: images[role] for number, images in batches.items() if role in images}
            for number in tiles:
                batches[number][role] = dilate(tiles, number, options.padding)
