# SPDX-License-Identifier: GPL-2.0-or-later
"""Graph copies, revision migration and offline rollback after removing the authoring packs."""
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_publish as library
from bl_operators import material_publish_versions as revisions, material_shelf as shelf


def run(root):
    source = md.new('Original')
    control = md.add(source, 'CONSTANT', Value=.3)
    md.expose(control, 'Value', name='Level', minimum=0., maximum=1.)
    md.output(source, control, 'Value', 'height')
    second = md.add(source, 'CONSTANT', Value=.6)
    md.expose(second, 'Value', name='Variation', minimum=.1, maximum=.9)
    md.output(source, second, 'Value', 'roughness')
    image = bpy.data.images.new("Dye", 32, 32, alpha=True)
    pixels = np.full((32, 32, 4), (.2, .4, .1, 1.), np.float32)
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    child = md.new('Dye')
    picture = md.add(child, 'IMAGE', image=image)
    md.output(child, picture, 'Color', 'color')
    md.output(source, md.group(source, child), 'color', 'color')
    first = root / 'first'
    later = root / 'next'
    library.publish(first, source, uid='timber', version=1)
    control.controls[0].name = 'Depth'
    control.controls[0].value = .46
    second.controls.clear()
    library.publish(later, source, uid='timber', version=2)
    shelf.register_library(bpy.context, first)
    assert bpy.ops.material.graph_revision(action='COPY', token=str(first)+'/timber') == {'FINISHED'}
    a = md.active(bpy.context)
    b = library.load(first, 'timber')
    left, right = [next(n.child for n in t.nodes if hasattr(n, 'child')) for t in (a, b)]
    assert left != right
    im1, im2 = [next(n.image for n in t.nodes if getattr(n, 'image', None)) for t in (left, right)]
    im1.pixels[0] = .8
    assert im1 != im2 and abs(im2.pixels[0]-.2) < .01
    md.parameters(a)[0].value = .88
    md.parameters(a)[1].value = .45
    assert abs(md.parameters(b)[0].value-.3) < 1e-5
    assert not a['publication_track']
    md.activate(bpy.context, a)
    assert bpy.ops.material.graph_revision(action='TRACK') == {'FINISHED'}
    before = set(bpy.data.user_map())
    report = revisions.upgrade(a, later, preview=True)
    assert 'Depth' in str(report['changed']) and report['unresolved'] == ['Variation']
    assert set(bpy.data.user_map()) == before
    try:
        revisions.upgrade(a, later)
    except ValueError as ex:
        assert 'Variation' in str(ex)
    else:
        raise AssertionError("A removed override was silently dropped")
    assert set(bpy.data.user_map()) == before
    update = revisions.upgrade(a, later, reset=True, expected=report)
    assert len(md.parameters(update)) == 1 and abs(md.parameters(update)[0].value-.88) < 1e-5
    assert revisions.previous(update) == a
    assert a['publication_version'] == 1 and update['publication_version'] == 2
    assert a['publication_sha256'] != update['publication_sha256']
    md.activate(bpy.context, update)
    image.pack()
    im1.pack()
    location = str(root/'User.blend')
    bpy.ops.wm.save_as_mainfile(filepath=location)
    first.rename(root/'offline-v1')
    later.rename(root/'offline-v2')
    bpy.ops.wm.open_mainfile(filepath=location, load_ui=False)
    assert md.active(bpy.context)['publication_version'] == 2
    assert bpy.ops.material.graph_revision(action='ROLLBACK') == {'FINISHED'}
    original = md.active(bpy.context)
    assert original['publication_version'] == 1 and abs(md.parameters(original)[1].value-.45) < 1e-5
    np.testing.assert_allclose(md.evaluate(original, 32, 32)['height'], .88, atol=1e-6)
    print("PASS independent copies, tracked review, explicit reset, retained overrides and offline rollback")


with tempfile.TemporaryDirectory() as work:
    run(Path(work))
