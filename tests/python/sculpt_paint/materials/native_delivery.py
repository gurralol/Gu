# SPDX-License-Identifier: GPL-2.0-or-later
"""Files written by Export Textures, decoded again and compared with the paint."""
import os
import struct
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import paint_export

SIZE = 64
COLOR, ROUGH, METAL = (153/255, 77/255, 26/255), .25, .75


def encode(value):
    value = np.asarray(value, float)
    return np.where(value <= .0031308, value*12.92, 1.055*np.maximum(value, 0)**(1/2.4)-.055)


def scene(tiles=""):
    """A plane with a layer that covers the left half."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_plane_add()
    obj = bpy.context.object
    mat = bpy.data.materials.new("My Paint")
    obj.data.materials.append(mat)
    assert bpy.ops.material.native_start(resolution=SIZE, tiles=tiles) == {'FINISHED'}
    stack = mat.native_paint
    canvas = next(e.image for e in stack.entries if e.kind == 'TARGET' and e.image)
    values = np.zeros((SIZE, SIZE, 4), np.float32)
    values[:, :SIZE//2] = *COLOR, 1
    canvas.pixels.foreach_set(values.ravel())
    canvas.update()
    node = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    settings = mat.paint_export
    settings.directory = tempfile.mkdtemp()
    settings.padding = 0
    return mat, node, settings


def decode(value):
    value = np.asarray(value, float)
    return np.where(value <= .04045, value/12.92, ((value+.055)/1.055)**2.4)


def fill(mat, **roles):
    """A layer that covers everything with one value for each channel."""
    stack = mat.native_paint
    assert bpy.ops.paint.native_layer(action='FILL', name="Fill") == {'FINISHED'}
    uid = stack.active_uid
    for role, value in roles.items():
        if role not in {'color', 'height', 'roughness', 'metallic'}:
            assert bpy.ops.paint.native_layer(action='OUTPUT', uid=uid, name=role, channel=role) == {'FINISHED'}
        entry = next(e for e in stack.entries if e.parent_uid == uid and e.role == role)
        entry.locked = False
        entry.value = (*value, 1) if isinstance(value, tuple) else (value,)*3+(1,)


def run(mat, expected=None):
    assert bpy.ops.material.paint_export() == {'FINISHED'}
    folder = mat.paint_export.directory
    names = sorted(os.listdir(folder))
    if expected is not None:
        assert names == sorted(expected), names
    return {name: read(os.path.join(folder, name)) for name in names}


def read(path):
    image = bpy.data.images.load(path, check_existing=False)
    image.colorspace_settings.name = 'Non-Color'
    image.alpha_mode = 'CHANNEL_PACKED'
    assert tuple(image.size) == (SIZE, SIZE), (path, tuple(image.size))
    result = np.array(image.pixels[:], np.float32).reshape(SIZE, SIZE, 4)
    bpy.data.images.remove(image)
    return result


def refused(text):
    try:
        status = bpy.ops.material.paint_export()
    except RuntimeError as error:
        assert text in str(error), error
    else:
        raise AssertionError((text, status))


def near(value, expected, step):
    np.testing.assert_allclose(value, np.broadcast_to(expected, np.shape(value)), atol=step)


def header(path):
    """Bits and channels as another program reads them."""
    data = open(path, 'rb').read(40)
    if path.endswith('.png'):
        assert data[:8] == b'\x89PNG\r\n\x1a\n'
        return data[24], {2: 3, 6: 4}[data[25]]
    if path.endswith('.tga'):
        return 8, data[16]//8
    assert struct.unpack('<I', data[:4])[0] == 20000630
    return 32, None


def formats():
    """Every format holds the painted color, and the material where nothing is painted."""
    for kind, step, bits in (('PNG8', .51/255, 8), ('PNG16', .51/65535+1e-6, 16), ('TGA', .51/255, 8),
                             ('EXR', 1e-5, 32)):
        mat, node, settings = scene()
        node.inputs['Base Color'].default_value = .1, .2, .4, 1
        settings.preset, settings.format = 'COLOR', kind
        ending = paint_export.EXTENSIONS[kind]
        pixels = run(mat, ["My_Paint_BaseColor"+ending])["My_Paint_BaseColor"+ending]
        # The canvas holds display colors in 8 bits, and EXR files hold linear colors.
        stored = np.rint(np.array(COLOR)*255)/255
        painted = decode(stored) if kind == 'EXR' else stored
        below = (.1, .2, .4) if kind == 'EXR' else encode((.1, .2, .4))
        near(pixels[:, :30, :3], painted, step)
        near(pixels[:, 34:, :3], below, step)
        near(pixels[..., 3], 1, 1e-6)
        found = header(os.path.join(settings.directory, "My_Paint_BaseColor"+ending))
        assert found[0] == bits and found[1] in {3, None}, found
        # Without the material, unpainted areas are transparent.
        settings.fill, settings.replace = False, True
        pixels = run(mat)["My_Paint_BaseColor"+ending]
        near(pixels[:, :30, 3], 1, 1e-6)
        near(pixels[:, 34:, 3], 0, 1e-6)
        near(pixels[:, :30, :3], painted, step)


def presets():
    """Each program gets its own files, channels and normal direction."""
    expected = {
        'PBR': {"BaseColor", "Normal", "Roughness", "Metallic", "Height", "Coat"},
        'GLTF': {"BaseColor", "Normal", "ORM"}, 'UNREAL': {"BaseColor", "Normal", "ORM"},
        'UNITY': {"BaseColor", "Normal", "MetallicSmoothness", "Height"},
        'HDRP': {"BaseColor", "Normal", "MaskMap", "Height"},
        'COLOR': {"BaseColor"}, 'HEIGHT': {"Height"},
    }
    green = {}
    for preset, names in expected.items():
        mat, _, settings = scene()
        fill(mat, roughness=ROUGH, metallic=METAL, coat=.5)
        # A slope along V, so that the normal leans.
        stack = mat.native_paint
        assert bpy.ops.paint.native_layer(action='PAINT', name="Relief") == {'FINISHED'}
        uid = next(e.uid for e in stack.entries if e.name == "Relief" and e.kind == 'LAYER')
        assert bpy.ops.material.native_target(uid=uid, channel='height') == {'FINISHED'}
        ramp = stack.entries[stack.active_uid].image
        values = np.ones((SIZE, SIZE, 4), np.float32)
        values[..., :3] = np.linspace(0, .5, SIZE)[:, None, None]
        ramp.pixels.foreach_set(values.ravel())
        ramp.update()
        assert stack.is_valid
        settings.preset = preset
        ending = {'PBR': '.png', 'HEIGHT': '.exr'}.get(preset, '.png')
        _, left = paint_export.files(mat)
        found = run(mat, ["My_Paint_"+name+ending for name in names])
        maps = {name.removeprefix("My_Paint_").partition('.')[0]: value[32, 32] for name, value in found.items()}
        step = .51/255
        if "ORM" in maps:
            near(maps["ORM"], (1, ROUGH, METAL, 1), step)
            assert "Coat Weight" in left and "Height" in left, left
        if "MetallicSmoothness" in maps:
            near(maps["MetallicSmoothness"], (METAL, METAL, METAL, 1-ROUGH), step)
        if "MaskMap" in maps:
            near(maps["MaskMap"], (METAL, 1, 1, 1-ROUGH), step)
        if preset == 'PBR':
            assert not left
            near(maps["Roughness"][:3], ROUGH, 1e-4)
            near(maps["Metallic"][:3], METAL, 1e-4)
            near(maps["Coat"][:3], .5, 1e-4)
            # Half is flat in files that cannot hold negative height.
            near(maps["Height"][:3], .5+.5*.5*32/63, 1e-3)
        if preset == 'HEIGHT':
            near(maps["Height"][:3], .5*32/63, 1e-5)
        if "Normal" in maps:
            green[preset] = float(maps["Normal"][1])
    slope = 4*.5/63
    lean = .5*slope/(1+slope*slope)**.5
    near(green.pop('UNREAL'), .5+lean, .51/255)
    near(list(green.values()), .5-lean, .51/255)


def shade():
    """Baked ambient occlusion fills its channel, and paint on that channel comes first."""
    mat, _, settings = scene()
    stack = mat.native_paint
    image = bpy.data.images.new("Shade", SIZE, SIZE, alpha=True, float_buffer=True)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set(np.tile((.3, .3, .3, 1), SIZE*SIZE).astype(np.float32))
    image.alpha_mode = 'CHANNEL_PACKED'
    image.pack()
    assert bpy.ops.material.bind_native_map(role='AO', image=image.name) == {'FINISHED'}
    settings.preset = 'GLTF'
    near(run(mat)["My_Paint_ORM.png"][..., 0], .3, .51/255)
    settings.preset, settings.replace = 'PBR', True
    settings.directory = tempfile.mkdtemp()
    assert "My_Paint_Occlusion.png" in run(mat)


def extras():
    """Painted opacity and glow are exported, also while they are connected to the shader."""
    mat, node, settings = scene()
    node.inputs['Emission Strength'].default_value = 1
    fill(mat, opacity=.4, emission=(.2, .5, .1))
    assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}
    assert node.inputs['Alpha'].is_linked and node.inputs['Emission Color'].is_linked
    settings.preset = 'GLTF'
    found = run(mat, ["My_Paint_BaseColor.png", "My_Paint_Normal.png", "My_Paint_ORM.png", "My_Paint_Emission.png"])
    near(found["My_Paint_Emission.png"][..., :3], encode((.2, .5, .1)), .51/255)
    near(found["My_Paint_BaseColor.png"][..., 3], .4, .51/255)


def unused():
    """Only channels with paint count, and hidden layers do not."""
    mat, _, settings = scene()
    stack = mat.native_paint
    assert list(paint_export.channels(stack)) == ['color']
    fill(mat, roughness=.3, coat=.5)
    assert {'color', 'roughness', 'coat'} <= set(paint_export.channels(stack))
    layer = next(e for e in stack.entries if e.name == "Fill")
    layer.hidden = True
    assert list(paint_export.channels(stack)) == ['color']
    settings.preset = 'UNREAL'
    assert not paint_export.files(mat)[1]


def names():
    """Patterns make safe names, and mistakes are explained before anything is written."""
    mat, _, settings = scene()
    mat.name = 'Böse: a/b "x"'
    settings.preset = 'COLOR'
    todo = paint_export.plan(bpy.context, mat)
    assert [job[2] for job in todo.jobs] == ["Böse_a_b_x__BaseColor.png"], todo.jobs
    settings.pattern = "T_{object}_{map}"
    assert paint_export.plan(bpy.context, mat).jobs[0][2] == "T_Plane_BaseColor.png"
    for pattern, text in (("{material}", "Keep {map}"), ("../{map}", "slashes"), ("{nope}_{map}", "Use {material}"),
                          ("{map}{", "Use {material}"), ("x"*250+"{map}", "shorter")):
        settings.pattern = pattern
        refused(text)
    settings.pattern = "{material}_{map}"
    settings.directory = ""
    refused("Choose a folder")
    settings.directory = "//textures"
    refused("Save the file first")
    path = os.path.join(tempfile.mkdtemp(), "project.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    assert bpy.ops.material.paint_export() == {'FINISHED'}
    assert len(os.listdir(os.path.join(os.path.dirname(path), "textures"))) == 1


def existing():
    """Files are only replaced when asked, and a failure leaves all of them as they were."""
    mat, node, settings = scene()
    settings.preset = 'GLTF'
    first = run(mat)
    path = os.path.join(settings.directory, "My_Paint_ORM.png")
    other = os.path.join(settings.directory, "notes.txt")
    open(other, 'w').write("mine")
    before = open(path, 'rb').read()
    node.inputs['Roughness'].default_value = .9
    refused("Some files already exist")
    settings.replace = True
    # A texture under the paint cannot be filled in. Nothing may change.
    noise = mat.node_tree.nodes.new('ShaderNodeTexNoise')
    mix = next(l.from_node for l in mat.node_tree.links if l.to_socket == node.inputs['Metallic'])
    base = next(s for s in mix.inputs if s.name == 'A' and s.type == 'VALUE' and s.enabled)
    link = mat.node_tree.links.new(noise.outputs[0], base)
    try:
        bpy.ops.material.paint_export()
    except RuntimeError as error:
        assert "Nothing was exported" in str(error) and "Turn off Fill" in str(error), error
    else:
        raise AssertionError("Exported a linked input as a constant")
    assert open(path, 'rb').read() == before
    assert sorted(os.listdir(settings.directory)) == sorted([*first, "notes.txt"])
    mat.node_tree.links.remove(link)
    assert bpy.ops.material.paint_export() == {'FINISHED'}
    near(read(path)[..., 1], .9, .51/255)
    assert open(other).read() == "mine"


def tiles():
    """Each UV tile gets its own files."""
    mat, _, settings = scene(tiles="1001, 1002")
    settings.preset = 'GLTF'
    run(mat, [f"My_Paint_{name}.{tile}.png" for name in ("BaseColor", "Normal", "ORM") for tile in (1001, 1002)])
    settings.pattern, settings.directory = "{udim}-{map}", tempfile.mkdtemp()
    settings.preset = 'COLOR'
    run(mat, ["1001-BaseColor.png", "1002-BaseColor.png"])


def custom():
    """Files with chosen names and channels. They start with those of the last preset."""
    mat, _, settings = scene()
    fill(mat, color=(.5, .2, .1), roughness=ROUGH, metallic=METAL, height=.2)
    reference = {}
    for preset in ('PBR', 'GLTF', 'UNREAL', 'UNITY', 'HDRP', 'COLOR', 'HEIGHT'):
        settings.files.clear()
        settings.directory, settings.preset = tempfile.mkdtemp(), preset
        reference = run(mat)
        previous = settings.format
        settings.directory, settings.preset = tempfile.mkdtemp(), 'CUSTOM'
        assert settings.format == previous
        copy = run(mat, reference)
        for name in reference:
            np.testing.assert_array_equal(copy[name], reference[name], err_msg=preset+name)
    settings.files.clear()
    refused("Add a file")
    settings.format = 'PNG16'
    for _ in range(3):
        assert bpy.ops.material.paint_export_file() == {'FINISHED'}
    assert [item.name for item in settings.files] == ["Texture1", "Texture2", "Texture3"]
    assert bpy.ops.material.paint_export_file(index=1) == {'FINISHED'}
    first, second = settings.files
    first.name, first.content = "Gloss", '!roughness'
    second.name, second.content = "Mix", 'PACKED'
    second.red, second.green, second.blue, second.alpha = 'metallic', 'black', 'white', '!roughness'
    settings.directory = tempfile.mkdtemp()
    maps = run(mat, ["My_Paint_Gloss.png", "My_Paint_Mix.png"])
    near(maps["My_Paint_Gloss.png"], (1-ROUGH,)*3+(1,), 1e-4)
    near(maps["My_Paint_Mix.png"], (METAL, 0, 1, 1-ROUGH), 1e-4)
    assert {"Height"} <= set(paint_export.plan(bpy.context, mat).left)
    second.name = "Gloss"
    refused("Two files")
    second.name = " "
    refused("name")


def saved():
    """Export settings can be kept and used for another material."""
    mat, _, settings = scene()
    settings.preset = 'UNITY'
    settings.preset = 'CUSTOM'
    settings.files[0].name, settings.padding, settings.format, settings.versions = "Albedo", 5, 'TGA', True
    names = [(f.name, f.content, f.red, f.alpha) for f in settings.files]
    directory = settings.directory
    assert bpy.ops.material.paint_export_preset(name="Studio") == {'FINISHED'}
    path = bpy.utils.preset_find("Studio", "material_paint_export")
    settings.files.clear()
    settings.preset, settings.padding, settings.versions, settings.directory = 'PBR', 16, False, "//other"
    assert bpy.ops.script.execute_preset(filepath=path, menu_idname="MATERIAL_PT_paint_export_presets") == {'FINISHED'}
    assert [(f.name, f.content, f.red, f.alpha) for f in settings.files] == names
    assert (settings.preset, settings.padding, settings.format, settings.versions) == ('CUSTOM', 5, 'TGA', True)
    assert settings.directory == "//other" != directory
    assert bpy.ops.material.paint_export_preset(name="Studio", remove_name=True) == {'FINISHED'}
    assert not os.path.exists(path)


def versions():
    """Each export gets its own folder, and a failed one leaves nothing behind."""
    mat, node, settings = scene()
    settings.preset, settings.versions = 'GLTF', True
    os.mkdir(os.path.join(settings.directory, "v007"))
    os.mkdir(os.path.join(settings.directory, "valley"))
    for name in ("v008", "v009"):
        assert bpy.ops.material.paint_export() == {'FINISHED'}
        assert len(os.listdir(os.path.join(settings.directory, name))) == 3
    noise = mat.node_tree.nodes.new('ShaderNodeTexNoise')
    mix = next(l.from_node for l in mat.node_tree.links if l.to_socket == node.inputs['Metallic'])
    mat.node_tree.links.new(noise.outputs[0], next(s for s in mix.inputs
                                                   if s.name == 'A' and s.type == 'VALUE' and s.enabled))
    refused("Turn off Fill")
    assert sorted(os.listdir(settings.directory)) == ["v007", "v008", "v009", "valley"]


def batch():
    """Several materials in one go, each with its own paint and the same settings."""
    mat, _, settings = scene()
    fill(mat, color=(1, 0, 0))
    first = bpy.context.object
    bpy.ops.mesh.primitive_plane_add()
    second = bpy.context.object
    for name, tiles_, color in (("Green", "", (0, 1, 0)), ("Blue", "1001 1002", (0, 0, 1))):
        other = bpy.data.materials.new(name)
        second.data.materials.append(other)
        second.active_material_index = len(second.material_slots)-1
        assert bpy.ops.material.native_start(resolution=SIZE, tiles=tiles_) == {'FINISHED'}
        fill(other, color=color)
    second.data.materials.append(bpy.data.materials.new("Not Painted"))
    second.data.materials.append(mat)
    bpy.context.view_layer.objects.active = first
    settings.preset, settings.scope, settings.pattern = 'COLOR', 'OBJECTS', "{map}"
    first.select_set(False)
    second.select_set(False)
    refused("Select objects")
    first.select_set(True)
    maps = run(mat, ["BaseColor.png"])
    near(maps["BaseColor.png"][..., :3], (1, 0, 0), 1/255)
    settings.directory = tempfile.mkdtemp()
    second.select_set(True)
    everything = ["Blue_BaseColor.1001.png", "Blue_BaseColor.1002.png", "Green_BaseColor.png", "My_Paint_BaseColor.png"]
    maps = run(mat, everything)
    for name, color in (("Blue", (0, 0, 1)), ("Green", (0, 1, 0)), ("My_Paint", (1, 0, 0))):
        for file in (file for file in maps if file.startswith(name)):
            near(maps[file][..., :3], color, 1/255)
    first.select_set(False)
    second.select_set(False)
    settings.scope, settings.directory = 'FILE', tempfile.mkdtemp()
    run(mat, everything)
    # One material that fails stops all files, and is named.
    green = bpy.data.materials["Green"]
    node = next(n for n in green.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    noise = green.node_tree.nodes.new('ShaderNodeTexNoise')
    mix = next(l.from_node for l in green.node_tree.links if l.to_socket == node.inputs['Base Color'])
    green.node_tree.links.new(noise.outputs[1], next(s for s in mix.inputs
                                                     if s.name == 'A' and s.type == 'RGBA' and s.enabled))
    settings.directory = tempfile.mkdtemp()
    refused("Green: ")
    assert not os.listdir(settings.directory)


if __name__ == "__main__":
    chosen = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    for check in (formats, presets, shade, extras, unused, names, existing, tiles, custom, saved, versions, batch):
        if not chosen or check.__name__ in chosen:
            check()
            print("PASS", check.__name__, flush=True)
