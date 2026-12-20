/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include "xpbd_cuda_liquid.hh"

namespace water {
using ::operator+;
using ::operator-;
using ::operator*;
using V = WaterVec;

__device__ V operator+(V a, V b)
{
  return {a.x + b.x, a.y + b.y, a.z + b.z};
}
__device__ V operator-(V a, V b)
{
  return {a.x - b.x, a.y - b.y, a.z - b.z};
}
__device__ V operator*(V a, double s)
{
  return {a.x * s, a.y * s, a.z * s};
}
__device__ int index()
{
  return blockIdx.x * blockDim.x + threadIdx.x;
}

__device__ double squared(V a)
{
  return a.x * a.x + a.y * a.y + a.z * a.z;
}

__device__ double kernel(double r)
{
  const double a = fmax(0.0, 1 - r * 0.5);
  return a * a * a * a * (1 + 2 * r);
}

__device__ double slope(double r)
{
  const double a = fmax(0.0, 1 - r * 0.5);
  return -5 * (a * a * a);
}

__device__ int bucket(WaterCell c, int mask)
{
  return ((unsigned(c.x) * 73856093u) ^ (unsigned(c.y) * 19349663u) ^
          (unsigned(c.z) * 83492791u)) & mask;
}

__device__ int coordinate(double x)
{
  return int(fmin(1e9, fmax(-1e9, floor(x))));
}

extern "C" __global__ void water_insert(WaterParams w)
{
  const int i = index();
  if (i >= w.count) {
    return;
  }
  const V v = w.p[i] * (0.5 / w.spacing);
  const WaterCell c{coordinate(v.x), coordinate(v.y), coordinate(v.z)};
  w.cells[i] = c;
  w.next[i] = atomicExch(&w.head[bucket(c, w.mask)], i);
}

/* One thread per occupied bucket restores descending particle order after parallel
 * insertion. No global pair buffer, fixed neighbour cap or floating point atomics. */
extern "C" __global__ void water_order(WaterParams w)
{
  const int h = index();
  if (h > w.mask) {
    return;
  }
  int sorted = -1;
  for (int j = w.head[h]; j >= 0;) {
    const int next = w.next[j];
    int *link = &sorted;
    while (*link > j) {
      link = &w.next[*link];
    }
    w.next[j] = *link;
    *link = j;
    j = next;
  }
  w.head[h] = sorted;
}

template<typename Visit> __device__ void neighbors(WaterParams w, int i, Visit visit)
{
  const WaterCell c = w.cells[i];
  for (int z = -1; z <= 1; z++) {
    for (int y = -1; y <= 1; y++) {
      for (int x = -1; x <= 1; x++) {
        const WaterCell b{c.x + x, c.y + y, c.z + z};
        for (int j = w.head[bucket(b, w.mask)]; j >= 0; j = w.next[j]) {
          const WaterCell other = w.cells[j];
          if (i == j || other.x != b.x || other.y != b.y || other.z != b.z) {
            continue;
          }
          const V r = (w.p[i] - w.p[j]) * (1 / w.spacing);
          const double q = squared(r);
          if (q < 4) {
            visit(j, r, sqrt(q));
          }
        }
      }
    }
  }
}

extern "C" __global__ void water_density(WaterParams w)
{
  const int i = index();
  if (i >= w.count) {
    return;
  }
  WaterConstraint c{};
  c.density = 1;
  neighbors(w, i, [&](int, V r, double d) {
    const V g = r * slope(d);
    c.density += kernel(d);
    c.gradient = c.gradient + g;
    c.weight += squared(g);
  });
  w.constraints[i] = c;
}

extern "C" __global__ void water_pressure(WaterParams w)
{
  const int i = index();
  if (i < w.count) {
    WaterConstraint &c = w.constraints[i];
    c.lambda = -0.5 * w.spacing * fmax(0.0, c.density - w.rest) /
               (squared(c.gradient) + c.weight + 1e-6);
  }
}

extern "C" __global__ void water_project(WaterParams w)
{
  const int i = index();
  if (i >= w.count) {
    return;
  }
  const WaterConstraint c = w.constraints[i];
  V p = w.p[i] + c.gradient * c.lambda;
  neighbors(w, i, [&](int j, V r, double d) {
    p = p + (r * slope(d)) * w.constraints[j].lambda;
  });
  w.scratch[i] = p;
}

extern "C" __global__ void water_material(WaterParams w)
{
  const int i = index();
  if (i >= w.count) {
    return;
  }
  V change{};
  neighbors(w, i, [&](int j, V r, double d) {
    const double norm = fmax(1.0, fmax(w.constraints[i].density, w.constraints[j].density) - 1);
    V impulse = (w.v[j] - w.v[i]) * (w.diffusion * kernel(d) / norm);
    if (d > 1) {
      impulse = impulse - r * (w.pull * (d - 1) * kernel(d) / (d * norm));
    }
    change = change + impulse;
  });
  w.scratch[i] = w.v[i] + change;
}

extern "C" __global__ void water_floor(WaterParams w)
{
  const int i = index();
  if (i < w.count) {
    V &p = w.p[i];
    const double depth = w.floor_height + 0.5 * w.spacing - p.z;
    if (depth > 0) {
      const V slide = {p.x - w.previous[i].x, p.y - w.previous[i].y, 0};
      const double length = sqrt(squared(slide));
      if (length > 0) {
        p = p - slide * fmin(1.0, w.friction * depth / length);
      }
      p.z += depth;
    }
  }
}

extern "C" __global__ void water_predict(WaterParams w)
{
  const int i = index();
  if (i < w.count) {
    w.previous[i] = w.p[i];
    w.p[i] = w.p[i] + (w.v[i] + w.gravity * w.dt) * w.dt;
  }
}

extern "C" __global__ void water_finish(WaterParams w)
{
  const int i = index();
  if (i < w.count) {
    w.v[i] = (w.p[i] - w.previous[i]) * (1 / w.dt);
  }
}
__device__ Vec vec(V a)
{
  return {a.x, a.y, a.z};
}

__device__ V water_vec(Vec a)
{
  return {a.x, a.y, a.z};
}

/* Use the same swept finite-feature test as deformable contacts. */
__device__ bool triangle(const Vec old[4], const Vec now[4], double gap,
                         double weights[4], Vec &normal, double &depth)
{
  if (!swept(old, now, false, weights, normal)) {
    if (!face_weights(now, weights)) {
      return false;
    }
    normal = unit(cross(now[2] - now[1], now[3] - now[1]));
    if (dot(sep(old, weights), normal) < 0) {
      normal = normal * -1;
    }
    if (dot(sep(now, weights), normal) < -gap) {
      return false;
    }
  }
  depth = gap - dot(sep(now, weights), normal);
  return true;
}

extern "C" __global__ void water_walls(WaterParams w)
{
  const int i = index();
  if (i >= w.count) {
    return;
  }
  Vec p = vec(w.p[i]);
  for (int j = 0; j < w.walls_num; j++) {
    const WaterWall &f = w.walls[j];
    const Vec old[] = {vec(w.previous[i]), vec(f.a), vec(f.b), vec(f.c)};
    const Vec now[] = {p, vec(f.d), vec(f.e), vec(f.f)};
    double weights[4], depth;
    Vec n;
    if (triangle(old, now, f.gap, weights, n, depth) && depth > 0) {
      p = p + n * depth;
    }
  }
  w.p[i] = water_vec(p);
}

__device__ xpbd_gpu::Vector rigid_vec(V a)
{
  return {a.x, a.y, a.z};
}

__device__ V water_vec(xpbd_gpu::Vector a)
{
  return {a.x, a.y, a.z};
}

/* Recompute the same sample from the unprojected positions for the reaction.
 * This bounds temporary storage independently of particle/body pair count. */
template<bool react>
__device__ void rigid_contact(WaterParams w, int i, const WaterSolid &solid, V &force, V &torque)
{
  using namespace xpbd_gpu;
  SurfaceContact c;
  static_cast<Contact &>(c) = solid.shape;
  c.planes = w.planes;
  const Body &body = solid.body;
  const State &s = body.state;
  if (c.thin_axis >= 0) {
    const Vector old = rotate(conjugate(s.previous_rotation),
                              rigid_vec(w.previous[i]) - s.previous_position);
    c.side = old[c.thin_axis] >= c.thin_center ? 1 : -1;
  }
  const Vector p = rigid_vec(react ? w.scratch[i] : w.p[i]);
  Vector n;
  const double distance = contact_distance(body, p, Vector{}, c, n);
  const double r = fmax(0.5, 0.5 + distance / w.spacing);
  if (r >= 2) {
    return;
  }
  n = rotate(s.rotation, n);
  const Vector arm = p - s.position - n * distance;
  const double weight = w.mass * s.positional_weight(arm, n);
  const double edge = sqrt(r * r + 1), corner = sqrt(r * r + 2);
  const double gradient = r * (slope(r) + 4 * (slope(edge) + slope(corner)));
  WaterConstraint &constraint = w.constraints[i];
  if (!react) {
    constraint.density += kernel(r) + 4 * (kernel(edge) + kernel(corner));
    constraint.gradient = constraint.gradient + water_vec(n) * gradient;
    constraint.weight += weight * gradient * gradient;
    return;
  }
  const double gap = 0.25 * w.spacing - dot(rigid_vec(w.p[i]) - s.position - arm, n);
  const double push = fmax(0.0, gap) / (1 + weight);
  w.p[i] = w.p[i] + water_vec(n) * push;
  const Vector change = n * (-w.mass * (constraint.lambda * gradient + push));
  force = force + water_vec(change);
  torque = torque + water_vec(cross(arm, change));
}

extern "C" __global__ void water_solid_density(WaterParams w)
{
  const int i = index();
  if (i < w.count) {
    V unused{};
    for (int j = 0; j < w.solids_num; j++) {
      rigid_contact<false>(w, i, w.solids[j], unused, unused);
    }
  }
}

/* One block applies bodies in group order. Deterministic reduction, including torque. */
extern "C" __global__ void water_react(WaterParams w)
{
  __shared__ V forces[128], torques[128];
  const int lane = threadIdx.x;
  for (int j = 0; j < w.solids_num; j++) {
    WaterSolid &solid = w.solids[j];
    V force{}, torque{};
    for (int i = lane; i < w.count; i += blockDim.x) {
      rigid_contact<true>(w, i, solid, force, torque);
    }
    forces[lane] = force;
    torques[lane] = torque;
    __syncthreads();
    for (int stride = 64; stride; stride /= 2) {
      if (lane < stride) {
        forces[lane] = forces[lane] + forces[lane + stride];
        torques[lane] = torques[lane] + torques[lane + stride];
      }
      __syncthreads();
    }
    auto &s = solid.body.state;
    if (lane == 0 && s.is_dynamic()) {
      s.position += rigid_vec(forces[0]) * s.inverse_mass;
      s.rotation = xpbd_gpu::turn_exactly(s.rotation, s.apply_inverse_inertia(rigid_vec(torques[0])));
      solid.wake |= squared(forces[0]) > 0;
    }
    __syncthreads();
  }
}
}  // namespace water
