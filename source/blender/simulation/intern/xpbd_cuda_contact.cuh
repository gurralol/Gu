/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include "xpbd_cuda_contact_types.hh"
#include "xpbd_sweep.hh"

namespace {

__device__ Vec unit(Vec v)
{
  const double length = sqrt(dot(v, v));
  return length > 0 ? v * (1.0 / length) : Vec{};
}

__device__ Vec sep(const Vec p[4], const double w[4])
{
  return (p[1] - p[0]) * w[1] + (p[2] - p[0]) * w[2] + (p[3] - p[0]) * w[3];
}

__device__ bool face_weights(const Vec p[4], double w[4])
{
  const Vec u = p[2] - p[1], v = p[3] - p[1], q = p[0] - p[1], n = cross(u, v);
  const double area = dot(n, n);
  if (area == 0) {
    return false;
  }
  const double b = dot(cross(q, v), n) / area, c = dot(cross(u, q), n) / area, a = 1 - b - c;
  w[0] = 1;
  w[1] = -a;
  w[2] = -b;
  w[3] = -c;
  return fmin(a, fmin(b, c)) >= -1e-9;
}

__device__ double saturate(double v)
{
  return fmin(1.0, fmax(0.0, v));
}

__device__ void edge_weights(const Vec p[4], double w[4])
{
  const Vec a = p[1] - p[0], b = p[3] - p[2], r = p[0] - p[2], n = cross(a, b);
  const double aa = dot(a, a), bb = dot(b, b), ab = dot(a, b), ar = dot(a, r), br = dot(b, r),
               det = dot(n, n);
  const double s0 = det > 1e-14 * aa * bb ? saturate((ab * br - bb * ar) / det) : 0;
  const double t = bb > 0 ? saturate((ab * s0 + br) / bb) : 0;
  const double s = aa > 0 ? saturate((ab * t - ar) / aa) : 0;
  w[0] = 1 - s;
  w[1] = s;
  w[2] = t - 1;
  w[3] = -t;
}

__device__ double oriented(const Vec p[4])
{
  return dot(p[0] - p[1], cross(p[2] - p[1], p[3] - p[1]));
}

__device__ bool swept(const Vec old[4], const Vec now[4], bool edges,
                      double w[4],
                      Vec &normal,
                      bool entering_only = false)
{
  const Vec q0 = old[0] - old[1], q1 = now[0] - now[1];
  const Vec u0 = old[2] - old[1], u1 = now[2] - now[1];
  const Vec v0 = old[3] - old[1], v1 = now[3] - now[1];
  const Vec n0 = cross(u0, v0), n1 = cross(u1, v1);
  const Vec mixed = cross(u0, v1) + cross(u1, v0);
  const auto roots = blender::xpbd::sweep::crossings(dot(q0, n0),
                                                     dot(q1, n0) + dot(q0, mixed),
                                                     dot(q0, n1) + dot(q1, mixed),
                                                     dot(q1, n1));
  for (int root = 0; root < roots.count; root++) {
    const double t = roots.time[root];
    Vec hit[4];
    for (int j = 0; j < 4; j++) {
      hit[j] = old[j] * (1 - t) + now[j] * t;
    }
    if (edges) {
      edge_weights(hit, w);
      const Vec u = hit[1] - hit[0], v = hit[3] - hit[2], d = sep(hit, w);
      if (dot(d, d) > 1e-12 * (dot(u, u) + dot(v, v))) {
        continue;
      }
      normal = unit(cross(u, v));
    }
    else {
      if (!face_weights(hit, w)) {
        continue;
      }
      normal = unit(cross(hit[2] - hit[1], hit[3] - hit[1]));
    }
    if (dot(sep(old, w) - sep(now, w), normal) < 0) {
      if (entering_only) {
        continue;
      }
      normal = normal * -1;
    }
    if (dot(normal, normal) > 0) {
      return true;
    }
  }
  return false;
}

__device__ Vec lower(Vec a, Vec b)
{
  return {fmin(a.x, b.x), fmin(a.y, b.y), fmin(a.z, b.z)};
}
__device__ Vec upper(Vec a, Vec b)
{
  return {fmax(a.x, b.x), fmax(a.y, b.y), fmax(a.z, b.z)};
}
__device__ bool overlaps(CudaBounds a, CudaBounds b, double margin)
{
  return a.low.x <= b.high.x + margin && b.low.x <= a.high.x + margin &&
         a.low.y <= b.high.y + margin && b.low.y <= a.high.y + margin &&
         a.low.z <= b.high.z + margin && b.low.z <= a.high.z + margin;
}

__device__ bool find_feature(CudaContact &out,
                             const CudaPositions positions,
                             const CudaPositions previous,
                             const Vec *normals,
                             const double *masses,
                             const CudaPointMeta *meta,
                             const CudaFacePairGroup &group,
                             bool edges,
                             bool closed_face,
                             bool any_closed,
                             bool covered_edges,
                             Vec layer_normal)
{
  Vec p[4], old[4];
  double m[4];
  for (int i = 0; i < 4; i++) {
    const int v = out.vertex[i];
    p[i] = positions[v];
    old[i] = previous[v];
    m[i] = v < positions.particles ? masses[v] : 0.0;
  }
  double *w = out.weights;
  Vec n;
  const int first = edges ? 2 : 1;
  const double distance = group.distance;
  /* Swept boxes for the individual features are much tighter than their
   * parent triangles. Disjoint boxes exclude a crossing, including when a
   * point crosses twice. Keep signed recovery even past the ordinary gap. */
  bool sweep = true;
  {
    CudaBounds a{lower(p[0], old[0]), upper(p[0], old[0])};
    CudaBounds b{lower(p[3], old[3]), upper(p[3], old[3])};
    for (int j = 1; j <= 2; j++) {
      CudaBounds &box = j < first ? a : b;
      box.low = lower(box.low, lower(p[j], old[j]));
      box.high = upper(box.high, upper(p[j], old[j]));
    }
    const Vec size = (a.high - a.low) + (b.high - b.low);
    const double tolerance = 1e-5 * fmax(size.x, fmax(size.y, size.z));
    const Vec gap = upper(a.low - b.high, b.low - a.high);
    sweep = fmax(gap.x, fmax(gap.y, gap.z)) <= tolerance;
    if (!sweep && (edges || !closed_face)) {
      const Vec separation = upper(gap, Vec{});
      const double limit = distance + tolerance;
      if (dot(separation, separation) > limit * limit) {
        return false;
      }
    }
  }
  out.share = 1.0;
  out.pinch_depth = 0.0;
  out.clearance = distance;
  out.friction = group.friction;
  if (closed_face && !edges) {
    if (face_weights(p, w)) {
      n = unit(cross(p[2] - p[1], p[3] - p[1]));
    }
    else if (!sweep || !swept(old, p, false, w, n, true)) {
      return false;
    }
    const double now = dot(sep(p, w), n), start = dot(sep(old, w), n);
    if (dot(n, n) == 0 || now >= distance) {
      return false;
    }
    if (now < 0 && start < 0) {
      const Vec own = normals[out.vertex[0]];
      if (start < -2 * distance || (dot(own, own) > 0 && dot(own, n) > -0.25) || m[0] == 0) {
        return false;
      }
      out.pinch_depth = now;
      out.share = 0.25;
      out.clearance = group.external ? distance : fmin(distance, group.push_out);
    }
    else if (!group.external) {
      out.clearance = fmin(distance, fmax(0.0, start) + group.push_out);
    }
  }
  else {
    if (edges && dot(layer_normal, layer_normal) > 0) {
      if (covered_edges) {
        return false;
      }
      edge_weights(p, w);
      const Vec delta = sep(p, w);
      const double side = dot(delta, layer_normal);
      if (dot(delta, delta) >= distance * distance) {
        if (!sweep || !swept(old, p, true, w, n)) {
          return false;
        }
      }
      else {
        if (side * side + 1e-18 < 0.99 * dot(delta, delta)) {
          return false;
        }
        n = layer_normal;
      }
    }
    else if (dot(layer_normal, layer_normal) > 0 && face_weights(p, w) &&
        dot(sep(old, w), sep(old, w)) < distance * distance &&
        dot(sep(p, w), sep(p, w)) < distance * distance)
    {
      n = layer_normal;
    }
    else if (!sweep || !swept(old, p, edges, w, n)) {
      if (edges) {
        if (covered_edges) {
          return false;
        }
        edge_weights(p, w);
      }
      else if (!face_weights(p, w)) {
        return false;
      }
      const Vec delta = sep(p, w);
      if (dot(delta, delta) >= distance * distance) {
        return false;
      }
      n = dot(layer_normal, layer_normal) > 0 ? layer_normal : unit(delta);
      if (dot(n, n) == 0) {
        n = unit(sep(old, w));
        if (dot(n, n) == 0) {
          return false;
        }
      }
      if (any_closed) {
        Vec side[2]{};
        for (int i = 0; i < 4; i++) {
          side[i >= first] = side[i >= first] + normals[out.vertex[i]] * fabs(w[i]);
        }
        if (dot(n, side[0]) > 0 || dot(n, side[1]) < 0) {
          return false;
        }
      }
    }
    if (!group.external) {
      if (meta[out.vertex[0]].piece == meta[out.vertex[first]].piece) {
        const Vec reference[4] = {meta[out.vertex[0]].rest,
                                  meta[out.vertex[1]].rest,
                                  meta[out.vertex[2]].rest,
                                  meta[out.vertex[3]].rest};
        const Vec d = sep(reference, w);
        out.clearance = fmin(distance, sqrt(dot(d, d)));
      }
      else {
        const double signed_gap = dot(sep(old, w), n);
        const double gap = dot(layer_normal, layer_normal) > 0 ? signed_gap : fmax(0.0, signed_gap);
        out.clearance = fmin(distance, gap + group.push_out);
      }
    }
  }
  double total[2]{}, movable[2]{};
  out.denominator = 0.0;
  for (int i = 0; i < 4; i++) {
    total[i >= first] += fabs(w[i]);
    movable[i >= first] += m[i] != 0 ? fabs(w[i]) : 0;
    out.denominator += m[i] * w[i] * w[i];
  }
  out.normal = n;
  return out.denominator > 0 && ((total[0] > 0 && movable[0] >= 0.5 * total[0]) ||
                                 (total[1] > 0 && movable[1] >= 0.5 * total[1]));
}

/** Orders doubles like their values, for an atomic maximum. */
__device__ unsigned long long ordered_depth(double depth)
{
  const unsigned long long bits = (unsigned long long)__double_as_longlong(depth);
  return (bits >> 63) ? ~bits : (bits | 0x8000000000000000ull);
}

/** The order of hits found on the CPU: group, then faces, then feature. */
__device__ unsigned long long hit_key(const CudaContact &c)
{
  return ((unsigned long long)c.group << 52) | ((unsigned long long)c.face_a << 28) |
         ((unsigned long long)c.face_b << 4) | (unsigned long long)c.feature;
}

/** Pinches against external colliders are resolved independently per collider. */
__device__ size_t pinch_slot(const CudaContact &c, const CudaFacePairGroup *groups, int vertices)
{
  const auto &group = groups[c.group];
  return size_t(group.external ? group.owner_b : 0) * size_t(vertices) + size_t(c.vertex[0]);
}

__device__ unsigned long long fixed(double value)
{
  const double limited = fmin(fmax(value, -cuda_contact_fixed_limit), cuda_contact_fixed_limit);
  return (unsigned long long)__double2ll_rn(limited * cuda_contact_fixed_scale);
}

/** Two faces whose boxes overlap, and which of their points are held by the other's body. */
struct Candidate {
  int a, b;
  /** Bits 0 to 2 for the points of face a, 3 to 5 for those of face b. */
  int held;
  bool covered;
  unsigned char lane;
};

/** Whether the faces of this thread's pair in the tiles may touch. */
__device__ bool candidate(const CudaPositions p,
                          const CudaPositions old,
                          const CudaPointMeta *meta,
                          const CudaFace *faces,
                          const CudaTileFace *order,
                          const CudaBounds *boxes,
                          const CudaFacePairGroup &g,
                          const CudaTilePair pair,
                          Candidate &out)
{
  const int ia = g.first_a + pair.a * cuda_contact_tile + int(threadIdx.x) / cuda_contact_tile;
  const int ib = g.first_b + pair.b * cuda_contact_tile + int(threadIdx.x) % cuda_contact_tile;
  if (ia >= g.first_a + g.size_a || ib >= g.first_b + g.size_b || (g.self && ia >= ib)) {
    return false;
  }
  const int fa = order[ia].id, fb = order[ib].id;
  /* Restore the original orientation for self pairs, including parallel edges. */
  const int ai = g.self ? min(fa, fb) : fa;
  const int bi = g.self ? max(fa, fb) : fb;
  if (!overlaps(boxes[ai], boxes[bi], g.broad_margin)) {
    return false;
  }
  const CudaFace &a = faces[ai], &b = faces[bi];
  /* Outside the rounded margin there is no crossing or ordinary contact.
   * Keep signed recovery if any sheet point may be behind a closed face. */
  if (!a.closed && (!b.closed || g.external)) {
    const CudaBounds x = boxes[ai], y = boxes[bi];
    const Vec gap = upper(Vec{}, upper(x.low - y.high, y.low - x.high));
    const Vec size = (x.high - x.low) + (y.high - y.low);
    const double limit = g.distance + 1e-5 * fmax(size.x, fmax(size.y, size.z));
    const bool separated = dot(gap, gap) > limit * limit;
    if (separated && !b.closed) {
      return false;
    }
    if (b.closed) {
      const Vec origin = p[b.v[0]];
      const Vec normal = cross(p[b.v[1]] - origin, p[b.v[2]] - origin);
      const auto nearest = [&](CudaPositions points) {
        return fmin(dot(points[a.v[0]] - origin, normal),
                    fmin(dot(points[a.v[1]] - origin, normal),
                         dot(points[a.v[2]] - origin, normal)));
      };
      const double front = nearest(p);
      if (separated && front > 0) {
        return false;
      }
      /* Project both endpoints onto the same axis. Linear interpolation cannot
       * cross the plane if the old and new projected intervals stay separated. */
      const double length = sqrt(dot(normal, normal));
      if (front > limit * length) {
        const double back = fmax(dot(old[b.v[0]] - origin, normal),
                                fmax(dot(old[b.v[1]] - origin, normal),
                                     dot(old[b.v[2]] - origin, normal)));
        if (nearest(old) - back > (limit - g.distance) * length) {
          return false;
        }
      }
    }
  }
  const bool diagonal = g.self && pair.a == pair.b;
  if (diagonal && (order[ia].adjacent & (1u << (threadIdx.x % cuda_contact_tile)))) {
    return false;
  }
  int held = 0;
  for (int i = 0; i < 3; i++) {
    if (g.self && !diagonal) {
      for (int j = 0; j < 3; j++) {
        if (a.v[i] == b.v[j]) {
          return false;
        }
      }
    }
    if (!g.external) {
      held |= (g.owner_b >= 0 && meta[a.v[i]].attached == g.owner_b) << i;
      held |= (g.owner_a >= 0 && meta[b.v[i]].attached == g.owner_a) << (3 + i);
    }
  }
  if ((held & 7) == 7 || (held >> 3) == 7) {
    return false;
  }
  out = {ai, bi, held, false, static_cast<unsigned char>(threadIdx.x)};
  return true;
}

/** The features of a face pair: for each point i of face a, its point against face b, face
 * b's point i against face a, and its edge against each edge of face b. */
constexpr int face_pair_features = 15;

/** The points of one feature, or false when the attachments rule it out. */
__device__ bool feature_points(const Candidate &c,
                               const int feature,
                               const CudaFace *faces,
                               CudaContact &out,
                               bool &edges,
                               bool &closed_face,
                               bool &any_closed)
{
  const int i = feature / 5, j = feature % 5;
  const CudaFace &a = faces[c.a], &b = faces[c.b];
  const auto ah = [&](int k) { return (c.held >> k) & 1; };
  const auto bh = [&](int k) { return (c.held >> (3 + k)) & 1; };
  edges = j >= 2;
  closed_face = j == 0 ? b.closed : a.closed;
  any_closed = a.closed || b.closed;
  if (j == 0) {
    if (ah(i)) {
      return false;
    }
    out.vertex[0] = a.v[i];
    for (int k = 0; k < 3; k++) {
      out.vertex[k + 1] = b.v[k];
    }
    return true;
  }
  if (j == 1) {
    if (bh(i)) {
      return false;
    }
    out.vertex[0] = b.v[i];
    for (int k = 0; k < 3; k++) {
      out.vertex[k + 1] = a.v[k];
    }
    return true;
  }
  const int e = j - 2, an = (i + 1) % 3, bn = (e + 1) % 3;
  if (a.v[i] == a.v[an] || b.v[e] == b.v[bn] || (ah(i) && ah(an)) || (bh(e) && bh(bn))) {
    return false;
  }
  out.vertex[0] = a.v[i];
  out.vertex[1] = a.v[an];
  out.vertex[2] = b.v[e];
  out.vertex[3] = b.v[bn];
  return true;
}

/* Scheduling hint only. The full sweep also checks for two crossings in a tick. */
__device__ bool crosses(const CudaContact &out, const CudaPositions p, const CudaPositions old)
{
  Vec now[4], before[4];
  for (int k = 0; k < 4; k++) {
    now[k] = p[out.vertex[k]];
    before[k] = old[out.vertex[k]];
  }
  const double a = oriented(before), b = oriented(now);
  return !((a > 0) == (b > 0) || a == b);
}

/**
 * Test the faces of one pair of tiles. The pairs whose boxes overlap are gathered first, then
 * every thread takes one of their features at a time. Features that crossed their plane need a
 * long search for the moment they did, so they wait and are taken together after the others,
 * which keeps the threads of a warp on the same work. Call with the whole block.
 */
__device__ void search_tiles(const CudaPositions p,
                             const CudaPositions old,
                             const double *masses,
                             const CudaPointMeta *meta,
                             const CudaFace *faces,
                             const CudaTileFace *order,
                             const CudaBounds *boxes,
                             const Vec *normals,
                             const CudaFacePairGroup *groups,
                             const CudaTilePair pair,
                             CudaContact *found,
                             unsigned long long *count,
                             unsigned capacity)
{
  constexpr int face_pairs = cuda_contact_tile * cuda_contact_tile;
  __shared__ Candidate listed[face_pairs];
  __shared__ short crossing[face_pairs * face_pair_features];
  __shared__ int listed_num, crossing_num;
  __shared__ unsigned rows[cuda_contact_tile], columns[cuda_contact_tile];
  if (threadIdx.x < cuda_contact_tile) {
    rows[threadIdx.x] = columns[threadIdx.x] = 0;
  }
  const CudaFacePairGroup &g = groups[pair.group];
  if (threadIdx.x == 0) {
    listed_num = crossing_num = 0;
  }
  __syncthreads();
  Candidate mine;
  if (candidate(p, old, meta, faces, order, boxes, g, pair, mine)) {
    Candidate &c = mine;
    if (g.external) {
      const int i = threadIdx.x / cuda_contact_tile, j = threadIdx.x % cuda_contact_tile;
      atomicOr(&rows[i], 1u << j);
      atomicOr(&columns[j], 1u << i);
    }
    if (!g.external && !g.self && !c.held) {
      const CudaFace &a = faces[c.a], &b = faces[c.b];
      const auto normal = [&](const CudaFace &f) {
        return cross(p[f.v[1]] - p[f.v[0]], p[f.v[2]] - p[f.v[0]]);
      };
      const Vec na = normal(a), nb = normal(b);
      if (dot(na, nb) * dot(na, nb) > 0.999999 * dot(na, na) * dot(nb, nb)) {
        const auto covers = [&](const CudaFace &f, int point) {
          double w[4];
          const Vec q[4] = {p[point], p[f.v[0]], p[f.v[1]], p[f.v[2]]};
          return face_weights(q, w) && dot(sep(q, w), sep(q, w)) < g.distance * g.distance;
        };
        for (int i = 0; i < 3; i++) {
          if (covers(a, b.v[i]) || covers(b, a.v[i])) {
            c.covered = true;
            break;
          }
        }
      }
    }
    listed[atomicAdd(&listed_num, 1)] = mine;
  }
  __syncthreads();
  const auto test = [&](const int item, const bool defer) {
    const Candidate c = listed[item / face_pair_features];
    const int feature = item % face_pair_features;
    /* The same point can occur on several candidate faces. Test it once
     * per opposite face, keeping its multiplicity in the integer reduction.
     * Directed edge pairs retain their original closest-point ordering. */
    int multiplicity = 1;
    if (g.external && feature % 5 < 2) {
      const int i = c.lane / cuda_contact_tile, j = c.lane % cuda_contact_tile;
      const bool reverse = feature % 5 == 1;
      const int index = reverse ? g.first_b + pair.b * cuda_contact_tile + j :
                                  g.first_a + pair.a * cuda_contact_tile + i;
      const unsigned mask = (reverse ? rows[i] : columns[j]) & order[index].incident[feature / 5];
      if (__ffs(mask) - 1 != (reverse ? j : i)) {
        return;
      }
      multiplicity = __popc(mask);
    }
    CudaContact out{};
    bool edges, closed_face, any_closed;
    if (!feature_points(c, feature, faces, out, edges, closed_face, any_closed)) {
      return;
    }
    if (defer && !g.external && !(closed_face && !edges) && crosses(out, p, old)) {
      crossing[atomicAdd(&crossing_num, 1)] = short(item);
      return;
    }
    Vec layer_normal{};
    if (g.layer_order && !any_closed) {
      const CudaFace &f = faces[g.layer_order < 0 ? c.a : c.b];
      const Vec n = unit(cross(p[f.v[1]] - p[f.v[0]], p[f.v[2]] - p[f.v[0]]));
      layer_normal = n * ((g.layer_order < 0) == (feature % 5 != 1) ? -1.0 : 1.0);
    }
    if (find_feature(out, p, old, normals, masses, meta, g, edges, closed_face,
                     any_closed, c.covered, layer_normal)) {
      /* Hits past the end are counted but not kept, so the caller can tell. */
      const unsigned long long slot = atomicAdd(count, 1ull);
      if (slot < capacity) {
        const int a = faces[c.a].area_weight, b = faces[c.b].area_weight;
        out.area_weight = any_closed && !c.covered && !g.external && !g.self ? 32 :
                          edges ? max(1, (a * b + 16) / 32) : (feature % 5 == 0 ? a : b);
        if (!g.external && !g.self && !any_closed && !edges &&
            fmin(-out.weights[1], fmin(-out.weights[2], -out.weights[3])) <= 1e-9)
        {
          out.area_weight = max(1, out.area_weight / 2);
        }
        if (c.covered && !edges && masses[out.vertex[0]] == 0) {
          out.denominator = fmax(masses[out.vertex[1]],
                                 fmax(masses[out.vertex[2]], masses[out.vertex[3]]));
        }
        if (out.pinch_depth == 0) {
          out.area_weight *= multiplicity;
        }
        out.group = pair.group;
        out.face_a = c.a;
        out.face_b = c.b;
        out.feature = feature;
        found[slot] = out;
      }
    }
  };
  const int items = listed_num * face_pair_features;
  for (int item = threadIdx.x; item < items; item += blockDim.x) {
    /* Keep point/face tests together and edge tests together so a warp
     * rarely takes both paths. Preserve the feature index used to break ties. */
    const int points = listed_num * 6;
    if (item < points) {
      /* A closed collider has a signed point test in only one direction. */
      const int reverse = item >= listed_num * 3;
      const int point = item - reverse * listed_num * 3;
      test(point / 3 * face_pair_features + point % 3 * 5 + reverse, true);
    }
    else {
      const int edge = item - points;
      test(edge / 9 * face_pair_features + (edge % 9) / 3 * 5 + 2 + edge % 3, true);
    }
  }
  __syncthreads();
  for (int k = threadIdx.x; k < crossing_num; k += blockDim.x) {
    test(crossing[k], false);
  }
  /* The next pair reuses the lists. */
  __syncthreads();
}

}  // namespace

/* Match mul_m4_v3 in the Collision modifier before converting to metres.
 * The trajectory between these two samples is linear even for rotations. */
static __device__ Vec collider_point(const float *v, const CudaColliderPose &pose)
{
  const auto &m = pose.matrix;
  double p[3];
  for (int j = 0; j < 3; j++) {
    p[j] = (m[0][j] * v[0] + m[1][j] * v[1] + m[2][j] * v[2] + m[3][j]) * pose.scale;
  }
  return {p[0], p[1], p[2]};
}

extern "C" __global__ void xpbd_contact_motion(const float *local,
                                               const Vec *from,
                                               const Vec *to,
                                               Vec *previous,
                                               Vec *current,
                                               CudaColliderMotion pose,
                                               int count)
{
  const int i = blockIdx.x * blockDim.x + threadIdx.x;
  if (i < count) {
    const Vec a = local ? collider_point(local + 3 * i, pose.from) : from[i];
    const Vec b = local ? collider_point(local + 3 * i, pose.to) : to[i];
    if (pose.sparse && a.x == b.x && a.y == b.y && a.z == b.z) {
      previous[i] = current[i] = a;
      return;
    }
    previous[i] = a * (1.0 - pose.start) + b * pose.start;
    current[i] = a * (1.0 - pose.end) + b * pose.end;
  }
}

extern "C" __global__ void xpbd_contact_prepare(const CudaPositions p,
                                                const CudaPositions old,
                                                const CudaFace *faces,
                                                CudaBounds *boxes,
                                                Vec *face_normals,
                                                int count)
{
  const int i = blockIdx.x * blockDim.x + threadIdx.x;
  if (i >= count) {
    return;
  }
  const CudaFace &f = faces[i];
  Vec lo = p[f.v[0]], hi = lo;
  for (int k = 0; k < 3; k++) {
    lo = lower(lo, lower(p[f.v[k]], old[f.v[k]]));
    hi = upper(hi, upper(p[f.v[k]], old[f.v[k]]));
  }
  boxes[i] = {lo, hi};
  face_normals[i] = f.closed ? cross(p[f.v[1]] - p[f.v[0]], p[f.v[2]] - p[f.v[0]]) : Vec{};
}

extern "C" __global__ void xpbd_contact_normals(
    const Vec *face_normals, const int *offsets, const int *refs, Vec *normals, int count)
{
  const int i = blockIdx.x * blockDim.x + threadIdx.x;
  if (i >= count) {
    return;
  }
  Vec n{};
  for (int j = offsets[i]; j < offsets[i + 1]; j++) {
    n = n + face_normals[refs[j]];
  }
  normals[i] = unit(n);
}

/** The box around each tile's faces, from a lane per face. Launch whole warps. */
extern "C" __global__ void xpbd_contact_tiles(const CudaBounds *boxes,
                                              const CudaTile *tiles,
                                              const CudaTileFace *order,
                                              CudaBounds *bounds,
                                              int count)
{
  const int index = blockIdx.x * blockDim.x + threadIdx.x;
  const int t = index / cuda_contact_tile, lane = index % cuda_contact_tile;
  /* A second reduction over contiguous tile bounds builds the coarse level.
   * Keep whole warps active through the shuffles, including the last partial run. */
  const int first = t * cuda_contact_tile;
  const int output_count = tiles ? count : (count + cuda_contact_tile - 1) / cuda_contact_tile;
  CudaTile tile{};
  if (t < output_count) {
    tile = tiles ? tiles[t] : CudaTile{first, min(cuda_contact_tile, count - first)};
  }
  /* Lanes past the end of a tile repeat its first face, which leaves the box unchanged. */
  CudaBounds box{};
  if (tile.size > 0) {
    const int i = tile.first + (lane < tile.size ? lane : 0);
    box = boxes[order ? order[i].id : i];
  }
  for (int offset = cuda_contact_tile / 2; offset > 0; offset /= 2) {
    CudaBounds other;
    other.low.x = __shfl_xor_sync(0xffffffffu, box.low.x, offset, cuda_contact_tile);
    other.low.y = __shfl_xor_sync(0xffffffffu, box.low.y, offset, cuda_contact_tile);
    other.low.z = __shfl_xor_sync(0xffffffffu, box.low.z, offset, cuda_contact_tile);
    other.high.x = __shfl_xor_sync(0xffffffffu, box.high.x, offset, cuda_contact_tile);
    other.high.y = __shfl_xor_sync(0xffffffffu, box.high.y, offset, cuda_contact_tile);
    other.high.z = __shfl_xor_sync(0xffffffffu, box.high.z, offset, cuda_contact_tile);
    box.low = lower(box.low, other.low);
    box.high = upper(box.high, other.high);
  }
  if (t < output_count && lane == 0) {
    bounds[t] = box;
  }
}

/* Small surfaces have at most 128 tiles. One block owns the complete
 * pair, so reject separated bodies before enumerating any tile pairs.
 * Bound the swept tiles, never the positions from the last host read. */
extern "C" __global__ void xpbd_contact_small_pairs(const CudaBounds *bounds,
                                                    const CudaFacePairGroup *groups,
                                                    CudaTilePair *pairs,
                                                    unsigned *count,
                                                    unsigned capacity)
{
  const int index = blockIdx.x;
  const CudaFacePairGroup &g = groups[index];
  __shared__ CudaBounds a[cuda_contact_small_tiles], b[cuda_contact_small_tiles];
  const int lane = threadIdx.x;
  if (lane < g.tiles_a) {
    a[lane] = bounds[g.tile_a + lane];
  }
  if (lane < g.tiles_b) {
    b[lane] = bounds[g.tile_b + lane];
  }
  __syncthreads();
  /* Reduce the smaller set. Against the resulting box, one test per tile
   * on the other side rejects the whole row. */
  const bool swap = g.tiles_a > g.tiles_b;
  const CudaBounds *small = swap ? b : a;
  const int n = swap ? g.tiles_b : g.tiles_a;
  const int m = swap ? g.tiles_a : g.tiles_b;
  __shared__ CudaBounds row;
  if (lane < 32) {
    CudaBounds box = small[min(lane, n - 1)];
    for (int j = lane + 32; j < n; j += 32) {
      box.low = lower(box.low, small[j].low);
      box.high = upper(box.high, small[j].high);
    }
    for (int step = 16; step; step /= 2) {
      const Vec lo{__shfl_xor_sync(0xffffffffu, box.low.x, step),
                   __shfl_xor_sync(0xffffffffu, box.low.y, step),
                   __shfl_xor_sync(0xffffffffu, box.low.z, step)};
      const Vec hi{__shfl_xor_sync(0xffffffffu, box.high.x, step),
                   __shfl_xor_sync(0xffffffffu, box.high.y, step),
                   __shfl_xor_sync(0xffffffffu, box.high.z, step)};
      box.low = lower(box.low, lo);
      box.high = upper(box.high, hi);
    }
    if (lane == 0) {
      row = box;
    }
  }
  __syncthreads();
  if (lane >= m) {
    return;
  }
  const CudaBounds tile = swap ? a[lane] : b[lane];
  if (!overlaps(row, tile, g.broad_margin)) {
    return;
  }
  for (int j = 0; j < n; j++) {
    if (overlaps(tile, small[j], g.broad_margin)) {
      const unsigned slot = atomicAdd(count, 1u);
      if (slot < capacity) {
        pairs[slot] = {index, swap ? lane : j, swap ? j : lane};
      }
    }
  }
}

/** List overlapping tile pairs. Reject entire runs on large meshes. */
extern "C" __global__ void xpbd_contact_broad(const CudaBounds *bounds,
                                              const CudaBounds *coarse,
                                              CudaCandidateRun *candidates,
                                              int reuse,
                                              const CudaFacePairGroup *groups,
                                              const int *pair_offsets,
                                              int group_count,
                                              CudaTilePair *pairs,
                                              unsigned *pair_count,
                                              unsigned pair_capacity)
{
  const int i = blockIdx.x * blockDim.x + threadIdx.x;
  if (i >= pair_offsets[group_count]) {
    return;
  }
  int lo = 0, hi = group_count - 1;
  while (lo < hi) {
    const int mid = (lo + hi + 1) / 2;
    if (pair_offsets[mid] <= i) {
      lo = mid;
    }
    else {
      hi = mid - 1;
    }
  }
  const CudaFacePairGroup &g = groups[lo];
  const int local = i - pair_offsets[lo];
  int a, begin, end;
  if (g.tiles_b >= cuda_contact_coarse_threshold) {
    const int first = g.tile_b / cuda_contact_tile;
    const int runs = (g.tile_b + g.tiles_b - 1) / cuda_contact_tile - first + 1;
    a = local / runs;
    const int run = first + local % runs;
    /* Global runs may straddle collider boundaries. Never emit a pair from
     * the neighboring group, even when it contributed to this coarse box. */
    begin = max(0, run * cuda_contact_tile - g.tile_b);
    end = min(g.tiles_b, (run + 1) * cuda_contact_tile - g.tile_b);
    const CudaBounds tile = bounds[g.tile_a + a];
    if (candidates) {
      CudaCandidateRun &saved = candidates[i];
      /* The collider has not moved on a cache hit. The complete trajectory
       * of each cloth point is inside its swept tile. Recheck exact bounds
       * for every retained pair before emitting it, even on a hit. */
      if (!reuse || tile.low.x < saved.envelope.low.x || tile.low.y < saved.envelope.low.y ||
          tile.low.z < saved.envelope.low.z || tile.high.x > saved.envelope.high.x ||
          tile.high.y > saved.envelope.high.y || tile.high.z > saved.envelope.high.z)
      {
        const double r = g.broad_margin * 0.05;
        const Vec pad{r, r, r};
        const CudaBounds box{tile.low - pad, tile.high + pad};
        unsigned mask = 0;
        if (overlaps(box, coarse[run], g.broad_margin)) {
          for (int b = begin; b < end; b++) {
            if (overlaps(box, bounds[g.tile_b + b], g.broad_margin)) {
              mask |= 1u << (b - begin);
            }
          }
        }
        saved = {box, mask};
      }
      for (unsigned mask = saved.mask; mask; mask &= mask - 1) {
        const int b = begin + __ffs(mask) - 1;
        if (overlaps(tile, bounds[g.tile_b + b], g.broad_margin)) {
          const unsigned slot = atomicAdd(pair_count, 1u);
          if (slot < pair_capacity) {
            pairs[slot] = {lo, a, b};
          }
        }
      }
      return;
    }
    if (!overlaps(tile, coarse[run], g.broad_margin)) {
      return;
    }
    if (g.self) {
      begin = max(a, begin);
    }
  }
  else {
    a = local / g.tiles_b;
    begin = local % g.tiles_b;
    end = begin + 1;
    if (g.self && a > begin) {
      return;
    }
  }
  for (int b = begin; b < end; b++) {
    if (overlaps(bounds[g.tile_a + a], bounds[g.tile_b + b], g.broad_margin)) {
      const unsigned slot = atomicAdd(pair_count, 1u);
      if (slot < pair_capacity) {
        pairs[slot] = {lo, a, b};
      }
    }
  }
}

/** Search the listed tile pairs, a block per pair, with as many blocks as fill the device. */
extern "C" __global__ void xpbd_contact_find(const CudaPositions p,
                                             const CudaPositions old,
                                             const double *masses,
                                             const CudaPointMeta *meta,
                                             const CudaFace *faces,
                                             const CudaTileFace *order,
                                             const CudaBounds *boxes,
                                             const Vec *normals,
                                             const CudaFacePairGroup *groups,
                                             const CudaTilePair *pairs,
                                             const unsigned *pair_count,
                                             unsigned pair_capacity,
                                             CudaContact *found,
                                             unsigned long long *count,
                                             unsigned capacity)
{
  const unsigned listed = min(*pair_count, pair_capacity);
  for (unsigned i = blockIdx.x; i < listed; i += gridDim.x) {
    search_tiles(
        p, old, masses, meta, faces, order, boxes, normals, groups, pairs[i], found, count, capacity);
  }
}

/**
 * The deepest pinch per point and collider. Also records the most hits and tile pairs any search
 * found, and whether this one found more than it kept.
 */
extern "C" __global__ void xpbd_contact_pinch(const CudaContact *contacts,
                                              const unsigned long long *count,
                                              unsigned capacity,
                                              const unsigned *pair_count,
                                              unsigned pair_capacity,
                                              const CudaFacePairGroup *groups,
                                              int vertices,
                                              unsigned long long *depths,
                                              unsigned long long *stats)
{
  const unsigned long long total = *count;
  if (blockIdx.x == 0 && threadIdx.x == 0) {
    const unsigned listed = *pair_count;
    atomicMax(&stats[0], total);
    atomicMax(&stats[1], (unsigned long long)listed);
    if (total > capacity || listed > pair_capacity) {
      stats[2] = 1;
    }
  }
  const unsigned kept = unsigned(min(total, (unsigned long long)capacity));
  for (unsigned i = blockIdx.x * blockDim.x + threadIdx.x; i < kept; i += gridDim.x * blockDim.x) {
    const CudaContact &c = contacts[i];
    if (c.pinch_depth != 0) {
      atomicMax(&depths[pinch_slot(c, groups, vertices)], ordered_depth(c.pinch_depth));
    }
  }
}

/** Of the pinches at the deepest depth, keep the first in the CPU's order. */
extern "C" __global__ void xpbd_contact_pick(const CudaContact *contacts,
                                             const unsigned long long *count,
                                             unsigned capacity,
                                             const CudaFacePairGroup *groups,
                                             int vertices,
                                             const unsigned long long *depths,
                                             unsigned long long *ties)
{
  const unsigned kept = unsigned(min(*count, (unsigned long long)capacity));
  for (unsigned i = blockIdx.x * blockDim.x + threadIdx.x; i < kept; i += gridDim.x * blockDim.x) {
    const CudaContact &c = contacts[i];
    if (c.pinch_depth != 0) {
      const size_t slot = pinch_slot(c, groups, vertices);
      if (ordered_depth(c.pinch_depth) == depths[slot]) {
        atomicMin(&ties[slot], hit_key(c));
      }
    }
  }
}

/** Project each kept contact and add its share to each point's sum, as fixed point. */
extern "C" __global__ void xpbd_contact_project(const CudaPositions pos,
                                                const CudaPositions previous,
                                                const double *masses,
                                                CudaContact *contacts,
                                                const unsigned long long *count,
                                                unsigned capacity,
                                                const CudaFacePairGroup *groups,
                                                int vertices,
                                                const unsigned long long *ties,
                                                int particles,
                                                unsigned long long *sums,
                                                int *counts,
                                                const int *supports,
                                                int *next)
{
  const unsigned kept = unsigned(min(*count, (unsigned long long)capacity));
  for (unsigned i = blockIdx.x * blockDim.x + threadIdx.x; i < kept; i += gridDim.x * blockDim.x) {
    CudaContact &c = contacts[i];
    if (c.pinch_depth != 0 && ties[pinch_slot(c, groups, vertices)] != hit_key(c)) {
      continue;
    }
    Vec p[4], old[4];
    for (int j = 0; j < 4; j++) {
      p[j] = pos[c.vertex[j]];
      old[j] = previous[c.vertex[j]];
    }
    const Vec delta = sep(p, c.weights);
    const double depth = fmax(0.0, c.share * (c.clearance - dot(delta, c.normal)));
    if (depth == 0 && c.load == 0) {
      continue;
    }
    Vec motion = delta - sep(old, c.weights);
    const int kind = c.feature % 5;
    const int face = supports && kind < 2 && c.share == 1.0 ?
                         (kind == 0 ? c.face_b : c.face_a) + 1 : 0;
    if (face && supports[c.vertex[0]] == face) {
      double anchor[4];
      if (face_weights(old, anchor) &&
          dot(sep(old, anchor), sep(old, anchor)) <= 1.21 * c.clearance * c.clearance)
      {
        motion = sep(p, anchor);
      }
    }
    const Vec slip = motion - c.normal * dot(motion, c.normal);
    const Vec trial = c.tangent - slip;
    const double length = sqrt(dot(trial, trial));
    c.load += depth;
    const double limit = c.friction * c.load;
    const double threshold = groups[c.group].static_friction * c.load;
    if (face && next && threshold > 0 && length <= threshold) {
      atomicMax(&next[c.vertex[0]], face);
    }
    const Vec tangent = length > threshold ? trial * (limit / length) : trial;
    const Vec step = c.normal * depth + (tangent - c.tangent);
    c.tangent = tangent;
    if (!(dot(step, step) > 0)) {
      continue;
    }
    for (int j = 0; j < 4; j++) {
      const int v = c.vertex[j];
      if (v >= particles || masses[v] == 0 || !(fabs(c.weights[j]) > 1e-12)) {
        continue;
      }
      const Vec d = step * (masses[v] * c.weights[j] / c.denominator);
      atomicAdd(&sums[3 * size_t(v)], fixed(d.x) * c.area_weight);
      atomicAdd(&sums[3 * size_t(v) + 1], fixed(d.y) * c.area_weight);
      atomicAdd(&sums[3 * size_t(v) + 2], fixed(d.z) * c.area_weight);
      atomicAdd(&counts[v], c.area_weight);
    }
  }
}

/** Move each point by the mean of its corrections, and clear the sums for the next sweep. */
extern "C" __global__ void xpbd_contact_apply(
    Vec *pos, const CudaPointMeta *meta, unsigned long long *sums, int *counts, int particles)
{
  const int v = blockIdx.x * blockDim.x + threadIdx.x;
  if (v >= particles || counts[v] == 0) {
    return;
  }
  const double fixed_unit = 1.0 / cuda_contact_fixed_scale;
  const Vec sum{double((long long)sums[3 * size_t(v)]) * fixed_unit,
                double((long long)sums[3 * size_t(v) + 1]) * fixed_unit,
                double((long long)sums[3 * size_t(v) + 2]) * fixed_unit};
  Vec d = sum * (1.0 / counts[v]);
  sums[3 * size_t(v)] = sums[3 * size_t(v) + 1] = sums[3 * size_t(v) + 2] = 0;
  counts[v] = 0;
  const double len = sqrt(dot(d, d));
  if (meta[v].clamp > 0 && len > meta[v].clamp) {
    d = d * (meta[v].clamp / len);
  }
  pos[v] = pos[v] + d;
}
