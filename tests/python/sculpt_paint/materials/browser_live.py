# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Material Library controls with --enable-event-simulate -- DIR."""
from pathlib import Path
import sys
import traceback

import bpy
from bl_operators import material_browser, material_shelf


def step(callback, delay=.5):
    def run():
        try:
            callback()
        except Exception:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=delay)


def dismiss():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)


def show(name, callback):
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='VIEW3D_PT_material_browser', keep_open=True)

    def capture():
        bpy.ops.screen.screenshot(filepath=str(directory / (name + ".png")))
        dismiss()
        step(callback)
    step(capture)


def start():
    dismiss()
    bpy.context.window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=500, y=685)
    step(open_library)


def open_library():
    root = directory / 'Core'
    material_shelf.register_library(bpy.context, root)
    assert len(material_browser.catalog().entries) >= 100
    assert material_browser._icons is None
    show("browser-library", move)


def move():
    assert 0 < len(material_browser._icons) <= material_browser.PER_PAGE
    bpy.context.window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=310, y=490)
    step(details)


def details():
    state = bpy.context.window_manager.material_browser
    state.filter_type = '=Base'
    state.query = "Aluminum"
    selected, = material_browser.matches(state)
    state.selected = selected.token
    bpy.context.object.active_material.paint_stack.resolution = 128
    bpy.ops.material.paint_stack_setup(editable=True)
    bpy.ops.ed.undo_push(message="Paint layers")
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.material.browser_details('INVOKE_DEFAULT', token=selected.token) == {'FINISHED'}

    def capture():
        bpy.ops.screen.screenshot(filepath=str(directory / "browser-details.png"))
        dismiss()
        step(preview)
    step(capture)


def preview():
    obj = bpy.context.object
    old = obj.active_material
    selected = material_browser.matches(bpy.context.window_manager.material_browser)[0]
    assert bpy.ops.material.browser_preview('INVOKE_DEFAULT', token=selected.token) == {'RUNNING_MODAL'}
    assert obj.active_material != old

    def check():
        assert obj.active_material == old
        state = bpy.context.window_manager.material_browser
        assert state.filter_type == '=Base' and state.query == "Aluminum" and state.selected == selected.token
        assert bpy.ops.material.browser_preview('INVOKE_DEFAULT', True, token=selected.token) == {'RUNNING_MODAL'}
        step(confirm)

    def confirm():
        for value in ('PRESS', 'RELEASE'):
            bpy.context.window.event_simulate(type='RET', value=value)
        step(verify)

    def verify():
        assert obj.active_material.paint_stack.active.name == "Aluminum"
        assert len(obj.active_material.paint_stack.layers) == len(old.paint_stack.layers) + 1
        assert bpy.ops.ed.undo() == {'FINISHED'}
        step(restored)

    def restored():
        assert len(bpy.context.object.active_material.paint_stack.layers) == 1
        state = bpy.context.window_manager.material_browser
        assert state.filter_type == '=Base' and state.query == "Aluminum" and state.selected == selected.token
        print("PASS search, preview, cancel, insert and undo preserved browser state")
        filters()

    def capture():
        bpy.ops.screen.screenshot(filepath=str(directory / "browser-preview.png"))
        dismiss()
        step(check)
    step(capture, 2)


def filters():
    state = bpy.context.window_manager.material_browser
    state.query = "impossible"
    state.filters = True
    bpy.context.preferences.view.ui_scale = 1.25
    step(lambda: show("browser-filters", storage))


def storage():
    bpy.context.window_manager.material_browser.storage = True
    step(lambda: show("browser-storage", missing))


def missing():
    # Simulate the disconnected UI without modifying the source. Real moves are covered by browser_test.
    state = bpy.context.window_manager.material_browser
    state.storage = False
    state.query = "Aluminum"
    state.filters = False
    index = material_browser.catalog()
    first = material_browser.matches(state)[0]
    index.add(first.root, dict(id=first.pack, items=[first.item]), status="Missing")
    step(lambda: show("browser-missing", finish))


def finish():
    print("PASS foreground library, filters and empty search at large scale")
    bpy.ops.wm.quit_blender()


directory = Path(sys.argv[-1])
step(start, 1)
