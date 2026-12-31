# SPDX-FileCopyrightText: 2009-2023 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

from __future__ import annotations

# support reloading sub-modules
if "bpy" in locals():
    from importlib import reload
    _modules_loaded[:] = [reload(val) for val in _modules_loaded]
    del reload

_modules = [
    "add_mesh_torus",
    "anim",
    "animation_layers",
    "assets",
    "bone_selection_sets",
    "clip",
    "connect_to_output",
    "console",
    "constraint",
    "copy_global_transform",
    "fascia",
    "file",
    "garment",
    "geometry_nodes",
    "groom",
    "grease_pencil",
    "image",
    "image_as_planes",
    "mesh",
    "muscle",
    "node",
    "object",
    "object_align",
    "object_quick_effects",
    "object_randomize_transform",
    "paint_stack",
    "material_channels",
    "material_surface_tools",
    "material_flatten",
    "material_shelf",
    "material_browser",
    "material_bake",
    "material_workspace",
    "material_designer",
    "material_publish",
    "material_exchange",
    "presets",
    "references",
    "render",
    "rigidbody",
    "screen_play_rendered_anim",
    "sequencer",
    "spreadsheet",
    "userpref",
    "uvcalc_follow_active",
    "uvcalc_lightmap",
    "uvcalc_transform",
    "vertex_groups_modifier",
    "vertexpaint_dirt",
    "view3d",
    "world",
    "wm",
]

import bpy

if bpy.app.build_options.freestyle:
    _modules.append("freestyle")

__import__(name=__name__, fromlist=_modules)
_namespace = globals()
_modules_loaded = [_namespace[name] for name in _modules]
del _namespace


def register():
    from bpy.utils import register_class
    from . import (
        bone_selection_sets,
        copy_global_transform,
        material_browser,
        material_shelf,
        material_bake,
        material_workspace,
        material_designer,
        material_channels,
        material_surface_tools,
        paint_stack,
    )

    for mod in _modules_loaded:
        for cls in mod.classes:
            register_class(cls)

    bone_selection_sets.register()
    copy_global_transform.register()
    paint_stack.register()
    material_channels.register(True)
    material_surface_tools.register(True)
    material_shelf.register(True)
    material_browser.register(True)
    material_bake.register()
    material_designer.register(True)
    material_workspace.listen(True)


def unregister():
    from bpy.utils import unregister_class
    from . import (
        bone_selection_sets,
        copy_global_transform,
        material_browser,
        material_shelf,
        material_bake,
        material_workspace,
        material_designer,
        material_channels,
        material_surface_tools,
        paint_stack,
    )

    bone_selection_sets.unregister()
    copy_global_transform.unregister()
    material_designer.register(False)
    material_workspace.listen(False)
    material_bake.unregister()
    material_browser.register(False)
    material_shelf.register(False)
    material_surface_tools.register(False)
    material_channels.register(False)
    paint_stack.unregister()

    for mod in reversed(_modules_loaded):
        for cls in reversed(mod.classes):
            if getattr(cls, "is_registered", "bl_rna" in cls.__dict__):
                unregister_class(cls)
