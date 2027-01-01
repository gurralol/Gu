# SPDX-License-Identifier: GPL-2.0-or-later
"""Several selected layers: move, duplicate, group, lock, hide, isolate, delete and undo."""
import bpy
import numpy as np


def native():
    return bpy.context.object.active_material.native_paint


def edit(action, uid="", **props):
    assert bpy.ops.paint.native_layer('EXEC_DEFAULT', True, action=action, uid=uid, **props) == {'FINISHED'}, action
    assert native().is_valid


def rows(parent=""):
    return [e for e in native().entries if e.kind in {'LAYER', 'GROUP'} and e.parent_uid == parent]


def tree(parent=""):
    """Names from top to bottom. A group is a pair of its name and contents."""
    return [(e.name, tree(e.uid)) if e.kind == 'GROUP' else e.name for e in reversed(rows(parent))]


def item(name):
    return next(e for e in native().entries if e.kind in {'LAYER', 'GROUP'} and e.name == name)


def select(*names):
    """Like the layer list: the first row is active, and the others are selected with it."""
    native().select(item(names[0]).uid)
    for e in native().entries:
        e.is_selected = e.kind in {'LAYER', 'GROUP'} and e.name in names


def snapshot():
    return [(e.uid, e.parent_uid, e.name, e.hidden, e.locked, e.image) for e in native().entries]


def refuse(message, action, **props):
    before, images = snapshot(), len(bpy.data.images)
    try:
        edit(action, **props)
    except RuntimeError as error:
        assert message in str(error), error
    else:
        raise AssertionError((action, props))
    assert snapshot() == before and len(bpy.data.images) == images and native().is_valid


def shown():
    return {e.name for e in native().entries if e.kind in {'LAYER', 'GROUP'} and not e.hidden}


edit('START', resolution=32)
first = rows()[0]
assert bpy.ops.material.native_name(uid=first.uid, name="A") == {'FINISHED'}
for name in "BCDE":
    edit('FILL', name=name)
assert tree() == ['E', 'D', 'C', 'B', 'A']

# Selected rows move together and keep their order, whatever their distance was.
select("B", "D")
edit('UP', selected=True)
assert tree() == ['D', 'E', 'B', 'C', 'A']
refuse("No adjacent", 'UP', selected=True)
edit('DOWN', selected=True)
assert tree() == ['E', 'D', 'C', 'B', 'A']
edit('MOVE', selected=True, source_uid=item("A").uid, location='BELOW')
assert tree() == ['E', 'C', 'A', 'D', 'B']
refuse("outside", 'MOVE', selected=True, source_uid=item("D").uid, location='ABOVE')
edit('MOVE', selected=True, source_uid=item("E").uid, location='ABOVE')
assert tree() == ['D', 'B', 'E', 'C', 'A']

# A selection without the active row is left over and is not used.
native().select(item("A").uid)
edit('HIDE', selected=True)
assert shown() == set("BCDE")
edit('HIDE', selected=True)

select("B", "D", "C")
edit('GROUP_ROWS', name="Group")
assert tree() == [('Group', ['D', 'B', 'C']), 'E', 'A'], tree()
assert {e.name for e in native().entries if e.is_selected} == {'B', 'C', 'D'}
select("D", "B")
edit('GROUP_ROWS', name="Inner")
assert tree() == [('Group', [('Inner', ['D', 'B']), 'C']), 'E', 'A']

# Copies of groups own their canvases, keep their contents and get new names.
edit('REPARENT', item("A").uid, source_uid=item("Inner").uid)
assert tree() == [('Group', [('Inner', ['A', 'D', 'B']), 'C']), 'E']
canvases = {e.image for e in native().entries if e.image}
count = len(bpy.data.images)
select("Group")
bpy.ops.ed.undo_push(message="Before")
before = snapshot()
edit('DUPLICATE', selected=True)
assert tree() == [('Group.001', [('Inner', ['A', 'D', 'B']), 'C']), ('Group', [('Inner', ['A', 'D', 'B']), 'C']), 'E']
owned = [e.image for e in native().entries if e.image]
assert len(owned) == len(set(owned)) and len(bpy.data.images) == count + len(canvases)
assert bpy.ops.ed.undo() == {'FINISHED'}
assert [s[:5] for s in snapshot()] == [s[:5] for s in before]
assert bpy.ops.ed.redo() == {'FINISHED'} and len(rows()) == 3

# Several rows at once, each copy next to its original.
item("Group.001").name = "Copy"
select("E", "Copy")
edit('DUPLICATE', selected=True)
assert [t if isinstance(t, str) else t[0] for t in tree()] == ['Copy.001', 'Copy', 'Group', 'E.001', 'E']
assert {e.name for e in native().entries if e.is_selected} == {'Copy.001', 'E.001'}
edit('DELETE', selected=True)
assert [t if isinstance(t, str) else t[0] for t in tree()] == ['Copy', 'Group', 'E']

# A selected group includes its contents only once.
select("Copy", "E")
for e in rows(item("Copy").uid):
    e.is_selected = True
edit('LOCK', selected=True)
assert item("Copy").locked and item("E").locked and not any(e.locked for e in rows(item("Copy").uid))
refuse("Unlock", 'DELETE', selected=True)
refuse("Unlock", 'GROUP_ROWS', name="No")
refuse("Unlock", 'UP', selected=True)
edit('LOCK', selected=True)
edit('DELETE', selected=True)
assert [t[0] for t in tree()] == ['Group']

# A failed copy in the middle leaves nothing behind.
edit('PAINT', name="Good")
edit('PAINT', name="Bad")
bad = next(e for e in native().entries if e.kind == 'TARGET' and e.image and "Bad" in
           native().entries[native().entries[e.parent_uid].parent_uid].name)
bad.image.unpack(method='REMOVE')
select("Good", "Bad")
refuse("Cannot copy", 'DUPLICATE', selected=True)
edit('DELETE', item("Bad").uid)

# Isolating remembers what was hidden before. Parents and clipping bases stay visible.
edit('FILL', name="Base")
edit('FILL', name="Clipped")
item("Clipped").clip = True
item("Good").hidden = True
everything = shown()
select("Clipped")
edit('ISOLATE')
assert shown() == {"Clipped", "Base", "Inner", "A", "B", "C", "D"}, shown()
select("D")
edit('ISOLATE')
assert shown() == {"Group", "Inner", "D"}, shown()
edit('SHOW_ALL')
assert shown() == everything and not any(e.is_isolated_out for e in native().entries)
select("Group", "Base")
edit('ISOLATE')
assert shown() == {"Group", "Inner", "A", "B", "C", "D", "Base"}
edit('SHOW_ALL')
assert shown() == everything
print("PASS select, move, group, duplicate, lock, delete and isolate several layers")
