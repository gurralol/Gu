# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in a disposable factory window with --enable-event-simulate -p 0 0 1280 940."""
from pathlib import Path
import sys
import tempfile
import traceback

import bpy
from bl_operators.material_shelf import register_library

sys.path.insert(0, str(Path(__file__).parent))
from shelf import make_pack

folder = tempfile.TemporaryDirectory()
custom = '--' in sys.argv and sys.argv[-1] == 'custom'
pilot = Path(sys.argv[-1]) if '--' in sys.argv and not custom else None


def step(callback, interval=.75):
    def go():
        try:
            callback()
        except BaseException:
            traceback.print_exc()
            folder.cleanup()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(go, first_interval=interval)


def viewport():
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return bpy.context.temp_override(area=area, region=region)


def event(kind, value='NOTHING', **kwargs):
    bpy.context.window.event_simulate(type=kind, value=value, **kwargs)


def start():
    event('ESC', 'PRESS')
    event('ESC', 'RELEASE')
    step(setup)


def setup():
    with viewport():
        obj = bpy.context.object
        obj.active_material.paint_stack.resolution = 128
        if custom:
            from bl_operators.material_smart import save
            original = obj.active_material
            bpy.ops.material.apply_steel()
            saved = save(bpy.context, Path(folder.name), "Weathered Local", "smart")
            obj.active_material = original
        bpy.ops.material.paint_stack_setup()
        bpy.ops.paint.texture_paint_toggle()
        bpy.ops.material.paint_stack_select()
        root = pilot or Path(folder.name)
        if custom:
            root = saved.parents[2]
        elif not pilot:
            make_pack(root)
        register_library(bpy.context, root)
        bpy.ops.ed.undo_push(message="Before using the material shelf")
    event('MOUSEMOVE', x=580, y=715)
    step(show)


def show():
    with viewport():
        assert bpy.ops.wm.call_asset_shelf_popover('INVOKE_DEFAULT', name='VIEW3D_AST_material_paint') == {'INTERFACE'}
    step(search if pilot or custom else click)


def click():
    event('MOUSEMOVE', x=293, y=705)
    event('LEFTMOUSE', 'PRESS', x=293, y=705)
    event('LEFTMOUSE', 'RELEASE', x=293, y=705)
    step(verify)


def verify():
    assert bpy.context.tool_settings.image_paint.brush.name == "Steel Draw"
    print("PASS material shelf brush click", flush=True)
    bpy.ops.wm.quit_blender()


def search():
    for ch in 'weather':
        event(ch.upper(), 'PRESS', unicode=ch)
        event(ch.upper(), 'RELEASE')
    step(lambda: begin_drag(cancel=True))


def begin_drag(cancel):
    event('MOUSEMOVE', x=293, y=705)
    event('LEFTMOUSE', 'PRESS', x=293, y=705)
    step(lambda: drag(cancel))


def drag(cancel):
    assert len(bpy.context.object.active_material.paint_stack.layers) == 1
    event('MOUSEMOVE', x=301, y=658)
    event('MOUSEMOVE', x=512, y=454)
    step(lambda: release(cancel))


def release(cancel):
    assert len(bpy.context.object.active_material.paint_stack.layers) == 1
    assert any(op.bl_idname == "MATERIAL_OT_paint_asset_drag" for op in bpy.context.window.modal_operators)
    if cancel:
        event('ESC', 'PRESS')
        event('ESC', 'RELEASE')
    event('LEFTMOUSE', 'RELEASE', x=512, y=454)
    step(lambda: begin_drag(cancel=False) if cancel else verify_drop())


def verify_drop():
    stack = bpy.context.object.active_material.paint_stack
    assert len(stack.layers) == 7
    if custom:
        from bl_operators.material_smart import owners
        assert next(owners(stack))['smart_base']['title'] == 'Weathered Local'
    else:
        assert stack.active.recipe_role == 'scratch'
    with viewport():
        assert bpy.ops.ed.undo() == {'FINISHED'}
    assert len(bpy.context.object.active_material.paint_stack.layers) == 1
    print("PASS material search, drag, cancel, same filtered result, drop and undo", flush=True)
    bpy.ops.wm.quit_blender()


if __name__ == '__main__':
    step(start)
