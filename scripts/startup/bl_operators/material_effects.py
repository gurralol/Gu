# SPDX-License-Identifier: GPL-2.0-or-later
"""Bottom-to-top layer and mask evaluation."""


def masks(inputs, layer):
    from . import material_generators
    result = None
    for effect in layer.effects:
        if not effect.enabled:
            continue
        if effect.version != 1:
            raise ValueError(f"{effect.name}: unsupported effect version")
        if effect.kind == 'GENERATOR':
            value = material_generators.evaluate(inputs, effect)
        else:
            value = inputs.signal(layer, effect)
        result = value if result is None else result * value
    return result
