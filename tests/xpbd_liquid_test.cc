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
#include "SIM_xpbd_world.hh"
#include "RBI_api.h"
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

static void whitewater_checks()
{
  using liquid::WhitewaterType;
  std::vector<float3> particles;
  for (int z = -1; z <= 1; z++) {
    for (int y = -1; y <= 1; y++) {
      for (int x = -1; x <= 1; x++) {
        particles.emplace_back(x, y, z);
        particles.emplace_back(0);
      }
    }
  }
  check(liquid::whitewater(particles, 1, 1).empty(), "still water");
  particles[2 * 13 + 1].z = 20;
  particles.emplace_back(100000, 0, 0);
  particles.emplace_back(0, 0, 5);
  const auto points = liquid::whitewater(particles, 1, 1);
  check(points.size() == 28, "one secondary point per parent");
  check(points[13].type == WhitewaterType::Bubble && points[0].type == WhitewaterType::Foam &&
            points[27].type == WhitewaterType::Spray,
        "agitated interior, surface and isolated drop");
  particles.clear();
  for (int i = 0; i < 8192; i++) {
    particles.emplace_back(10 * i, 0, 0);
    particles.emplace_back(0, 0, 5);
  }
  check(liquid::whitewater(particles, 1, 1).size() == 8192, "sparse whitewater");
}

static void absorption_checks()
{
  liquid::Tank tank;
  tank.spacing = 0.1;
  tank.capacity = 3;
  tank.receivers.push_back({1, 2, 0.5});
  tank.owners = {0, 0};
  auto &s = tank.state;
  s.retained.resize(2);
  s.positions.resize(3, double3(0));
  s.velocities.resize(3, double3(2, 0, 0));
  s.ids = {0, 1, 2};
  s.next_id = 3;
  tank.recipients = {0, 0, 1};
  double3 points[2] = {double3(0), double3(0)};
  const double3 previous[2] = {double3(0), double3(0)};
  double inverse[2] = {0.5, 0};
  const double dry[2] = {0.5, 0.5};
  float exposure[] = {1, 1};
  const auto step = [&]() {
    tank.exchange({points, 2}, {previous, 2}, {inverse, 2}, {dry, 2}, {exposure, 2}, 0.25);
    check(int(s.ids.size()) + s.stored + s.evaporated + s.drained == 3, "mass balance");
  };
  step();
  check(s.stored == 3 && std::abs(inverse[0] - 0.25) < 1e-12, "wet mass");
  check(std::abs(4 * points[0].x / 0.25 - 4) < 1e-12, "absorbed momentum");
  check(inverse[1] == 0 && points[1].x == 0, "wet pin");
  exposure[0] = exposure[1] = 0;
  step();
  check(s.released == 1 && s.ids[0] == 3 && std::abs(s.velocities[0].x - 1) < 1e-12,
        "release at surface speed");
  tank.recipients = {-1};
  step();
  step();
  check(s.evaporated == 2 && s.stored == 0 && inverse[0] == dry[0] && inverse[1] == 0,
        "restored dry mass and pin");
}

static void flow_checks()
{
  liquid::Tank tank;
  tank.capacity = 2;
  tank.emitter.emplace_back(0);
  tank.drain = true;
  liquid::Flow from, to;
  from.rate = to.rate = 1.5;
  from.inherit = to.inherit = 0.5;
  to.transform[3].x = 2;
  tank.update_flow(from, to, 1);
  auto &s = tank.state;
  check(s.ids == std::vector<int>{0} && s.remainder == 0.5 && s.velocities[0].x == 1,
        "moving emitter");
  const auto saved = s;
  tank.update_flow(from, to, 1);
  check(s.ids == std::vector<int>({0, 1}) && s.limited, "particle cap");
  s = saved;
  to.height = 1;
  tank.update_flow(from, to, 1);
  check(s.ids.empty() && s.drained == 3 && s.next_id == s.drained && !s.limited,
        "restore remainder and drain");
  to.height = -1;
  tank.update_flow(from, to, 1);
  check(s.ids == std::vector<int>{3} && s.next_id == int(s.ids.size()) + s.drained,
        "persistent IDs and mass balance");
}

static void material_checks()
{
  for (const double spacing : {0.01, 0.02}) {
    for (const int fps : {24, 48}) {
      const double dt = 1.0 / (5 * fps);
      const auto make_drop = [&]() {
        liquid::Tank tank;
        tank.lower = double3(0);
        tank.bounded = false;
        tank.spacing = spacing;
        for (int z = -1; z <= 1; z++) {
          for (int y = -1; y <= 1; y++) {
            for (int x = -1; x <= 1; x++) {
              tank.state.positions.push_back(1.05 * spacing * double3(x, y, z));
              tank.state.velocities.emplace_back(0);
            }
          }
        }
        return tank;
      };
      /* Two counter-flowing layers with equal mass must slow without drifting. */
      const auto shear = [&](double viscosity, double density) {
        auto tank = make_drop();
        tank.density = density;
        tank.viscosity = viscosity;
        for (int i = 0; i < 27; i++) {
          tank.state.velocities[i].x = (i / 9 - 1) * 0.001;
        }
        for (int i = 0; i < fps; i++) {
          tank.step(double3(0), dt);
        }
        double3 total(0);
        double speed = 0;
        for (const double3 &v : tank.state.velocities) {
          total += v;
          speed += math::length_squared(v);
        }
        check(math::length(total) < 1e-9, "diffusion conserves momentum");
        return speed;
      };
      const double water = shear(0.001, 1000);
      const double oil = shear(0.08, 910);
      const double syrup = shear(6, 1350);
      check(syrup < oil && oil < water && water <= 1.80001e-5, "viscous flow ordering");
      auto drop = make_drop();
      drop.surface_tension = 0.072;
      drop.viscosity = 6;
      double before = 0;
      for (const double3 &p : drop.state.positions) {
        before += math::length_squared(p);
      }
      for (int i = 0; i < 10 * fps; i++) {
        drop.step(double3(0), dt);
      }
      double after = 0;
      double3 center(0);
      double peak = 0;
      for (int i = 0; i < 27; i++) {
        center += drop.state.positions[i];
        after += math::length_squared(drop.state.positions[i]);
        peak = std::max(peak, math::length(drop.state.velocities[i]));
      }
      printf("drop d=%.3f fps=%d radius ratio=%.6f peak=%.6g\n",
             spacing, fps, std::sqrt(after / before), peak);
      check(math::length(center) < 1e-8 && after < before && after > 0.65 * before &&
                peak < 0.005,
            "resting drop contracts without collapsing or drifting");
    }
  }
}

static void strand_drag()
{
  const int3 edge[] = {{0, 1, 1}};
  const double3 rest[] = {{0, 0, 0}, {1, 0, 0}};
  const double weights[] = {1, 1};
  const double radii[] = {0.01, 0.002};
  double transfer[2];
  for (int i = 0; i < 2; i++) {
    double3 points[] = {rest[0], rest[1]};
    contact::MovingSurface cord{{edge, 1}, {rest, 2}, {points, 2}, {points, 2}, {weights, 2}, 1, {radii, 2}};
    const double3 start(i, 0.05, 0);
    double3 p = start + double3(0, 0, 0.01);
    cord.project(start, 0.025, p, true);
    transfer[i] = points[i].z;
    check(std::abs(p.z + transfer[i] - 0.01) < 1e-12, "equal strand reaction");
    double3 dry(i, 0.2, 0);
    cord.project(start, 0.025, dry, true);
    check(dry == double3(i, 0.2, 0), "dry segment");
  }
  check(transfer[0] > transfer[1] && transfer[1] > 0, "strand taper reduces drag");
}

static void deformable_impact()
{
  const int3 face[] = {{0, 1, 2}};
  const double3 initial[] = {{-1, -1, 0}, {1, -1, 0}, {0, 1, 0}};
  for (const double side : {-1.0, 1.0}) {
    for (const bool pinned : {false, true}) {
      double3 points[] = {initial[0], initial[1], initial[2]};
      const double weights[] = {pinned ? 0.0 : 1.0, 0.5, 0.25};
      const double mass = 0.7;
      contact::MovingSurface sheet{{face, 1}, {initial, 3}, {points, 3}, {points, 3}, {weights, 3}, mass};
      const double3 start(0, 0, side);
      double3 p = -start;
      sheet.project(start, 0.025, p);
      double3 balance = mass * (p + start);
      for (int k = 0; k < 3; k++) {
        if (weights[k]) {
          balance += (points[k] - initial[k]) / weights[k];
        }
      }
      check(pinned ? points[0] == initial[0] : math::length(balance) < 1e-12,
            "triangle pin and equal reaction");
      const double3 center = 0.25 * (points[0] + points[1]) + 0.5 * points[2];
      check(std::abs(side * (p.z - center.z) - 0.025) < 1e-12, "two-sided swept contact");
    }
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
  check(t.state.positions.size() == t.initial.positions.size(), "constant particle count");
  for (size_t i = 0; i < t.state.positions.size(); i++) {
    const double3 p = t.state.positions[i];
    check(std::isfinite(math::length_squared(t.state.velocities[i])), "finite velocity");
    for (int axis = 0; axis < 3; axis++) {
      check(p[axis] >= t.lower[axis] && p[axis] <= t.upper[axis], "finite and contained");
    }
  }
}

/* One measurement per 24 fps output frame. Exclude fixture validation and
 * the independent volume estimator from the solver timings. */
struct Timings {
  std::vector<double> frames;
  double elapsed = 0;

  void record(Clock::time_point start, int step, int hz)
  {
    elapsed += std::chrono::duration<double, std::milli>(Clock::now() - start).count();
    if (step % (hz / 24) == 0) {
      frames.push_back(elapsed);
      elapsed = 0;
    }
  }

  void report()
  {
    std::sort(frames.begin(), frames.end());
    printf("median_ms=%.3f p95_ms=%.3f ", frames[frames.size() / 2],
           frames[frames.size() * 95 / 100]);
  }
};

static void closed_tanks()
{
  auto drop = tank(8);
  drop.state = {.positions = {double3(0.3)}, .velocities = {double3(0)}};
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
        Timings timings;
        const int seconds = hz == 120 ? 10 : 2;
        for (int i = 1; i <= seconds * hz; i++) {
          if (test == 2) {
            t.lower.x = wall_x(double(i) / hz);
          }
          const auto before = Clock::now();
          t.step(gravity, 1.0 / hz);
          timings.record(before, i, hz);
          contained(t);
          if (i % (hz / 10) == 0) {
            peak = std::max(peak, t.compression(0.3));
          }
        }
        timings.report();
        const double drift = occupied(t.state.positions, n) / start - 1;
        printf("n=%d hz=%d %s peak=%.4f drift=%.4f\n", n, hz,
               test == 0 ? "rest" : test == 1 ? "dam" : "wall", peak, drift);
        if (test == 1) {
          check(std::any_of(t.state.positions.begin(), t.state.positions.end(),
                            [](const double3 &p) { return p.x > 0.5; }), "dam released");
        }
        check(std::abs(drift) < 0.05, "settled tank volume");
        check(peak < 0.1, "interior compression");
      }
    }
  }
}

static void coupled_step(liquid::Tank &t, rigid::Body &b, double dt, const double3 &g)
{
  rigid::integrate(b, g, dt);
  t.step(g, dt, &b);
  rigid::update_velocities(b, dt, 1);
}

static void impact()
{
  auto t = tank(8);
  auto b = cube(500);
  const double3 point(0.38, 0.3, 0.3 - 0.25 * t.spacing);
  const double3 v(0, 0, 1);
  t.state = {.positions = {point}, .velocities = {v}};
  const double mass = t.density * std::pow(t.spacing, 3);
  const double3 arm = point - b.position;
  coupled_step(t, b, 1.0 / 120, double3(0));
  const double3 received = mass * (v - t.state.velocities.front());
  check(b.velocity.z > 0 && b.angular_velocity.y < 0, "off-centre reaction");
  check(math::length(received - b.velocity / b.inverse_mass) < 1e-10, "linear momentum");
  const double3 spin = b.angular_velocity / b.inverse_inertia;
  check(math::length(math::cross(arm, received) - spin) < 1e-8, "angular momentum");

  auto fixed = rigid::Body{};
  fixed.position = double3(0.3, 0.3, 0.45);
  t.state = {.positions = {point}, .velocities = {v}};
  coupled_step(t, fixed, 1.0 / 120, double3(0));
  check(fixed.position.z == 0.45 && t.state.velocities.front().z < b.velocity.z,
        "prescribed boundary takes no reaction");

  /* Compress a symmetric patch against the box, clear of the tank walls.
   * Check the pressure reaction separately from a single hard impact. */
  b = cube(500);
  t.state = {};
  for (int x = -1; x <= 1; x++) {
    for (int y = -1; y <= 1; y++) {
      for (int z = 0; z < 2; z++) {
        t.state.positions.push_back(double3(0.3) + double3(x, y, -z - 0.6) * (0.8 * t.spacing));
        t.state.velocities.push_back(double3(0));
      }
    }
  }
  t.iterations = 1;
  coupled_step(t, b, 1.0 / 120, double3(0));
  double3 total = b.velocity / b.inverse_mass;
  for (const auto &velocity : t.state.velocities) {
    total += mass * velocity;
  }
  check(b.velocity.z > 0 && math::length(total) < 1e-10, "pressure reaction");
}

/* Estimate the undisturbed level from the top of each outer column. Sample
 * the rotated solid on a separate lattice to measure its submerged fraction. */
static double submerged(const liquid::Tank &t, const rigid::Body &b, int n)
{
  double level = 0;
  int columns = 0;
  for (int x = 0; x < n; x++) {
    for (int y = 0; y < n; y++) {
      if (x != 0 && y != 0 && x != n - 1 && y != n - 1) {
        continue;
      }
      double top = 0;
      for (const double3 &p : t.state.positions) {
        const double2 offset = p.xy() / t.spacing - double2(x + 0.5, y + 0.5);
        if (math::length_squared(offset) < 0.75) {
          top = std::max(top, p.z);
        }
      }
      check(top > 0, "wet perimeter");
      level += top + 0.5 * t.spacing;
      columns++;
    }
  }
  level /= columns;
  constexpr int samples = 32;
  int wet = 0;
  for (int x = 0; x < samples; x++) {
    for (int y = 0; y < samples; y++) {
      for (int z = 0; z < samples; z++) {
        const double3 local = ((double3(x, y, z) + 0.5) / samples - 0.5) * cube_width;
        wet += b.to_world(local).z < level;
      }
    }
  }
  return double(wet) / (samples * samples * samples);
}

static void displacement()
{
  constexpr double dt = 1.0 / 120;
  for (int n : {8, 12}) {
    for (double density : {500.0, 1500.0}) {
      auto t = tank(n);
      auto b = cube(density);
      Timings timings;
      for (int i = 1; i <= 1200; i++) {
        const auto before = Clock::now();
        coupled_step(t, b, dt, gravity);
        timings.record(before, i, 120);
        contained(t);
      }
      timings.report();
      const double fraction = submerged(t, b, n);
      printf("n=%d density=%.0f z=%.5f fraction=%.4f\n", n, density, b.position.z, fraction);
      if (density < 1000) {
        check(fraction >= 0.4 && fraction <= 0.6 && std::abs(b.velocity.z) < 0.03,
              "half-density cube settles");
      }
      else {
        check(fraction > 0.9 && b.position.z < 0.25, "dense cube sinks");
      }
    }
  }
}

static void replay()
{
  World w;
  w.settings = {1.0 / 120, gravity, 0, Device::CPU};
  w.steps_per_frame = 5;
  w.history[0] = {};
  w.liquid = std::make_unique<liquid::Tank>(tank(8));
  w.liquid->box_member = 0;
  w.rigid = std::make_unique<RigidContents>();
  RigidMember member;
  const float loc[] = {0.3f, 0.3f, 0.45f};
  const float rot[] = {1, 0, 0, 0};
  member.shape = RB_shape_new_box(0.15f, 0.15f, 0.15f);
  member.body = RB_body_new(member.shape, loc, rot);
  w.rigid->members.append(member);
  auto &body = w.rigid->body(0);
  w.rigid->members[0].rest_position = body.state.position;
  body.set_mass(13.5);
  w.rigid->world.add_body(body);
  /* Compare the exact same dry world with no liquid and an empty tank.
   * Interleave runs to reduce clock and temperature bias. */
  auto water = std::move(w.liquid);
  auto empty = std::make_unique<liquid::Tank>();
  const auto dry = w.snapshot();
  std::vector<double> times[2];
  double3 reference(0);
  for (int run = 0; run < 42; run++) {
    w.restore(dry);
    const int mode = run % 2;
    if (mode) {
      w.liquid = std::move(empty);
    }
    const auto start = Clock::now();
    advance(w, 24, w.history[0]);
    const double us = std::chrono::duration<double, std::micro>(Clock::now() - start).count();
    if (run >= 2) {
      times[mode].push_back(us);
    }
    if (mode) {
      empty = std::move(w.liquid);
      check(body.state.position == reference, "empty tank preserves dry motion");
    }
    reference = body.state.position;
  }
  for (auto &samples : times) {
    std::sort(samples.begin(), samples.end());
  }
  printf("dry world 120 ticks us=%.2f empty_us=%.2f\n", times[0][10], times[1][10]);
  w.restore(dry);
  w.liquid = std::move(water);
  const auto saved = w.snapshot();
  advance(w, 1, w.history[0]);
  const auto a = w.liquid->state;
  const auto b = body.state;
  check(a.positions != saved.liquid->positions && b.position.z < 0.45, "shared substep");
  check(b.velocity.z > 5 * gravity.z / 120 + 0.01, "water pushes the world member");
  w.restore(saved);
  advance(w, 1, w.history[0]);
  check(a.positions == w.liquid->state.positions && a.velocities == w.liquid->state.velocities &&
        b.position == body.state.position && b.velocity == body.state.velocity &&
        b.angular_velocity == body.state.angular_velocity &&
        b.rotation.w == body.state.rotation.w && b.rotation.x == body.state.rotation.x &&
        b.rotation.y == body.state.rotation.y && b.rotation.z == body.state.rotation.z,
        "coupled retry");
  w.reset();
  check(w.liquid->state.positions == w.liquid->initial.positions &&
        w.liquid->state.velocities == w.liquid->initial.velocities &&
        body.state.position == w.rigid->members[0].rest_position, "coupled reset");
}

static void baseline()
{
  for (int n : {8, 12}) {
    const auto tank = fill(n, false);
    check(tank.size() == fill(n, true).size(), "equal tank and dam mass");
    check(occupied(tank, n) > occupied(fill(n / 2, false), n), "occupied volume responds to gaps");
  }
  check(std::abs(wall_x(0.5) - 0.06) < 1e-12 && std::abs(wall_x(1)) < 1e-12,
        "wall excursion");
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
  blender::xpbd::test::absorption_checks();
  blender::xpbd::test::whitewater_checks();
  blender::xpbd::test::flow_checks();
  blender::xpbd::test::material_checks();
  blender::xpbd::test::strand_drag();
  blender::xpbd::test::deformable_impact();
  blender::xpbd::test::baseline();
  blender::xpbd::test::impact();
  blender::xpbd::test::replay();
  blender::xpbd::test::displacement();
  blender::xpbd::test::closed_tanks();
}
