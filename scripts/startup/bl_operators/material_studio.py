# SPDX-License-Identifier: GPL-2.0-or-later
"""Lit Material Designer turntable in an isolated viewport. No preview objects or material assignments."""
import bpy
import numpy as np


def mesh_data(shape, obj):
    if shape == 'SELECTED':
        if not obj or obj.type != 'MESH' or not obj.data.uv_layers.active:
            raise ValueError("Select an unwrapped mesh")
        mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        if not mesh.uv_layers.active or not mesh.loop_triangles:
            raise ValueError("The evaluated mesh needs UV faces")
        tri = np.empty((len(mesh.loop_triangles), 3), np.int32)
        mesh.loop_triangles.foreach_get("loops", tri.ravel())
        verts = np.empty((len(mesh.vertices), 3), np.float32)
        mesh.vertices.foreach_get("co", verts.ravel())
        corners = np.empty(len(mesh.loops), np.int32)
        mesh.loops.foreach_get("vertex_index", corners)
        uv = np.empty((len(corners), 2), np.float32)
        mesh.uv_layers.active.uv.foreach_get("vector", uv.ravel())
        normals = np.empty((len(corners), 3), np.float32)
        mesh.corner_normals.foreach_get("vector", normals.ravel())
        ids = tri.ravel()
        pos = verts[corners[ids]]
        pos -= (pos.max(0)+pos.min(0))*.5
        pos *= 2./max(1.e-6, np.ptp(pos, axis=0).max())
        return dict(pos=pos, uv=uv[ids], norm=normals[ids])
    u, v = np.meshgrid(np.linspace(0, 1, 81), np.linspace(0, 1, 41))
    lon, lat = 2*np.pi*u, np.pi*(v-.5)
    ring = np.stack((np.cos(lon), np.sin(lon), np.zeros_like(v)), axis=-1)
    if shape in {'SPHERE', 'CYLINDER'}:
        norm = ring.copy()
        pos = ring.copy()
        if shape == 'SPHERE':
            pos *= np.cos(lat)[..., None]
            pos[..., 2] = np.sin(lat)
            norm = pos
        else:
            pos[..., 2] = 2*v-1.
        ids = np.arange(v.size).reshape(v.shape)[:-1, :-1]
        idx = (ids[..., None] + [0, 1, 82, 0, 82, 81]).ravel()
        coords = np.stack((u, v), -1).reshape(-1, 2)[idx]
        points = pos.reshape(-1, 3)[idx]
        normals = norm.reshape(-1, 3)[idx]
        if shape == 'CYLINDER':
            for direction in (-1, 1):
                rim = ring[0].copy()
                rim[:, 2] = direction
                cap = np.stack((rim[:-1], rim[1:], np.tile([0., 0., direction], (80, 1))), 1).reshape(-1, 3)
                points = np.vstack((points, cap))
                coords = np.vstack((coords, cap[:, :2]*.5+.5))
                normals = np.vstack((normals, np.tile([0., 0., direction], (len(cap), 1))))
    else:
        plane = np.array([[-1,-1], [1,-1], [1,1], [-1,-1], [1,1], [-1,1]], float)
        faces = [(0, -1, 0)] if shape == 'PLANE' else [(s if d == 0 else 0, s if d == 1 else 0,
                                                       s if d == 2 else 0) for d in range(3) for s in (-1, 1)]
        coords = np.tile(plane*.5+.5, (len(faces), 1))
        normals = np.repeat(faces, 6, axis=0)
        points = []
        for n in faces:
            up = (0, 0, 1) if not n[2] else (0, 1, 0)
            center = np.array(n) if shape == 'CUBE' else 0.
            points.extend(center + plane[:, :1]*np.cross(up, n) + plane[:, 1:]*up)
    return {k: np.asarray(v, dtype=np.float32) for k, v in dict(pos=points, uv=coords, norm=normals).items()}


def textures(fields):
    from .paint_export import tangent_normal
    color = fields.get('color', next(iter(fields.values())))
    base = np.ones((*color.shape[:2], 4), np.float32)
    base[..., :3] = color[..., :3]
    base[..., :3] *= fields.get('ao', 1.)
    alpha = fields.get('opacity')
    if alpha is None and color.shape[2] == 4:
        alpha = color[..., 3:]
    if alpha is not None:
        y, x = np.indices(color.shape[:2])
        step = max(1, color.shape[1]//12)
        checker = (.2 + .2 * ((x//step+y//step) % 2))[..., None]
        base[..., :3] = base[..., :3]*alpha + checker*(1-alpha)
    base[..., 3:] = fields.get('metallic', 0.)
    detail = np.empty_like(base)
    if 'normal' in fields:
        detail[..., :3] = fields['normal'][..., :3]
    elif 'height' in fields:
        detail[..., :3] = tangent_normal(fields['height'], 'OPENGL', 3.)
    else:
        detail[..., :3] = (.5, .5, 1.)
    detail[..., 3:] = fields.get('roughness', .48)
    return base, detail


def shader_create():
    import gpu
    varying = gpu.types.GPUStageInterfaceInfo("designer_stage")
    varying.smooth('VEC2', "coords")
    varying.smooth('VEC3', "surface")
    varying.smooth('VEC3', "direction")
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', "transform")
    info.push_constant('MAT4', "view")
    info.sampler(0, 'FLOAT_2D', "albedo")
    info.sampler(1, 'FLOAT_2D', "detail")
    info.vertex_in(0, 'VEC3', "pos")
    info.vertex_in(1, 'VEC2', "uv")
    info.vertex_in(2, 'VEC3', "norm")
    info.vertex_out(varying)
    info.fragment_out(0, 'VEC4', "result")
    info.vertex_source("""
        void main() {
            coords = uv;
            surface = (view * vec4(pos, 1.0)).xyz;
            direction = mat3(view) * norm;
            gl_Position = transform * vec4(pos, 1.0);
        }
    """)
    info.fragment_source("""
        void main() {
            vec4 base = texture(albedo, fract(coords));
            vec4 data = texture(detail, fract(coords));
            vec3 normal = normalize(direction);
            vec3 dx = dFdx(surface), dy = dFdy(surface);
            vec2 sx = dFdx(coords), sy = dFdy(coords);
            vec3 px = cross(dy, normal), py = cross(normal, dx);
            vec3 T = px * sx.x + py * sy.x;
            vec3 B = px * sx.y + py * sy.y;
            float factor = inversesqrt(max(1.e-18, max(dot(T,T), dot(B,B))));
            vec3 n = normalize(mat3(T*factor, B*factor, normal) * (data.xyz*2.0-1.0));
            vec3 key = normalize(vec3(-0.54, 0.62, 0.70));
            vec3 eye = normalize(-surface);
            float diffuse = max(dot(n, key), 0.0);
            float rough = clamp(data.w, 0.03, 1.0);
            float metal = clamp(base.w, 0.0, 1.0);
            float gloss = pow(max(dot(n,normalize(key+eye)),0.0), mix(180., 3., rough*rough));
            float rim = pow(1.0 - clamp(dot(eye, n), 0., 1.), 3.0);
            vec3 lit = max(base.rgb,vec3(0.)) * (0.18 + diffuse * 0.96 + 0.09*n.y) * (1.-.7*metal);
            lit += mix(vec3(0.22),base.rgb,metal) * gloss * (1.7-rough) + rim * vec3(.14,.20,.27);
            result = vec4(pow(max(lit,vec3(0.)), vec3(.4545)), 1.0);
        }
    """)
    return gpu.shader.create_from_info(info)


class Studio:
    def __init__(self, tree, fields, obj):
        self.data = mesh_data(tree.preview_shape, obj)
        self.fields = textures(fields)
        # Fit a bounding sphere even in the shallow, wide viewport of a laptop workspace.
        radius = np.sqrt(np.max(np.sum(self.data["pos"]**2, axis=1)))
        self.data["pos"] /= max(1.e-6, radius)
        self.data["uv"] *= tree.repeats
        self.batch = self.shader = None
        self.error = ""

    def draw(self, context):
        import gpu
        from gpu_extras.batch import batch_for_shader
        if self.error:
            return
        state = gpu.state
        depth, mask, blend = state.depth_test_get(), state.depth_mask_get(), state.blend_get()
        try:
            if not self.batch:
                self.shader = shader_create()
                self.batch = batch_for_shader(self.shader, 'TRIS', self.data)
                self.maps = [gpu.types.GPUTexture(data.shape[1::-1], format='RGBA16F',
                             data=gpu.types.Buffer('FLOAT', data.size, data.ravel())) for data in self.fields]
                self.fields = self.data = None
            self.shader.uniform_sampler("albedo", self.maps[0])
            self.shader.uniform_sampler("detail", self.maps[1])
            from mathutils import Matrix
            view = context.region_data
            projection = view.window_matrix
            scale = 2.45 / max(abs(projection[0][0]), abs(projection[1][1]))
            if not view.is_perspective:
                scale *= 1./max(.1, view.view_distance)
            model = Matrix.Scale(scale, 4)
            self.shader.uniform_float("transform", view.perspective_matrix @ model)
            self.shader.uniform_float("view", view.view_matrix @ model)
            state.depth_test_set('LESS_EQUAL')
            state.depth_mask_set(True)
            state.blend_set('NONE')
            self.batch.draw(self.shader)
        except (RuntimeError, ValueError, TypeError, MemoryError) as error:
            self.error = str(error) or "Studio preview unavailable"
            print("Designer preview:", self.error)
        finally:
            state.depth_mask_set(mask)
            state.depth_test_set(depth)
            state.blend_set(blend)
