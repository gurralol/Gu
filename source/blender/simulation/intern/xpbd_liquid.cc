/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include "SIM_xpbd_liquid.hh"

#include "BLI_math_vector.hh"

namespace blender::xpbd::liquid {

/* Poly6 in units of particle spacing. At rest the support contains the centre,
 * six axial and twelve diagonal neighbours of a simple cubic lattice. */
constexpr double radius = 1.5;
constexpr double h2 = radius * radius;
constexpr double cube(double x)
{
  return x * x * x;
}
constexpr double rest = cube(h2) + 6 * cube(h2 - 1) + 12 * cube(h2 - 2);

struct Constraint {
  double density = cube(h2);
  double3 gradient = double3(0);
  double weights = 0;
  double lambda = 0;
};

struct Pair {
  int a, b;
  double3 gradient;
};

/* Projected Jacobi. Build pairs in particle order, visiting each cell in fixed
 * order. Each pair contributes opposite corrections even at a free surface. */
struct Projection {
  int3 size;
  std::vector<int> head, next;
  std::vector<Constraint> constraints;
  std::vector<Pair> pairs;

  explicit Projection(const Tank &tank)
  {
    size = int3((tank.upper - tank.lower) / (radius * tank.spacing)) + 3;
    head.resize(size.x * size.y * size.z);
    next.resize(tank.state.positions.size());
    constraints.resize(next.size());
  }

  void gather(const Tank &tank)
  {
    const auto &p = tank.state.positions;
    const double d = tank.spacing;
    std::fill(head.begin(), head.end(), -1);
    std::fill(constraints.begin(), constraints.end(), Constraint{});
    pairs.clear();
    for (int i = 0; i < int(p.size()); i++) {
      Constraint &a = constraints[i];
      const int3 c = int3((p[i] - tank.lower) / (radius * d)) + 1;
      const int cell = (c.z * size.y + c.y) * size.x + c.x;
      for (int z = -1; z <= 1; z++) {
        for (int y = -1; y <= 1; y++) {
          const int row = cell + (z * size.y + y) * size.x;
          for (int x = -1; x <= 1; x++) {
            for (int j = head[row + x]; j >= 0; j = next[j]) {
              const double3 r = (p[i] - p[j]) / d;
              const double q = h2 - math::length_squared(r);
              if (q <= 0) {
                continue;
              }
              Constraint &b = constraints[j];
              const double3 g = -6 * q * q * r;
              a.density += cube(q);
              b.density += cube(q);
              a.gradient += g;
              b.gradient -= g;
              a.weights += math::length_squared(g);
              b.weights += math::length_squared(g);
              pairs.push_back({i, j, g});
            }
          }
        }
      }
      next[i] = head[cell];
      head[cell] = i;
      /* Virtual solid layer half a spacing behind each plane. Include its
       * four lateral neighbours in the integrated wall kernel. */
      for (int axis = 0; axis < 3; axis++) {
        for (int sign : {-1, 1}) {
          const double wall = sign > 0 ? tank.lower[axis] : tank.upper[axis];
          const double r = sign * (p[i][axis] - wall) / d + 0.5;
          const double q = h2 - r * r;
          if (q > 0) {
            const double lateral = std::max(0.0, q - 1);
            a.density += cube(q) + 4 * cube(lateral);
            a.gradient[axis] -= sign * 6 * r * (q * q + 4 * lateral * lateral);
          }
        }
      }
    }
  }
};

void Tank::step(const double3 &gravity, const double dt)
{
  auto &p = state.positions;
  if (p.empty()) {
    return;
  }
  const auto previous = p;
  const auto bound = [&](double3 point) {
    return math::clamp(point, lower + 0.5 * spacing, upper - 0.5 * spacing);
  };
  Projection solver(*this);
  for (int i = 0; i < int(p.size()); i++) {
    p[i] = bound(p[i] + dt * (state.velocities[i] + gravity * dt));
  }
  for (int pass = 0; pass < iterations; pass++) {
    solver.gather(*this);
    for (Constraint &c : solver.constraints) {
      /* Unilateral pressure avoids pulling isolated drops into the bulk. */
      c.lambda = -0.5 * spacing * std::max(0.0, c.density - rest) /
                 (math::length_squared(c.gradient) + c.weights + 1e-6);
    }
    for (int i = 0; i < int(p.size()); i++) {
      const Constraint &c = solver.constraints[i];
      p[i] += c.lambda * c.gradient;
    }
    for (const Pair &pair : solver.pairs) {
      p[pair.a] += solver.constraints[pair.b].lambda * pair.gradient;
      p[pair.b] -= solver.constraints[pair.a].lambda * pair.gradient;
    }
    for (double3 &point : p) {
      point = bound(point);
    }
  }
  for (int i = 0; i < int(p.size()); i++) {
    state.velocities[i] = (p[i] - previous[i]) / dt;
  }
}

double Tank::compression(double surface_height) const
{
  Projection solver(*this);
  solver.gather(*this);
  double peak = 0;
  for (int i = 0; i < int(state.positions.size()); i++) {
    const double3 p = state.positions[i];
    if (math::reduce_min(math::min(p - lower, upper - p)) >= spacing &&
        p.z <= surface_height - spacing)
    {
      peak = std::max(peak, solver.constraints[i].density / rest - 1);
    }
  }
  return peak;
}

}  // namespace blender::xpbd::liquid
