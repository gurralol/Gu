/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

  CUdeviceptr water_storage = 0;
  size_t water_bytes = 0;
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
    const size_t required = 3 * bytes;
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
    const double3 g = world.settings.gravity;
    w.gravity = {g.x, g.y, g.z};
    w.dt = dt;
    auto launch = [&](const char *name) {
      CUfunction &fn = water_functions[name];
      if (!fn && !check(cuModuleGetFunction(&fn, module, name), error)) {
        return false;
      }
      void *args[] = {&w};
      return check(cuLaunchKernel(fn, (count + 127) / 128, 1, 1, 128, 1, 1, 0, stream, args, nullptr),
                   error);
    };
    return check(cuMemcpyHtoD(water_storage, state.positions.data(), bytes), error) &&
           check(cuMemcpyHtoD(water_storage + bytes, state.velocities.data(), bytes), error) &&
           launch("water_predict") && launch("water_finish") &&
           check(cuStreamSynchronize(stream), error) &&
           check(cuMemcpyDtoH(state.positions.data(), water_storage, bytes), error) &&
           check(cuMemcpyDtoH(state.velocities.data(), water_storage + bytes, bytes), error);
  }
