# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

import bpy

modifier = next(md for md in bpy.context.object.modifiers if md.type == 'LIQUID')
modifier.density = 1025.0
modifier.viscosity = 0.0011
modifier.surface_tension = 0.074
