/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

  CUdeviceptr water_aux = 0;
  size_t water_aux_bytes = 0;
  CUdeviceptr water_storage = 0;
  size_t water_bytes = 0;
  WaterParams water_state{};
  std::unordered_map<std::string, CUfunction> water_functions;

  bool liquid_step(World &world,
                   const double dt,
                   const contact::Frame &colliders,
                   Span<rigid::RigidBody *> solids,
                   Span<contact::MovingSurface> surfaces) override
  {
    auto &tank = *world.liquid;
    auto &state = tank.state;
    const int count = int(state.positions.size());
    if (!count) {
      return true;
    }
    ContextScope current(context);
    std::string &error = world.device_error;
    if (!current.active) {
      return check(CUDA_ERROR_INVALID_CONTEXT, error);
    }
    static_assert(sizeof(WaterVec) == sizeof(double3));
    const size_t bytes = count * sizeof(WaterVec);
    const int buckets = int(std::bit_ceil(unsigned(count + 1)));
    const size_t required = 4 * bytes + count * (sizeof(WaterConstraint) + sizeof(WaterCell) +
                                                 sizeof(int)) + buckets * sizeof(int);
    if (water_bytes < required) {
      if (water_storage) {
        cuMemFree(water_storage);
        water_storage = 0;
        water_bytes = 0;
      }
      if (!check(cuMemAlloc(&water_storage, required), error)) {
        return false;
      }
      water_bytes = required;
    }
    WaterParams w{};
    w.count = count;
    w.p = reinterpret_cast<WaterVec *>(water_storage);
    w.v = w.p + count;
    w.previous = w.v + count;
    w.scratch = w.previous + count;
    w.constraints = reinterpret_cast<WaterConstraint *>(w.scratch + count);
    w.cells = reinterpret_cast<WaterCell *>(w.constraints + count);
    w.next = reinterpret_cast<int *>(w.cells + count);
    w.head = w.next + count;
    w.mask = buckets - 1;
    w.spacing = tank.spacing;
    w.rest = liquid::rest_density();
    const double3 g = world.settings.gravity;
    w.gravity = {g.x, g.y, g.z};
    w.dt = dt;
    const double scale = dt / (tank.density * tank.spacing * tank.spacing);
    w.diffusion = -0.5 * std::expm1(-12 * tank.viscosity * scale);
    w.pull = std::min(tank.surface_tension * scale, 0.1 * tank.spacing / dt);
    w.floor_height = tank.boundaries.height;
    w.friction = tank.boundaries.friction;
    w.use_floor = tank.boundaries.floor;
    Vector<WaterWall> walls;
    Vector<WaterSolid> shapes;
    Vector<xpbd_gpu::Plane> planes;
    const auto xyz = [](const double3 &v) { return WaterVec{v.x, v.y, v.z}; };
    if (tank.boundaries.collide) {
      for (const auto &motion : colliders.motions()) {
        const auto &collider = *motion.to;
        if (!contact::accepts(tank.boundaries.filter, collider.filter)) {
          continue;
        }
        const auto &a = motion.from ? motion.previous : collider.positions;
        const auto &b = motion.from ? motion.current : collider.positions;
        for (const int3 &face : *collider.faces) {
          walls.append({xyz(a[face.x]), xyz(a[face.y]), xyz(a[face.z]),
                        xyz(b[face.x]), xyz(b[face.y]), xyz(b[face.z]),
                        0.25 * w.spacing + collider.thickness});
        }
      }
    }
    for (const rigid::RigidBody *body : solids) {
      rigid::ContactShape shape;
      if (!rigid::contact_shape(*body, shape)) {
        error = "Unsupported CUDA liquid rigid shape";
        return false;
      }
      WaterSolid solid{};
      solid.body = pack(*body);
      auto &c = solid.shape;
      c.shape = static_cast<xpbd_gpu::Shape>(shape.type);
      c.half_extents = pack(shape.half_extents);
      c.shape_radius = shape.radius;
      c.half_height = shape.half_height;
      c.tolerance = shape.face_tolerance;
      c.skin = shape.skin;
      c.first_plane = int(planes.size());
      c.plane_count = int(shape.planes.size());
      c.thin_axis = shape.thin_axis;
      c.thin_center = shape.thin_center;
      c.thin_half = shape.thin_half;
      for (const double4 &plane : shape.planes) {
        planes.append({{plane.x, plane.y, plane.z}, plane.w});
      }
      shapes.append(solid);
    }
    Vector<WaterFace> faces;
    Vector<WaterVertex> vertices;
    MutableSpan<float> exposure;
    auto &sim = world.particles;
    if (!surfaces.is_empty()) {
      vertices.resize(sim.positions.size());
      for (int v : sim.positions.index_range()) {
        vertices[v] = {xyz(sim.previous[v]), xyz(sim.positions[v]), sim.inverse_masses[v], 0, 0};
      }
      for (const auto &surface : surfaces) {
        const int flags = int(!surface.predicted.is_empty()) |
                          (int(!surface.exposure.is_empty()) << 1) | (int(surface.absorb) << 2);
        if (!surface.exposure.is_empty()) {
          exposure = surface.exposure;
        }
        for (const int3 &face : surface.faces) {
          if (face.y == face.z) {
            if (surface.strand_radii.is_empty()) {
              continue;
            }
            vertices[face.x].radius = surface.strand_radii[face.x];
            vertices[face.y].radius = surface.strand_radii[face.y];
          }
          faces.append({face.x, face.y, face.z, flags});
        }
      }
    }
    const bool retaining = !state.retained.empty();
    const size_t vertex_bytes = vertices.size() * sizeof(WaterVertex);
    const size_t face_bytes = faces.size() * sizeof(WaterFace);
    const size_t recipient_bytes = retaining ? count * sizeof(int) : 0;
    const size_t wall_bytes = walls.size() * sizeof(WaterWall);
    const size_t solid_bytes = shapes.size() * sizeof(WaterSolid);
    const size_t plane_bytes = planes.size() * sizeof(xpbd_gpu::Plane);
    const size_t geometry_bytes = wall_bytes + solid_bytes + plane_bytes;
    const size_t aux_bytes = geometry_bytes + vertex_bytes + face_bytes + recipient_bytes;
    if (aux_bytes) {
      if (!check(cuStreamSynchronize(stream), error)) {
        return false;
      }
      if (aux_bytes > water_aux_bytes) {
        if (water_aux) {
          cuMemFree(water_aux);
          water_aux = 0;
          water_aux_bytes = 0;
        }
        if (!check(cuMemAlloc(&water_aux, aux_bytes), error)) {
          return false;
        }
        water_aux_bytes = aux_bytes;
      }
      w.walls = reinterpret_cast<WaterWall *>(water_aux);
      w.solids = reinterpret_cast<WaterSolid *>(water_aux + wall_bytes);
      w.planes = reinterpret_cast<xpbd_gpu::Plane *>(water_aux + wall_bytes + solid_bytes);
      w.walls_num = int(walls.size());
      w.solids_num = int(shapes.size());
      w.mass = tank.particle_mass();
      w.faces_num = int(faces.size());
      w.vertices = reinterpret_cast<WaterVertex *>(water_aux + geometry_bytes);
      w.faces = reinterpret_cast<WaterFace *>(water_aux + geometry_bytes + vertex_bytes);
      w.recipient = reinterpret_cast<int *>(water_aux + geometry_bytes + vertex_bytes + face_bytes);
      if ((vertex_bytes && !check(cuMemcpyHtoD(CUdeviceptr(w.vertices), vertices.data(), vertex_bytes), error)) ||
          (face_bytes && !check(cuMemcpyHtoD(CUdeviceptr(w.faces), faces.data(), face_bytes), error)) ||
          (retaining && !check(cuMemsetD32Async(CUdeviceptr(w.recipient), 0xffffffff, count, stream), error)))
      {
        return false;
      }
      if ((wall_bytes && !check(cuMemcpyHtoD(water_aux, walls.data(), wall_bytes), error)) ||
          (solid_bytes && !check(cuMemcpyHtoD(CUdeviceptr(w.solids), shapes.data(), solid_bytes), error)) ||
          (plane_bytes && !check(cuMemcpyHtoD(CUdeviceptr(w.planes), planes.data(), plane_bytes), error)))
      {
        return false;
      }
    }
    auto launch = [&](const char *name, int threads = 0) {
      CUfunction &fn = water_functions[name];
      if (!fn && !check(cuModuleGetFunction(&fn, module, name), error)) {
        return false;
      }
      void *args[] = {&w};
      return check(cuLaunchKernel(fn, ((threads ? threads : count) + 127) / 128, 1, 1, 128, 1, 1, 0, stream, args, nullptr),
                   error);
    };
    const auto gather = [&]() {
      return check(cuMemsetD32Async(CUdeviceptr(w.head), 0xffffffff, buckets, stream), error) &&
             launch("water_insert") && launch("water_order", buckets) && launch("water_density");
    };
    if (world.upload_liquid || retaining) {
      if (!check(cuMemcpyHtoD(water_storage, state.positions.data(), bytes), error) ||
          !check(cuMemcpyHtoD(water_storage + bytes, state.velocities.data(), bytes), error))
      {
        return false;
      }
    }
    else {
      w.p = water_state.p;
      w.v = water_state.v;
      w.scratch = water_state.scratch;
    }
    if (w.diffusion > 0 || w.pull > 0) {
      if (!gather() || !launch("water_material")) {
        return false;
      }
      std::swap(w.v, w.scratch);
    }
    if (!launch("water_predict")) {
      return false;
    }
    for (int pass = 0; pass < tank.iterations; pass++) {
      if (!gather() || (w.solids_num && !launch("water_solid_density")) ||
          !launch("water_pressure") || !launch("water_project"))
      {
        return false;
      }
      std::swap(w.p, w.scratch);
      w.pass = pass;
      if ((w.solids_num && !launch("water_react", 1)) ||
          (w.walls_num && !launch("water_walls")) ||
          (w.faces_num && !launch("water_surfaces", 1)) || (w.use_floor && !launch("water_floor")))
      {
        return false;
      }
    }
    if (!launch("water_finish")) {
      return false;
    }
    if (solid_bytes) {
      if (!check(cuStreamSynchronize(stream), error) ||
          !check(cuMemcpyDtoH(shapes.data(), CUdeviceptr(w.solids), solid_bytes), error))
      {
        return false;
      }
      for (int j : solids.index_range()) {
        publish(solids[j]->state, shapes[j].body.state);
        if (shapes[j].wake) {
          solids[j]->sleeping = false;
        }
      }
    }
    if (vertex_bytes || retaining) {
      if (!check(cuStreamSynchronize(stream), error)) {
        return false;
      }
      if (vertex_bytes &&
          !check(cuMemcpyDtoH(vertices.data(), CUdeviceptr(w.vertices), vertex_bytes), error))
      {
        return false;
      }
      for (const int v : vertices.index_range()) {
        const auto &p = vertices[v].p;
        sim.positions[v] = double3(p.x, p.y, p.z);
        if (v < exposure.size()) {
          exposure[v] = vertices[v].exposure;
        }
      }
      if (retaining) {
        tank.recipients.resize(count);
        if (!check(cuMemcpyDtoH(tank.recipients.data(), CUdeviceptr(w.recipient), recipient_bytes), error)) {
          return false;
        }
      }
    }
    water_state = w;
    if (!world.download_liquid && !retaining) {
      return true;
    }
    return check(cuStreamSynchronize(stream), error) &&
           check(cuMemcpyDtoH(state.positions.data(), CUdeviceptr(w.p), bytes), error) &&
           check(cuMemcpyDtoH(state.velocities.data(), CUdeviceptr(w.v), bytes), error);
  }
