# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise expanded panels and the recipe dependency dialog in a disposable Blender window."""
from pathlib import Path
import sys
import traceback
import bpy
from bl_operators import material_effects

seen = set()


class VIEW3D_PT_effect_test(bpy.types.Panel):
    bl_label = "Mask & Effects"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Paint'

    def draw(self, context):
        stack = context.object.active_material.paint_stack
        material_effects.draw(self.layout, stack)
        seen.add(stack.active.effects[-1].kind)


def later(fn, interval=.55):
    def run():
        try:
            fn()
        except BaseException:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=interval)


def dismiss():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)


def show():
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.wm.call_panel(name='VIEW3D_PT_effect_test', keep_open=True)


def capture(name):
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / (name + ".png")))
    dismiss()


def start():
    dismiss()
    bpy.utils.register_class(VIEW3D_PT_effect_test)
    bpy.context.object.active_material.paint_stack.resolution = 64
    bpy.ops.material.apply_steel()
    bpy.ops.material.paint_effect(kind='CURVE')
    bpy.context.window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=520, y=790)
    later(curve)


def curve():
    show()
    later(fill)


def fill():
    assert 'CURVE' in seen
    capture("response-curve")
    bpy.context.preferences.view.ui_scale = 1.25
    bpy.ops.material.paint_effect(kind='FILL')
    layer = bpy.context.object.active_material.paint_stack.active
    layer.effects[0].expanded = False
    layer.effects[-1].target = 'LAYER'
    layer.effects[-1].mapping = 'TRIPLANAR'
    later(show_fill)


def show_fill():
    show()
    later(recipe)


def recipe():
    assert 'FILL' in seen
    capture("fill-placement")
    later(dialog)


def dialog():
    assert bpy.ops.material.paint_create_smart('INVOKE_DEFAULT', kind='smart') == {'RUNNING_MODAL'}
    later(finish)


def finish():
    capture("recipe-includes")
    print("PASS foreground response curve, triplanar placement and recipe dependency controls")
    later(bpy.ops.wm.quit_blender)


if __name__ == '__main__':
    later(start)
