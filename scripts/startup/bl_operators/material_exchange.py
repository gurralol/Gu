# SPDX-License-Identifier: GPL-2.0-or-later
"""Local Material Designer exchange. Frozen EXR tiles and separate editable library packs."""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bpy.props import EnumProperty, IntProperty, StringProperty

from . import material_designer as md, material_pack as pack, material_publish, paint_export
from .material_filters_nodes import _CHANNELS

ERRORS = (ValueError, KeyError, TypeError, OSError, RuntimeError, MemoryError, ArithmeticError)
NORMAL = (('OPENGL', "OpenGL (+Y)", "The graph uses positive green for tangent Y"),
          ('DIRECTX', "DirectX (−Y)", "The graph uses negative green for tangent Y"))


@contextmanager
def _destination(path):
    """Build on the destination filesystem. Never merge with a previous export."""
    root = Path(path).expanduser().absolute()
    if not path or root.is_symlink() or root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise ValueError("Choose a new or empty destination folder")
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        staged = Path(tmp)/'staged'
        staged.mkdir()
        yield staged
        if root.exists():
            root.rmdir()  # Fails safely if another process added a file.
        staged.rename(root)


def _write(path, manifest):
    path.write_text(json.dumps(manifest, indent=2, allow_nan=False, sort_keys=True)+'\n', encoding='utf8')


def _fields(tree, result):
    types = md.outputs(tree)
    channels = {key.lower(): kind for key, (kind, _) in _CHANNELS.items()}
    yielded = set()
    for name, value in result.items():
        fields = value if isinstance(value, dict) else {name: value}
        for role, field in fields.items():
            pack._identifier(role)
            if role in yielded:
                raise ValueError(f"{role} is exported twice. Use a single output or unpack the bundle")
            yielded.add(role)
            kind = channels[role] if isinstance(value, dict) else types[name]
            if role == 'normal' and kind != 'NORMAL':
                raise ValueError("Connect a tangent normal to the normal output")
            if role == 'orm' and kind != 'COLOR':
                raise ValueError("Connect Pack ORM to the orm output")
            if kind == 'ID' and not np.array_equal(field, field.astype(np.float32)):
                raise ValueError(f"{role} contains IDs that cannot be stored exactly in a float EXR")
            yield role, field, kind
    if not yielded:
        raise ValueError("Publish at least one populated channel")


def _freeze(tree, root, width, height, normal, options):
    if normal not in {'OPENGL', 'DIRECTX'}:
        raise ValueError("Declare the graph's normal orientation")
    result = md.evaluate(tree, width=width, height=height, **options)
    wanted = options.get('outputs')
    selected = {wanted} if isinstance(wanted, str) else set(wanted or md.outputs(tree))
    if set(result) != selected:
        raise ValueError("Incomplete graph evaluation")
    size = options.get('size') if options.get('size') is not None else tree.size
    seed = options.get('seed') if options.get('seed') is not None else tree.seed
    wrap = options.get('wrap') if options.get('wrap') is not None else tree.wrap
    channels = {}
    ones = np.ones((height, width, 1), np.float32)
    for role, values, kind in _fields(tree, result):
        path = root / (role+'.exr')
        if values.shape[:2] != (height, width) or not np.isfinite(values).all():
            raise ValueError(f"{role} needs finite pixels at {width} × {height}")
        rgba = values.shape[2] == 4
        alpha = values[..., 3:] if rgba else ones
        paint_export.save_exr(path, values[..., :3], alpha)
        color = kind == 'COLOR' and role not in {'orm', 'normal', 'roughness', 'metallic', 'ao', 'opacity', 'mask'}
        channels[role] = dict(file=path.name, kind=kind, encoding='SCENE_LINEAR' if color else 'DATA',
                              alpha='STRAIGHT' if color else ('CHANNEL_PACKED' if rgba else 'ONE'),
                              sha256=pack.file_digest(path))
    metadata = dict(schema=1, title=tree.name, width=width, height=height, meters=[size, size*height/width],
                    normal=normal, format='OPEN_EXR_32', wrap=wrap, seed=seed, channels=channels,
                    required_maps=sorted(md.required_maps(tree)))
    _write(root/'images.json', metadata)
    return metadata


def bake(tree, directory, *, width=1024, height=1024, normal='OPENGL', **options):
    """Freeze a graph in a new directory without publishing its editable source."""
    with _destination(directory) as staged:
        _freeze(tree, staged, width, height, normal, options)
    return Path(directory).expanduser().absolute()


def publish(tree, directory, *, uid='local-graph', version=1, width=1024, height=1024, normal='OPENGL',
            kind='procedural', presets=None, **options):
    """Publish a validated local graph pack and a matching full-precision frozen set."""
    if options.get('wrap') is not None and options['wrap'] != tree.wrap:
        raise ValueError("Set Repeat Edges on the editable graph before publishing")
    with _destination(directory) as staged:
        frozen = staged/'Frozen'
        frozen.mkdir()
        metadata = _freeze(tree, frozen, width, height, normal, options)
        material_publish.publish(staged/'Source', tree, uid=uid, version=version, kind=kind,
                                 controls=options.get('overrides'), seed=metadata['seed'],
                                 size=metadata['meters'][0], presets=presets)
        _write(staged/'exchange.json', dict(schema=1, id=uid, version=version, source='Source',
                                           images='Frozen', channels=list(metadata['channels'])))
    return Path(directory).expanduser().absolute()


def _manifest(root):
    root = Path(root)
    if (root/'exchange.json').is_file():
        root = root/'Frozen'
    path = root/'images.json'
    if root.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError("Choose a frozen image set with images.json")
    meta = json.loads(path.read_text(encoding='utf8'))
    if (not isinstance(meta, dict) or meta.get('schema') != 1 or meta.get('format') != 'OPEN_EXR_32'
            or meta.get('normal') not in {'OPENGL', 'DIRECTX'} or not pack._text(meta.get('title'))
            or not isinstance(meta.get('channels'), dict) or not meta['channels']
            or not all(type(meta.get(k)) is int and 1 <= meta[k] <= 8192 for k in ('width', 'height'))):
        raise ValueError("Unsupported frozen image set")
    files = {}
    for role, info in meta['channels'].items():
        name = pack._identifier(role)+'.exr'
        path = root/name
        if (not isinstance(info, dict) or info.get('file') != name or path.is_symlink() or not path.is_file()
                or info.get('sha256') != pack.file_digest(path)):
            raise ValueError(f"{role} is missing or changed. Re-export the set")
        files[role] = path
    return meta, files


def _wire(mat, textures, normal):
    """Map available channels to a fresh shader. Keep utility textures accessible."""
    tree = mat.node_tree
    shader = tree.nodes['Principled BSDF']
    shader.location = 180, 240
    tree.get_output_node('ALL').location = 540, 240
    sources = {key: node.outputs['Color'] for key, node in textures.items()}

    def node(kind, x, y):
        created = tree.nodes.new(kind)
        created.location = x, y
        return created

    if 'orm' in sources:
        split = node('ShaderNodeSeparateColor', -320, 100)
        split.label = "Red AO · Green Roughness · Blue Metallic"
        tree.links.new(sources['orm'], split.inputs[0])
        sources.setdefault('roughness', split.outputs[1])
        sources.setdefault('metallic', split.outputs[2])
    if 'normal' in sources:
        tex = sources['normal']
        if normal == 'DIRECTX':
            flip = node('ShaderNodeVectorMath', -525, -220)
            flip.operation = 'MULTIPLY_ADD'
            flip.inputs[1].default_value = (1, -1, 1)
            flip.inputs[2].default_value = (0, 1, 0)
            tree.links.new(tex, flip.inputs[0])
            tex = flip.outputs[0]
        tangent = node('ShaderNodeNormalMap', -260, -220)
        tree.links.new(tex, tangent.inputs['Color'])
        tree.links.new(tangent.outputs['Normal'], shader.inputs['Normal'])
    elif 'height' in sources:
        bump = node('ShaderNodeBump', -260, -220)
        bump.inputs['Distance'].default_value = .02
        tree.links.new(sources['height'], bump.inputs['Height'])
        tree.links.new(bump.outputs['Normal'], shader.inputs['Normal'])
    for role, socket in (('color', 'Base Color'), ('metallic', 'Metallic'), ('roughness', 'Roughness'),
                         ('opacity', 'Alpha'), ('emission', 'Emission Color')):
        if role in sources:
            tree.links.new(sources[role], shader.inputs[socket])
    if 'color' in textures and 'opacity' not in sources:
        tree.links.new(textures['color'].outputs['Alpha'], shader.inputs['Alpha'])
    if 'emission' in sources:
        shader.inputs['Emission Strength'].default_value = 1.


def import_material(directory):
    """Import only the frozen images, without loading or linking a source graph."""
    meta, files = _manifest(directory)
    mat = bpy.data.materials.new(meta['title'] + " · Frozen")
    textures = {}
    loaded = []
    try:
        for index, (role, path) in enumerate(files.items()):
            image = bpy.data.images.load(str(path), check_existing=False)
            loaded.append(image)
            image.colorspace_settings.name = 'Non-Color'  # Scene-linear EXRs already have the desired RGB values.
            image.alpha_mode = 'CHANNEL_PACKED'
            if image.size[:] != (meta['width'], meta['height']) or not image.is_float:
                raise ValueError(f"{role} has the wrong resolution or precision")
            image.pack()
            tex = mat.node_tree.nodes.new('ShaderNodeTexImage')
            tex.image = image
            tex.extension = 'REPEAT' if meta['wrap'] else 'EXTEND'
            tex.name = role
            tex.label = role.title()
            tex.location = -950, 510-index*305
            textures[role] = tex
        _wire(mat, textures, meta['normal'])
        mat['material_exchange'] = json.dumps(meta, sort_keys=True)
        return mat
    except Exception:
        bpy.data.materials.remove(mat)
        for image in loaded:
            if not image.users:
                bpy.data.images.remove(image)
        raise


def _tree(context, graph):
    tree = bpy.data.node_groups.get(graph) if graph else md.active(context)
    if not tree or tree.bl_idname != md.TREE:
        raise ValueError("Select a Material Designer graph")
    return tree


def _maps(context, tree):
    from . import paint_maps
    roles = md.required_maps(tree)
    if not roles:
        return {}
    mat = getattr(context.object, 'active_material', None)
    if not mat or mat.paint_stack.version != 2 or mat.paint_stack.source_object != context.object:
        raise ValueError("Select an object with baked " + ", ".join(sorted(roles)))
    paint_maps.validate_maps(context)
    return {role: paint_maps.map_values(mat.paint_stack, role) for role in roles}


class MATERIAL_OT_publish_set(bpy.types.Operator):
    """Write an editable source pack and full-precision EXR maps to a new local folder"""
    bl_idname = "material.designer_publish_set"
    bl_label = "Publish Graph with Maps"

    graph: StringProperty(options={'HIDDEN'})
    directory: StringProperty(name="New Folder", subtype='DIR_PATH')
    width: IntProperty(name="Width", default=1024, min=1, max=8192, subtype='PIXEL')
    height: IntProperty(name="Height", default=1024, min=1, max=8192, subtype='PIXEL')
    normal: EnumProperty(name="Graph Normals", items=NORMAL)

    def invoke(self, context, _event):
        try:
            tree = _tree(context, self.graph)
        except ValueError as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        self.graph = tree.name
        conventions = {node.p_Format for node in tree.nodes
                       if getattr(node, 'op', '') in {'HEIGHT_NORMAL', 'NORMAL_BLEND'}}
        if not self.properties.is_property_set("normal") and len(conventions) == 1:
            self.normal = next(iter(conventions))
        if tree.sizing == 'ABSOLUTE':
            self.width, self.height = tree.width_px, tree.height_px
        return context.window_manager.invoke_props_dialog(self, width=420, confirm_text="Publish")

    def draw(self, context):
        layout = self.layout
        layout.label(text=self.graph, translate=False, icon='NODETREE')
        layout.prop(self, 'directory')
        row = layout.row(align=True)
        row.prop(self, 'width')
        row.prop(self, 'height')
        layout.prop(self, 'normal')
        tree = bpy.data.node_groups.get(self.graph)
        try:
            if not tree:
                raise ValueError("Select a graph")
            outputs = md.outputs(tree)
            names = "All connected channels" if 'MATERIAL' in outputs.values() else ", ".join(outputs)
            layout.label(text="Frozen EXR · " + names, translate=False)
            roles = md.required_maps(tree)
            if roles:
                obj = getattr(context.object, 'name', "Select a painted mesh")
                layout.label(text=obj + " · " + ", ".join(sorted(roles)), translate=False)
            layout.label(text="The new folder also contains editable source")
        except ValueError as ex:
            layout.label(text=str(ex), icon='ERROR', translate=False)

    def execute(self, context):
        try:
            tree = _tree(context, self.graph)
            if not self.directory:
                raise ValueError("Specify a new folder for the source and frozen maps")
            path = publish(tree, bpy.path.abspath(self.directory), width=self.width, height=self.height,
                           normal=self.normal, maps=_maps(context, tree))
            self.report({'INFO'}, f"Published {path}")
            return {'FINISHED'}
        except ERRORS as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}


class MATERIAL_OT_import_material(bpy.types.Operator):
    """Load a frozen folder as a new packed material and keep existing material assignments"""
    bl_idname = "material.designer_import_material"
    bl_label = "Import Frozen Material"
    bl_options = {'UNDO'}

    directory: StringProperty(subtype='DIR_PATH')

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            mat = import_material(bpy.path.abspath(self.directory))
            mat.use_fake_user = True
            self.report({'INFO'}, f"Choose {mat.name} from the material menu")
            return {'FINISHED'}
        except ERRORS as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}


def draw_exchange(layout, tree):
    layout.operator("material.designer_publish_set", icon='EXPORT').graph = tree.name
    layout.operator("material.designer_import_material", icon='IMPORT')


classes = (MATERIAL_OT_publish_set, MATERIAL_OT_import_material)
