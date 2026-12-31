# SPDX-License-Identifier: GPL-2.0-or-later
"""Local graph revisions. Only an explicit import or update reads a library."""
import json

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty


def parameters(tree):
    from . import material_designer as md
    return {p.uid: dict(name=p.name, value=p.value, minimum=p.minimum, maximum=p.maximum,
                        choices=p.choices, kind=p.kind, unit=p.unit, default=p.default)
            for p in md.parameters(tree)}


def pin(tree, item, track):
    tree["publication_id"] = item['id']
    tree["publication_version"] = item['version']
    tree["publication_sha256"] = item['sha256']
    tree["publication_track"] = bool(track)
    tree["publication_base"] = json.dumps(parameters(tree), allow_nan=False)


def compare(original, candidate):
    """Match controls by the author's stable IDs, including renamed fields and changed enums."""
    from . import material_designer as md
    if not original.get("publication_track"):
        raise ValueError("Enable version tracking on the local copy first")
    if original.get("publication_id") != candidate.get("publication_id"):
        raise ValueError("Select another revision of this graph")
    if original.get("publication_version") >= candidate.get("publication_version"):
        raise ValueError("Select a newer revision")
    current = parameters(original)
    previous = json.loads(original["publication_base"])
    incoming = parameters(candidate)
    changed, unresolved, overrides = [], [], {}
    for key in sorted(previous.keys() | current.keys() | incoming.keys()):
        old, new, local = previous.get(key), incoming.get(key), current.get(key)
        if old is None and new is not None:
            changed.append("New · " + new['name'])
        elif old is not None and new is None:
            changed.append("Removed · " + old['name'])
        elif new != old:
            changes = [f"{old['name']} → {new['name']}" if old['name'] != new['name'] else old['name']]
            for field in ('value', 'minimum', 'maximum', 'default', 'unit', 'choices', 'kind'):
                if new[field] != old[field]:
                    changes.append(f"{field} {old[field]} → {new[field]}")
            changed.append(" · ".join(changes))
        if not local or (old and local['value'] == old['value']):
            continue
        if not new or local['kind'] != new['kind'] or local['unit'] != new['unit']:
            unresolved.append(local['name'])
            continue
        value = local['value']
        try:
            if local['kind'] == 'ENUM':
                value = local['choices'].split('|')[int(value)]
            accepted, missing = md.migrate(candidate, {key: value})
            if missing:
                raise ValueError()
            overrides.update(accepted)
        except (ValueError, IndexError):
            unresolved.append(local['name'])
    return dict(changed=changed, unresolved=unresolved, overrides=overrides,
                current=original['publication_version'], incoming=candidate['publication_version'],
                digest=candidate["publication_sha256"])


def upgrade(original, root, *, preview=False, reset=False, expected=None):
    """Return a change report or a new graph. The old graph and all uses of it stay intact."""
    from . import material_publish as library, material_designer as md
    keep = set(bpy.data.user_map())
    accept = False
    try:
        tree = library.load(root, original["publication_id"], track=True)
        report = compare(original, tree)
        if preview:
            return report
        if expected and report != expected:
            raise ValueError("Graph changed during review. Preview this revision again")
        if report['unresolved'] and not reset:
            raise ValueError("Resolve or reset local changes to " + ", ".join(report['unresolved']))
        md.set_overrides(tree, report['overrides'])
        library.graphs.evaluate(tree, 64)
        tree["publication_previous"] = original
        original.use_fake_user = True
        accept = True
        return tree
    finally:
        if not accept:
            created = set(bpy.data.user_map())-keep
            if created:
                bpy.data.batch_remove(ids=created)


def previous(tree):
    graph = tree.get("publication_previous")
    if not graph or not isinstance(graph, bpy.types.NodeTree) or graph.get("publication_id") != tree.get("publication_id"):
        raise ValueError("No previous local revision is available")
    return graph


def entry(context, token):
    from . import material_browser_preview
    asset = material_browser_preview.entry_for(context, token)
    if asset.item['type'] != 'NODETREE':
        raise ValueError("Select an editable graph")
    return asset


class MATERIAL_OT_graph_revision(bpy.types.Operator):
    """Open or review an independent graph copy. Existing painted objects retain their current version"""
    bl_idname = "material.graph_revision"
    bl_label = "Material Graph Version"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[
        ('COPY', "Open a Copy", "Keep a local graph with no automatic updates"),
        ('TRACK', "Track Versions", "Show available revisions for this asset"),
        ('UPDATE', "Review Update", "Review the incoming graph and local changes"),
        ('ROLLBACK', "Previous Version", "Reopen the previous local graph"),
    ])
    token: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    reset: BoolProperty(name="Reset Unresolved Controls", options={'SKIP_SAVE'},
                        description="Use new defaults where custom values cannot be transferred")

    def invoke(self, context, _event):
        from . import material_designer as md, material_publish as library
        if self.action != 'UPDATE':
            return self.execute(context)
        try:
            tree = md.active(context)
            if not tree:
                raise ValueError("Open the local graph in Material Designer")
            self._report = upgrade(tree, entry(context, self.token).root, preview=True)
        except library.ERRORS as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=425, confirm_text="Open Updated Copy")

    def draw(self, context):
        from . import material_browser
        asset = material_browser.catalog().entries.get(self.token)
        if not asset:
            self.layout.label(text="Refresh the material library", icon='ERROR')
            return
        report = self._report
        col = self.layout.column(align=True)
        col.label(text=f"{asset.item['title']} · v{report['current']} → v{report['incoming']}", translate=False)
        icon = material_browser.thumbnail(asset)
        if icon:
            row = col.row()
            row.alignment = 'CENTER'
            row.template_icon(icon_value=icon, scale=5.)
        for change in report['changed']:
            col.label(text=change, translate=False)
        col.label(text=f"Keep {len(report['overrides'])} local overrides")
        col.label(text="Existing graphs and paint layers stay unchanged", icon='INFO')
        for conflict in report['unresolved']:
            col.label(text=conflict, icon='ERROR', translate=False)
        if report['unresolved']:
            col.prop(self, 'reset')

    def execute(self, context):
        from . import material_designer as md, material_publish as library
        try:
            if self.action == 'COPY':
                asset = entry(context, self.token)
                tree = library.load(asset.root, asset.item['id'])
                md.activate(context, tree)
                self.report({'INFO'}, f"Opened {tree.name} in Material Designer")
                return {'FINISHED'}
            tree = md.active(context)
            if not tree or not tree.get('publication_id') or not tree.is_editable:
                raise ValueError("Select a local copy of a published graph")
            if self.action == 'TRACK':
                tree['publication_track'] = not tree.get('publication_track')
            elif self.action == 'ROLLBACK':
                md.activate(context, previous(tree))
            elif self.action == 'UPDATE':
                asset = entry(context, self.token)
                if tree['publication_id'] != asset.item['id']:
                    raise ValueError("Select the corresponding local graph")
                updated = upgrade(tree, asset.root, expected=getattr(self, '_report', None), reset=self.reset)
                md.activate(context, updated)
        except library.ERRORS as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_browser(layout, context, asset):
    from . import material_designer as md
    op = layout.operator('material.graph_revision', text="Open in Designer", icon='NODETREE')
    op.action, op.token = 'COPY', asset.token
    tree = md.active(context)
    if (tree and tree.get('publication_track') and tree.get('publication_id') == asset.item['id'] and
            tree.get('publication_version', 0) < asset.item['version']):
        op = layout.operator('material.graph_revision', text="Review Update", icon='FILE_REFRESH')
        op.action, op.token = 'UPDATE', asset.token


def draw_versions(layout, tree):
    if not tree or not tree.get('publication_id'):
        return
    row = layout.row(align=True)
    label = "Track Versions · v" + str(tree.get('publication_version'))
    active = bool(tree.get("publication_track"))
    row.operator("material.graph_revision", text=label, depress=active).action = 'TRACK'
    if tree.get("publication_previous"):
        row.operator("material.graph_revision", text="Previous", icon='LOOP_BACK').action = 'ROLLBACK'
