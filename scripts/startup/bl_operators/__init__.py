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
    "surface_patterns",
    "material_native",
    "paint_library",
    "material_workspace",
    "paint_palette",
    "paint_images",
    "paint_surface",
    "paint_export",
    "paint_packs",
    "paint_shelf",
    "paint_own",
    "paint_styles",
    "paint_view",
    "portable_copy",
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
        material_native,
        material_workspace,
        paint_strokes,
        paint_sets,
        paint_limit,
        paint_transfer,
        paint_export,
        paint_packs,
        paint_shelf,
        paint_own,
        paint_view,
        paint_bake,
        paint_surface,
        surface_patterns,
    )

    for mod in _modules_loaded:
        for cls in mod.classes:
            register_class(cls)

    bone_selection_sets.register()
    copy_global_transform.register()
    surface_patterns.register()
    material_native.register()
    paint_surface.register()
    paint_strokes.register()
    paint_sets.register()
    paint_limit.register()
    paint_transfer.register()
    paint_export.register()
    paint_shelf.register()
    paint_view.register()
    paint_bake.register()
    material_workspace.listen(True)


def unregister():
    from bpy.utils import unregister_class
    from . import (
        bone_selection_sets,
        copy_global_transform,
        material_native,
        material_workspace,
        paint_strokes,
        paint_sets,
        paint_limit,
        paint_transfer,
        paint_export,
        paint_packs,
        paint_shelf,
        paint_own,
        paint_view,
        paint_bake,
        paint_surface,
        surface_patterns,
    )

    bone_selection_sets.unregister()
    copy_global_transform.unregister()
    material_workspace.listen(False)
    paint_strokes.unregister()
    paint_sets.unregister()
    paint_limit.unregister()
    paint_transfer.unregister()
    paint_export.unregister()
    paint_shelf.unregister()
    paint_view.unregister()
    paint_bake.unregister()
    paint_surface.unregister()
    material_native.unregister()
    surface_patterns.unregister()

    for mod in reversed(_modules_loaded):
        for cls in reversed(mod.classes):
            if getattr(cls, "is_registered", "bl_rna" in cls.__dict__):
                unregister_class(cls)
