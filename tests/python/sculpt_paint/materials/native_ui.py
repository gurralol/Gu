# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Material Properties checks on a native-only material."""
from pathlib import Path
import sys
import tempfile
import time
import traceback
import bpy
from bl_ui import properties_material


def exercise():
    ctx = bpy.context
    ctx.preferences.view.show_developer_ui = False
    area = next(a for a in ctx.screen.areas if a.type == 'PROPERTIES')
    area.spaces.active.context = 'MATERIAL'
    mat = ctx.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
    assert stack.resolution == 64 and stack.version == 1
    assert not hasattr(bpy.types, 'MATERIAL_OT_paint_stack_setup')
    target = stack.entries[stack.active_uid]
    layer = stack.entries[stack.entries[target.parent_uid].parent_uid]
    drawn = []
    bpy.types.WindowManager.test_open = bpy.props.BoolProperty(default=True)

    opened = set()
    section = properties_material.native_section

    def panel(layout, idname, closed=True):
        opened.add(idname.split('fx_')[0])
        return layout.panel_prop(ctx.window_manager, 'test_open')

    # Lists and sections need a real editor region, so draw the actual Properties panel with all sections open.
    properties_material.native_section = panel
    try:
        def draw(self, context):
            if stack.entries[stack.active_uid].kind == 'LAYER':
                self.layout.menu_contents('MATERIAL_MT_native_anchor')
                self.layout.menu_contents('MATERIAL_MT_native_filter')
                channel = next(e for e in stack.entries if e.kind == 'CHANNEL' and e.role == 'metallic'
                               and e.parent_uid == stack.active_uid)
                self.layout.context_pointer_set("native_pattern_channel", channel)
                self.layout.menu_contents('MATERIAL_MT_native_pattern')
                self.layout.menu_contents("MATERIAL_MT_native_pattern_layer")
                self.layout.menu_contents('MATERIAL_MT_native_generator')
                self.layout.menu_contents('MATERIAL_MT_native_output')
            drawn.append(stack.active_uid)

        bpy.types.MATERIAL_PT_paint_stack.append(draw)
        for action in ('PAINT', 'MASK', 'PAINT_MASK', 'FILL', 'GROUP', 'STYLE'):
            if action in {'MASK', 'PAINT_MASK'}:
                assert bpy.ops.paint.native_layer(action=action, uid=layer.uid) == {'FINISHED'}
            elif action == 'FILL':
                assert bpy.ops.paint.native_layer(action='FILL') == {'FINISHED'}
                uid = stack.active_uid
                assert bpy.ops.paint.native_layer(action='OUTPUT', uid=uid, channel='emission') == {'FINISHED'}
                assert bpy.ops.paint.native_layer(action='GENERATOR', uid=uid, effect='WOOD') == {'FINISHED'}
                for kind in ('LEVELS', 'COLOR', 'SHARPEN', 'BLUR', 'FILL', 'CURVE'):
                    assert bpy.ops.paint.native_layer(action='FILTER', uid=uid, effect=kind) == {'FINISHED'}
                assert bpy.ops.paint.native_layer(action='ANCHOR', channel='coverage',
                                                  uid=uid, source_uid=layer.uid) == {'FINISHED'}
                anchor = next(e for e in stack.entries if e.kind == 'REFERENCE')
                assert bpy.ops.paint.native_layer(action='BREAKUP', uid=anchor.uid) == {'FINISHED'}
                assert bpy.ops.paint.native_layer(action='MASK_FOLDER', uid=uid) == {'FINISHED'}
                folder = stack.entries[-1]
                assert bpy.ops.paint.native_layer(action='MOVE_MASK', uid=anchor.uid,
                                                  source_uid=folder.uid) == {'FINISHED'}
                selection = stack.add('EFFECT', name="Material ID", parent_uid=uid, role='MASK.MATERIAL_ID')
                selection.value = (.5, 0, 0, 1)
                source = stack.add('TARGET', image=target.image, parent_uid=selection.uid, role='MATERIAL_ID')
                source.locked = True
                assert bpy.ops.paint.native_layer(action='BREAKUP', uid=selection.uid) == {'FINISHED'}
                for kind, role in (('SURFACE.FUR', 'color.mask'), ('BAKED_PATTERN', 'roughness'),
                                   ('CHECKER', 'height')):
                    pattern = stack.add('EFFECT', name="FUR", parent_uid=uid, role=kind)
                    pattern.value = (.32, 11, .45, 0)
                    if kind != 'CHECKER':
                        signal = stack.add('TARGET', parent_uid=pattern.uid, image=target.image,
                                           role='SIGNAL' if kind == 'BAKED_PATTERN' else 'SURFACE_ORIGINAL')
                        signal.value = pattern.value
                    stack.add('REFERENCE', parent_uid=uid, role=role, source_uid=pattern.uid)
                stack.select(uid)
            elif action == 'PAINT':
                assert bpy.ops.paint.native_layer(action='OUTPUT', uid=layer.uid, channel='ior') == {'FINISHED'}
            elif action != 'PAINT':
                assert bpy.ops.paint.native_layer(action=action) == {'FINISHED'}
            drawn.clear()
            area.tag_redraw()
            yield .3
            # Appended draws only run after the panel itself was drawn without an exception.
            assert stack.active_uid in drawn, action
        assert {'gu_native_', 'gu_native_effects', 'gu_native_channels', 'gu_native_history'} <= opened, opened
        assert bpy.ops.paint.native_layer(action='SELECT', uid=layer.uid) == {'FINISHED'}
        assert stack.active_uid == target.uid
        assert not mat.node_tree.nodes
        with tempfile.TemporaryDirectory() as tmp:
            maps = Path(tmp) / 'maps'
            for command, args in ((bpy.ops.paint.native_export, dict(directory=str(maps))),
                                  (bpy.ops.paint.native_evaluate, dict(output='Ink check', channel='roughness'))):
                for key in ('ESC', 'RET'):
                    with ctx.temp_override(area=area):
                        assert command('INVOKE_DEFAULT', **args) == {'RUNNING_MODAL'}
                    yield .3
                    for value in ('PRESS', 'RELEASE'):
                        ctx.window.event_simulate(type=key, value=value)
                    yield .4
                    if 'directory' in args:
                        assert (maps / 'color.exr').exists() == (key == 'RET')
                    else:
                        assert ('Ink check' in bpy.data.images) == (key == 'RET')
            assert stack.active_uid == target.uid and not mat.node_tree.nodes
            print("PASS inspect and export dialogs, cancellation and confirmation", flush=True)
        if '--stress' in sys.argv:
            # Distinct owners force shader preview workers to publish new renders.
            # Keep the event loop servicing redraw and GPU cleanup meanwhile.
            copies = []
            for index in range(12):
                copy = mat.copy()
                copy.diffuse_color = (.1, .2, index / 12, 1)
                copies.append(copy)
                copy.asset_generate_preview()
                layer.opacity = .2 + .05 * index
                area.tag_redraw()
                yield .06
            start = time.monotonic()
            while not all(copy.preview and copy.preview.image_size[0] for copy in copies):
                assert time.monotonic() - start < 35, "Incomplete material previews"
                area.tag_redraw()
                yield .05
            print("PASS", len(copies), "concurrent preview requests with redraw", flush=True)
        print("PASS native setup without a shader and drawing paint, mask, fill and group controls", flush=True)
    finally:
        bpy.types.MATERIAL_PT_paint_stack.remove(draw)
        properties_material.native_section = section
        del bpy.types.WindowManager.test_open


def poll():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.context.preferences.view.show_splash = False
test = exercise()
bpy.app.timers.register(poll, first_interval=1)
