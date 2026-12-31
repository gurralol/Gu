# SPDX-License-Identifier: GPL-2.0-or-later
"""Export the paint contribution into a new directory without replacing source images."""

from pathlib import Path
import tempfile

import bpy


def save_exr(path, values, alpha):
    import numpy as np
    h, w = values.shape[:2]
    image = bpy.data.images.new("Paint Export", w, h, alpha=True, float_buffer=True)
    scene = bpy.data.scenes.new("Paint Export")
    try:
        image.colorspace_settings.name = 'Non-Color'
        image.alpha_mode = 'CHANNEL_PACKED'
        scene.render.image_settings.file_format = 'OPEN_EXR'
        scene.render.image_settings.color_mode = 'RGBA'
        scene.render.image_settings.color_depth = '32'
        rgba = np.empty((h, w, 4), dtype=np.float32)
        rgba[:, :, :3] = values
        rgba[:, :, 3:] = alpha
        image.pixels.foreach_set(rgba.ravel())
        image.update()
        image.save_render(filepath=str(path), scene=scene)
        if not path.is_file():
            raise OSError("Could not save " + str(path))
    finally:
        bpy.data.images.remove(image)
        bpy.data.scenes.remove(scene)


def tangent_normal(height, convention, strength):
    """UV height derivatives in Blender bottom-up image order. Encode unit vectors."""
    import numpy as np
    dy, dx = np.gradient(height[:, :, 0])
    normal = np.stack((-dx*strength, dy*strength if convention == 'DIRECTX' else -dy*strength,
                       np.ones_like(dx)), axis=2)
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    return normal*.5 + .5


def save_png(path, channel, values, alpha, *, bits=16, srgb=False):
    """8/16-bit straight RGBA. Apply sRGB only to scene-linear color in standard Rec.709."""
    import numpy as np
    import struct
    import zlib
    from .paint_stack import CHANNELS
    h, w = values.shape[:2]
    rgb = np.divide(values, alpha, out=np.zeros_like(values), where=alpha > 0) if channel in CHANNELS else values
    from .material_channels import BUILTIN
    is_color = channel == 'color' or channel in BUILTIN and BUILTIN[channel].encoding == 'SCENE_LINEAR'
    if is_color:
        rgb = np.maximum(0, rgb)
        rgb = np.where(rgb <= .0031308, 12.92*rgb, 1.055*rgb**(1/2.4)-.055)
    elif channel == 'height':
        rgb = .5 + .5*rgb

    def chunk(tag, data):
        file.write(struct.pack(">I", len(data)))
        file.write(tag)
        file.write(data)
        file.write(struct.pack(">I", zlib.crc32(data, zlib.crc32(tag))))

    if bits not in {8, 16}:
        raise ValueError("Choose 8 or 16 bits for PNG")
    with path.open("xb") as file:
        file.write(b"\x89PNG\r\n\x1a\n")
        chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, bits, 6, 0, 0, 0))
        if srgb or is_color:
            chunk(b"sRGB", bytes([0]))
        else:
            chunk(b"gAMA", struct.pack(">I", 100000))
        stream = zlib.compressobj(4)
        line = np.empty((w, 4), dtype=np.float32)
        for row in reversed(range(h)):
            line[:, :3] = rgb[row]
            line[:, 3:] = alpha[row]
            encoded = np.rint(np.clip(line, 0, 1)*((1 << bits)-1)).astype(">u2" if bits == 16 else "u1")
            data = stream.compress(b"\0"+encoded.tobytes())
            if data:
                chunk(b"IDAT", data)
        chunk(b"IDAT", stream.flush())
        chunk(b"IEND", b"")


def export_maps(material, parent):
    from .paint_stack import tile_numbers
    stack = material.paint_stack
    if stack.version >= 2:
        from .material_output import validate_output
        validate_output(stack, bpy.context)
    if stack.sculpt_maps:
        from .paint_maps import sculpt_refresh
        obj = bpy.context.object
        if not obj or obj.type != 'MESH':
            raise ValueError("Select the source mesh for this sculpt map export")
        slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == material}
        if not slots or sculpt_refresh(obj.data, slots, stack, False):
            raise ValueError("Refresh sculpt maps on the source mesh before export")
    prefix = bpy.path.clean_name(material.name) + "_paint_"
    directory = Path(tempfile.mkdtemp(prefix=prefix, dir=parent))
    for number in tile_numbers(stack):
        export_tile(stack, directory, number)
    return directory


def export_tile(stack, directory, number):
    from .paint_stack import CHANNELS, composite

    if stack.version == 2:
        from .material_output import evaluate_tile
        channels = evaluate_tile(stack, number, packed=stack.export_preset == 'ORM')
    else:
        channels = None

    def read(role, base=None):
        if channels is not None:
            return channels[role]
        return composite(stack, role, tile=number, base=base)

    def write(channel, values, alpha):
        if stack.tile_count > 1 or number != 1001:
            channel_name = channel + "." + str(number)
        else:
            channel_name = channel
        if stack.export_format == 'PNG':
            save_png(directory / (channel_name + ".png"), channel, values, alpha)
        else:
            save_exr(directory / (channel_name + ".exr"), values, alpha)

    if stack.sculpt_maps:
        import numpy as np
        from .paint_stack import tile_buffer
        for entry in stack.sculpt_maps:
            if entry.stale or not entry.image:
                raise ValueError("Refresh sculpt maps before export")
            n = stack.resolution
            rgba = np.empty((n, n, 4), dtype=np.float32)
            tile_buffer(entry.image, number).pixels.foreach_get(rgba.ravel())
            label = entry.name.lower().replace(" ", "_")
            # Preserve signed relief in full precision regardless of color export format.
            filename = label + (("." + str(number)) if stack.tile_count > 1 or number != 1001 else "") + ".exr"
            save_exr(directory / filename, rgba[:, :, :3], rgba[:, :, 3:])
    if stack.export_preset == 'ORM':
        import numpy as np
        from .paint_maps import map_values
        orm = np.ones((stack.resolution, stack.resolution, 3), dtype=np.float32)
        if channels is not None and 'ao' in channels:
            orm[:, :, 0] = channels['ao'][0][..., 0]
        elif stack.maps.get('AO' if number == 1001 else f'AO.{number}'):
            ao = map_values(stack, 'AO', number)
            orm[:, :, 0] = 1 - ao[:, :, 3]*(1-ao[:, :, 0])
        orm[:, :, 1:2] = read('roughness', base=.5)[0]
        orm[:, :, 2:] = read('metallic', base=0)[0]
        write("orm", orm, np.ones_like(orm[:, :, :1]))
    for channel in CHANNELS:
        if stack.export_preset == 'UNLIT' and channel != 'color':
            continue
        if stack.export_preset == 'ORM' and channel in {'roughness', 'metallic'}:
            continue
        values, alpha = read(channel)
        write(channel, values, alpha)
        if channel == "height" and (channels is None or 'normal' not in channels):
            normal = tangent_normal(values, stack.normal_convention, stack.normal_strength)
            write("normal", normal, alpha*0 + 1)
    if channels is not None:
        for channel, (values, alpha) in channels.items():
            if channel in CHANNELS or (channel == 'ao' and stack.export_preset == 'ORM'):
                continue
            if stack.export_preset == 'UNLIT' and channel in {'ao', 'normal'}:
                continue
            write(channel, values, alpha)


class MATERIAL_OT_paint_export(bpy.types.Operator):
    bl_idname = "material.paint_export"
    bl_label = "Export Paint Maps"
    bl_description = "Write the composited paint contribution into a new subdirectory"

    directory: bpy.props.StringProperty(subtype='DIR_PATH')

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.paint_stack.version in {1, 2} and mat.paint_stack.layers)

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if not self.directory:
            return {'CANCELLED'}
        try:
            mat = context.object.active_material
            stack = mat.paint_stack
            if stack.version == 1 and stack.export_preset == 'ORM' and stack.maps.get('AO'):
                from .paint_maps import validate_maps
                validate_maps(context)
            path = export_maps(mat, bpy.path.abspath(self.directory))
        except (ValueError, RuntimeError, OSError, MemoryError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, "Saved paint maps in " + str(path))
        return {'FINISHED'}
