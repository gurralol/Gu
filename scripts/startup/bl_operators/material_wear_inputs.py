# SPDX-License-Identifier: GPL-2.0-or-later
"""Record point fields explicitly. Material evaluation only reads packed samples."""

from hashlib import blake2b

import bpy
import numpy as np


KINDS = [
    ('CONTACT', "Contact Wear", "Mean recorded contact per point"),
    ('SLIDING', "Sliding Wear", "Sum of recorded per-frame sliding distances"),
    ('STRAIN', "Strain Wear", "Peak absolute recorded strain"),
]
ATTRIBUTES = {'CONTACT': "contact", 'SLIDING': "sliding_distance", 'STRAIN': "strain"}


def topology(mesh):
    digest = blake2b(digest_size=16)
    digest.update(str(len(mesh.vertices)).encode())
    for collection, name, size in ((mesh.edges, 'vertices', 2), (mesh.loops, 'vertex_index', 1),
                                   (mesh.polygons, 'loop_total', 1)):
        indices = np.empty(len(collection)*size, np.int32)
        collection.foreach_get(name, indices)
        digest.update(indices)
    return digest.hexdigest()


def record(obj, kind, frame, sample):
    """Import one already computed simulation sample in original vertex order."""
    sample = np.asarray(sample, np.float32)
    if kind not in ATTRIBUTES or not obj.is_editable:
        raise ValueError("Choose a supported wear input on a local mesh")
    if sample.shape != (len(obj.data.vertices),) or not np.isfinite(sample).all():
        raise ValueError("Record one finite value for each point on the source mesh")
    if kind != 'STRAIN' and sample.min(initial=0.) < 0:
        raise ValueError("Record nonnegative contact and sliding distance")
    key = topology(obj.data)
    if '_gu_wear' not in obj:
        obj['_gu_wear'] = {'topology': key}
    records = obj['_gu_wear']
    if records.get('topology') != key:
        raise ValueError("Restore the topology used for the wear recordings")
    if kind not in records:
        records[kind] = {}
    records[kind][str(int(frame))] = np.ascontiguousarray(sample)


def values(obj, data, frame):
    first, last = data['first'], data['last']
    kind = data['kind']
    if first > last:
        raise ValueError("End must be on or after Start")
    records = obj.get('_gu_wear', {})
    if kind not in records:
        raise ValueError("Record this wear field before linking it")
    if records.get("topology") != topology(obj.data):
        raise ValueError("Restore the topology used for the wear recordings")
    samples = records[kind]
    result = np.zeros(len(obj.data.vertices), np.float32)
    end = min(last, frame) if data['follow'] else last
    for f in range(first, last+1):
        field = samples.get(str(f))
        if field is None:
            raise ValueError(f"Record {ATTRIBUTES[kind]} at frame {f} or shorten the range")
        if f > end:
            continue
        x = np.asarray(field, np.float32)
        if x.shape != result.shape:
            raise ValueError(f"Restore the point recording at frame {f}")
        if kind == 'STRAIN':
            np.maximum(result, np.abs(x), out=result)
        else:
            result += x
    if kind == 'CONTACT':
        result /= max(end-first+1, 1)
    return result


class MATERIAL_OT_record_wear(bpy.types.Operator):
    """Copy one evaluated float point attribute into the object's wear cache at the current frame"""
    bl_idname = "material.record_wear"
    bl_label = "Record Wear Sample"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj and obj.type == 'MESH' and obj.is_editable and context.scene.material_input.kind in ATTRIBUTES

    def execute(self, context):
        from . import material_integrations
        obj = context.object
        opt = context.scene.material_input
        name = opt.wear_attribute.strip() or ATTRIBUTES[opt.kind]
        mesh = obj.evaluated_get(context.view_layer.depsgraph).data
        field = mesh.attributes.get(name)
        try:
            if not field or field.data_type != 'FLOAT' or field.domain != 'POINT':
                raise ValueError(f"Supply a Float point attribute named {name} on the evaluated mesh")
            if topology(mesh) != topology(obj.data):
                raise ValueError("Use a simulation preserving the source mesh topology")
            values = np.empty(len(mesh.vertices), np.float32)
            field.data.foreach_get("value", values)
            record(obj, opt.kind, context.scene.frame_current, values)
        except ValueError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        material_integrations.schedule(obj)
        return {'FINISHED'}


def draw(layout, context, opt):
    row = layout.row(align=True)
    row.prop(opt, 'first')
    row.prop(opt, 'last')
    layout.prop(opt, 'follow')
    box = layout.box()
    box.prop(opt, 'wear_attribute', placeholder=ATTRIBUTES[opt.kind], text="Field")
    records = context.object.get('_gu_wear', {}).get(opt.kind, {})
    frame = context.scene.frame_current
    label = "Replace" if str(frame) in records else "Record"
    box.operator("material.record_wear", text=f"{label} Frame {frame}", icon='REC')
    box.label(text=f"{len(records)} recorded frames", icon='TIME')
