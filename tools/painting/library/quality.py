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
