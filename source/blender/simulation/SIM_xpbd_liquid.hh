/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <vector>

#include "BLI_math_vector_types.hh"

namespace blender::xpbd::liquid {

/** Separate indices keep liquid particles out of the deformable constraint topology. */
struct State {
  std::vector<double3> positions, velocities;
};

/** CPU reference for a closed rectangular tank, in meters and seconds. */
struct Tank {
  double3 lower, upper;
  double spacing;
  int iterations = 5;
  State initial, state;

  void step(const double3 &gravity, double dt);
  /** Largest excess kernel density away from walls and the free surface. */
  double compression(double surface_height) const;
};

}  // namespace blender::xpbd::liquid
