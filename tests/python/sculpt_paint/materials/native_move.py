# SPDX-License-Identifier: GPL-2.0-or-later
"""Moving layers and groups: order, nesting, refusals, collapse state, undo and reopening."""
from pathlib import Path
import sys
import tempfile

import bpy


def native():
    return bpy.context.object.active_material.native_paint


def edit(action, uid="", **props):
    # Ask for an undo step, like a button or a drop does.
    assert bpy.ops.paint.native_layer('EXEC_DEFAULT', True, action=action, uid=uid, **props) == {'FINISHED'}, action
    assert native().is_valid


def move(item, location, target=None):
    edit('MOVE', uids[item], source_uid=uids[target] if target else "", location=location)


def tree(parent=""):
    """Names from top to bottom. A group is a pair of its name and contents."""
    rows = [e for e in native().entries if e.kind in {'LAYER', 'GROUP'} and e.parent_uid == parent
            and e.role not in {'GRAPH_MAPS', 'SCULPT_MAPS'}]
    return [(e.name, tree(e.uid)) if e.kind == 'GROUP' else e.name for e in reversed(rows)]


def snapshot():
    return [(e.uid, e.parent_uid, e.source_uid, e.name, e.opacity, e.hidden, e.is_expanded)
            for e in native().entries]


def refuse(action, item, message, **props):
    before = snapshot()
    try:
        edit(action, uids[item], **props)
    except RuntimeError as error:
        assert message in str(error), error
    else:
        raise AssertionError((action, item, props))
    assert snapshot() == before and native().is_valid


def refuse_move(item, location, target, message):
    refuse('MOVE', item, message, location=location, source_uid=uids[target] if target else "")


edit('START', resolution=32)
stack = native()
first = stack.entries[stack.entries[stack.entries[stack.active_uid].parent_uid].parent_uid]
assert bpy.ops.material.native_name(uid=first.uid, name="A") == {'FINISHED'}
uids = {'A': first.uid}
for action, name in (('FILL', 'B'), ('GROUP', 'G'), ('GROUP', 'H'), ('FILL', 'C')):
    edit(action, name=name)
    uids[name] = next(e.uid for e in native().entries if e.name == name)
assert tree() == ['C', ('H', []), ('G', []), 'B', 'A']
active = native().active_uid

# Reorder, nest, leave a group and use the ends of the stack.
move('A', 'ABOVE', 'B')
assert tree() == ['C', ('H', []), ('G', []), 'A', 'B']
move('A', 'INTO', 'G')
move('B', 'INTO', 'G')
assert tree() == ['C', ('H', []), ('G', ['B', 'A'])]
move('C', 'BELOW', 'B')
assert tree() == [('H', []), ('G', ['B', 'C', 'A'])]
move('G', 'INTO', 'H')
assert tree() == [('H', [('G', ['B', 'C', 'A'])])]
move('B', 'BELOW', 'H')
move('C', 'INTO')
move('A', 'BELOW')
assert tree() == ['C', ('H', [('G', [])]), 'B', 'A']
# Children can be stored after later siblings of their group. A row still lands next to its target.
move('B', 'INTO', 'G')
move('A', 'ABOVE', 'H')
assert tree() == ['C', 'A', ('H', [('G', ['B'])])]
assert native().active_uid == active
print("PASS reorder, nest and leave groups without changing the brush target")

refuse_move('H', 'INTO', 'H', "next to itself")
refuse_move('H', 'INTO', 'G', "into itself")
refuse_move('H', 'ABOVE', 'B', "into itself")
refuse_move('C', 'INTO', 'A', "Choose a group")
refuse_move('C', 'ABOVE', 'A', "Already")
refuse_move('C', 'INTO', None, "Already")
refuse_move('H', 'BELOW', None, "Already")
refuse('REPARENT', 'H', "into itself", source_uid=uids['G'])
refuse('MOVE', 'C', "Missing destination", source_uid="missing", location='ABOVE')
for locked, item, message in (('H', 'C', "destination group"), ('H', 'B', "its parents"), ('C', 'C', "Unlock")):
    edit('LOCK', uids[locked])
    refuse_move(item, 'INTO' if item != 'B' else 'ABOVE', 'G' if item != 'B' else 'A', message)
    edit('LOCK', uids[locked])
print("PASS cycles, locks and unchanged positions are refused before mutation")

# The arrows follow the same rules. C above A, then an anchor in C that needs A to stay lower.
edit('DOWN', uids['C'])
assert tree() == ['A', 'C', ('H', [('G', ['B'])])]
edit('UP', uids['C'])
assert tree() == ['C', 'A', ('H', [('G', ['B'])])]
edit('ANCHOR', uids['C'], source_uid=uids['A'], channel='coverage')
refuse_move('C', 'BELOW', 'A', "above the one it follows")
refuse_move('A', 'ABOVE', 'C', "above the one it follows")
refuse('DOWN', 'C', "above the one it follows")
move('H', 'INTO')
move('C', 'INTO', 'G')
assert tree() == [('H', [('G', ['C', 'B'])]), 'A']
print("PASS anchored layers stay above their source")

# Collapsing never touches the paint and survives undo of other edits, saving and reopening.
# Background mode starts without an initial undo step.
bpy.ops.ed.undo_push(message="Initial")
bpy.ops.ed.undo_push(message="Before")
before, order = snapshot(), tree()
move('B', 'BELOW', 'H')
assert tree() == [('H', [('G', ['C'])]), 'B', 'A']
after = snapshot()
assert bpy.ops.ed.undo() == {'FINISHED'}
assert snapshot() == before and tree() == order
assert bpy.ops.ed.redo() == {'FINISHED'}
assert snapshot() == after
assert bpy.ops.ed.undo() == {'FINISHED'}
assert snapshot() == before
print("PASS undo and redo restore exact order and nesting")

assert all(e.is_expanded for e in native().entries)
native().entries[uids['G']].is_expanded = False
move('G', 'ABOVE', 'H')
assert tree() == [('G', ['C', 'B']), ('H', []), 'A'] and not native().entries[uids['G']].is_expanded
move('G', 'INTO', 'H')
assert tree() == order
expected = snapshot()
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / 'tree.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    assert snapshot() == expected and tree() == order
    assert not native().entries[uids['G']].is_expanded and native().entries[uids['H']].is_expanded
    bpy.ops.wm.read_factory_settings()
print("PASS collapsed groups survive moving, saving and reopening")
