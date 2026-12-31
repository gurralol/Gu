# SPDX-License-Identifier: GPL-2.0-or-later
"""Material operation declarations and CPU context, also usable outside Blender."""
from dataclasses import dataclass, field
import numpy as np


@dataclass(frozen=True)
class Context:
    width: int
    height: int
    seed: int = 0
    size: float = 1.
    wrap: bool = True
    maps: dict = field(default_factory=dict)
    image: np.ndarray | None = None
    source: np.ndarray | None = None
    budget: int = 512 << 20

    def uv(self):
        u = (np.arange(self.width, dtype=np.float32) + .5) / self.width
        v = (np.arange(self.height, dtype=np.float32) + .5) / self.height
        return np.stack(np.broadcast_arrays(u, v[:, None]), axis=-1)


@dataclass(frozen=True)
class Parameter:
    default: object
    minimum: float
    maximum: float
    unit: str
    description: str
    choices: tuple


def param(default, minimum=-1e6, maximum=1e6, unit="", description=""):
    choices = ()
    if isinstance(default, tuple):
        choices = default
        default, minimum, maximum = choices[0], 0, len(choices)-1
    elif isinstance(default, bool):
        minimum, maximum = 0, 1
    return Parameter(default, minimum, maximum, unit, description, choices)


@dataclass(frozen=True)
class Operation:
    key: str
    label: str
    category: str
    inputs: dict
    outputs: dict
    params: dict
    description: str
    fn: object


OPERATIONS = {}
COMPONENTS = dict(SCALAR=1, HEIGHT=1, MASK=1, ID=1, COLOR=4, VECTOR=3, NORMAL=3, MATERIAL=0)


def operation(key, label, category, *, outputs, inputs=None, params=None, description=""):
    def register(fn):
        if key in OPERATIONS:
            raise ValueError(f"Duplicate material operation {key}")
        options = {k: v if isinstance(v, Parameter) else param(v) for k, v in (params or {}).items()}
        for kind in [*(spec[0] for spec in (inputs or {}).values()), *outputs.values()]:
            if kind not in COMPONENTS:
                raise ValueError(f"{label} uses unknown type {kind}")
        OPERATIONS[key] = Operation(key, label, category, inputs or {}, outputs, options,
                                    description or fn.__doc__ or label, fn)
        return fn
    return register
