/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_array.hh"
#include "SIM_xpbd_liquid.hh"

namespace blender {
struct LiquidModifierData;
struct Mesh;
struct ModifierEvalContext;
struct Object;

namespace physics_world {

struct LiquidSource {
  unsigned int object;
  double spacing, density, viscosity, surface_tension;
  int iterations;
  double4x4 local = double4x4::identity();
  Array<double3> vertices;
  Array<int3> triangles;
  std::vector<double3> fill;
};

const char *sample_liquid(LiquidSource &source, const Mesh &mesh);
Mesh *liquid_mesh(const ModifierEvalContext &ctx, const Mesh &mesh, LiquidModifierData &data);
Mesh *liquid_surface(const ModifierEvalContext &ctx,
                     const Mesh &mesh,
                     LiquidModifierData &data,
                     Span<float3> particles,
                     const xpbd::liquid::Output *output);

}  // namespace physics_world
}  // namespace blender
