# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify the steel export on a small cube, or retain fixture renders in two processes.

Use --offline-mode and a fresh user directory for each retained run.
Append -- --save <new-dir> --source <fixture.blend> --size 1024, then -- --verify <dir>.
"""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import struct
import sys
import tempfile
from time import perf_counter
import zlib

import bpy
import numpy as np
from bl_operators import material_recipe, paint_maps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from image_compare import assert_image_close

TIMES = {}
# Independent local finishes. Mark positions lie on the visible right side and crown.
FINISHES = {
    'Enclosure': dict(color=(.68, .14, .025), wear=.41, dirt=.3, scale=31., seed=14),
    'Crown': dict(color=(.025, .24, .26), wear=.39, dirt=.24, scale=48., seed=7),
}


def mark_start(stack):
    u, v = (.36, .58) if stack.source_object.name == 'Enclosure' else (.5, .5)
    return int(u*stack.resolution), int(v*stack.resolution)


@contextmanager
def timed(label):
    start = perf_counter()
    yield
    TIMES[label] = round(perf_counter() - start, 3)
    print(label, TIMES[label], 's', flush=True)


def pixels(image):
    data = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(data)
    return data.reshape(*reversed(image.size), 4)


def load_exr(path):
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = 'Non-Color'
    image.alpha_mode = 'CHANNEL_PACKED'
    return image


def read_png(path, size):
    # Read the writer's unfiltered 16-bit scanlines before Blender applies any transform.
    data = bytearray()
    with path.open('rb') as file:
        assert file.read(8) == b'\x89PNG\r\n\x1a\n'
        while True:
            length, tag = struct.unpack('>I4s', file.read(8))
            chunk = file.read(length)
            assert struct.unpack('>I', file.read(4))[0] == zlib.crc32(tag+chunk)
            if tag == b'IHDR':
                assert struct.unpack('>IIBBBBB', chunk) == (size, size, 16, 6, 0, 0, 0)
            elif tag == b'IDAT':
                data.extend(chunk)
            elif tag == b'IEND':
                break
    rows = np.frombuffer(zlib.decompress(data), np.uint8).reshape(size, size*8+1)
    assert not rows[:, 0].any()
    return rows[::-1, 1:].view('>u2').reshape(size, size, 4)


def png_codes(role, rgba):
    rgb = rgba[:, :, :3]
    alpha = rgba[:, :, 3:]
    if role in {'height', 'color'}:
        rgb = np.divide(rgb, alpha, out=np.zeros_like(rgb), where=alpha > 0)
        if role == 'color':
            rgb = np.where(rgb <= .0031308, 12.92*rgb, 1.055*np.maximum(rgb, 0)**(1/2.4)-.055)
        else:
            rgb = .5*(1+rgb)
    return np.rint(65535*np.clip(np.concatenate((rgb, alpha), axis=2), 0, 1))


def encoded_normal(stack, height):
    # Central differences and one-sided edges, independent of the export implementation.
    dx = np.empty_like(height)
    dx[:, 1:-1] = (height[:, 2:]-height[:, :-2])*.5
    dx[:, (0, -1)] = height[:, (1, -1)]-height[:, (0, -2)]
    dy = np.empty_like(height)
    dy[1:-1] = (height[2:]-height[:-2])*.5
    dy[[0, -1]] = height[[1, -1]]-height[[0, -2]]
    dx *= -stack.normal_strength
    dy *= -stack.normal_strength if stack.normal_convention == 'OPENGL' else stack.normal_strength
    z = 1/np.sqrt(1+dx*dx+dy*dy)
    return np.stack((.5+.5*dx*z, .5+.5*dy*z, .5+.5*z, np.ones_like(z)), axis=2)


def preview():
    assert bpy.ops.material.paint_proof(channel='MATERIAL') == {'FINISHED'}
    nodes = bpy.context.object.active_material.node_tree.nodes
    group, = (node for node in nodes if node.get("material_preview") and node.type == 'GROUP')
    return group.node_tree


def check_maps(folder, stack, group):
    def compare(role, expected):
        path, = folder.glob('*/' + role + '.exr')
        image = load_exr(path)
        rgba = pixels(image)
        bpy.data.images.remove(image)
        assert_image_close(rgba, expected, folder / (role+'.ppm'), normal=role == 'normal')
        path, = folder.glob('*/' + role + '.png')
        encoded = read_png(path, stack.resolution)
        assert_image_close(encoded, png_codes(role, expected), folder / (role+'-png.ppm'), atol=1)

    compare('color', pixels(group.nodes['color'].image))
    orm = paint_maps.map_values(stack, 'AO')
    orm[:, :, 0] = 1-orm[:, :, 3]*(1-orm[:, :, 0])
    orm[:, :, 1] = pixels(group.nodes['roughness'].image)[:, :, 0]
    orm[:, :, 2] = pixels(group.nodes['metallic'].image)[:, :, 0]
    orm[:, :, 3] = 1
    u, v = mark_start(stack)
    assert orm[v, u, 2] > .99 and orm[v, u, 1] < orm[v, u-1, 1]
    assert np.ptp(orm[:, :, 2]) > .1
    compare('orm', orm)
    height = pixels(group.nodes['height'].image)
    assert height[v, u, 0] < 0 and np.max(height[:, :, 0]) > 0
    compare('height', height)
    compare('normal', encoded_normal(stack, height[:, :, 0]))


def import_material(folder):
    """Build a separate Principled shader from EXRs with the proof's bump distance."""
    material = bpy.data.materials.new("Reimport")
    tree = material.node_tree

    def texture(role):
        path, = folder.glob('*/' + role + '.exr')
        tex = tree.nodes.new("ShaderNodeTexImage")
        tex.image = load_exr(path)
        return tex.outputs['Color']

    shader = tree.nodes['Principled BSDF']
    tree.links.new(texture('color'), shader.inputs['Base Color'])
    split = tree.nodes.new("ShaderNodeSeparateColor")
    tree.links.new(texture('orm'), split.inputs[0])
    tree.links.new(split.outputs[1], shader.inputs['Roughness'])
    tree.links.new(split.outputs[2], shader.inputs['Metallic'])
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs['Distance'].default_value = .02
    tree.links.new(texture('height'), bump.inputs['Height'])
    tree.links.new(bump.outputs[0], shader.inputs['Normal'])
    bpy.context.object.active_material = material


def render(path):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = 'OPENIMAGEDENOISE'
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.seed = 7834
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_depth = '8'
    previous = scene.render.filepath
    scene.render.filepath = str(path)
    try:
        assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    finally:
        scene.render.filepath = previous


def save(folder, size, source=None, *, rendered=False):
    if source:
        bpy.ops.wm.open_mainfile(filepath=str(source.resolve()))
        # Retain the fixture camera and open in a useful state for hands-on review.
        for area in bpy.context.screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.shading.type = 'MATERIAL'
            elif area.type == 'PROPERTIES':
                area.spaces.active.context = 'MATERIAL'
    finish = FINISHES.get(bpy.context.object.name, {})
    with timed("apply"):
        mat = material_recipe.apply_steel(bpy.context, resolution=size, **finish)
    stack = mat.paint_stack
    assert stack.export_preset == 'ORM' and stack.resolution == size
    # Deterministic UV-space scratch. Check that the mark contributes after reopening.
    layer, = (layer for layer in stack.layers if layer.recipe_role == 'scratch')
    mark = pixels(layer.coverage)
    u, v = mark_start(stack)
    for y in range(v, v+size//10):
        x = u + (y-v)//4
        mark[y, x:x+max(1, size//256)] = 1
    layer.coverage.pixels.foreach_set(mark.ravel())
    layer.coverage.update()
    layer.coverage.pack()
    material_recipe.refresh(stack)
    with timed("preview"):
        group = preview()
    if rendered:
        render(folder / 'preview.png')
    if not source:
        stack.normal_convention = 'DIRECTX'
    for fmt in ('PNG', 'EXR'):
        stack.export_format = fmt
        with timed(fmt):
            assert bpy.ops.material.paint_export(directory=str(folder)) == {'FINISHED'}
        assert len(list(folder.glob('*/*.' + fmt.lower()))) == 4
    check_maps(folder, stack, group)
    assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
    with timed("save"):
        assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'steel.blend'), compress=True) == {'FINISHED'}


def verify(folder, *, rendered=False):
    with timed("open"):
        assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'steel.blend'), load_ui=False) == {'FINISHED'}
    assert not bpy.data.libraries
    assert all(im.packed_file for im in bpy.data.images if im.source == 'FILE' and im.users)
    stack = bpy.context.object.active_material.paint_stack
    assert stack.source_object == bpy.context.object and stack.export_preset == 'ORM'
    layer, = (layer for layer in stack.layers if layer.recipe_role == 'scratch')
    u, v = mark_start(stack)
    assert pixels(layer.coverage)[v, u, 3] == 1
    with timed("reopened_preview"):
        group = preview()
    assert all(entry.image.packed_file and not entry.stale for entry in stack.maps)
    check_maps(folder, stack, group)
    assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
    if rendered:
        import_material(folder)
        render(folder / 'reimport.png')
        images = [bpy.data.images.load(str(folder / name)) for name in ('preview.png', 'reimport.png')]
        for image in images:
            image.colorspace_settings.name = 'Non-Color'
        before, after = (np.rint(pixels(image)*255) for image in images)
        print("Peak render error, 8-bit codes", np.max(np.abs(before-after)))
        assert_image_close(before, after, folder / 'render.ppm', atol=1)


def main():
    if "--" not in sys.argv:
        with tempfile.TemporaryDirectory() as output:
            save(Path(output), 64)
            verify(Path(output))
    else:
        parser = argparse.ArgumentParser()
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument('--save', type=Path)
        mode.add_argument('--verify', type=Path)
        mode.add_argument('--timings', type=Path, help="Record warm operator times in a new JSON file")
        parser.add_argument('--source', type=Path)
        parser.add_argument('--size', type=int, default=1024)
        args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
        assert not bpy.app.online_access
        if args.timings:
            assert args.source and args.source.is_file()
            trials = []
            for _ in range(4):
                with tempfile.TemporaryDirectory() as output:
                    save(Path(output), args.size, args.source)
                    verify(Path(output))
                    trials.append(TIMES.copy())
            with args.timings.open('x', encoding='utf-8') as file:
                json.dump(dict(warmup=trials[0], trials=trials[1:]), file, indent=2)
            return
        elif args.save:
            assert args.source and args.source.is_file()
            args.save.mkdir(parents=True)
            save(args.save.resolve(), args.size, args.source, rendered=True)
            log = args.save / 'save.json'
        else:
            verify(args.verify.resolve(), rendered=True)
            log = args.verify / 'verify.json'
        log.write_text(json.dumps(TIMES, indent=2)+'\n', encoding='utf-8')
    print("PASS Weathered Painted Steel delivery checks")


if __name__ == '__main__':
    main()
