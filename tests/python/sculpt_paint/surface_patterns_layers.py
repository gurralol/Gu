# SPDX-License-Identifier: GPL-2.0-or-later
"""Procedural layers regenerate from rest without affecting manual layers."""
from pathlib import Path
import sys
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import native_sculpt as sculpt


def relief():
    mesh, basis, _, ctx = sculpt.clay_compare.setup('Clay', 'sphere', 129)
    mesh.uv_layers.remove(mesh.uv_layers.active)
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='ADD', name="Wrinkles") == {'FINISHED'}
    sculpt.line(sculpt.activate('Wrinkle'), ctx)
    manual = sculpt.positions(mesh)
    assert np.any(manual != basis.reshape(-1, 3))
    params = dict(pattern_type=1, pattern_size=.15, pattern_seed=17, height_scale=-.02)
    assert edit(action='PATTERN', **params) == {'FINISHED'}
    pores = sculpt.positions(mesh)
    assert np.max(np.abs(pores - manual)) > .005
    edit(action='UPDATE_PATTERN', pattern_seed=32, height_scale=-.02)
    assert not np.allclose(pores, sculpt.positions(mesh))
    edit(action='UPDATE_PATTERN', **params)
    np.testing.assert_allclose(sculpt.positions(mesh), pores, atol=1e-6)
    edit(action='DOWN')
    edit(action='VISIBILITY')
    np.testing.assert_allclose(sculpt.positions(mesh), manual, atol=1e-6)
    edit(action='VISIBILITY')
    edit(action='MASK')
    np.testing.assert_allclose(sculpt.positions(mesh), manual, atol=1e-6)
    edit(action='UNMASK')
    np.testing.assert_allclose(sculpt.positions(mesh), pores, atol=1e-6)
    bpy.ops.sculpt.pattern_settings()
    assert bpy.context.scene.surface_pattern.seed == 17


relief()
