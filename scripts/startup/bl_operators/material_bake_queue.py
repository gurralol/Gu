# SPDX-License-Identifier: GPL-2.0-or-later
"""One main-thread queue for a dialog, a background script or a generator binding."""
from . import paint_maps
from .material_bake_signatures import signatures
from .material_bake_surface import render
from .material_bake_tiles import filter_tiles, numbers, resolve

import bpy


class Cancelled(RuntimeError):
    pass


def _assign(item, image, key):
    item.image = image
    item.signature = key
    item.stale = False


def publish(staged):
    """Update all bindings together. On allocation or assignment failure unwind in reverse order."""
    changed = []
    replaced = set()
    try:
        for stack, name, image, key in staged:
            item = stack.maps.get(name)
            old = (item.image, item.signature, item.stale) if item else None
            changed.append((stack, name, old))
            if item is None:
                item = stack.maps.add()
                item.name = name
            elif item.image:
                replaced.add(item.image)
            _assign(item, image, key)
    except Exception:
        for stack, name, old in reversed(changed):
            if old:
                item = stack.maps[name]
                item.image, item.signature, item.stale = old
            elif name in stack.maps:
                stack.maps.remove(stack.maps.find(name))
        raise
    return replaced


def notify(staged, replaced):
    from . import material_anchors
    for image in replaced:
        if not image.users and (image.get("material_bake") or image.get("recipe_bake")):
            bpy.data.images.remove(image)
    for mat in {stack.id_data for stack, _, _, _ in staged}:
        for layer in mat.paint_stack.layers:
            for effect in layer.effects:
                if effect.map_role or getattr(effect, 'generator', ''):
                    material_anchors.queue(mat, effect_uid=effect.uid)
    if bpy.app.background:
        material_anchors.flush()


def needed(stack, role, tile, signature, automatic, incremental):
    from .material_bake import map_key
    item = stack.maps.get(map_key(role, tile))
    if (not item or not item.image or item.image.is_missing or item.stale or
            item.image.size[:] != (stack.resolution, stack.resolution)):
        return True
    if automatic:
        return False
    return not incremental or signature != item.signature


def tasks(context, requested=None):
    """Yield only uncommitted progress. Closing the generator is equivalent to Cancel."""
    from .material_bake import configuration, map_key, prepare, roles
    context.view_layer.update()
    automatic = requested is not None
    options = configuration(context, requested)
    selected = roles(options)
    targets = prepare(context, options)
    result = {'maps': 0, 'misses': 0, 'wrong': 0, 'skipped': 0}
    total = sum(len(numbers(t, options)) for t in targets)
    staged = []
    checks = []
    finished = 0
    committed = False
    try:
        yield 0., "Checking mesh maps"
        for target in targets:
            stack = target.mat.paint_stack
            if automatic:
                paint_maps.validate_maps(context)
            batches = {}
            keys = {}
            for tile in numbers(target, options):
                label = f"{target.mat.name} · {tile}"
                keys[tile] = signatures(context, target, options, selected, automatic=automatic, tile=tile)
                todo = [r for r in selected if needed(stack, r, tile, keys[tile][r], automatic, options.incremental)]
                result['skipped'] += len(selected)-len(todo)
                if todo:
                    checks.append((target, tile, keys[tile]))
                    worker = render(context, target, options, todo, tile)
                    try:
                        while True:
                            try:
                                part = next(worker)
                            except StopIteration as done:
                                images = done.value
                                break
                            yield (finished+.9*part)/total, label
                    finally:
                        worker.close()
                    for role in images:
                        images[role] = resolve(images[role], role, target.size)
                    batches[tile] = images
                finished += 1
            filter_tiles(batches, options)
            for tile, outputs in batches.items():
                for role, pixels in outputs.items():
                    name = map_key(role, tile)
                    image = paint_maps.packed_map(target.mat.name + " " + name.title(), pixels, channel_packed=True)
                    staged.append((stack, name, image, keys[tile][role]))
                    image['material_bake'] = True
                    if role == 'RAY_ERRORS':
                        image["misses"] = int(pixels[..., 0].sum())
                        image["wrong"] = int(pixels[..., 1].sum())
                        result['misses'] += image["misses"]
                        result['wrong'] += image["wrong"]
                    else:
                        result['maps'] += 1
            yield finished / total, target.mat.name
        # A driver, an operator or a script may have changed geometry between timer events.
        context.view_layer.update()
        for target, tile, expected in checks:
            if signatures(context, target, options, selected, automatic=automatic, tile=tile) != expected:
                raise Cancelled("Bake input changed. Check meshes and try again")
        replaced = publish(staged)
        committed = True
        notify(staged, replaced)
        return result
    finally:
        if not committed:
            for _, _, image, _ in staged:
                if not image.users:
                    bpy.data.images.remove(image)
