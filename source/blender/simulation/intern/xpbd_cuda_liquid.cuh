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
__device__ double vdot(V a, V b)
{
  return a.x * b.x + a.y * b.y + a.z * b.z;
}

__device__ void touch(WaterParams w, int particle, int v, double weight, int flags)
{
  if (flags & 2) {
    w.vertices[v].exposure = fmaxf(w.vertices[v].exposure, float(weight));
    if ((flags & 4) && w.recipient[particle] < 0 && weight >= 1.0 / 3) {
      w.recipient[particle] = v;
    }
  }
}

__device__ void strand(WaterParams w, int i, WaterFace f)
{
  auto &a = w.vertices[f.a];
  auto &b = w.vertices[f.b];
  const V edge = b.p - a.p;
  const double len = squared(edge);
  if (!len) {
    return;
  }
  const double t = saturate(vdot(w.p[i] - a.p, edge) / len);
  const double radius = (1 - t) * a.radius + t * b.radius;
  const double gap = w.spacing * 0.25;
  const double range = radius + 4 * gap;
  const V offset = w.p[i] - (a.p + edge * t);
  const double distance = sqrt(squared(offset));
  if (radius <= 0 || distance >= range) {
    return;
  }
  if (distance <= radius + 2 * gap) {
    touch(w, i, f.a, 1 - t, f.flags & 2);
    touch(w, i, f.b, t, f.flags & 2);
    if ((f.flags & 4) && w.recipient[i] < 0) {
      w.recipient[i] = t < 0.5 ? f.a : f.b;
    }
  }
  const V relative = offset - (w.previous[i] - (a.old * (1 - t) + b.old * t));
  const V n = distance > 1e-12 ? offset * (1 / distance) : water_vec(unit(vec(relative))) * -1;
  const double falloff = 1 - distance / range;
  const double drag = w.pass == 0 ? fmin(1.0, sqrt(len) / range) * falloff * falloff *
                                       fmin(1.0, radius / gap) : 0;
  V delta = relative * -drag;
  const double depth = radius + fmin(radius, gap) - distance;
  delta = delta + n * fmax(0.0, depth - vdot(delta, n));
  const double wa = a.inverse * (1 - t), wb = b.inverse * t;
  delta = delta * (1 / (1 + w.mass * ((1 - t) * wa + t * wb)));
  w.p[i] = w.p[i] + delta;
  a.p = a.p - delta * (w.mass * wa);
  b.p = b.p - delta * (w.mass * wb);
}

__device__ bool disjoint(double x, double y, double a, double b, double c,
                         double d, double e, double f, double gap)
{
  const double lo = fmin(fmin(a, b), fmin(fmin(c, d), fmin(e, f)));
  const double hi = fmax(fmax(a, b), fmax(fmax(c, d), fmax(e, f)));
  const double margin = gap * 1.00002 + (hi - lo) * 3e-9;
  return fmax(x, y) < lo - margin || fmin(x, y) > hi + margin;
}

__device__ bool candidate(WaterParams w, int i, WaterFace f)
{
  const auto &a = w.vertices[f.a], &b = w.vertices[f.b], &c = w.vertices[f.c];
  const V p = w.previous[i], q = w.p[i];
  const double gap = f.b == f.c ? w.spacing + fmax(a.radius, b.radius) : 0.25 * w.spacing;
  return !disjoint(p.x, q.x, a.old.x, b.old.x, c.old.x, a.p.x, b.p.x, c.p.x, gap) &&
         !disjoint(p.y, q.y, a.old.y, b.old.y, c.old.y, a.p.y, b.p.y, c.p.y, gap) &&
         !disjoint(p.z, q.z, a.old.z, b.old.z, c.old.z, a.p.z, b.p.z, c.p.z, gap);
}

__device__ void surface_contact(WaterParams w, int i, WaterFace f)
{
  if (f.b == f.c) {
    strand(w, i, f);
    return;
  }
  const int v[] = {f.a, f.b, f.c};
  const auto &a = w.vertices[f.a], &b = w.vertices[f.b], &c = w.vertices[f.c];
  const Vec old[] = {vec(w.previous[i]), vec(a.old), vec(b.old), vec(c.old)};
  const Vec now[] = {vec(w.p[i]), vec(a.p), vec(b.p), vec(c.p)};
  Vec n;
  double weights[4], depth;
  const double gap = w.spacing * 0.25;
  if (!triangle(old, now, gap, weights, n, depth)) {
    if (!(f.flags & 1) || face_weights(now, weights)) {
      return;
    }
    double best = gap * gap;
    for (int k = 0; k < 3; k++) {
      const int u = k + 1, t = 1 + (k + 1) % 3;
      const Vec edge = now[t] - now[u];
      const double s = saturate(dot(now[0] - now[u], edge) / fmax(dot(edge, edge), 1e-30));
      const Vec delta = now[0] - (now[u] + edge * s);
      if (dot(delta, delta) < best) {
        best = dot(delta, delta);
        weights[1] = weights[2] = weights[3] = 0;
        weights[u] = s - 1;
        weights[t] = -s;
        n = unit(delta);
      }
    }
    if (!best || best >= gap * gap) {
      return;
    }
    depth = gap - dot(sep(now, weights), n);
  }
  double denom = 1;
  for (int k = 0; k < 3; k++) {
    const double t = weights[k + 1];
    if (depth >= -gap * 1e-5) {
      touch(w, i, v[k], -t, f.flags);
    }
    if (f.flags & 1) {
      denom += w.mass * w.vertices[v[k]].inverse * t * t;
    }
  }
  if (depth > 0) {
    const V delta = water_vec(n) * (depth / denom);
    w.p[i] = w.p[i] + delta;
    if (f.flags & 1) {
      for (int k = 0; k < 3; k++) {
        auto &point = w.vertices[v[k]];
        point.p = point.p + delta * (w.mass * point.inverse * weights[k + 1]);
      }
    }
  }
}

/* A reaction moves both endpoints, so later candidates must see updated positions.
 * Cooperatively reject a warp of faces, apply the first hit in CPU order and rescan. */
extern "C" __global__ void water_surfaces(WaterParams w)
{
  if (threadIdx.x >= 32) {
    return;
  }
  for (int i = 0; i < w.count; i++) {
    int first = 0;
    while (first < w.faces_num) {
      const int j = first + threadIdx.x;
      const unsigned mask = __ballot_sync(0xffffffff, j < w.faces_num && candidate(w, i, w.faces[j]));
      if (mask) {
        first += __ffs(mask);
        if (threadIdx.x == 0) {
          surface_contact(w, i, w.faces[first - 1]);
        }
        __syncwarp();
      }
      else {
        first += 32;
      }
    }
  }
}
__device__ V transform(const V *matrix, V p)
{
  return matrix[0] * p.x + matrix[1] * p.y + matrix[2] * p.z + matrix[3];
}

/* Claims on a receiving point and birth IDs must be resolved in particle order.
 * Compact in place. Released drops use slots vacated by previously captured water. */
extern "C" __global__ void water_exchange(WaterParams w)
{
  if (index() != 0) {
    return;
  }
  WaterCounts &s = *w.totals;
  int kept = 0;
  for (int i = 0; i < w.count; i++) {
    const int v = w.retention_num ? w.recipient[i] : -1;
    if (v >= 0 && w.vertices[v].stored < w.vertices[v].capacity) {
      WaterVertex &point = w.vertices[v];
      const double ratio = w.mass * point.inverse;
      point.p = point.p + (w.v[i] * w.dt - (point.p - point.old)) * (ratio / (1 + ratio));
      point.inverse /= 1 + ratio;
      if (++point.stored == point.capacity) {
        point.elapsed = 0;
      }
      s.stored++;
    }
    else if (w.drain && w.p[i].z < w.height) {
      s.drained++;
    }
    else {
      if (kept != i) {
        w.p[kept] = w.p[i];
        w.v[kept] = w.v[i];
        w.ids[kept] = w.ids[i];
      }
      kept++;
    }
  }
  for (int i = 0; i < w.retention_num; i++) {
    WaterVertex &point = w.vertices[i];
    if (!point.stored || point.exposure > 0) {
      continue;
    }
    int lost = 0;
    if (point.stored == point.capacity && s.next_id < 16777216) {
      point.elapsed += w.dt;
      if (point.elapsed < 0.1) {
        continue;
      }
      point.elapsed = 0;
      const V p = point.p - V{0, 0, 0.5 * w.spacing};
      if (w.drain && p.z < w.height) {
        s.drained++;
      }
      else {
        w.ids[kept] = s.next_id;
        w.p[kept] = p;
        w.v[kept++] = (point.p - point.old) * (1 / w.dt);
      }
      s.next_id++;
      s.released++;
      lost = 1;
    }
    else if (point.evaporation > 0) {
      point.elapsed += w.dt;
      lost = int(fmin(double(point.stored), point.elapsed / point.evaporation));
      point.elapsed -= lost * point.evaporation;
      s.evaporated += lost;
    }
    if (lost) {
      point.stored -= lost;
      s.stored -= lost;
      if (!point.stored) {
        point.elapsed = 0;
      }
      if (point.inverse > 0) {
        point.inverse = point.dry / (1 + point.stored * w.mass * point.dry);
      }
    }
  }
  if (w.emitter_num) {
    s.remainder += w.births;
    const int count = int(floor(s.remainder + 1e-10));
    s.remainder = fmax(0.0, s.remainder - count);
    for (int i = 0; i < count; i++) {
      if (kept + s.stored >= w.capacity || s.next_id >= 16777216) {
        s.limited = 1;
        break;
      }
      const V source = w.emitter[(s.next_id - s.released) % w.emitter_num];
      const V end = transform(w.to, source);
      const int id = s.next_id++;
      if (w.drain && end.z < w.height) {
        s.drained++;
        continue;
      }
      w.ids[kept] = id;
      w.p[kept] = end;
      w.v[kept++] = (end - transform(w.from, source)) * (w.inherit / w.dt);
    }
  }
  s.count = kept;
}
extern "C" __global__ void water_whitewater(WaterParams w)
{
  const int i = index();
  if (i >= w.count) {
    return;
  }
  int number = 0;
  double shear = 0;
  V outward{};
  neighbors(w, i, [&](int j, V, double) {
    number++;
    outward = outward + (w.p[i] - w.p[j]);
    shear += squared(w.v[i] - w.v[j]);
  });
  const double threshold = 9.81 * w.spacing / w.unit;
  WaterSample result{};
  if (number <= 3 && squared(w.v[i]) > threshold) {
    result.weight = 1;
    result.velocity = w.v[i] * (0.25 * w.spacing / sqrt(squared(w.v[i])));
  }
  else if (number && shear > number * threshold) {
    const double length = sqrt(squared(outward));
    if (number < 18 || length > 0.25 * number * w.spacing) {
      result.weight = 2;
      if (length > 0) {
        result.velocity = outward * (0.55 * w.spacing / length);
      }
    }
    else {
      result.weight = 3;
    }
  }
  w.samples[i] = result;
}

extern "C" __global__ void water_field(WaterParams w)
{
  const int i = index();
  if (i >= w.nodes) {
    return;
  }
  const int row = i / w.width;
  const V node = {w.origin.x + i % w.width, w.origin.y + row % w.height_cells,
                  w.origin.z + row / w.height_cells};
  const V center = node * (0.5 / w.detail);
  const WaterCell c{coordinate(center.x), coordinate(center.y), coordinate(center.z)};
  const double support = 1.6 * w.detail;
  WaterSample sample{};
  for (int z = -1; z <= 1; z++) {
    for (int y = -1; y <= 1; y++) {
      for (int x = -1; x <= 1; x++) {
        const WaterCell key{c.x + x, c.y + y, c.z + z};
        for (int j = w.head[bucket(key, w.mask)]; j >= 0; j = w.next[j]) {
          const WaterCell other = w.cells[j];
          if (other.x != key.x || other.y != key.y || other.z != key.z) {
            continue;
          }
          const V delta = node - w.p[j] * (w.detail / w.spacing);
          const double q = 1 - squared(delta) / (support * support);
          if (q > 0) {
            sample.weight += q * q * q;
            sample.velocity = sample.velocity + w.v[j] * (q * q * q);
          }
        }
      }
    }
  }
  w.samples[i] = sample;
}

/* Pack each directed crossing as two 3-bit corner indices. The host welds
 * shared edges into the indexed Blender mesh in deterministic grid order. */
extern "C" __global__ void water_march(WaterParams w)
{
  const int i = index();
  if (i >= w.nodes) {
    return;
  }
  WaterPatch &patch = w.patches[i];
  patch.size = 0;
  const int layer = w.width * w.height_cells;
  if (i % w.width == w.width - 1 || (i / w.width) % w.height_cells == w.height_cells - 1 ||
      i >= w.nodes - layer)
  {
    return;
  }
  int mask = 0;
  for (int k = 0; k < 8; k++) {
    const int v = i + (k & 1) + ((k >> 1) & 1) * w.width + (k >> 2) * layer;
    mask |= (w.samples[v].weight >= 0.68) << k;
  }
  if (mask == 0 || mask == 255) {
    return;
  }
  const int ring[] = {1, 3, 2, 6, 4, 5, 1};
  for (int j = 0; j < 6; j++) {
    const int corners[] = {0, ring[j], ring[j + 1], 7};
    int in[4], out[4], ni = 0, no = 0;
    for (int k : corners) {
      if (mask & (1 << k)) {
        in[ni++] = k;
      }
      else {
        out[no++] = k;
      }
    }
    if (!ni || !no) {
      continue;
    }
    const int a = 8 * in[0] + out[0];
    const int b = ni == 1 ? 8 * in[0] + out[1] : 8 * in[1] + out[0];
    const int c = no == 1 ? 8 * in[2] + out[0] : 8 * in[0] + out[no - 1];
    patch.edges[patch.size++] = a;
    patch.edges[patch.size++] = b;
    patch.edges[patch.size++] = c;
    if (ni == 2) {
      patch.edges[patch.size++] = b;
      patch.edges[patch.size++] = 8 * in[1] + out[1];
      patch.edges[patch.size++] = c;
    }
  }
}
}  // namespace water
