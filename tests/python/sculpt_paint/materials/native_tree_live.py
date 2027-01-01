# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground checks of the layer tree in Material Properties with simulated mouse input.

Run with --factory-startup --enable-event-simulate, followed by -- and an empty folder for the
screenshots, saved file and recovery files. Then run it again in a new process with the saved
tree.blend from that folder open, to check the file after a restart.
"""
from pathlib import Path
import sys
import traceback

import bpy

OUT = Path(sys.argv[sys.argv.index('--') + 1])
# Quitting saves a recovery file. Never replace the artist's.
bpy.context.preferences.filepaths.temporary_directory = str(OUT)
ROW = None
# Simulated input has no real pointer that a dragged value could capture.
bpy.context.preferences.inputs.use_mouse_continuous = False


def native():
    return bpy.context.object.active_material.native_paint


def entry(name):
    return next(e for e in native().entries if e.name == name and e.kind in {'LAYER', 'GROUP'})


def active():
    stack = native()
    item = stack.entries.get(stack.active_uid)
    while item and item.kind not in {'LAYER', 'GROUP'}:
        item = stack.entries.get(item.parent_uid)
    return item and item.name


def tree(parent=""):
    rows = [e for e in native().entries if e.kind in {'LAYER', 'GROUP'} and e.parent_uid == parent]
    return [(e.name, tree(e.uid)) if e.kind == 'GROUP' else e.name for e in reversed(rows)]


def visible(parent="", depth=0):
    """Rows in the order they are drawn, with their depth."""
    rows = []
    for e in reversed(native().entries):
        if e.kind in {'LAYER', 'GROUP'} and e.parent_uid == parent:
            rows.append((e.name, depth))
            if e.kind == 'GROUP' and e.is_expanded:
                rows.extend(visible(e.uid, depth + 1))
    return rows


def area():
    return next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')


def region():
    return next(r for r in area().regions if r.type == 'WINDOW')


def event(kind, value, x, y, **keys):
    bpy.context.window.event_simulate(type=kind, value=value, x=int(x), y=int(y), **keys)


def position(name, part=.5):
    """Window coordinates in a row. The fraction is measured from its lower edge."""
    left, top, height = ROW
    index = [row for row, _ in visible()].index(name)
    return left + 105, top - (index + 1 - part) * height


def control(name, offset, from_right=False):
    """A button in a row. Everything on the left moves with the depth of the row."""
    reg = region()
    x = reg.x + reg.width - offset if from_right else reg.x + offset + dict(visible())[name] * 14
    return x, position(name)[1]


CHEVRON, EYE = 33, 50


def click(x, y):
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield .15
    event('LEFTMOUSE', 'PRESS', x, y)
    yield .05
    event('LEFTMOUSE', 'RELEASE', x, y)
    yield .45


def key(kind, **keys):
    x, y = position(visible()[0][0])
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield .1
    for value in ('PRESS', 'RELEASE'):
        event(kind, value, x, y, **keys)
    yield .5


def drag(name, end, shot=None):
    x, y = position(name)
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield .15
    event('LEFTMOUSE', 'PRESS', x, y)
    yield .05
    for step in range(1, 9):
        event('MOUSEMOVE', 'NOTHING', x + (end[0] - x) * step / 8, y + (end[1] - y) * step / 8 + (step < 8) * 3)
        yield .04
    event('MOUSEMOVE', 'NOTHING', *end)
    yield .3
    if shot:
        screenshot(shot)
        yield .2
    event('LEFTMOUSE', 'RELEASE', *end)
    yield .5


def screenshot(name):
    bpy.ops.screen.screenshot(filepath=str(OUT / f"{name}.png"))


def expect(rows, message):
    assert tree() == rows, (message, tree())
    assert native().is_valid


def locate():
    """Find the rows with clicks instead of relying on the theme's spacing."""
    global ROW
    reg = region()
    x, y = reg.x + 105, reg.y + reg.height - 4
    while y > reg.y + 100:
        event('MOUSEMOVE', 'NOTHING', x, y)
        yield .02
        with bpy.context.temp_override(window=bpy.context.window, area=area(), region=reg):
            if bpy.ops.ui.view_item_select.poll():
                ROW = reg.x, y, 22 * bpy.context.preferences.system.ui_scale
                return
        y -= 3
    raise AssertionError("The layer tree was not drawn")


def setup():
    ctx = bpy.context
    ctx.preferences.view.show_developer_ui = False
    assert bpy.ops.material.native_start(resolution=64) == {'FINISHED'}
    yield .8
    edit = bpy.ops.paint.native_layer
    edit(action='GROUP', name="Rust")
    group = entry("Rust").uid
    edit(action='FILL', name="Orange", uid=group)
    edit(action='PAINT', name="Chips", uid=group)
    edit(action='MASK', name="Layer Mask", uid=entry("Orange").uid)
    edit(action='GROUP', name="Dirt")
    edit(action='FILL', name="Base")
    color = next(e for e in native().entries if e.parent_uid == entry("Orange").uid and e.role == 'color')
    color.color = (.6, .2, .05)
    native().active_index = list(native().entries).index(entry("Paint"))
    area().spaces.active.context = 'MATERIAL'
    bpy.ops.ed.undo_push(message="Layers")
    yield .8
    yield from locate()


def drags():
    expect(["Base", ("Dirt", []), ("Rust", ["Chips", "Orange"]), "Paint"], "setup")
    screenshot("1-tree")
    yield .2
    target = native().active_uid
    yield from drag("Base", position("Paint", .2), "2-drag-below")
    expect([("Dirt", []), ("Rust", ["Chips", "Orange"]), "Paint", "Base"], "reorder")
    yield from drag("Paint", position("Rust", .5), "3-drag-into-group")
    expect([("Dirt", []), ("Rust", ["Paint", "Chips", "Orange"]), "Base"], "into a group")
    yield from drag("Chips", position("Dirt", .8))
    moved = ["Chips", ("Dirt", []), ("Rust", ["Paint", "Orange"]), "Base"]
    expect(moved, "out of a group")
    assert native().active_uid == target, "Dragging changed the brush target"
    print("PASS drag to reorder, into a group and out of a group", flush=True)

    yield from key('Z', ctrl=True)
    expect([("Dirt", []), ("Rust", ["Paint", "Chips", "Orange"]), "Base"], "undo")
    yield from key('Z', ctrl=True)
    expect([("Dirt", []), ("Rust", ["Chips", "Orange"]), "Paint", "Base"], "second undo")
    for _ in range(2):
        yield from key('Z', ctrl=True, shift=True)
    expect(moved, "redo")
    print("PASS Ctrl Z and Ctrl Shift Z after dragging", flush=True)

    yield from drag("Rust", position("Orange", .5), "4-refused")
    expect(moved, "group into its own layer")
    yield from drag("Rust", position("Dirt", .5))
    nested = ["Chips", ("Dirt", [("Rust", ["Paint", "Orange"])]), "Base"]
    expect(nested, "nested group")
    yield from drag("Dirt", position("Rust", .5))
    expect(nested, "group into its descendant")
    x, y = position("Chips")
    event('LEFTMOUSE', 'PRESS', x, y)
    yield .05
    for step in range(1, 5):
        event('MOUSEMOVE', 'NOTHING', x, y - step * 20)
        yield .05
    event('ESC', 'PRESS', x, y - 80)
    event('ESC', 'RELEASE', x, y - 80)
    yield .2
    event('LEFTMOUSE', 'RELEASE', x, y - 80)
    yield .4
    expect(nested, "cancelled drag")
    print("PASS a group cannot enter itself or its contents, and Esc cancels", flush=True)


def collapse():
    target = native().active_uid
    assert active() == "Paint"
    yield from click(*control("Rust", CHEVRON))
    assert not entry("Rust").is_expanded and entry("Dirt").is_expanded
    screenshot("5-collapsed")
    yield .2
    yield from click(*control("Dirt", CHEVRON))
    assert not entry("Dirt").is_expanded and native().active_uid == target
    # Three rows leave an empty area below the last one.
    left, top, height = ROW
    yield from drag("Chips", (left + 105, top - 4.5 * height))
    expect([("Dirt", [("Rust", ["Paint", "Orange"])]), "Base", "Chips"], "drop below the list")
    yield from drag("Chips", position("Dirt", .5))
    expect([("Dirt", ["Chips", ("Rust", ["Paint", "Orange"])]), "Base"], "into a collapsed group")
    assert not entry("Dirt").is_expanded
    area().tag_redraw()
    yield .3
    assert not entry("Dirt").is_expanded and not entry("Rust").is_expanded
    yield from click(*position("Dirt"))
    assert active() == "Dirt"
    yield from click(*control("Dirt", CHEVRON))
    assert entry("Dirt").is_expanded and not entry("Rust").is_expanded
    yield from click(*position("Chips"))
    assert active() == "Chips" and native().entries[native().active_uid].image
    print("PASS collapse with the chevron, keep the brush target and drop on collapsed rows", flush=True)


def controls():
    yield from click(*control("Chips", EYE))
    assert entry("Chips").hidden and active() == "Chips"
    yield from click(*control("Chips", EYE))
    assert not entry("Chips").hidden
    yield from click(*control("Rust", CHEVRON))
    x = region().x + region().width - 106
    yield from click(x, position("Orange")[1])
    assert native().entries[native().active_uid].kind == 'MASK' and active() == "Orange"
    # Dragging the value edits the opacity and leaves the layer in place.
    order, before = tree(), entry("Orange").opacity
    x, y = region().x + region().width - 80, position("Orange")[1]
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield .2
    event('LEFTMOUSE', 'PRESS', x, y)
    yield .1
    for step in range(1, 9):
        event('MOUSEMOVE', 'NOTHING', x - 8 * step, y)
        yield .04
    event('LEFTMOUSE', 'RELEASE', x - 64, y)
    yield .4
    assert entry("Orange").opacity < before and tree() == order
    print("PASS visibility, mask and opacity in the rows", flush=True)

    x, y = position("Base")
    yield from click(x, y)
    # Simulated presses carry no time, so they never count as a double-click. F2 starts the same edit.
    for value in ('PRESS', 'RELEASE'):
        event('F2', value, x, y)
    yield .5
    screenshot("6-rename")
    for letter in "Steel":
        event(letter.upper(), 'PRESS', x, y, unicode=letter)
        event(letter.upper(), 'RELEASE', x, y)
        yield .05
    for value in ('PRESS', 'RELEASE'):
        event('RET', value, x, y)
    yield .5
    assert any(e.name == "Steel" for e in native().entries), [e.name for e in native().entries]
    yield from key('Z', ctrl=True)
    assert entry("Base")
    print("PASS rename in the row and undo", flush=True)

    order = tree()
    x, y = position("Base")
    for confirm in ('ESC', 'RET'):
        yield from key('X')
        for value in ('PRESS', 'RELEASE'):
            event(confirm, value, x, y)
        yield .5
        assert ("Base" in tree()) == (confirm == 'ESC'), confirm
    yield from key('Z', ctrl=True)
    expect(order, "undo delete")
    yield from click(*position("Chips"))
    x, y = position("Base")
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield .1
    event('RIGHTMOUSE', 'PRESS', x, y)
    event('RIGHTMOUSE', 'RELEASE', x, y)
    yield .5
    assert active() == "Base"
    screenshot("9-right-click")
    for value in ('PRESS', 'RELEASE'):
        event('ESC', value, x, y)
    yield .4
    expect(order, "closed menu")
    print("PASS delete asks first, and right-click opens the layer menu", flush=True)


def popups():
    """Lists in popups opened from a timer have no editor region. That crashed template_list."""
    material = bpy.context.object.active_material
    drawn = []

    def draw(self, context):
        self.layout.template_material_paint_layers(material)
        drawn.append(context.region)

    class TEST_PT_layers(bpy.types.Panel):
        bl_label = "Layers"
        bl_space_type = 'PROPERTIES'
        bl_region_type = 'WINDOW'
        bl_options = {'INSTANCED'}

    TEST_PT_layers.draw = draw
    bpy.utils.register_class(TEST_PT_layers)
    wm = bpy.context.window_manager
    for index, (name, show) in enumerate((
            ("menu", lambda: wm.popup_menu(draw, title="Layers")),
            ("popover", lambda: wm.popover(draw)),
            ("panel", lambda: bpy.ops.wm.call_panel(name="TEST_PT_layers", keep_open=True)))):
        x, y = 500 + index * 40, 500
        event('MOUSEMOVE', 'NOTHING', x, y)
        yield .2
        before = tree(), [e.is_expanded for e in native().entries]
        count = len(drawn)
        show()
        yield .5
        assert len(drawn) > count, name
        for dy in (0, -22, 22, 44, 0):
            event('MOUSEMOVE', 'NOTHING', x + dy, y + dy)
            yield .06
        screenshot(f"7-{name}")
        yield from drag_points((x, y), (x, y + 44))
        for value in ('PRESS', 'RELEASE'):
            event('ESC', value, x, y)
        yield .2
        event('MOUSEMOVE', 'NOTHING', 200, 200)
        yield .4
        assert native().is_valid
        print("PASS tree in a", name, "opened from a timer", before[0] == tree(), flush=True)
    bpy.utils.unregister_class(TEST_PT_layers)


def drag_points(start, end):
    event('LEFTMOUSE', 'PRESS', *start)
    yield .05
    for step in range(1, 5):
        event('MOUSEMOVE', 'NOTHING', *(a + (b - a) * step / 4 for a, b in zip(start, end)))
        yield .05
    event('LEFTMOUSE', 'RELEASE', *end)
    yield .4


def state():
    return repr([(e.uid, e.parent_uid, e.name, e.is_expanded) for e in native().entries])


def exercise():
    yield from setup()
    yield from drags()
    yield from collapse()
    yield from controls()
    yield from popups()
    entry("Rust").is_expanded = False
    native().active_index = list(native().entries).index(entry("Paint"))
    yield .3
    (OUT / "state.txt").write_text(state())
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "tree.blend"))
    print("PASS saved with a collapsed group around the active layer", flush=True)


def reopen():
    yield 1
    assert state() == (OUT / "state.txt").read_text()
    for _ in range(3):
        area().tag_redraw()
        yield .2
    assert not entry("Rust").is_expanded and active() == "Paint"
    yield from locate()
    screenshot("8-reopened")
    yield .2
    yield from click(*control("Rust", CHEVRON))
    assert entry("Rust").is_expanded and active() == "Paint"
    print("PASS collapsed group and brush target after a restart", flush=True)


def poll():
    try:
        return next(test)
    except StopIteration:
        print("PASS layer tree", flush=True)
    except Exception:
        traceback.print_exc()
        try:
            screenshot("failed")
        except RuntimeError:
            pass
    bpy.ops.wm.quit_blender()


bpy.context.preferences.view.show_splash = False
test = reopen() if bpy.data.filepath else exercise()
bpy.app.timers.register(poll, first_interval=1)
