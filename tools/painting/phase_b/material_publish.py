# SPDX-License-Identifier: GPL-2.0-or-later
"""Validate and publish a standalone, editable asset to a new local library."""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
from uuid import uuid4

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty

from . import material_pack as pack, material_publish_graph as graphs, material_shelf_preview as views
from . import material_publish_versions as revisions

CATALOGS = dict(procedural='Graphs', pattern='Patterns', generator='Generators',
                smart='Smart Materials', mask='Masks', brush='Brushes',
                stamp='Stamps', filter='Filters', environment='Lighting', template='Export Templates')
GRAPH_TYPES = dict(procedural='procedural', pattern='pattern', generator='generator',
                   filter='filter', mask_graph='mask', brush_graph='brush')
COLLECTION = dict(NODETREE='node_groups', MATERIAL='materials', IMAGE='images', WORLD='worlds', BRUSH='brushes')
EXPORT = 'material-paint-template-v1'
TEMPLATE = ('export_preset', 'export_format', 'normal_convention', 'normal_strength')
ERRORS = (ValueError, KeyError, TypeError, OSError, RuntimeError, MemoryError)


def check_header(uid, title, version, kind, tags, catalog, description='', **_):
    pack._identifier(uid)
    if kind not in CATALOGS:
        raise ValueError("Select a supported asset type")
    if not pack._positive(version):
        raise ValueError("Use a positive integer revision")
    if not pack._text(title) or '/' in title or '\\' in title or len(title.encode()) > 255:
        raise ValueError("Use a single-line title without path separators")
    if not pack._strings(list(tags)):
        raise ValueError("Use unique, nonempty tags")
    if not pack._text(catalog) or any(t in catalog for t in (':', '\\')) or any(
            not pack._text(t) or t in {'.', '..'} for t in catalog.split('/')):
        raise ValueError("Use catalog names separated by forward slashes")
    if description and not pack._text(description):
        raise ValueError("Use a single line of description")


def describe(source, kind, freeze):
    from . import material_smart
    if not source:
        raise ValueError("Select a source for the asset")
    if source.id_type == 'NODETREE' and kind in GRAPH_TYPES.values():
        return graphs.metadata(source, kind)
    if source.id_type == 'MATERIAL' and kind in {'smart', 'mask'}:
        stack = source.paint_stack
        _, roles, _, local = material_smart.describe(stack, kind, freeze)
        return dict(features=[material_smart.FEATURE], required_maps=roles,
                    outputs=list(material_smart.v2.ROLES) if kind == 'smart' else ['mask'],
                    local=local)
    if source.id_type == 'MATERIAL' and kind == 'template':
        stack = source.paint_stack
        outputs = {'UNLIT': ['color'], 'ORM': ['color', 'orm', 'normal', 'height'],
                   'SEPARATE': ['color', 'roughness', 'metallic', 'normal', 'height']}
        return dict(features=[EXPORT], outputs=outputs[stack.export_preset])
    if source.id_type == 'BRUSH' and kind == 'brush':
        if not source.use_paint_image or not source.image_brush_type:
            raise ValueError("Select a Texture Paint brush")
        return dict(mapping='View plane', outputs=['stroke'])
    if source.id_type == 'IMAGE' and kind == 'stamp':
        if not all(source.size) or len(source.tiles) != 1:
            raise ValueError("Choose a single readable brush mask")
        return dict(mapping='View plane', outputs=['mask'])
    if source.id_type == 'WORLD' and kind == 'environment':
        textures = [n for n in source.node_tree.nodes if n.type == 'TEX_ENVIRONMENT'] if source.node_tree else []
        if len(textures) != 1 or not textures[0].image or textures[0].projection != 'EQUIRECTANGULAR':
            raise ValueError("Choose a World with one equirectangular environment texture")
        return dict(mapping='Equirectangular', tiling='X', outputs=['radiance'])
    raise ValueError(f"Choose a compatible source for {CATALOGS[kind]}")


def pixels(image):
    w, h = image.size
    if not min(w, h) or len(image.tiles) != 1 or len(image.pixels) != w*h*4:
        raise ValueError(f"{image.name}: use a readable, single-tile RGBA image")
    data = np.empty((h, w, 4), dtype=np.float32)
    image.pixels.foreach_get(data.ravel())
    if not np.isfinite(data).all():
        raise ValueError(f"{image.name}: fix non-finite pixel values")
    return data


def own_image(image):
    """Snapshot the in-memory pixels, including unsaved edits, without altering the source."""
    data = pixels(image)
    local = bpy.data.images.new(image.name, *image.size, alpha=True, float_buffer=image.is_float)
    local.colorspace_settings.name = image.colorspace_settings.name
    local.alpha_mode = image.alpha_mode
    local.pixels.foreach_set(data.ravel())
    local.update()
    local.pack()
    return local


def detached(source, kind, title, freeze):
    """Clone nested tips and maps so changing any local copy cannot edit an authoring source."""
    cache = {}

    def image_copy(image):
        if image not in cache:
            cache[image] = own_image(image)
        return cache[image]

    if source.id_type == 'NODETREE':
        block = graphs.clone(source, image_copy)
        if kind in {'mask', 'brush', 'filter', 'pattern', 'generator'}:
            block["designer_use"] = kind
    elif kind == 'stamp':
        block = image_copy(source)
    elif kind == 'brush':
        block = source.copy()
        for key in ('texture', 'mask_texture'):
            tex = getattr(source, key)
            if tex:
                local = tex.copy()
                local.asset_clear()
                if tex.type == 'IMAGE':
                    if not tex.image:
                        raise ValueError(f"Restore the missing brush image in {tex.name}")
                    local.image = image_copy(tex.image)
                setattr(block, key, local)
    elif kind == 'environment':
        block = source.copy()
        for node in block.node_tree.nodes:
            if getattr(node, 'image', None):
                node.image = image_copy(node.image)
    else:
        block = bpy.data.materials.new(title)
        if kind == 'template':
            settings = {key: getattr(source.paint_stack, key) for key in TEMPLATE}
            block["material_export"] = json.dumps(settings)
        else:
            from . import material_smart
            material_smart.capture(block, source.paint_stack, kind, freeze)
    block.asset_clear()
    return block


def asset_preview(source, block, kind):
    if block.id_type == 'NODETREE':
        return graphs.preview(block)
    if kind in {'smart', 'mask'}:
        from . import material_smart
        return dict(preview=material_smart.swatch(block, source.paint_stack, kind))
    if kind == 'template':
        settings = json.loads(block['material_export'])
        lanes = {'ORM': [[.68, .25, .15], [.2, .65, .28], [.2, .28, .71]],
                 'SEPARATE': [[.63, .34, .18], [.72]*3, [.34]*3, [.53, .58, .92]],
                 'UNLIT': [[.79, .46, .22]]}
        rgb = np.full((1024, 1024, 3), .16, np.float32)
        colors = lanes[settings['export_preset']]
        for x, color in zip(np.array_split(np.arange(96, 928), len(colors)), colors):
            rgb[260:764, x[12:-12]] = color
        return views.catalog_views(block, rgb, 'Export channels')
    if kind == 'brush':
        image = source.preview_ensure()
        if not all(image.image_size) and not block.mask_texture and not block.texture:
            raise ValueError("Supply a brush thumbnail or a packed tip image")
        if all(image.image_size):
            w, h = image.image_size
            data = np.array(image.image_pixels_float[:], np.float32).reshape(h, w, 4)
        else:
            texture = block.mask_texture or block.texture
            if texture.type != 'IMAGE':
                raise ValueError("Supply a brush thumbnail or an image tip")
            data = pixels(texture.image)
    elif kind == 'stamp':
        data = pixels(block)
    else:
        data = pixels(next(n.image for n in block.node_tree.nodes if n.type == 'TEX_ENVIRONMENT'))
    axis = (np.arange(1024)+.5)/1024
    rgb = data[(axis[:, None]*data.shape[0]).astype(int), (axis*data.shape[1]).astype(int), :3]
    if kind == 'environment':
        rgb = np.sqrt(np.maximum(rgb, 0)/(1+np.maximum(rgb, 0)))
    if kind == 'stamp' and np.ptp(rgb) < 1e-5:
        raise ValueError("Use a stamp with visible differences in mask values")
    return views.catalog_views(block, rgb, 'Source image')


@contextmanager
def prepare(source, *, uid='local-graph', kind='procedural', title=None, version=1, tags=(), catalog=None,
            description='', controls=None, presets=None, size=None, seed=None, freeze=False,
            author=None, license=None, record=None, style='Studio', preview=True, origin='existing'):
    title = title or getattr(source, 'name', '')
    catalog = catalog or 'Material Paint/' + CATALOGS.get(kind, '')
    check_header(uid, title, version, kind, tags, catalog, description)
    if any(v and not pack._text(v) for v in (author, record, license)) or not pack._text(style):
        raise ValueError("Use single-line source and style names")
    metadata = describe(source, kind, freeze)
    kept = set(bpy.data.user_map())
    try:
        block = detached(source, kind, title, freeze)
        probes = []
        if block.id_type == 'NODETREE':
            graphs.configure(block, controls, presets, seed, size)
            metadata = describe(block, kind, freeze)
            probes = graphs.check_controls(block)
        if block.library or not block.is_editable:
            raise ValueError("Choose a local editable asset")
        refs = pack.dependencies(block)
        if block.id_type == 'NODETREE':
            block["publication_dependencies"] = json.dumps(graphs.embedded(block, refs['images']))
        metadata.update(style=style, source=dict(origin=origin, author=author or None, record=record or None,
                        acquired=None, license=license or None, credit=None, permissions=[], evidence=None))
        local = metadata.pop('local', [])
        warnings = [('Freeze ' if freeze else 'Exclude ') + item for item in local]
        report = dict(errors=[], warnings=warnings, probes=probes, outputs=metadata['outputs'],
                      inputs=metadata.get('inputs', {}),
                      required_maps=metadata.get('required_maps', []), images=refs['images'], title=title,
                      kind=kind, id=uid, version=version)
        if preview:
            metadata.update(asset_preview(source, block, kind))
        block.asset_mark()
        block.asset_data.description = description
        if author:
            block.asset_data.author = author
        block["publication_version"] = version
        yield block, report, dict(tags=tags, catalog=catalog, version=version, **metadata)
    finally:
        created = {b for b in set(bpy.data.user_map())-kept if b.id_type in pack.ID_TYPES | {'TEXTURE'}}
        if created:
            bpy.data.batch_remove(ids=created)


def validate(tree, **kwargs):
    """Return a machine-readable validation report. Never create an output directory."""
    try:
        with prepare(tree, **kwargs) as (_, report, _):
            return report
    except ERRORS as ex:
        return dict(errors=[str(ex) or "Insufficient memory for publication"], warnings=[], outputs=[])


def write(root, tree, **kwargs):
    """Append one checked item to an unfinalized build directory."""
    with prepare(tree, **kwargs) as (block, report, options):
        title = report['title']
        ids = getattr(bpy.data, COLLECTION[block.id_type])
        occupied = ids.get((title, None))
        try:
            # Blender needs the requested asset name on the ID while serializing.
            block.rename(title, mode='ALWAYS')
            if block.name != title:
                raise ValueError("Choose a shorter, unique title")
            return pack.write_asset(root, report['id'], report['kind'], block, **options)
        finally:
            if occupied and occupied != block:
                occupied.rename(title, mode='ALWAYS')


def publish(root, tree, **kwargs):
    """Create one local pack. A successful isolated inspection precedes publication."""
    root = Path(root).expanduser().absolute()
    if root.is_symlink() or (root.exists() and (not root.is_dir() or any(root.iterdir()))):
        raise ValueError("Choose a new or empty destination directory")
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        staged = Path(tmp) / 'checked'
        item = write(staged, tree, **kwargs)
        pack.build_pack(staged, uid=item['id'], version=item['version'])
        report = pack.validate_pack(staged, inspect=True)
        if root.exists():
            root.rmdir()  # Only an explicitly selected, still-empty directory.
        staged.rename(root)
        return report


def apply_template(context, path, item):
    from .material_shelf_io import temporary_asset
    mat = getattr(context.object, 'active_material', None)
    if not mat or not mat.is_editable or not mat.paint_stack.version:
        raise ValueError("Select an editable paint stack to set export options")
    if item['features'] != [EXPORT]:
        raise ValueError("Unsupported export template")
    stack = mat.paint_stack
    with temporary_asset(path, item) as block:
        data = json.loads(block.get("material_export", "{}"))
    if not isinstance(data, dict) or set(data) != set(TEMPLATE):
        raise ValueError("Invalid template fields")
    for key, value in data.items():
        prop = stack.bl_rna.properties[key]
        if prop.type == 'ENUM':
            if value not in prop.enum_items.keys():
                raise ValueError(f"Unsupported {prop.name}")
        elif not pack._finite(value) or not prop.hard_min <= value <= prop.hard_max:
            raise ValueError(f"Invalid {prop.name}")
    for key, value in data.items():
        setattr(stack, key, value)


def load(root, uid, *, track=False):
    """Append a fresh local graph, with no external library link or implicit update."""
    from . import material_designer as md, material_shelf
    root = Path(root).resolve()
    item = next((i for i in material_shelf.checked_pack(root)['items'] if i['id'] == uid), None)
    if not item or item['type'] != 'NODETREE' or item['features'] != [graphs.FEATURE]:
        raise ValueError("Select an editable Material Designer graph")
    kept = set(bpy.data.user_map())
    try:
        with bpy.data.libraries.load(str(root / item['path']), assets_only=True) as (_, dst):
            dst.node_groups = [item['title']]
        tree, = dst.node_groups
        if not tree or not tree.asset_data or tree.asset_data.get('material_paint_uid') != uid:
            raise ValueError("Repair the graph asset")
        pack.dependencies(tree)
        if tree.bl_idname != graphs.TREE:
            raise ValueError("Unsupported graph type")
        md.validate(tree)
        tree.asset_clear()
        tree.use_fake_user = True
        revisions.pin(tree, item, track)
        return tree
    except Exception:
        created = set(bpy.data.user_map())-kept
        if created:
            bpy.data.batch_remove(ids=created)
        raise


def apply_graph(context, path, item, resolution, *, insert):
    from . import material_designer as md
    if item['kind'] == 'brush':
        # A brush consumes just the evaluated tip. Open in Designer keeps the editable copy.
        from .material_shelf_io import temporary_asset
        with temporary_asset(path, item) as tree:
            graphs.metadata(tree, 'brush')
            return md.apply(context, tree, kind='brush', resolution=resolution)
    kept = set(bpy.data.user_map())
    try:
        tree = load(path.parents[2], item['id'])
        kind = {'procedural': 'material', 'pattern': 'material', 'generator': 'mask',
                'mask': 'mask', 'filter': 'filter'}[item['kind']]
        return md.apply(context, tree, kind=kind, resolution=resolution, insert=insert)
    except Exception:
        created = {b for b in set(bpy.data.user_map())-kept if b.id_type in {'NODETREE', 'IMAGE'}}
        if created:
            bpy.data.batch_remove(ids=created)
        raise


def graph_type(tree):
    if tree:
        use = tree.get('designer_use')
        for key, kind in GRAPH_TYPES.items():
            if kind == use:
                return key
        if set(node.channel for node in tree.nodes if hasattr(node, 'channel')) == {'mask'}:
            return 'mask_graph'
    return 'procedural'


def source_for(context, kind):
    if kind in GRAPH_TYPES:
        from . import material_designer as md
        return md.active(context)
    if kind in {'smart', 'mask', 'template'}:
        return getattr(context.object, 'active_material', None)
    if kind == 'environment':
        return context.scene.world
    if kind == 'brush':
        return context.tool_settings.image_paint.brush
    return getattr(context.space_data, 'image', None)


def source_collection(kind):
    if kind in GRAPH_TYPES:
        return 'node_groups'
    return {'stamp': 'images', 'brush': 'brushes', 'environment': 'worlds'}.get(kind, 'materials')


class MATERIAL_OT_publish_asset(bpy.types.Operator):
    """Validate an editable source and write an independent local library revision"""
    bl_idname = "material.publish_asset"
    bl_label = "Publish Local Asset"

    kind: EnumProperty(name="Type", options={'SKIP_SAVE'}, items=[
        ('procedural', "Material Graph", ""), ('filter', "Filter Graph", ""),
        ('pattern', "Pattern Graph", "Insert a repeating color or height signal"),
        ('generator', "Generator Graph", "Generate a reusable mask on the active layer"),
        ('mask_graph', "Mask Graph", "Apply an editable graph to a paint layer as a mask"),
        ('brush_graph', "Brush Alpha Graph", "Evaluate a brush tip for the active Draw brush"),
        ('smart', "Material Folder", ""), ('mask', "Smart Mask", ""),
        ('brush', "Brush", ""), ('stamp', "Stamp", ""),
        ('environment', "Environment", ""), ('template', "Export Template", "")])
    source: StringProperty(name="Source", options={'SKIP_SAVE'})
    title: StringProperty(name="Title", options={'SKIP_SAVE'})
    uid: StringProperty(name="Asset ID", options={'SKIP_SAVE'})
    version: IntProperty(name="Version", default=1, min=1, options={'SKIP_SAVE'})
    directory: StringProperty(name="Destination", subtype='DIR_PATH')
    tags: StringProperty(name="Tags", description="Comma-separated keywords", options={'SKIP_SAVE'})
    catalog: StringProperty(name="Catalog", options={'SKIP_SAVE'})
    author: StringProperty(name="Author")
    license: StringProperty(name="License", options={'SKIP_SAVE'})
    record: StringProperty(name="Source Record", options={'SKIP_SAVE'})
    description_text: StringProperty(name="Description", options={'SKIP_SAVE'})
    freeze: BoolProperty(name="Include Local Paint", description="Freeze object-specific inputs", options={'SKIP_SAVE'})
    register_pack: BoolProperty(name="Add to Material Library", default=True)

    def settings(self):
        kind = GRAPH_TYPES.get(self.kind, self.kind)
        return dict(kind=kind, uid=self.uid, title=self.title, version=self.version,
                    tags=tuple(v.strip() for v in self.tags.split(',') if v.strip()),
                    author=self.author.strip(), description=self.description_text.strip(),
                    license=self.license.strip(), record=self.record.strip(), freeze=self.freeze,
                    catalog=self.catalog.strip() or 'Material Paint/' + CATALOGS[kind])

    def block(self):
        return getattr(bpy.data, source_collection(self.kind)).get(self.source)

    def select(self, context):
        block = source_for(context, self.kind)
        self.source = block.name if block else ''
        self.title = self.source
        self.catalog = 'Material Paint/' + CATALOGS[GRAPH_TYPES.get(self.kind, self.kind)]
        self._selected = self.kind

    def revision(self):
        block = self.block()
        published = block and block.get("publication_id")
        self.uid = published or 'local-' + uuid4().hex[:12]
        self.version = block.get("publication_version", 0) + 1 if published else 1

    def invoke(self, context, _event):
        if not self.source:
            if not self.properties.is_property_set("kind"):
                self.kind = graph_type(source_for(context, 'procedural'))
            self.select(context)
        self._selected = self.kind
        self._selected_source = self.source
        self.title = self.title or self.source
        if not self.uid:
            self.revision()
        self.catalog = self.catalog or 'Material Paint/' + CATALOGS[GRAPH_TYPES.get(self.kind, self.kind)]
        return context.window_manager.invoke_props_dialog(self, width=438, confirm_text="Publish")

    def check(self, context):
        changed_type = self._selected != self.kind
        if changed_type:
            self.select(context)
        if changed_type or self.source != self._selected_source:
            self.revision()
        if not self.title or self.title == self._selected_source:
            self.title = self.source
        self._selected_source = self.source
        return True

    def draw(self, context):
        box = self.layout.column()
        box.use_property_split = True
        box.prop(self, 'kind')
        box.prop_search(self, 'source', bpy.data, source_collection(self.kind))
        for key in ('title', 'uid', 'version', 'catalog', 'tags', 'description_text', 'author', 'license', 'record'):
            box.prop(self, key)
        if self.kind in {'smart', 'mask'}:
            box.prop(self, 'freeze')
        box.prop(self, 'directory')
        box.prop(self, 'register_pack')
        report = self.layout.box()
        try:
            check_header(**self.settings())
            fields = describe(self.block(), GRAPH_TYPES.get(self.kind, self.kind), self.freeze)
            report.label(text="Outputs · " + ", ".join(fields['outputs']), icon='CHECKMARK')
            if fields.get('required_maps'):
                report.label(text="Required · " + ", ".join(fields['required_maps']), icon='MESH_DATA')
            if fields.get('local'):
                report.label(text=("Freeze" if self.freeze else "Exclude") +
                             f" {len(fields['local'])} local inputs", icon='INFO')
            report.label(text=f"{self.uid}-v{self.version}", icon='FILE_FOLDER')
        except ERRORS as ex:
            report.label(text=str(ex), icon='ERROR', translate=False)

    def execute(self, context):
        try:
            if not self.directory:
                raise ValueError("Choose a destination folder")
            options = self.settings()
            check_header(**options)
            root = Path(bpy.path.abspath(self.directory)) / f"{self.uid}-v{self.version}"
            publish(root, self.block(), **options)
        except ERRORS as ex:
            self.report({'WARNING'}, str(ex) or "Insufficient memory to publish this asset")
            return {'CANCELLED'}
        if self.register_pack:
            from .material_shelf import register_library
            try:
                register_library(context, root)
            except ERRORS as ex:
                self.report({'WARNING'}, f"Saved in {root}. Add to library manually. {ex}")
                return {'FINISHED'}
        self.report({'INFO'}, f"Saved {self.title} in {root}")
        return {'FINISHED'}


def draw_publish(layout, tree):
    row = layout.row()
    row.enabled = bool(tree)
    op = row.operator('material.publish_asset', text="Publish", icon='ASSET_MANAGER')
    op.kind = graph_type(tree)
    if tree:
        op.source = tree.name
        from .material_templates import validate_outputs
        try:
            validate_outputs(tree, 'mask' if op.kind == 'generator' else GRAPH_TYPES[op.kind])
        except (ValueError, KeyError) as error:
            layout.label(text=str(error), icon='ERROR', translate=False)
    revisions.draw_versions(layout, tree)


classes = (MATERIAL_OT_publish_asset, revisions.MATERIAL_OT_graph_revision)
