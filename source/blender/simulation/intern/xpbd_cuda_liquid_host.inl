/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

  CUdeviceptr water_aux = 0;
  size_t water_aux_bytes = 0;
  CUdeviceptr water_storage = 0;
  size_t water_bytes = 0;
  WaterParams water_state{};
  std::unordered_map<std::string, CUfunction> water_functions;

  /* Reserve the entire particle budget before the first tick. Auto can still choose CPU
   * here without having to unwind any constraints, counters or recorded frames. */
  bool reserve_liquid(const int capacity, std::string &error) override
  {
    ContextScope current(context);
    if (!current.active) {
      return check(CUDA_ERROR_INVALID_CONTEXT, error);
    }
    const size_t required = capacity * (4 * sizeof(WaterVec) + sizeof(WaterConstraint) +
                                        sizeof(WaterCell) + 2 * sizeof(int)) +
                            std::bit_ceil(unsigned(capacity + 1)) * sizeof(int);
    if (required <= water_bytes) {
      return true;
    }
    if (const char *limit = std::getenv("BLENDPHYS_CUDA_LIQUID_LIMIT_MB")) {
      char *end = nullptr;
      const unsigned long long mb = std::strtoull(limit, &end, 10);
      if (end != limit && !*end && mb < (required + 1048575) / 1048576) {
        error = "Liquid particle buffers exceed BLENDPHYS_CUDA_LIQUID_LIMIT_MB";
        return false;
      }
    }
    CUdeviceptr allocation = 0;
    if (!check(cuMemAlloc(&allocation, required), error)) {
      return false;
    }
    if (water_storage) {
      cuMemFree(water_storage);
    }
    water_storage = allocation;
    water_bytes = required;
    return true;
  }

  bool liquid_step(World &world,
                   const liquid::Flow &from,
                   const liquid::Flow &to,
                   const double dt,
                   const contact::Frame &colliders,
                   Span<rigid::RigidBody *> solids,
                   Span<contact::MovingSurface> surfaces) override
  {
    auto &tank = *world.liquid;
    auto &state = tank.state;
    const int count = int(state.positions.size());
    const int capacity = tank.capacity ? tank.capacity : count;
    if (!capacity) {
      return true;
    }
    ContextScope current(context);
    std::string &error = world.device_error;
    if (!current.active) {
      return check(CUDA_ERROR_INVALID_CONTEXT, error);
    }
    static_assert(sizeof(WaterVec) == sizeof(double3));
    BLI_assert(water_bytes && capacity >= count);
    const size_t bytes = count * sizeof(WaterVec);
    const int buckets = int(std::bit_ceil(unsigned(count + 1)));
    const size_t stride = capacity * sizeof(WaterVec);
    WaterParams w{};
    w.count = count;
    w.p = reinterpret_cast<WaterVec *>(water_storage);
    w.v = w.p + capacity;
    w.previous = w.v + capacity;
    w.scratch = w.previous + capacity;
    w.constraints = reinterpret_cast<WaterConstraint *>(w.scratch + capacity);
    w.cells = reinterpret_cast<WaterCell *>(w.constraints + capacity);
    w.next = reinterpret_cast<int *>(w.cells + capacity);
    w.head = w.next + capacity;
    w.ids = w.head + buckets;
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
    if (!surfaces.is_empty() || !state.retained.empty()) {
      vertices.resize(sim.positions.size());
      for (int v : sim.positions.index_range()) {
        vertices[v] = {xyz(sim.previous[v]), xyz(sim.positions[v]), sim.inverse_masses[v], 0, 0, 0, 0, 0, 0, 0};
        if (v < int(state.retained.size())) {
          const auto &material = tank.receivers[tank.owners[v]];
          vertices[v].capacity = material.capacity;
          vertices[v].stored = state.retained[v].count;
          vertices[v].elapsed = state.retained[v].elapsed;
          vertices[v].evaporation = material.evaporation;
          vertices[v].dry = sim.unpinned_inverse_masses[v];
        }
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
    WaterCounts totals{state.remainder, count, state.next_id, state.stored, state.drained,
                       state.released, state.evaporated, int(state.limited)};
    const size_t counter_bytes = tank.capacity ? sizeof(totals) : 0;
    const size_t emitter_bytes = tank.emitter.size() * sizeof(WaterVec);
    const size_t geometry_bytes = wall_bytes + solid_bytes + plane_bytes + counter_bytes + emitter_bytes;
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
      if (tank.capacity) {
        w.totals = reinterpret_cast<WaterCounts *>(water_aux + wall_bytes + solid_bytes + plane_bytes);
        w.emitter = reinterpret_cast<WaterVec *>(w.totals + 1);
        w.capacity = tank.capacity;
        w.retention_num = int(state.retained.size());
        w.emitter_num = int(tank.emitter.size());
        w.drain = tank.drain;
        w.height = to.height;
        w.inherit = to.inherit;
        w.births = 0.5 * (from.rate + to.rate) * dt;
        for (int j = 0; j < 4; j++) {
          w.from[j] = xyz(from.transform[j].xyz());
          w.to[j] = xyz(to.transform[j].xyz());
        }
        if (!check(cuMemcpyHtoD(CUdeviceptr(w.totals), &totals, counter_bytes), error) ||
            (count && !check(cuMemcpyHtoD(CUdeviceptr(w.ids), state.ids.data(), count * sizeof(int)), error)) ||
            (emitter_bytes && !check(cuMemcpyHtoD(CUdeviceptr(w.emitter), tank.emitter.data(), emitter_bytes), error)))
        {
          return false;
        }
      }
      w.mass = tank.particle_mass();
      w.faces_num = int(faces.size());
      w.vertices = reinterpret_cast<WaterVertex *>(water_aux + geometry_bytes);
      w.faces = reinterpret_cast<WaterFace *>(water_aux + geometry_bytes + vertex_bytes);
      w.recipient = reinterpret_cast<int *>(water_aux + geometry_bytes + vertex_bytes + face_bytes);
      if ((vertex_bytes && !check(cuMemcpyHtoD(CUdeviceptr(w.vertices), vertices.data(), vertex_bytes), error)) ||
          (face_bytes && !check(cuMemcpyHtoD(CUdeviceptr(w.faces), faces.data(), face_bytes), error)) ||
          (recipient_bytes && !check(cuMemsetD32Async(CUdeviceptr(w.recipient), 0xffffffff, count, stream), error)))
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
      return water_launch(name, w, threads ? threads : count, error);
    };
    const auto gather = [&]() {
      return check(cuMemsetD32Async(CUdeviceptr(w.head), 0xffffffff, buckets, stream), error) &&
             launch("water_insert") && launch("water_order", buckets) && launch("water_density");
    };
    if (world.upload_liquid || tank.capacity) {
      if (count && (!check(cuMemcpyHtoD(water_storage, state.positions.data(), bytes), error) ||
                    !check(cuMemcpyHtoD(water_storage + stride, state.velocities.data(), bytes), error)))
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
    if (tank.capacity) {
      if (!launch("water_exchange", 1) || !check(cuStreamSynchronize(stream), error) ||
          !check(cuMemcpyDtoH(&totals, CUdeviceptr(w.totals), sizeof(totals)), error))
      {
        return false;
      }
      state.remainder = totals.remainder;
      state.next_id = totals.next_id;
      state.stored = totals.stored;
      state.drained = totals.drained;
      state.released = totals.released;
      state.evaporated = totals.evaporated;
      state.limited = totals.limited != 0;
      state.positions.resize(totals.count);
      state.velocities.resize(totals.count);
      state.ids.resize(totals.count);
      if (totals.count && !check(cuMemcpyDtoH(state.ids.data(), CUdeviceptr(w.ids),
                                             totals.count * sizeof(int)), error))
      {
        return false;
      }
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
        if (v < int(state.retained.size())) {
          state.retained[v] = {vertices[v].stored, vertices[v].elapsed};
          sim.inverse_masses[v] = vertices[v].inverse;
        }
        if (v < exposure.size()) {
          exposure[v] = vertices[v].exposure;
        }
      }
    }
    water_state = w;
    if (!world.download_liquid && !tank.capacity) {
      return true;
    }
    const size_t result_bytes = state.positions.size() * sizeof(WaterVec);
    return check(cuStreamSynchronize(stream), error) &&
           (!result_bytes ||
            (check(cuMemcpyDtoH(state.positions.data(), CUdeviceptr(w.p), result_bytes), error) &&
             check(cuMemcpyDtoH(state.velocities.data(), CUdeviceptr(w.v), result_bytes), error)));
  }

  bool water_launch(const char *name, WaterParams &w, const int threads, std::string &error)
  {
    if (!threads) {
      return true;
    }
    CUfunction &fn = water_functions[name];
    if (!fn && !check(cuModuleGetFunction(&fn, module, name), error)) {
      return false;
    }
    void *args[] = {&w};
    return check(cuLaunchKernel(fn, (threads + 127) / 128, 1, 1, 128, 1, 1, 0, stream, args, nullptr),
                 error);
  }

  bool liquid_output(Span<float3> particles,
                     const double spacing,
                     const int detail,
                     const double unit,
                     liquid::Output &output,
                     std::string &error) override
  {
    ContextScope current(context);
    if (!current.active) {
      return check(CUDA_ERROR_INVALID_CONTEXT, error);
    }
    const int count = int(particles.size() / 2);
    if (!count) {
      return true;
    }
    WaterParams w{};
    w.count = count;
    w.spacing = spacing;
    w.detail = detail;
    w.unit = unit;
    const bool secondary = detail == 5;
    Array<double3> input(2 * count);
    double3 lo(particles[0]), hi(lo);
    for (int i = 0; i < count; i++) {
      input[i] = double3(particles[2 * i]);
      input[i + count] = double3(particles[2 * i + 1]);
      lo = math::min(lo, input[i]);
      hi = math::max(hi, input[i]);
    }
    if (!secondary) {
      const double cell = spacing / detail;
      const double3 origin = math::floor(lo / cell) - std::ceil(1.6 * detail);
      const double3 size = math::floor(hi / cell) + std::ceil(1.6 * detail) + 2.0 - origin;
      if (!(size.x * size.y * size.z <= 4000000 &&
            math::reduce_max(math::abs(origin)) < 2e9))
      {
        error = "Large grid, using sparse CPU extraction";
        return false;
      }
      output.origin = int3(origin);
      output.size = int3(size);
      w.width = int(size.x);
      w.height_cells = int(size.y);
      w.nodes = int(size.x * size.y * size.z);
      w.origin = {origin.x, origin.y, origin.z};
    }
    const size_t sample_count = secondary ? count : w.nodes;
    const int buckets = int(std::bit_ceil(unsigned(count + 1)));
    const size_t bytes = input.size() * sizeof(double3);
    const size_t field_bytes = sample_count * sizeof(WaterSample);
    const size_t patch_bytes = w.nodes * sizeof(WaterPatch);
    const size_t required = bytes + field_bytes + patch_bytes +
                            count * sizeof(WaterCell) + (count + buckets) * sizeof(int);
    /* Replay may execute before a solver exists. Do not disturb live particle buffers. */
    struct Scratch {
      CUdeviceptr ptr = 0;
      ~Scratch()
      {
        if (ptr) {
          cuMemFree(ptr);
        }
      }
    } buffer;
    if (!check(cuMemAlloc(&buffer.ptr, required), error) ||
        !check(cuMemcpyHtoD(buffer.ptr, input.data(), bytes), error))
    {
      return false;
    }
    w.p = reinterpret_cast<WaterVec *>(buffer.ptr);
    w.v = w.p + count;
    w.samples = reinterpret_cast<WaterSample *>(buffer.ptr + bytes);
    w.cells = reinterpret_cast<WaterCell *>(buffer.ptr + bytes + field_bytes);
    w.next = reinterpret_cast<int *>(w.cells + count);
    w.head = w.next + count;
    w.patches = reinterpret_cast<WaterPatch *>(w.head + buckets);
    w.mask = buckets - 1;
    if (!check(cuMemsetD32Async(CUdeviceptr(w.head), 0xffffffff, buckets, stream), error) ||
        !water_launch("water_insert", w, count, error) ||
        !water_launch("water_order", w, buckets, error) ||
        !water_launch(secondary ? "water_whitewater" : "water_field", w, int(sample_count), error) ||
        (!secondary && !water_launch("water_march", w, w.nodes, error)) ||
        !check(cuStreamSynchronize(stream), error))
    {
      return false;
    }
    static_assert(sizeof(WaterSample) == sizeof(liquid::GridSample));
    static_assert(sizeof(WaterPatch) == sizeof(liquid::Patch));
    output.samples.resize(sample_count);
    output.patches.resize(w.nodes);
    if (!check(cuMemcpyDtoH(output.samples.data(), CUdeviceptr(w.samples), field_bytes), error) ||
        (patch_bytes &&
         !check(cuMemcpyDtoH(output.patches.data(), CUdeviceptr(w.patches), patch_bytes), error)))
    {
      return false;
    }
    if (secondary) {
      for (int i = 0; i < count; i++) {
        const auto &s = output.samples[i];
        if (s.weight > 0) {
          const double factor = s.weight == 1 ? 0.13 : s.weight == 2 ? 0.22 : 0.10;
          output.points.push_back({i, liquid::WhitewaterType(int(s.weight)),
                                   float3(s.velocity), float(factor * spacing)});
        }
      }
    }
    return true;
  }
