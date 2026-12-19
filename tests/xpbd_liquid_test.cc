/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>

#include "BLI_math_vector.hh"
#include "SIM_xpbd_rigid.hh"
#include "SIM_xpbd_liquid.hh"

namespace blender::xpbd::test {

using Clock = std::chrono::steady_clock;
constexpr double side = 0.6;
constexpr double cube_width = 0.3;
const double3 gravity(0, 0, -9.81);

static void check(bool passed, const char *message)
{
  if (!passed) {
    fprintf(stderr, "FAIL: %s\n", message);
    std::exit(1);
  }
}

static rigid::Body cube(double density)
{
  rigid::Body b;
  b.position = double3(0.3, 0.3, 0.45);
  b.inverse_mass = 1.0 / (density * cube_width * cube_width * cube_width);
  b.inverse_inertia = double3(6 * b.inverse_mass / (cube_width * cube_width));
  return b;
}

static std::vector<double3> fill(int n, bool dam)
{
  const double d = side / n;
  std::vector<double3> points;
  for (int z = 0; z < (dam ? n : n / 2); z++) {
    for (int y = 0; y < n; y++) {
      for (int x = 0; x < (dam ? n / 2 : n); x++) {
        points.push_back((double3(x, y, z) + 0.5) * d);
      }
    }
  }
  return points;
}

static double wall_x(double t)
{
  return 0.03 * (1 - std::cos(2 * M_PI * std::min(t, 1.0)));
}

/* Sample the union of circumspheres of the initial cells on a fixed quarter-spacing
 * grid. Compare with the identical initial sampling to cancel surface dilation bias. */
static double occupied(const std::vector<double3> &points, int n)
{
  const int width = 4 * n + 12;
  const double h = side / (4 * n);
  std::vector<bool> grid(width * width * width);
  for (const double3 &p : points) {
    const double3 center = p / h + 6.0;
    const int3 base(center);
    for (int z = base.z - 4; z <= base.z + 4; z++) {
      for (int y = base.y - 4; y <= base.y + 4; y++) {
        for (int x = base.x - 4; x <= base.x + 4; x++) {
          if (math::distance_squared(double3(x, y, z) + 0.5, center) <= 12.0) {
            grid[(z * width + y) * width + x] = true;
          }
        }
      }
    }
  }
  return std::count(grid.begin(), grid.end(), true) * h * h * h;
}

static liquid::Tank tank(int n, bool dam = false)
{
  liquid::Tank t;
  t.lower = double3(0);
  t.upper = double3(side);
  t.spacing = side / n;
  t.initial.positions = fill(n, dam);
  t.initial.velocities.resize(t.initial.positions.size(), double3(0));
  t.state = t.initial;
  return t;
}

static void contained(const liquid::Tank &t)
{
  for (const auto &p : t.state.positions) {
    for (int axis = 0; axis < 3; axis++) {
      check(p[axis] >= t.lower[axis] && p[axis] <= t.upper[axis], "finite and contained");
    }
  }
}

static void closed_tanks()
{
  auto drop = tank(8);
  drop.state = {{double3(0.3)}, {double3(0)}};
  drop.step(gravity, 0.01);
  check(std::abs(drop.state.velocities[0].z + 0.0981) < 1e-12, "isolated drop");
  drop.state = {};
  drop.step(gravity, 0.01);

  for (int n : {8, 12}) {
    for (int hz : {120, 240}) {
      for (int test = 0; test < 3; test++) {
        auto t = tank(n, test == 1);
        const double start = occupied(t.state.positions, n);
        double peak = 0;
        for (int i = 1; i <= 2 * hz; i++) {
          if (test == 2) {
            t.lower.x = wall_x(double(i) / hz);
          }
          t.step(gravity, 1.0 / hz);
          contained(t);
          if (i % (hz / 10) == 0) {
            peak = std::max(peak, t.compression(0.3));
          }
        }
        const double drift = occupied(t.state.positions, n) / start - 1;
        printf("n=%d hz=%d %s peak=%.4f drift=%.4f\n", n, hz,
               test == 0 ? "rest" : test == 1 ? "dam" : "wall", peak, drift);
        if (test == 1) {
          check(std::any_of(t.state.positions.begin(), t.state.positions.end(),
                            [](const double3 &p) { return p.x > 0.5; }), "dam released");
        }
        if (test == 0) {
          check(std::abs(drift) < 0.05, "resting tank volume");
        }
      }
    }
  }
}

static void baseline()
{
  for (int n : {8, 12}) {
    const auto tank = fill(n, false);
    check(tank.size() == fill(n, true).size(), "equal tank and dam mass");
    check(occupied(tank, n) > occupied(fill(n / 2, false), n), "occupied volume responds to gaps");
  }
  check(wall_x(0.5) == 0.06 && wall_x(1) == 0, "wall excursion");
  constexpr double dt = 1.0 / 120;
  const auto start = Clock::now();
  double sum = 0;
  for (int run = 0; run < 10000; run++) {
    auto b = cube(500);
    for (int i = 1; i <= 120; i++) {
      rigid::integrate(b, gravity, dt);
      rigid::update_velocities(b, dt, 1);
      const double expected = 0.45 + gravity.z * dt * dt * i * (i + 1) / 2;
      check(std::abs(b.position.z - expected) < 1e-10, "dry trajectory");
    }
    sum += b.position.z;
  }
  printf("dry z=%.8f %.2f ns/step\n", sum / 10000,
         std::chrono::duration<double, std::nano>(Clock::now() - start).count() / 1200000);
}

}  // namespace blender::xpbd::test

int main()
{
  blender::xpbd::test::baseline();
  blender::xpbd::test::closed_tanks();
}
