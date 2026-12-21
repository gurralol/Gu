# SPDX-License-Identifier: GPL-2.0-or-later
import bpy
from bl_operators.groom import MATERIALS, set_material

strand = next(m for m in bpy.context.object.modifiers if m.type == 'STRAND')
set_material(strand, (*MATERIALS["Straight"], True))
