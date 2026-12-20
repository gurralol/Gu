/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include "xpbd_cuda_liquid.hh"

namespace water {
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
}  // namespace water
