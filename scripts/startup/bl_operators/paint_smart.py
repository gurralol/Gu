# SPDX-License-Identifier: GPL-2.0-or-later
"""Save layers as reusable smart materials and masks, and use them on any model.

A smart asset is a list of paint items without anything that belongs to one mesh. Maps, coordinates and
empty canvases are made again for the model it is used on. What is added is a normal group of layers.
"""
from contextlib import contextmanager
import json

import bpy
import numpy as np
from bpy.app.translations import pgettext_rpt as rpt_

from . import paint_images

FORMAT = 1
FEATURE = 'native-paint-layers-v1'
RECIPE = 'material-paint-recipe-v1'
# Custom property with the description, on the saved material and on materials that use one.
DATA, USED = "gu_smart_layers", "gu_smart_used"
# The shader follows every change while this is set.
LIVE = "_gu_native_live_v1"
ITEM_FLAGS = ('hidden', 'locked', 'fill', 'clip', 'invert', 'paint_rgb', 'shader_output', 'signed_normal')
SETTINGS = ('name', 'value', 'opacity', 'blend', 'flags')
# Made from the mesh whenever an asset is used.
COORDINATES = {'PROJECTION_COORDS', 'PROJECTION_NORMALS', 'SURFACE_COORDS', 'SURFACE_NORMALS'}
FREE_SIZE = {'UV_TEXTURE', 'PATTERN_IMAGE', 'PATTERN_REFERENCE', 'OUTPUT_IMAGE'}
MAP_NAMES = {'AO', 'CURVATURE', 'CAVITY', 'COVERAGE', 'POSITION', 'NORMAL', 'WORLD_NORMAL', 'BENT_NORMAL',
             'THICKNESS', 'HEIGHT', 'DISPLACEMENT', 'MATERIAL_ID', 'OBJECT_ID', 'ATTRIBUTE', 'SCULPT_MASK',
             'SCULPT_RELIEF', 'SCULPT_COLOR', 'LIGHT'}


# Reading layers

def subtree(stack, roots):
    """The items and everything inside them, in stack order."""
    found = set(roots)
    result = []
    for entry in stack.entries:
        if entry.uid in found or entry.parent_uid in found:
            found.add(entry.uid)
            result.append(entry)
    return result


def paint_command(stack, entry):
    """The layer command that makes an empty canvas like this one."""
    if entry.kind == 'MASK':
        return 'MASK'
    parent = stack.entries.get(entry.parent_uid)
    if entry.kind == 'TARGET' and parent:
        if parent.kind == 'CHANNEL':
            return 'CANVAS'
        if parent.role == 'MASK.PAINT':
            return 'PAINT_MASK'
    return ""


def read(stack, roots, *, paint=True):
    """Describe items as plain rows. The images are kept as data-blocks."""
    rows = []
    for entry in subtree(stack, roots):
        if entry.role in COORDINATES:
            continue
        row = dict(uid=entry.uid, parent="" if entry.uid in roots else entry.parent_uid,
                   source=entry.source_uid, kind=entry.kind, role=entry.role, name=entry.name,
                   value=[float(v) for v in entry.value], opacity=entry.opacity, blend=entry.blend,
                   flags=[flag for flag in ITEM_FLAGS if getattr(entry, flag)])
        if entry.image:
            parent = stack.entries.get(entry.parent_uid)
            if command := paint_command(stack, entry):
                row['paint'] = command
                if paint:
                    row['image'] = entry.image
            elif entry.role in MAP_NAMES and parent and parent.kind == 'EFFECT':
                row['map'] = True
            else:
                row['image'] = entry.image
        rows.append(row)
    return rows


def painted(stack, rows):
    """Something was painted by hand on these layers. Empty canvases do not count."""
    for row in rows:
        if 'paint' in row and (image := stack.entries[row['uid']].image):
            pixels = np.empty(len(image.pixels), np.float32)
            image.pixels.foreach_get(pixels)
            pixels = pixels.reshape(-1, image.channels)
            if (pixels[:, 3] > 0).any() if row['paint'] == 'CANVAS' else (pixels[:, 0] < 1).any():
                return True
    return False


def mask_roots(stack, layer):
    """Generated and filtered masks of a layer. Hand-painted ones only fit one model."""
    return [entry.uid for entry in stack.entries if entry.parent_uid == layer.uid and entry.kind == 'EFFECT'
            and entry.role.startswith('MASK.') and entry.role != 'MASK.PAINT']


def check_inside(stack, rows):
    """A saved asset can not read layers that are not part of it."""
    known = {row['uid'] for row in rows}
    for row in rows:
        if row['source'] and row['source'] not in known:
            other = stack.entries.get(row['source'])
            raise ValueError(rpt_("A mask reads the layer {:s}. Put both in one group and save the group").format(
                other.name if other else "?"))


def size_of(obj):
    """What the size of procedural detail is relative to."""
    size = max(obj.dimensions)
    if not size > 0:
        raise ValueError("The model has no size")
    return size


def scaled(rows, factor):
    """Keep detail the same size in the world on a model of another size."""
    kinds = {row['uid']: row['role'] for row in rows}
    for row in rows:
        if row['role'] == 'UV_SETTINGS' or (row['role'] == 'BREAKUP' and
                                            kinds.get(row['parent']) == 'MASK.EDGE_BREAK'):
            value = min(4096., (row['value'][0] + row['value'][3])*factor)
            row['value'][0] = float(np.float32(value))
            row['value'][3] = value - row['value'][0]
    return rows


# Storing

def pack(rows, obj, kind, name):
    """A new material that holds the description and copies of the images."""
    images, stored = {}, []
    for row in rows:
        row = dict(row)
        if image := row.pop('image', None):
            if image not in images:
                images[image] = str(len(images))
            row['image'] = images[image]
        stored.append(row)
    mat = bpy.data.materials.new(name)
    made = []
    try:
        for image, key in images.items():
            copy = duplicate(image)
            made.append(copy)
            mat["gu_smart_image_" + key] = copy
        mat[DATA] = json.dumps(dict(format=FORMAT, kind=kind, size=size_of(obj), rows=stored))
    except Exception:
        bpy.data.materials.remove(mat)
        for image in made:
            bpy.data.images.remove(image)
        raise
    return mat


def duplicate(image):
    """An independent packed copy, including strokes that were not saved yet."""
    copy = image.copy()
    copy.name = image.name
    if image.is_dirty or not copy.packed_file:
        copy.pixels.foreach_set(pixels_of(image))
        copy.update()
        copy.pack()
    # Recorded strokes belong to the original model.
    for key in list(copy.keys()):
        if key.startswith("_gu_"):
            del copy[key]
    copy.use_fake_user = False
    return copy


def pixels_of(image):
    values = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(values)
    return values


def unpack(mat, obj):
    """Rows of a saved material, with sizes that fit the object."""
    if DATA not in mat:
        return scaled(recipe_rows(mat), size_of(obj))
    data = json.loads(mat[DATA])
    if data.get('format') != FORMAT:
        raise ValueError("This item was made with a newer version of Gu")
    for row in data['rows']:
        if 'image' in row:
            row['image'] = mat["gu_smart_image_" + row['image']]
    return scaled(data['rows'], size_of(obj)/data['size'])


# Ready-made recipes from before native painting: fill layers with one generated mask each.

UV_DETAIL = {'NOISE', 'SCRATCH', 'SKIN', 'PORES', 'VEINS', 'RIDGES', 'WEAVE', 'WOOD', 'CHIPS', 'EXPOSE', 'OXIDE',
             'SEAM', 'HIGHLIGHT', 'STREAKS', 'DUST', 'SNOW', 'MUD', 'MOSS', 'RUNOFF'}
RECIPE_MAPS = {
    **dict.fromkeys(('CHIPS', 'EXPOSE', 'SEAM', 'EDGE', 'EDGE_BREAK', 'WEAR'), ('CURVATURE',)),
    **dict.fromkeys(('OXIDE', 'RECESS', 'DIRT'), ('CAVITY',)),
    **dict.fromkeys(('HIGHLIGHT', 'SLOPE', 'DIRECTIONAL', 'DUST', 'SNOW'), ('NORMAL',)),
    **dict.fromkeys(('MUD', 'MOSS', 'RUNOFF'), ('NORMAL', 'POSITION')),
    **dict.fromkeys(('ELEVATION', 'STREAKS'), ('POSITION',)),
}


def recipe_rows(mat):
    properties = mat.bl_system_properties_get()
    if not properties or 'paint_stack' not in properties:
        raise ValueError("This item is damaged. Repair its pack")
    rows = []

    def add(parent, kind, role="", name="", value=(0, 0, 0, 0), opacity=1., flags=(), blend='MIX', **settings):
        uid = str(len(rows))
        rows.append(dict(uid=uid, parent=parent, source="", kind=kind, role=role, name=name, value=list(value),
                         opacity=opacity, blend=blend, flags=list(flags), **settings))
        return uid

    group = add("", 'GROUP', name=mat.name)
    for layer in properties['paint_stack']['layers']:
        owner = add(group, 'LAYER', name=layer['name'], opacity=layer['opacity'], flags=('fill',))
        for channel in ('color', 'roughness', 'metallic', 'height'):
            value = tuple(layer[channel]) if channel == 'color' else (layer[channel],)*3
            add(owner, 'CHANNEL', channel, value=(*value, 1))
        for effect in layer.get('effects', ()):
            kind = effect['generator']
            if effect['kind'] != 'GENERATOR' or kind not in UV_DETAIL | RECIPE_MAPS.keys():
                raise ValueError("This item needs the Material Designer, which is not available yet")
            mask = add(owner, 'EFFECT', 'MASK.' + kind, effect['name'], opacity=effect['strength'],
                       value=(effect['threshold'], effect['width'], effect['edge_width'], effect['mix']),
                       blend=('MIX', 'MULTIPLY', 'SCREEN', 'OVERLAY', 'ADD')[effect['operation']],
                       flags=('invert',) if effect['invert'] else ())
            for index, role in enumerate(RECIPE_MAPS.get(kind, ())):
                directed = not index and role in {'NORMAL', 'POSITION'}
                add(mask, 'TARGET', role, role, (*effect['direction'], 0) if directed else (0, 0, 0, 0),
                    flags=('locked',), map=True)
                if directed and effect['world']:
                    for axis in 'XYZ':
                        add(mask, 'EFFECT', 'WORLD_' + axis)
            if kind in {'ELEVATION', 'MUD', 'MOSS'}:
                add(mask, 'EFFECT', 'BOUNDS')
            detail = (effect['scale']/effect['size']/8, effect['seed'], effect['angle'], 0)
            if kind in UV_DETAIL:
                add(mask, 'EFFECT', 'UV_SETTINGS', value=detail)
            if effect['noise']:
                add(mask, 'EFFECT', 'BREAKUP', opacity=effect['noise'],
                    value=detail if kind == 'EDGE_BREAK' else (effect['scale'], effect['seed'], 0, 0))
    return rows


# Adding

def resized(image, size):
    """A copy of the image with the resolution of this material."""
    copy = duplicate(image)
    if tuple(copy.size) != (size, size):
        copy.scale(size, size)
        copy.update()
        copy.pack()
    return copy


@contextmanager
def adding(mat):
    """Update the shader once at the end, and remove new items and images again when anything fails."""
    stack = mat.native_paint
    live = mat.pop(LIVE, None)
    known = {entry.uid for entry in stack.entries}
    images = set(bpy.data.images)
    try:
        yield
    except Exception:
        for uid in reversed([entry.uid for entry in stack.entries if entry.uid not in known]):
            stack.entries[uid].locked = False
            stack.remove(stack.entries[uid])
        raise
    finally:
        if live is not None:
            mat[LIVE] = live
        for image in set(bpy.data.images) - images:
            if not image.users:
                bpy.data.images.remove(image)


def build(context, mat, rows, parent=""):
    """Add the rows at the top, or inside the parent. Returns the new identifier of each row."""
    from .material_native import mesh_maps
    obj, stack = context.object, mat.native_paint
    layer_command = bpy.ops.paint.native_layer
    matrix = obj.matrix_world.to_3x3()
    if not matrix.determinant():
        raise ValueError("The model is scaled to zero")
    extent = [abs(a-b) for a, b in zip(obj.bound_box[6], obj.bound_box[0])]
    uids, lookup, copies = {}, {row['uid']: row for row in rows}, {}

    def owner(row):
        return uids.get(row['parent'], parent if not row['parent'] else None)

    def command(row, where, **settings):
        before = {entry.uid for entry in stack.entries}
        if 'FINISHED' not in layer_command('EXEC_DEFAULT', False, action=row['paint'], uid=where,
                                           name=row['name'] or "Paint", **settings):
            raise ValueError("Could not make a paint canvas")
        return [entry for entry in stack.entries if entry.uid not in before]

    with mesh_maps(context, mat, {row['role'] for row in rows if row.get('map')}) as maps:
        for row in rows:
            if row['kind'] == 'EFFECT' and row['role'] == 'MASK.PAINT':
                # Made together with its canvas, which is the next row that belongs to it.
                canvas = next(r for r in rows if r['parent'] == row['uid'] and r.get('paint'))
                for entry in command(dict(canvas, name=row['name']), owner(row)):
                    uids[row['uid'] if entry.kind == 'EFFECT' else canvas['uid']] = entry.uid
            elif row['uid'] in uids:
                pass
            elif 'paint' in row:
                channel = lookup[row['parent']] if row['paint'] == 'CANVAS' else None
                new = command(row, uids[channel['parent']] if channel else owner(row),
                              **(dict(channel=channel['role']) if channel else {}))
                uids[row['uid']] = new[-1].uid
            else:
                image = maps[row['role']] if row.get('map') else row.get('image')
                if image and not row.get('map'):
                    if image not in copies:
                        copies[image] = duplicate(image) if row['role'] in FREE_SIZE else \
                            resized(image, stack.resolution)
                    image = copies[image]
                entry = stack.add(row['kind'], name=row['name'], parent_uid=owner(row) or "", role=row['role'],
                                  source_uid=uids.get(row['source'], row['source']), image=image)
                if not entry:
                    raise ValueError("This item does not fit this material")
                uids[row['uid']] = entry.uid
            if 'paint' in row and (image := row.get('image')):
                canvas = stack.entries[uids[row['uid']]].image
                if len(canvas.tiles) == len(image.tiles) == 1:
                    temporary = resized(image, stack.resolution)
                    canvas.pixels.foreach_set(pixels_of(temporary))
                    canvas.update()
                    canvas.pack()
                    bpy.data.images.remove(temporary)
        for row in rows:
            entry = stack.entries[uids[row['uid']]]
            entry.value = row['value']
            if row['role'] in {'WORLD_X', 'WORLD_Y', 'WORLD_Z'}:
                entry.value = (*matrix.col['XYZ'.index(row['role'][-1])], 0)
            elif row['role'] == 'BOUNDS':
                entry.value = (*extent, 0)
            entry.opacity = row['opacity']
            if row['blend']:
                entry.blend = row['blend']
            for flag in ITEM_FLAGS:
                if flag != 'locked':
                    setattr(entry, flag, flag in row['flags'])
        new = set(uids.values())
        for uid, mapping in list(paint_images.bindings(stack)):
            if uid in new:
                layer_command('EXEC_DEFAULT', False, action='BIND_SURFACE', uid=uid, mapping=mapping)
        for row in rows:
            if 'locked' in row['flags']:
                stack.entries[uids[row['uid']]].locked = True
    return uids


def show(mat, uid):
    """Select a new layer and update the shader, also when it brought new channels."""
    bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='SELECT', uid=uid)
    if mat.get(LIVE):
        bpy.ops.paint.native_publish(live=True)


def place(stack, uid, other):
    """Move a layer above another one."""
    parent = stack.entries[uid].parent_uid
    rows = [entry.uid for entry in stack.entries if entry.kind in {'LAYER', 'GROUP'} and entry.parent_uid == parent]
    if stack.entries[other].parent_uid != parent or rows.index(uid) != rows.index(other)+1:
        bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='MOVE', uid=uid, source_uid=other, location='ABOVE')


# Smart materials in use

def instances(mat):
    """Groups that came from the library, with what they were like at first."""
    try:
        data = json.loads(mat.get(USED, "{}"))
    except (ValueError, TypeError):
        return {}
    return {uid: item for uid, item in data.items() if uid in mat.native_paint.entries}


def instance(mat, uid):
    return instances(mat).get(uid)


def remember(mat, uid, key, version, uids):
    """Keep the identifiers of the library and the first settings, to find changes later."""
    data = instances(mat)
    inverse = {local: original for original, local in uids.items()}
    data[uid] = dict(key=key, version=version, uids=inverse, rows={
        row['uid']: [row[name] for name in SETTINGS] for row in read(mat.native_paint, [uid], paint=False)})
    mat[USED] = json.dumps(data)


def forget(mat, uid):
    data = instances(mat)
    data.pop(uid, None)
    mat[USED] = json.dumps(data)


def changes(stack, uid, item):
    """Changed settings, new items and removed items of a smart material in use."""
    current = {row['uid']: row for row in read(stack, [uid])}
    added = [row for row in current.values() if row['uid'] not in item['rows']]
    removed = [key for key in item['rows'] if key not in current]
    edited = {}
    for key, old in item['rows'].items():
        if row := current.get(key):
            # The mesh decides these.
            if row['role'] in {'WORLD_X', 'WORLD_Y', 'WORLD_Z', 'BOUNDS'}:
                continue
            new = {name: row[name] for name, value in zip(SETTINGS, old) if differs(row[name], value)}
            if new:
                edited[key] = new
    return edited, added, removed


def differs(a, b):
    if isinstance(a, list) and a and isinstance(a[0], float):
        return not np.allclose(a, b, rtol=1e-6, atol=1e-6)
    return a != b


def untouched(mat, uid):
    """Trying another material may replace this one without losing any work."""
    item = instance(mat, uid)
    if not item:
        return False
    edited, added, removed = changes(mat.native_paint, uid, item)
    return not (edited or added or removed or any(
        'paint' in row for row in read(mat.native_paint, [uid], paint=False)))


def merged(stack, uid, item, rows):
    """The rows of a newer version, with everything that was changed in this material."""
    edited, added, removed = changes(stack, uid, item)
    originals = item['uids']
    gone = {originals.get(key) for key in removed}
    result = []
    for row in rows:
        if row['uid'] in gone or row['parent'] in gone:
            gone.add(row['uid'])
            continue
        result.append(row)
    lookup = {row['uid']: row for row in result}
    for key, settings in edited.items():
        if row := lookup.get(originals.get(key)):
            row.update(settings)
    # Identifiers of this material and of the library never collide, except for what came from it.
    lost = set()
    for row in added:
        row['parent'] = originals.get(row['parent'], row['parent'])
        row['source'] = originals.get(row['source'], row['source'])
        if row['parent'] in lost or (row['parent'] not in lookup):
            lost.add(row['uid'])
            continue
        lookup[row['uid']] = row
        result.append(row)
    if lost:
        raise ValueError("You added to a layer that the new version no longer has. Move it out of the group first")
    return result


def keep_paint(stack, uid, item, rows):
    """Carry hand-painted canvases over to the new rows."""
    local = {original: key for key, original in item['uids'].items()}
    for row in rows:
        if 'paint' in row and (entry := stack.entries.get(local.get(row['uid'], ""))) and entry.image:
            row['image'] = entry.image


def locked_by(stack, entry):
    while entry:
        if entry.locked:
            return entry
        entry = stack.entries.get(entry.parent_uid)
    return None


def insert(context, mat, source, key, version, *, swap=""):
    """Add a smart material above the selected layer, or in place of an untouched one."""
    stack = mat.native_paint
    rows = unpack(source, context.object)
    with adding(mat):
        other = stack.entries.get(swap) or selected(stack)
        group = other if not swap and other and other.kind == 'GROUP' and not instance(mat, other.uid) else None
        if other and not group:
            # Beside a smart material instead of inside it.
            outer = stack.entries.get(other.parent_uid)
            while not swap and outer:
                if instance(mat, outer.uid) or outer.role:
                    other = outer
                outer = stack.entries.get(outer.parent_uid)
        if (closed := locked_by(stack, group or (stack.entries.get(other.parent_uid) if other else None))):
            raise ValueError(rpt_("Unlock {:s} first").format(closed.name))
        other_uid, group_uid = other.uid if other else "", group.uid if group else ""
        uids = build(context, mat, rows, group_uid)
        uid = uids[rows[0]['uid']]
        if other_uid and not group_uid:
            place(stack, uid, other_uid)
        if swap:
            bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='DELETE', uid=swap)
    remember(mat, uid, key, version, uids)
    show(mat, uid)
    return uid


def insert_mask(context, mat, source):
    """Add the saved masks to the selected layer."""
    stack = mat.native_paint
    layer = selected(stack)
    if not layer or layer.kind != 'LAYER':
        raise ValueError("Select a layer for this mask first")
    if closed := locked_by(stack, layer):
        raise ValueError(rpt_("Unlock {:s} first").format(closed.name))
    uid, active = layer.uid, stack.active_uid
    rows = unpack(source, context.object)
    with adding(mat):
        build(context, mat, rows, uid)
    show(mat, active)


def renew(context, mat, uid, source, version, *, reset):
    """Bring a smart material back to the library version. Keeps the changes unless they are reset."""
    stack = mat.native_paint
    item = instance(mat, uid)
    entry = stack.entries[uid]
    if closed := locked_by(stack, entry):
        raise ValueError(rpt_("Unlock {:s} first").format(closed.name))
    name = entry.name
    rows = unpack(source, context.object)
    if not reset:
        rows = merged(stack, uid, item, rows)
    keep_paint(stack, uid, item, rows)
    parent = entry.parent_uid
    with adding(mat):
        uids = build(context, mat, rows, parent)
        new = uids[rows[0]['uid']]
        place(stack, new, uid)
        bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='DELETE', uid=uid)
    remember(mat, new, item['key'], version, uids)
    if not reset:
        first = {row['uid']: row for row in unpack(source, context.object)}
        data = instances(mat)
        known = data[new]
        for local in list(known['rows']):
            original = first.get(known['uids'].get(local))
            if original:
                known['rows'][local] = [original[name] for name in SETTINGS]
            else:
                del known['rows'][local], known['uids'][local]
        mat[USED] = json.dumps(data)
    bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='RENAME', uid=new, name=name)
    show(mat, new)
    return new


def selected(stack):
    entry = stack.entries.get(stack.active_uid)
    while entry and entry.kind not in {'LAYER', 'GROUP'}:
        entry = stack.entries.get(entry.parent_uid)
    return entry
