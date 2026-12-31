# SPDX-License-Identifier: GPL-2.0-or-later
"""Numerical checks for catalog authoring. Structural failures cannot be waived."""
import numpy as np


def audit(maps, *, tiles=None, exceptions=None):
    """Check normalized channel arrays, keyed by (role, UDIM). Record artistic decisions."""
    expected = set(tiles if tiles is not None else (number for _, number in maps))
    waived = exceptions or {}
    errors, flags, accepted = [], [], []
    dimensions = None
    if not maps or not expected or any(type(n) is not int or n < 1001 or n > 2000 for n in expected):
        errors.append("Provide maps and valid tile numbers")
    for role in sorted({key[0] for key in maps}):
        actual = {t for r, t in maps if r == role}
        if actual != expected:
            errors.append(f"{role}: missing {sorted(expected - actual)}, unexpected {sorted(actual - expected)}")
    for (role, tile), array in sorted(maps.items()):
        key = f'{role}.{tile}'
        values = np.asarray(array)
        vector = role in {'color', 'emission', 'normal'}
        components = values.shape[2] if values.ndim == 3 else 1
        if not values.size or values.ndim not in {2, 3} or components not in ((3, 4) if vector else (1,)):
            errors.append(f"{key}: empty or incorrect channel count")
            continue
        if dimensions is None:
            dimensions = values.shape[:2]
        if dimensions != values.shape[:2]:
            errors.append(f"{key}: dimensions do not match {dimensions}")
        if not np.isfinite(values).all():
            errors.append(f"{key}: nonfinite samples")
            continue
        if components == 4 or role == 'opacity':
            alpha = values[:, :, 3] if components == 4 else values
            if alpha.min() < 0 or alpha.max() > 1:
                errors.append(f"{key}: invalid alpha")
            if not np.any(alpha > 0):
                errors.append(f"{key}: no visible pixels")
            if components == 4:
                values = values[:, :, :3]

        def flag(code):
            marker = key + '/' + code
            explanation = waived.get(marker)
            if isinstance(explanation, str) and explanation.strip():
                accepted.append(dict(check=marker, reason=explanation))
            else:
                flags.append(marker)

        if role == 'normal':
            if np.std(values, axis=(0, 1)).max() < .001:
                flag('flat-normal')
            if np.max(np.abs(np.linalg.norm(values*2-1, axis=2)-1.)) > .05:
                flag('non-unit')
        if role == 'roughness' and (np.mean(values < .03) > .9 or np.mean(values > .97) > .9):
            flag('roughness-extreme')
        if role == 'metallic' and np.mean((values > .15) & (values < .85)) > .6:
            flag('mostly-partial-metal')
        if role not in {'emission', 'height'} and (values.min() < 0 or values.max() > 1):
            flag('out-of-range')
        if role not in {'metallic', 'opacity', 'mask', 'emission'} and np.mean((values <= 0) | (values >= 1)) > .1:
            flag('clipped')
        if not np.any(values):
            flag('empty')
    return dict(errors=errors, review=flags, exceptions=accepted)


def seams(channel, tiling='XY'):
    """Contrast the gradient crossing each repeated edge with gradients inside the tile."""
    if tiling not in {'X', 'Y', 'XY', 'NONE'}:
        raise ValueError("Choose X, Y, XY or NONE")
    array = np.asarray(channel, dtype=np.float32)
    if min(array.shape[:2]) < 4 or not np.isfinite(array).all():
        raise ValueError("Need at least four finite texels per axis")
    result = {}
    for axis, key in enumerate('YX'):
        if key not in tiling:
            continue
        moved = np.moveaxis(array, axis, 0)
        diffs = np.diff(moved, axis=0)
        strips = np.sqrt(np.mean(diffs.reshape(len(diffs), -1)**2, axis=1))
        interior = float(np.quantile(strips, .95))
        edge = float(np.sqrt(np.mean((moved[-1]-moved[0])**2)))
        result[key] = dict(edge=edge, interior=interior, review=edge > max(1/255, 1.65*interior))
    return result


def repeat(array, count, size):
    """Repeat about the tile center with wrap-aware bilinear filtering."""
    source = np.asarray(array)
    def axis(n):
        pos = (((np.arange(size)+.5)/size-.5)*count+.5)*n-.5
        index = np.floor(pos).astype(int)
        return index % n, (index+1) % n, (pos-index).astype(np.float32)
    a, b, fy = axis(source.shape[0])
    c, d, fx = axis(source.shape[1])
    fy = fy[:, None]
    if source.ndim == 3:
        fy, fx = fy[..., None], fx[..., None]
    return ((source[a[:, None], c]*(1-fx) + source[a[:, None], d]*fx)*(1-fy) +
            (source[b[:, None], c]*(1-fx) + source[b[:, None], d]*fx)*fy)


def grazing(height, count=3., *, size=1024, tile_width=.2, relief=.002):
    """Orthographic height-field render, linear Lambertian + fill. Distances are in meters."""
    if height.ndim != 2 or min(tile_width, count, size) <= 0:
        raise ValueError("Select positive dimensions and one height channel")
    tiled = repeat(height, count, size)
    dy, dx = np.gradient(tiled*(relief*size/(tile_width*count)))
    light = np.array([-.91, .33, .24])
    light /= np.linalg.norm(light)
    strength = (light[2]-dx*light[0]-dy*light[1])/np.sqrt(dx*dx+dy*dy+1)
    pixels = np.sqrt(np.clip(.038 + np.maximum(0, strength), 0, 1))
    return np.repeat(pixels[:, :, None], 3, axis=2)


def graph_signature(tree):
    """Fingerprint operations, grouped subgraphs and linked sockets independent of labels and positions."""
    import hashlib

    def digest(value):
        return hashlib.sha256(repr(value).encode('utf-8')).hexdigest()
    if not tree:
        return None
    signals = {
        n: digest((n.bl_idname, getattr(n, 'operation', ''), getattr(n, 'blend_type', ''),
                   graph_signature(getattr(n, 'node_tree', None))))
        for n in tree.nodes
    }
    incoming = {n: [] for n in signals}
    for link in tree.links:
        incoming[link.to_node].append((link.to_socket.identifier, link.from_socket.identifier, link.from_node))
    # Bound iterations even for graphs that contain feedback.
    for _ in range(min(32, len(signals))):
        signals = {n: digest((signature, sorted((to, src, signals[other]) for to, src, other in incoming[n])))
                   for n, signature in signals.items()}
    return digest(sorted(signals.values()))


def impression(image):
    """Exposure-independent spatial signature from area averages and gradients."""
    image = np.asarray(image, dtype=np.float32)
    if image.ndim == 3:
        image = image[:, :, :3] @ np.array([.2126, .7152, .0722], dtype=np.float32)
    h, w = image.shape
    if h < 32 or w < 32 or not np.isfinite(image).all():
        raise ValueError("Provide a finite review image of at least 32 px")
    # A single level can alias an 8-repeat weave to the same averages as a checker.
    levels = []
    for n in (32, 64):
        if min(h, w) < n:
            data = repeat(image, 1, n)
        else:
            data = image[:h//n*n, :w//n*n].reshape(n, h//n, n, w//n).mean(axis=(1, 3))
        data -= data.mean()
        grad = np.hypot(*np.gradient(data))
        levels.extend(field.ravel()/max(np.linalg.norm(field), 1e-6) for field in (data, grad))
    return np.concatenate(levels)/np.float32(np.sqrt(2))


def comparisons(samples):
    """Report exact duplicates, trivial variants and similarity groups. Never auto-approve a pair."""
    import itertools
    rejections, edges = [], []
    parent = {uid: uid for uid in samples}

    def cluster(uid):
        while parent[uid] != uid:
            uid = parent[uid]
        return uid

    for left, right in itertools.combinations(sorted(samples), 2):
        a, b = samples[left], samples[right]
        if a['digest'] == b['digest']:
            rejections.append((left, right, 'identical payload'))
            continue
        if a['kind'] != b['kind']:
            continue
        common = set(a['seeds']) & set(b['seeds'])
        if not common:
            continue
        distances = [float(np.linalg.norm(a['seeds'][s]-b['seeds'][s])) for s in common]
        graph = a['graph'] is not None and a['graph'] == b['graph']
        if max(distances) < .006 and (len(common) >= 2 or graph):
            rejections.append((left, right, 'same structure after color normalization'))
        elif max(distances) < (.27 if graph else .16):
            edges.append(dict(pair=[left, right], score=max(distances), same_graph=graph))
            parent[cluster(left)] = cluster(right)
    groups = {}
    for uid in sorted(samples):
        groups.setdefault(cluster(uid), []).append(uid)
    return dict(rejected=rejections, comparisons=edges, review=[v for v in groups.values() if len(v) > 1])
