# SPDX-License-Identifier: GPL-2.0-or-later
"""Images as fills, masks and grayscale patterns of native paint layers."""
from pathlib import Path

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty

SOURCES = {'UV_TEXTURE', 'PATTERN_IMAGE'}
VECTORS = {'normal', 'tangent_normal', 'tangent', 'coat_normal', 'subsurface_radius'}
COLORS = {'color', 'emission', 'specular_tint', 'coat_tint', 'sheen_tint'}


def children(stack, item):
    return [e for e in stack.entries if e.parent_uid == item.uid]


def image_entry(stack, effect):
    """The record that holds the image of a fill, mask or pattern."""
    return next((e for e in children(stack, effect) if e.role in SOURCES), None)


def covered(stack, layer, channel):
    """An image replaces the value of a channel, including its low to high patterns."""
    return any(e.parent_uid == layer and e.role == channel + '.UV_FILL' for e in stack.entries)


def choices(stack):
    """Images in the file that are not canvases, generated maps or shader outputs.

    Without users only pictures on disk are listed, because replaced canvases remain until saving.
    """
    used = {e.image for e in stack.entries if e.image and e.role not in SOURCES}
    return [image for image in bpy.data.images
            if image not in used and image.source in {'FILE', 'GENERATED'} and image.type != 'RENDER_RESULT'
            and not image.name.startswith(".") and (image.users or (image.filepath and not image.packed_file))
            and not any(key.startswith(("_gu_", "gu_map", "gu_paint")) for key in image.keys())]


def stored_image(image, *, data):
    """Independent packed copy. Painting data keeps raw values, and transparency wins over brightness."""
    import numpy as np
    if image.source not in {'FILE', 'GENERATED'} or image.is_multiview:
        raise ValueError("Choose a single image. Tiled images, sequences and movies cannot be fills")
    if not image.has_data and not len(image.pixels):
        raise ValueError(f"Cannot read {image.name}")
    width, height = image.size
    if not width or not height:
        raise ValueError(f"Cannot read {image.name}")
    space = image.colorspace_settings.name
    if not data and not image.is_float and space not in {'sRGB', 'Non-Color'}:
        raise ValueError(f"Set the color space of {image.name} to sRGB or Non-Color first")
    alpha = data and image.channels == 4 and image.alpha_mode != 'NONE'
    pixels = None
    if alpha or image.channels != 4 or image.source == 'GENERATED' or image.is_dirty:
        pixels = np.empty(width*height*image.channels, np.float32)
        image.pixels.foreach_get(pixels)
        pixels = pixels.reshape(-1, image.channels)
        alpha = alpha and pixels[:, 3].min() < .999
        if not alpha and image.channels == 4 and image.source == 'FILE' and not image.is_dirty:
            pixels = None
    if pixels is None:
        result = image.copy()
        try:
            if data and not image.is_float:
                result.colorspace_settings.name = 'Non-Color'
            if not result.packed_file:
                result.pack()
        except RuntimeError as error:
            bpy.data.images.remove(result)
            raise ValueError(f"Cannot store {image.name}") from error
    else:
        rgba = np.ones((width*height, 4), np.float32)
        if alpha:
            rgba[:, :3] = pixels[:, 3:]
        elif pixels.shape[1] >= 3:
            rgba[:, :pixels.shape[1]] = pixels
        else:
            rgba[:, :3] = pixels[:, :1]
        result = bpy.data.images.new(image.name, width, height, alpha=True, float_buffer=image.is_float,
                                     is_data=data or space == 'Non-Color')
        result.pixels.foreach_set(rgba.ravel())
        result.update()
        result.pack()
    result.use_fake_user = False
    return result


def transparent(image):
    import numpy as np
    if image.channels != 4 or image.alpha_mode == 'NONE':
        return False
    pixels = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(pixels)
    return bool(pixels[3::4].min() < .999)


def replace_image(mat, effect, image):
    """Swap the image and keep the mapping and every other setting."""
    stack = mat.native_paint
    old = image_entry(stack, effect)
    if not old:
        raise ValueError("Missing fill image")
    value, role, name = tuple(old.value), old.role, old.name
    previous, parent = old.image, effect.uid
    old.locked = False
    stack.remove(old)
    new = stack.add('TARGET', name=name, parent_uid=parent, role=role, image=image)
    new.value = value
    if previous and not previous.users:
        bpy.data.images.remove(previous)
    return stack.entries[parent]


def add_image(stack, layer, target, channel, image):
    """Add the records of one image use. The caller removes them if this fails."""
    title = image.name[:63]
    if target in {'PATTERN', 'PATTERN_MASK'}:
        effect = stack.add('EFFECT', name=title, parent_uid=layer, role='SURFACE.IMAGE')
        effect.value = (1, 0, 0, 0)
        uid = effect.uid
        stack.add('TARGET', name="Image", parent_uid=uid, role='PATTERN_IMAGE', image=image)
        role = channel + ('.mask' if target == 'PATTERN_MASK' else '')
        link = stack.add('REFERENCE', name="Pattern", parent_uid=layer, source_uid=uid, role=role)
        link.value = (0, 0, 0, 0)
    else:
        role = 'MASK' if target == 'MASK' else channel
        effect = stack.add('EFFECT', name=title, parent_uid=layer, role=role + '.UV_FILL')
        effect.value = (1, 1, 0, 0)
        uid = effect.uid
        stack.add('TARGET', name="Image", parent_uid=uid, role='UV_TEXTURE', image=image).value = (0, 0, 0, 0)
    return uid


class MATERIAL_OT_native_image(bpy.types.Operator):
    """Use an image on this layer. Gu stores its own copy in the file"""
    bl_idname = "material.native_image"
    bl_label = "Choose Image"
    bl_options = {'UNDO'}

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_image: bpy.props.BoolProperty(default=True, options={'HIDDEN', 'SKIP_SAVE'})
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN', 'SKIP_SAVE'})
    image: IntProperty(options={'HIDDEN', 'SKIP_SAVE'})
    target: EnumProperty(
        items=[('LAYER', "Layer", "New fill layer with this image as its color"),
               ('CHANNEL', "Channel", "Replace the color or value of a channel"),
               ('MASK', "Mask", "Show the layer where the image is bright"),
               ('PATTERN', "Pattern", "Blend a channel from a low value to its own by brightness"),
               ('PATTERN_MASK', "Pattern Mask", "Limit one channel to the bright areas"),
               ('REPLACE', "Replace", "Change the image and keep its settings")],
        options={'HIDDEN', 'SKIP_SAVE'})
    uid: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    channel: StringProperty(default="color", options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, 'active_material', None)
        return bool(mat and mat.is_editable and mat.native_paint.version)

    def invoke(self, context, event):
        if self.image:
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, context):
        pass

    def execute(self, context):
        from .material_workspace import publish_live
        mat = context.object.active_material
        stack = mat.native_paint
        loaded = stored = None
        known = {e.uid for e in stack.entries}
        created = []
        try:
            effect = stack.entries.get(self.uid) if self.target == 'REPLACE' else None
            layer = None if self.target in {'LAYER', 'REPLACE'} else stack.entries.get(self.uid)
            owner = stack.entries.get(effect.parent_uid) if effect else layer
            if self.target != 'LAYER' and (not owner or owner.kind != 'LAYER' or owner.locked):
                raise ValueError("Select an unlocked layer")
            if self.channel in VECTORS:
                raise ValueError("Images work on color and single value channels")
            if self.target == 'REPLACE' and not effect:
                raise ValueError("Select an image to replace")
            image = next((i for i in bpy.data.images if i.session_uid == self.image), None) if self.image else None
            if not image:
                if not self.filepath or not Path(bpy.path.abspath(self.filepath)).is_file():
                    raise ValueError("Choose an image file")
                image = loaded = bpy.data.images.load(self.filepath, check_existing=False)
            channel = role = effect.role.removesuffix('.UV_FILL') if effect else self.channel
            data = (self.target in {'MASK', 'PATTERN', 'PATTERN_MASK'} or role not in COLORS) \
                if self.target != 'LAYER' else False
            stored = stored_image(image, data=data)
            if self.target == 'REPLACE':
                replace_image(mat, effect, stored)
                created = [self.uid]
            else:
                uid = self.uid
                if self.target == 'LAYER':
                    bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='FILL', uid=self.uid,
                                               name=Path(image.name).stem[:63] or "Image")
                    uid = next(e.uid for e in stack.entries if e.kind == 'LAYER' and e.uid not in known)
                record = next((e for e in stack.entries if e.parent_uid == uid and e.kind == 'CHANNEL'
                               and e.role == self.channel), None)
                if self.target != 'MASK' and not record:
                    raise ValueError("The layer has no such channel")
                if self.target == 'PATTERN' and covered(stack, uid, self.channel):
                    raise ValueError("An image covers this channel. Use the pattern as a mask")
                taken = {'CHANNEL': self.channel + '.UV_FILL', 'PATTERN': self.channel,
                         'PATTERN_MASK': self.channel + '.mask'}.get(self.target)
                if any(e.parent_uid == uid and e.kind in {'EFFECT', 'REFERENCE'} and e.role == taken
                       for e in stack.entries):
                    raise ValueError("Replace or remove the current image on this channel first")
                created.append(add_image(stack, uid, self.target, self.channel, stored))
                if record and record.locked and self.target != 'MASK':
                    record.locked = False
        except (RuntimeError, ValueError, MemoryError) as error:
            for entry in reversed([e.uid for e in stack.entries if e.uid not in known]):
                stack.remove(stack.entries[entry])
            if stored and not stored.users:
                bpy.data.images.remove(stored)
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        finally:
            title = Path(loaded.name).stem if loaded else ""
            if loaded:
                bpy.data.images.remove(loaded)
        if title:
            stored.name = title
        # Setting a value refreshes the live output.
        effect = stack.entries[created[0]]
        effect.opacity = effect.opacity
        if channel == 'height':
            publish_live(self, mat)
        if not data and transparent(stored):
            self.report({'INFO'}, "The image has transparent areas. Add it as an Image Mask too to cut them out")
        return {'FINISHED'}


DESCRIPTIONS = {
    'UV': "Follow the UV map",
    'OBJECT': "Project along the local Z axis of the object",
    'TRIPLANAR': "Project from all sides and blend between them",
    'REPEAT': "Tile the image",
    'MIRROR': "Tile the image and flip every second one",
    'CLAMP': "Continue the border pixels",
}


class MATERIAL_OT_native_image_mapping(bpy.types.Operator):
    """Choose how this image is placed on the model"""
    bl_idname = "material.native_image_mapping"
    bl_label = "Image Mapping"
    bl_options = {'UNDO'}

    uid: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    mapping: EnumProperty(items=[('KEEP', "Keep", ""), ('UV', "UV", ""), ('OBJECT', "From Above", ""),
                                 ('TRIPLANAR', "Box", "")], options={'SKIP_SAVE'})
    extend: EnumProperty(items=[('KEEP', "Keep", ""), ('REPEAT', "Repeat", ""), ('MIRROR', "Mirror", ""),
                                ('CLAMP', "Extend", "")], options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        for name in ('mapping', 'extend'):
            value = getattr(properties, name)
            if value != 'KEEP':
                return DESCRIPTIONS[value]
        return cls.__doc__

    def execute(self, context):
        mat = context.object.active_material
        stack = mat.native_paint
        effect = stack.entries.get(self.uid)
        texture = image_entry(stack, effect) if effect else None
        if not texture:
            return {'CANCELLED'}
        if self.extend != 'KEEP':
            texture.value[1] = ('REPEAT', 'MIRROR', 'CLAMP').index(self.extend)
        if self.mapping != 'KEEP':
            try:
                bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='BIND_SURFACE', uid=self.uid,
                                           mapping=self.mapping)
            except RuntimeError as error:
                self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
                return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_MT_native_image(bpy.types.Menu):
    """Open an image or use one from this file"""
    bl_idname = "MATERIAL_MT_native_image"
    bl_label = "Image"

    def draw(self, context):
        layout = self.layout
        effect = getattr(context, 'native_image_effect', None)
        channel = getattr(context, 'native_image_channel', None)
        layer = getattr(context, 'native_image_layer', None)
        stack = context.object.active_material.native_paint
        settings = dict(target='LAYER', uid=getattr(getattr(context, 'native_image_group', None), 'uid', ""))
        if effect:
            settings = dict(target='REPLACE', uid=effect.uid)
        elif channel:
            settings = dict(target='CHANNEL', uid=channel.parent_uid, channel=channel.role)
        elif layer:
            settings = dict(target='MASK', uid=layer.uid)
        layout.operator_context = 'INVOKE_DEFAULT'
        image_buttons(layout, stack, settings)


def image_buttons(layout, stack, settings):
    def button(text, icon, image=0):
        op = layout.operator("material.native_image", text=text, icon=icon, translate=not image)
        for key, value in settings.items():
            setattr(op, key, value)
        op.image = image

    button("Open Image...", 'FILE_FOLDER')
    images = choices(stack)
    if images:
        layout.separator()
    for image in images[:20]:
        button(image.name, 'IMAGE_DATA', image.session_uid)


def draw_mapping(layout, stack, effect):
    """Placement controls of an image fill or mask."""
    texture = image_entry(stack, effect)
    if not texture or not texture.image:
        layout.label(text="Missing image", icon='ERROR')
        return
    row = layout.row(align=True)
    row.context_pointer_set("native_image_effect", effect)
    row.menu("MATERIAL_MT_native_image", text=texture.image.name, icon='IMAGE_DATA', translate=False)
    mode = texture.value[2]
    row = layout.row(align=True)
    for value, mapping, text in ((0, 'UV', "UV"), (2, 'OBJECT', "From Above"), (3, 'TRIPLANAR', "Box")):
        op = row.operator("material.native_image_mapping", text=text, depress=mode == value)
        op.uid, op.mapping = effect.uid, mapping
    if mode == 1:
        layout.label(text="Mapped with a second UV map", icon='UV')
    row = layout.row(align=True)
    for value, extend, text in ((0, 'REPEAT', "Repeat"), (1, 'MIRROR', "Mirror"), (2, 'CLAMP', "Extend")):
        op = row.operator("material.native_image_mapping", text=text, depress=texture.value[1] == value)
        op.uid, op.extend = effect.uid, extend
    coords = next((e for e in children(stack, effect) if e.role == 'PROJECTION_COORDS'), None)
    if coords and mode >= 2:
        layout.prop(coords, 'value', index=0, text="Size")
    row = layout.row(align=True)
    row.prop(effect, 'value', index=0, text="Tiles X")
    row.prop(effect, 'value', index=1, text="Y")
    row = layout.row(align=True)
    row.prop(effect, 'value', index=2, text="Move X")
    row.prop(effect, 'value', index=3, text="Y")
    if coords and mode == 3:
        layout.prop(coords, 'value', index=1, text="Move Z")
        layout.prop(coords, 'value', index=2, text="Edge Sharpness")
    layout.prop(texture, 'rotation')


def bindings(stack):
    """Images and patterns placed with object coordinates, with their mapping."""
    for effect in stack.entries:
        if effect.kind != 'EFFECT':
            continue
        if effect.role.startswith('SURFACE.'):
            mode = effect.value[3]
        elif effect.role.endswith('.UV_FILL'):
            source = image_entry(stack, effect)
            mode = source.value[2] if source else 0
        else:
            continue
        if mode in {2, 3}:
            yield effect.uid, 'OBJECT' if mode == 2 else 'TRIPLANAR'


classes = MATERIAL_OT_native_image, MATERIAL_OT_native_image_mapping, MATERIAL_MT_native_image
