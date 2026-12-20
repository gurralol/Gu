/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include <atomic>
#include <bit>
#include <cstdio>
#include <cstdlib>

#include "SIM_xpbd_liquid.hh"
#include "SIM_xpbd_rigid_world.hh"

#include "BLI_math_matrix.hh"
#include "BLI_math_vector.hh"

namespace blender::xpbd::liquid {

const bool Profile::enabled_ = std::getenv("BLENDPHYS_LIQUID_PROFILE") != nullptr;

void Profile::record()
{
  struct Totals {
    std::atomic<int64_t> ns[Count]{};
    ~Totals()
    {
      constexpr const char *names[] = {
          "search", "density", "boundary", "mesh", "transfer", "read", "write"};
      for (int i = 0; i < Count; i++) {
        std::fprintf(stderr, "liquid_profile %s %.6f ms\n", names[i], ns[i].load() * 1e-6);
      }
    }
  };
  static Totals totals;
  const auto now = Clock::now();
  totals.ns[stage_].fetch_add(std::chrono::duration_cast<std::chrono::nanoseconds>(now - start_).count(),
                             std::memory_order_relaxed);
  start_ = now;
}

/* Compact C2 Wendland kernel, measured in units of particle spacing. */
constexpr double radius = 2.0;
constexpr double h2 = radius * radius;
constexpr double cube(double x)
{
  return x * x * x;
}

static double kernel(double r)
{
  const double a = std::max(0.0, 1 - r / radius);
  return cube(a) * a * (1 + 4 * r / radius);
}

static double slope(double r)
{
  return -20 / h2 * cube(std::max(0.0, 1 - r / radius));
}

static const double rest = 1 + 6 * kernel(1) + 12 * kernel(std::sqrt(2.0)) +
                           8 * kernel(std::sqrt(3.0));

double rest_density()
{
  return rest;
}

static double wall_kernel(double r, double &density)
{
  const double edge = std::sqrt(r * r + 1);
  const double corner = std::sqrt(r * r + 2);
  density += kernel(r) + 4 * (kernel(edge) + kernel(corner));
  return r * (slope(r) + 4 * (slope(edge) + slope(corner)));
}

struct Constraint {
  double density = 1;
  double3 gradient = double3(0);
  double weights = 0;
  double lambda = 0;
};

/* A particle samples the closest point of the oriented solid. Pressure and
 * the non-penetration constraint share its normal and moment arm. */
struct Contact {
  int index;
  double3 normal, arm;
  double gradient, distance, weight;
  int body = 0;
};

static Contact sample(const rigid::Body &box,
                      const double3 &extent,
                      const double3 &point,
                      const double mass,
                      const int index)
{
  const double3 local = rigid::rotate(rigid::conjugate(box.rotation), point - box.position);
  double3 n = local - math::clamp(local, -extent, extent);
  double distance = math::length(n);
  if (distance > 0) {
    n /= distance;
  }
  else {
    const double3 delta = math::abs(local) - extent;
    /* Pick the closest face even when the point lies inside the box. */
    const int closest = delta.x >= delta.y && delta.x >= delta.z ? 0 : delta.y >= delta.z ? 1 : 2;
    n[closest] = std::copysign(1.0, local[closest]);
    distance = delta[closest];
  }
  const double3 normal = rigid::rotate(box.rotation, n);
  const double3 arm = point - box.position - normal * distance;
  return {index, normal, arm, 0, distance, mass * box.positional_weight(arm, normal)};
}

struct Pair {
  int a, b;
  double3 gradient;
};

struct CellGrid {
  /* Hash occupied cells so an isolated falling drop cannot grow a dense grid.
   * Check exact coordinates on bucket collisions. */
  std::vector<int3> cells;

  int bucket(const int3 &c) const
  {
    return (uint32_t(c.x) * 73856093u ^ uint32_t(c.y) * 19349663u ^
            uint32_t(c.z) * 83492791u) & (head.size() - 1);
  }
  std::vector<int> head, next;
  explicit CellGrid(const size_t count)
      : cells(count), head(std::bit_ceil(count + 1)), next(count)
  {
  }
};

/* Only sample the current frame. Switching output or seeking backwards must never
 * advance a second simulation. Use local velocity differences so bulk translation
 * alone cannot generate foam or submerged bubbles. */
std::vector<WhitewaterPoint> whitewater(const Span<float3> particles,
                                        const double spacing,
                                        const double meters_per_unit)
{
  const int count = particles.size() / 2;
  CellGrid grid(count);
  std::fill(grid.head.begin(), grid.head.end(), -1);
  for (int i = 0; i < count; i++) {
    const double3 cell = math::floor(double3(particles[2 * i]) / (radius * spacing));
    /* Leave room for adjacent cell coordinates even on extreme trajectories. */
    grid.cells[i] = int3(math::clamp(cell, double3(-1e9), double3(1e9)));
    const int bucket = grid.bucket(grid.cells[i]);
    grid.next[i] = grid.head[bucket];
    grid.head[bucket] = i;
  }

  std::vector<WhitewaterPoint> result;
  /* Classify only agitation faster than the gravity wave scale for one spacing. */
  const double speed_scale_sq = 9.81 * spacing / meters_per_unit;
  for (int i = 0; i < count; i++) {
    const double3 position(particles[2 * i]), velocity(particles[2 * i + 1]);
    double3 outward(0);
    double shear = 0;
    int neighbors = 0;
    for (int z = -1; z <= 1; z++) {
      for (int y = -1; y <= 1; y++) {
        for (int x = -1; x <= 1; x++) {
          const int3 cell = grid.cells[i] + int3(x, y, z);
          for (int j = grid.head[grid.bucket(cell)]; j >= 0; j = grid.next[j]) {
            if (i == j || grid.cells[j] != cell) {
              continue;
            }
            const double3 delta = position - double3(particles[2 * j]);
            if (math::length_squared(delta) >= h2 * spacing * spacing) {
              continue;
            }
            neighbors++;
            outward += delta;
            shear += math::length_squared(velocity - double3(particles[2 * j + 1]));
          }
        }
      }
    }
    if (neighbors <= 3 && math::length_squared(velocity) > speed_scale_sq) {
      result.push_back({i, WhitewaterType::Spray,
                        float3(math::normalize(velocity) * (0.25 * spacing)), float(0.13 * spacing)});
    }
    else if (neighbors && shear > neighbors * speed_scale_sq) {
      if (neighbors < 18 || math::length(outward) > 0.25 * neighbors * spacing) {
        result.push_back({i, WhitewaterType::Foam,
                          float3(math::normalize(outward) * (0.55 * spacing)), float(0.22 * spacing)});
      }
      else {
        result.push_back({i, WhitewaterType::Bubble, float3(0), float(0.10 * spacing)});
      }
    }
  }
  return result;
}

/* Projected Jacobi. Build pairs in particle order, visiting each cell in fixed
 * order. Each pair contributes opposite corrections even at a free surface. */
struct Projection : CellGrid {
  std::vector<Constraint> constraints;
  std::vector<Pair> pairs;

  explicit Projection(const Tank &tank) : CellGrid(tank.state.positions.size()), constraints(next.size())
  {
  }

  void gather(const Tank &tank)
  {
    Profile profile(Profile::Search);
    const auto &p = tank.state.positions;
    const double d = tank.spacing;
    std::fill(head.begin(), head.end(), -1);
    std::fill(constraints.begin(), constraints.end(), Constraint{});
    pairs.clear();
    for (int i = 0; i < int(p.size()); i++) {
      Constraint &a = constraints[i];
      const int3 c(math::floor((p[i] - tank.lower) / (radius * d)));
      cells[i] = c;
      const int cell = bucket(c);
      for (int z = -1; z <= 1; z++) {
        for (int y = -1; y <= 1; y++) {
          for (int x = -1; x <= 1; x++) {
            const int3 other = c + int3(x, y, z);
            for (int j = head[bucket(other)]; j >= 0; j = next[j]) {
              if (cells[j] != other) {
                continue;
              }
              const double3 r = (p[i] - p[j]) / d;
              const double q = h2 - math::length_squared(r);
              if (q <= 0) {
                continue;
              }
              Constraint &b = constraints[j];
              const double distance = math::length(r);
              const double3 g = slope(distance) * r;
              const double value = kernel(distance);
              a.density += value;
              b.density += value;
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
      if (!tank.bounded) {
        continue;
      }
      /* Integrate the nine nearest samples half a spacing behind each plane. */
      for (int axis = 0; axis < 3; axis++) {
        for (int sign : {-1, 1}) {
          const double wall = sign > 0 ? tank.lower[axis] : tank.upper[axis];
          const double r = sign * (p[i][axis] - wall) / d + 0.5;
          const double q = h2 - r * r;
          if (q > 0) {
            a.gradient[axis] += sign * wall_kernel(r, a.density);
          }
        }
      }
    }
  }
};

Flow interpolate(const Flow &a, const Flow &b, const double t)
{
  Flow result;
  for (int i = 0; i < 4; i++) {
    result.transform[i] = math::interpolate(a.transform[i], b.transform[i], t);
  }
  result.rate = std::lerp(a.rate, b.rate, t);
  result.inherit = std::lerp(a.inherit, b.inherit, t);
  result.height = std::lerp(a.height, b.height, t);
  return result;
}

/* Compact survivors in ID order. A drained slot can be reused, its ID cannot.
 * Emission integrates the linear rate over this substep, including retry subdivisions. */
void Tank::update_flow(const Flow &from, const Flow &to, const double dt)
{
  auto &s = state;
  if (drain) {
    int kept = 0;
    for (int i = 0; i < int(s.positions.size()); i++) {
      if (s.positions[i].z < to.height) {
        s.drained++;
        continue;
      }
      s.positions[kept] = s.positions[i];
      s.velocities[kept] = s.velocities[i];
      s.ids[kept++] = s.ids[i];
    }
    s.positions.resize(kept);
    s.velocities.resize(kept);
    s.ids.resize(kept);
  }
  if (emitter.empty()) {
    return;
  }
  s.remainder += 0.5 * (from.rate + to.rate) * dt;
  const int count = int(std::floor(s.remainder + 1e-10));
  s.remainder = std::max(0.0, s.remainder - count);
  for (int i = 0; i < count; i++) {
    if (int(s.positions.size()) + s.stored >= capacity || s.next_id >= 16777216) {
      s.limited = true;
      break;
    }
    const double3 &point = emitter[(s.next_id - s.released) % emitter.size()];
    const double3 end = math::transform_point(to.transform, point);
    const double3 start = math::transform_point(from.transform, point);
    const int id = s.next_id++;
    if (drain && end.z < to.height) {
      s.drained++;
      continue;
    }
    s.ids.push_back(id);
    s.positions.push_back(end);
    s.velocities.push_back((end - start) * (to.inherit / dt));
  }
}

/* Capture whole particles after contact. Combine the two momenta through predicted
 * displacement. Pins supply the external reaction. Drops leave at the point velocity. */
void Tank::exchange(MutableSpan<double3> points,
                    Span<double3> previous,
                    MutableSpan<double> inverse_mass,
                    Span<double> dry,
                    Span<float> exposure,
                    const double dt)
{
  State &s = state;
  const double mass = particle_mass();
  int kept = 0;
  for (int i = 0; i < int(s.positions.size()); i++) {
    const int v = recipients[i];
    if (v < 0 || s.retained[v].count >= receivers[owners[v]].capacity) {
      s.positions[kept] = s.positions[i];
      s.velocities[kept] = s.velocities[i];
      s.ids[kept++] = s.ids[i];
      continue;
    }
    const double ratio = mass * inverse_mass[v];
    points[v] += (dt * s.velocities[i] - (points[v] - previous[v])) * (ratio / (1 + ratio));
    inverse_mass[v] /= 1 + ratio;
    if (++s.retained[v].count == receivers[owners[v]].capacity) {
      s.retained[v].elapsed = 0;
    }
    s.stored++;
  }
  s.positions.resize(kept);
  s.velocities.resize(kept);
  s.ids.resize(kept);
  for (int v = 0; v < int(s.retained.size()); v++) {
    Retention &water = s.retained[v];
    if (!water.count || exposure[v] > 0) {
      continue;
    }
    const Receiver &material = receivers[owners[v]];
    int lost = 0;
    if (water.count == material.capacity && s.next_id < 16777216) {
      /* Give a saturated drop time to form. Otherwise adjacent wet guides can
       * capture and re-emit the same water on alternating solver ticks. */
      water.elapsed += dt;
      if (water.elapsed < 0.1) {
        continue;
      }
      water.elapsed = 0;
      s.ids.push_back(s.next_id++);
      s.positions.push_back(points[v] - double3(0, 0, 0.5 * spacing));
      s.velocities.push_back((points[v] - previous[v]) / dt);
      s.released++;
      lost = 1;
    }
    else if (material.evaporation > 0) {
      water.elapsed += dt;
      lost = int(std::min(double(water.count), water.elapsed / material.evaporation));
      water.elapsed -= lost * material.evaporation;
      s.evaporated += lost;
    }
    if (lost) {
      water.count -= lost;
      s.stored -= lost;
      if (!water.count) {
        water.elapsed = 0;
      }
      if (inverse_mass[v] > 0) {
        inverse_mass[v] = dry[v] / (1 + water.count * mass * dry[v]);
      }
    }
  }
}

void Tank::step(const double3 &gravity,
                const double dt,
                rigid::Body *box,
                const contact::Frame *colliders,
                Span<rigid::RigidBody *> bodies,
                Span<contact::MovingSurface> surfaces)
{
  auto &p = state.positions;
  if (!state.retained.empty()) {
    recipients.assign(p.size(), -1);
  }
  if (p.empty()) {
    return;
  }
  const auto previous = p;
  const auto bound = [&](double3 point) {
    if (!bounded) {
      return point;
    }
    return math::clamp(point, lower + 0.5 * spacing, upper - 0.5 * spacing);
  };
  Projection solver(*this);
  if (viscosity > 0 || surface_tension > 0) {
    solver.gather(*this);
    /* Equal mass pairs exchange opposite impulses before prediction. Normalize the diffusion
     * weights symmetrically so even a large timestep cannot reverse an isolated shear mode. */
    const double inv_scale = dt / (density * spacing * spacing);
    const double diffusion = -0.5 * std::expm1(-12 * viscosity * inv_scale);
    std::vector<double3> change(p.size(), double3(0));
    for (const Pair &pair : solver.pairs) {
      const int i = pair.a, j = pair.b;
      const double3 offset = (p[j] - p[i]) / spacing;
      const double r = math::length(offset);
      const double norm = std::max({1.0, solver.constraints[i].density - 1,
                                    solver.constraints[j].density - 1});
      double3 impulse = (state.velocities[j] - state.velocities[i]) * (diffusion * kernel(r) / norm);
      if (r > 1) {
        /* Cohesion vanishes at one spacing and at the edge of support. Cap the total pull
         * at a fraction of a cell per tick for fine drops at low temporal resolution. */
        const double pull = std::min(surface_tension * inv_scale, 0.1 * spacing / dt);
        impulse += offset * (pull * (r - 1) * kernel(r) / (r * norm));
      }
      change[i] += impulse;
      change[j] -= impulse;
    }
    for (int i = 0; i < int(p.size()); i++) {
      state.velocities[i] += change[i];
    }
  }
  for (int i = 0; i < int(p.size()); i++) {
    p[i] = bound(p[i] + dt * (state.velocities[i] + gravity * dt));
  }
  const double mass = density * cube(spacing);
  std::vector<Contact> contacts;
  const int count = box ? 1 : bodies.size();
  std::vector<double3> reaction(count), torque(count);
  const auto solid = [&](int j) -> rigid::Body & { return box ? *box : bodies[j]->state; };
  for (int pass = 0; pass < iterations; pass++) {
    solver.gather(*this);
    Profile profile(Profile::Boundary);
    contacts.clear();
    for (int j = 0; j < count; j++) {
      const rigid::Body &body = solid(j);
      for (int i = 0; i < int(p.size()); i++) {
        Contact hit{};
        if (box) {
          hit = sample(*box, half_extent, p[i], mass, i);
        }
        else {
          double side = 0;
          double3 normal;
          rigid::previous_surface_distance(*bodies[j], previous[i], side, normal);
          const double distance = rigid::surface_distance(*bodies[j], p[i], side, normal);
          const double3 arm = p[i] - body.position - normal * distance;
          hit = {i, normal, arm, 0, distance, mass * body.positional_weight(arm, normal), j};
        }
        const double r = std::max(0.5, 0.5 + hit.distance / spacing);
        const double q = h2 - r * r;
        if (q <= 0) {
          continue;
        }
        Constraint &c = solver.constraints[i];
        hit.gradient = wall_kernel(r, c.density);
        c.gradient += hit.gradient * hit.normal;
        c.weights += hit.weight * hit.gradient * hit.gradient;
        contacts.push_back(hit);
      }
    }
    profile.switch_to(Profile::Density);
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
    profile.switch_to(Profile::Boundary);
    if (count) {
      std::fill(reaction.begin(), reaction.end(), double3(0));
      std::fill(torque.begin(), torque.end(), double3(0));
      for (const Contact &hit : contacts) {
        const double pressure = solver.constraints[hit.index].lambda * hit.gradient;
        /* Pressure already excludes the solid layer. Reserve a quarter cell
         * as a hard stop to avoid double-counting displaced volume. */
        const double remaining = 0.25 * spacing -
                                 math::dot(p[hit.index] - solid(hit.body).position - hit.arm, hit.normal);
        const double contact = std::max(0.0, remaining) / (1 + hit.weight);
        p[hit.index] += contact * hit.normal;
        const double3 correction = -mass * (pressure + contact) * hit.normal;
        reaction[hit.body] += correction;
        torque[hit.body] += math::cross(hit.arm, correction);
      }
      for (int j = 0; j < count; j++) {
        rigid::Body &body = solid(j);
        if (body.is_dynamic()) {
          body.position += reaction[j] * body.inverse_mass;
          body.rotation = rigid::turn_exactly(body.rotation, body.apply_inverse_inertia(torque[j]));
          if (!box && !math::is_zero(reaction[j])) {
            bodies[j]->sleeping = false;
          }
        }
      }
    }
    for (int i = 0; i < int(p.size()); i++) {
      p[i] = bound(p[i]);
      if (colliders && boundaries.collide) {
        colliders->project_liquid(boundaries.filter, previous[i], 0.25 * spacing, p[i]);
      }
      for (const auto &surface : surfaces) {
        surface.project(previous[i],
                        0.25 * spacing,
                        p[i],
                        pass == 0,
                        surface.absorb ? &recipients[i] : nullptr);
      }
      if (boundaries.floor) {
        const double depth = boundaries.height + 0.5 * spacing - p[i].z;
        if (depth > 0) {
          const double2 slide = p[i].xy() - previous[i].xy();
          const double length = math::length(slide);
          if (length > 0) {
            p[i] -= double3(slide, 0) * std::min(1.0, boundaries.friction * depth / length);
          }
          p[i].z += depth;
        }
      }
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
