# SPDX-License-Identifier: GPL-2.0-or-later
"""Validate native and paint property references in exported libraries."""
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'scripts/startup/bl_operators'))
import material_pack as pack


def reject(block, message):
    try:
        pack.dependencies(block)
    except ValueError as ex:
        assert message in str(ex), ex
    else:
        raise AssertionError(f"Expected {message}")


def image(name):
    result = bpy.data.images.new(name, 16, 16, alpha=True)
    result.pixels[0] = 1
    result.pack()
    return result


def test_references():
    obj = bpy.context.object
    mat = bpy.data.materials.new("Painted")
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    assert bpy.ops.material.native_start(resolution=64) == {'FINISHED'}
    layer = next(entry.uid for entry in mat.native_paint.entries if entry.kind == 'LAYER')
    assert bpy.ops.material.native_target(uid=layer, channel='mask') == {'FINISHED'}
    for entry in mat.native_paint.entries:
        if entry.image:
            entry.image.pack()
    tree = bpy.data.node_groups.new("Surface", 'ShaderNodeTree')
    node = tree.nodes.new("ShaderNodeTexImage")
    node.image = image("Nested")
    mat.node_tree.nodes.new("ShaderNodeGroup").node_tree = tree
    entries = pack.dependencies(mat)['images']
    assert {'color', 'mask', 'image'} <= {entry['role'] for entry in entries}, entries
    assert "Nested" in {entry['name'] for entry in entries}
    node.image = bpy.data.images.new("Not packed", 4, 4)
    reject(mat, "Pack image")
    node.image = image("Absolute")
    node.image.filepath_raw = "/private/absolute.png"
    reject(mat, "author paths")
    node.image = None
    target = tree.nodes.new("ShaderNodeTexCoord")
    target.object = bpy.context.object
    reject(mat, "OBJECT")
    target.object = None
    script = tree.nodes.new("ShaderNodeScript")
    reject(mat, "unsupported node")
    tree.nodes.remove(script)
    tree.nodes.new("ShaderNodeUVMap").uv_map = "Explicit"
    assert pack.dependencies(mat)['bindings'] == ['UVMAP:Explicit']
    mat.driver_add('roughness')
    reject(mat, "drivers")
    brush = bpy.data.brushes.new("Custom", mode='TEXTURE_PAINT')
    brush.texture = bpy.data.textures.new("Tip", type='IMAGE')
    brush.texture.image = image("Tip")
    assert pack.dependencies(brush)['images'][0]['role'] == 'tip'


def test_link(folder):
    tree = bpy.data.node_groups.new("Linked graph", 'ShaderNodeTree')
    path = str(folder / "external.blend")
    bpy.data.libraries.write(path, {tree}, fake_user=True)
    with bpy.data.libraries.load(path, link=True) as (_, target):
        target.node_groups = [tree.name]
    mat = bpy.data.materials.new("Linked")
    mat.node_tree.nodes.new("ShaderNodeGroup").node_tree = target.node_groups[0]
    reject(mat, "linked")


with tempfile.TemporaryDirectory() as temp:
    test_references()
    test_link(Path(temp))
print("PASS packed paint, brush and nested dependencies")
