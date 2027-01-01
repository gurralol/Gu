# SPDX-License-Identifier: GPL-2.0-or-later
"""Mouse editing shared between the Image Editor and 3D View."""
import math
import bpy
import gpu
from bpy_extras.view3d_utils import location_3d_to_region_2d
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

from . import material_surface_paths as paths


def draw(primitive, coords, color):
    if not coords:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    shader.bind()
    shader.uniform_float("color", color)
    batch_for_shader(shader, primitive, {'pos': coords}).draw(shader)


def knob(center, color):
    ring = [center + Vector((math.cos(i*math.pi/8), math.sin(i*math.pi/8))) * 5 for i in range(16)]
    draw('TRIS', [p for i in range(16) for p in (center, ring[i-1], ring[i])], color)
    draw('LINE_LOOP', ring, (.04, .04, .04, 1.))


class Handles:
    def __init__(self, context, surface, region, points, tool=None):
        self.tool = tool or context.scene.material_surface.tool
        self.region = region
        self.area = context.area
        self.editor = self.area.type == 'IMAGE_EDITOR'
        self.surface = surface
        self.points = points
        self.drag = None
        self.space = bpy.types.SpaceImageEditor if self.editor else bpy.types.SpaceView3D
        self.callback = self.space.draw_handler_add(self.overlay, (), 'WINDOW', 'POST_PIXEL')

    def close(self):
        self.space.draw_handler_remove(self.callback, 'WINDOW')

    def screen(self, p):
        if self.editor:
            return Vector(self.region.view2d.view_to_region(*p['uv'], clip=False))
        rv = self.area.spaces.active.region_3d
        return location_3d_to_region_2d(self.region, rv, Vector(p['point']))

    def overlay(self):
        if bpy.context.region != self.region:
            return
        coords = [c for p in self.points if (c := self.screen(p)) is not None]
        if not coords:
            return
        old_width = gpu.state.line_width_get()
        try:
            gpu.state.line_width_set(2.)
            opt = bpy.context.scene.material_surface
            if self.tool == 'DECAL' and not self.editor and opt.image:
                from . import material_surface_projection as projection
                try:
                    origin, u, v, _, size = projection.axes(self.surface, self.points, dict(width=opt.width, rotation=opt.rotation))
                    aspect = opt.image.size[1]/max(1, opt.image.size[0])
                    border = [self.screen({'point': origin + (u*x + v*y*aspect)*(size*opt.scale*.5)})
                              for x, y in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
                    if all(p is not None for p in border):
                        draw('LINE_LOOP', border, (.25, .75, 1., 1.))
                except ValueError:
                    pass
            if self.tool == 'TRAILS' and not self.editor and not bpy.context.object.active_material.native_paint.version:
                from . import material_surface_source as source
                try:
                    for trail in source.trails.integrate(self.surface, self.points, source.settings(opt)):
                        projected = [self.screen({'point': p}) for p in trail]
                        if all(p is not None for p in projected):
                            draw('LINE_STRIP', projected, (.14, .8, 1., 1.))
                except ValueError:
                    pass
            if len(coords) > 1 and self.tool not in {'STAMP', 'TRAILS'}:
                closed = bpy.context.scene.material_surface.closed
                draw('LINE_LOOP' if closed else 'LINE_STRIP', coords, (1., .49, .08, 1.))
            for center in coords:
                knob(center, (1., .8, .2, 1.))
            for p in self.points:
                if 'tangent' in p:
                    a, b = self.screen(p), self.screen(p['tangent'])
                    if a is not None and b is not None:
                        draw('LINES', [a, b], (.3, .7, 1., 1.))
                        knob(b, (.3, .7, 1., 1.))
        finally:
            gpu.state.line_width_set(old_width)

    def motion(self, context, event):
        points = self.points
        region = self.region
        mouse = Vector((event.mouse_x-region.x, event.mouse_y-region.y))
        if event.type == 'BACK_SPACE' and event.value == 'PRESS' and points:
            points.pop()
            self.drag = None
        if event.type == 'LEFTMOUSE':
            if event.value == 'RELEASE':
                self.drag = None
                return
            for index, handle in enumerate(points):
                for key in ('tangent', ''):
                    if key and key not in handle:
                        continue
                    co = self.screen(handle[key] if key else handle)
                    if co is not None and (mouse-co).length <= 10:
                        self.drag = (index, key or ('tangent' if event.shift else ''))
                        return
            if self.tool == 'DECAL' and len(points) == 2:
                points.pop()
            points.append(self.surface.pick(context, region, mouse))
            points[-1]['pressure'] = float(event.pressure) if event.is_tablet else 1.
            if len(points) > 1 and self.tool == 'CLONE':
                self.drag = (len(points)-1, 'stroke')
            else:
                self.drag = (len(points)-1, 'tangent' if event.shift else '')
        if event.type == 'MOUSEMOVE' and self.drag:
            index, key = self.drag
            hit = self.surface.pick(context, region, mouse)
            if key == 'stroke':
                width = context.scene.material_surface.width
                if (Vector(hit['point'])-Vector(points[-1]['point'])).length > width*.25:
                    points.append(hit)
            elif key:
                points[index][key] = hit
            else:
                points[index].update(hit)
                if event.is_tablet and self.tool == 'STAMP':
                    # Contact can begin below a pen's useful pressure range. Track the peak
                    # until release instead of committing a near-zero height immediately.
                    points[index]['pressure'] = max(points[index].get('pressure', 0.), float(event.pressure))


def restore(surface, points):
    for point in points:
        point.update(paths.anchor(surface, point))
        if 'tangent' in point:
            point['tangent'].update(paths.anchor(surface, point['tangent']))


class Projector:
    def __init__(self, context, region, points):
        if context.area.type != 'VIEW_3D':
            raise ValueError("Open the 3D View to position an image projection")
        self.region = region
        self.rv = context.space_data.region_3d
        self.saved = (self.rv.view_location.copy(), self.rv.view_rotation.copy(), self.rv.view_distance,
                      self.rv.view_perspective, self.rv.view_camera_offset[:], self.rv.view_camera_zoom)
        self.center = points[0]['center'] if points else [.5, .5]
        self.drag = False
        self.callback = bpy.types.SpaceView3D.draw_handler_add(self.overlay, (), 'WINDOW', 'POST_PIXEL')

    @property
    def points(self):
        return [dict(size=(self.region.width, self.region.height), center=self.center,
                     matrix=[list(row) for row in self.rv.perspective_matrix])]

    def close(self):
        bpy.types.SpaceView3D.draw_handler_remove(self.callback, 'WINDOW')
        (self.rv.view_location, self.rv.view_rotation, self.rv.view_distance, self.rv.view_perspective,
         self.rv.view_camera_offset, self.rv.view_camera_zoom) = self.saved
        self.rv.update()

    def overlay(self):
        if bpy.context.region != self.region:
            return
        from . import material_surface_projection as projection
        opt = bpy.context.scene.material_surface
        if not opt.image:
            return
        options = dict(scale=opt.scale, rotation=opt.rotation, flip_x=opt.flip_x, flip_y=opt.flip_y)
        center, axes = projection.projection_plane(opt.image.size, self.points[0], options)
        uv = ((0, 0), (1, 0), (1, 1), (0, 1))
        corners = [center + axes @ (x-.5, y-.5) for x, y in uv]
        shader = gpu.shader.from_builtin('IMAGE_COLOR_SCENE_LINEAR_TO_REC709_SRGB')
        batch = batch_for_shader(shader, 'TRIS', {'pos': corners, 'texCoord': uv},
                                 indices=((0, 1, 2), (2, 3, 0)))
        old = gpu.state.blend_get()
        try:
            gpu.state.blend_set('ALPHA')
            shader.uniform_sampler("image", gpu.texture.from_image(opt.image))
            shader.uniform_float("color", (1., 1., 1., opt.reference_opacity))
            batch.draw(shader)
            draw('LINE_LOOP', corners, (.2, .72, 1., 1.))
        finally:
            gpu.state.blend_set(old)

    def motion(self, context, event):
        if event.type == 'LEFTMOUSE':
            self.drag = event.value == 'PRESS'
        if self.drag:
            self.center = [(event.mouse_x-self.region.x)/self.region.width,
                           (event.mouse_y-self.region.y)/self.region.height]
