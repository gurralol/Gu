/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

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
    if (world.upload_liquid) {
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
      if (!gather() || !launch("water_pressure") || !launch("water_project")) {
        return false;
      }
      std::swap(w.p, w.scratch);
      if (w.use_floor && !launch("water_floor")) {
        return false;
      }
    }
    if (!launch("water_finish")) {
      return false;
    }
    water_state = w;
    if (!world.download_liquid) {
      return true;
    }
    return check(cuStreamSynchronize(stream), error) &&
           check(cuMemcpyDtoH(state.positions.data(), CUdeviceptr(w.p), bytes), error) &&
           check(cuMemcpyDtoH(state.velocities.data(), CUdeviceptr(w.v), bytes), error);
  }
