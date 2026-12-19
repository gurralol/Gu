# SPDX-License-Identifier: GPL-2.0-or-later

"""Check File > New > BlendPhys and switching back to the General template."""

import bpy


def layout_state():
    context = bpy.context
    assert context.workspace.name == "Layout"
    view = next(area.spaces.active for area in context.screen.areas if area.type == 'VIEW_3D')
    return (
        context.mode,
        context.object.name,
        sorted(obj.name for obj in context.scene.objects),
        sorted(area.ui_type for area in context.screen.areas),
        view.shading.type,
        view.show_region_ui,
        view.show_region_toolbar,
        view.region_3d.view_distance,
        tuple(view.region_3d.view_rotation),
    )


def load(template):
    assert bpy.ops.wm.read_homefile(use_factory_startup=True, app_template=template) == {'FINISHED'}
    assert bpy.context.preferences.app_template == template


load("")
general = layout_state()
original_tabs = set(bpy.data.workspaces.keys())
load("BlendPhys")
assert layout_state() == general
workspaces = bpy.data.workspaces
assert set(workspaces.keys()) == {"Layout", "Model", "Sculpt", "Paint", "Animate", "Simulate", "Render"}
for name, mode in (("Model", 'EDIT'), ("Sculpt", 'SCULPT'), ("Paint", 'TEXTURE_PAINT'),
                   ("Animate", 'OBJECT'), ("Simulate", 'OBJECT'), ("Render", 'OBJECT')):
    assert workspaces[name].object_mode == mode, name


def editors(name):
    return {area.ui_type for area in workspaces[name].screens[0].areas}


assert {'UV', 'VIEW_3D'} <= editors("Model")
assert {'IMAGE_EDITOR', 'VIEW_3D'} <= editors("Paint")
assert 'DOPESHEET' in editors("Animate")
assert {'VIEW_3D', 'TIMELINE', 'OUTLINER'} <= editors("Simulate")
assert {'VIEW_3D', 'IMAGE_EDITOR', 'CompositorNodeTree'} <= editors("Render")
load("")
assert layout_state() == general and set(bpy.data.workspaces.keys()) == original_tabs
