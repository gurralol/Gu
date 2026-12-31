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
    if not root.is_dir():
        root = directory / 'Assembly'
    material_shelf.register_library(bpy.context, root)
    assert len(material_browser.catalog().entries) >= 100
    show("browser-library", filters)


def filters():
    state = bpy.context.window_manager.material_browser
    state.query = "impossible"
    state.filters = True
    bpy.context.preferences.view.ui_scale = 1.25
    step(lambda: show("browser-filters", finish))


def finish():
    print("PASS foreground library, filters and empty search at large scale")
    bpy.ops.wm.quit_blender()


directory = Path(sys.argv[-1])
step(start, 1)
