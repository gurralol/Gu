/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include <algorithm>
#include <climits>
#include <cmath>
#include <memory>

#include "quad_remesh.hh"

#include "BLI_array.hh"
#include "BLI_kdopbvh.hh"
#include "BLI_map.hh"
#include "BLI_math_geom_c.hh"
#include "BLI_math_vector.hh"
#include "BLI_set.hh"

namespace blender::ed::object::quad {

namespace {

struct Component {
  int borders = 0;
  int64_t euler = 0;
  bool inverted = false;

  auto operator<=>(const Component &) const = default;
};

struct Spoke {
  int uses = 0;
  int outgoing = -1;
};

/* Build the incident face list once. Reuse a single vertex-indexed scratch array for each
 * one-ring, so dense sculpt inputs need neither a hash table nor a sort of all edges. */
template<typename Face>
static std::string topology(const std::vector<float3> &positions,
                            const std::vector<Face> &faces,
                            const std::atomic_bool &cancel,
                            std::vector<Component> &components)
{
  constexpr int size = Face::type_length;
  if (cancel) {
    return "Quad remeshing canceled";
  }
  if (positions.empty() || faces.empty()) {
    return "Mesh has no surface faces";
  }
  if (positions.size() > INT_MAX || faces.size() > INT_MAX / size) {
    return "Mesh has too many vertices or corners for quad remeshing";
  }
  const int verts_num = int(positions.size());
  for (const float3 &p : positions) {
    if (!std::isfinite(p.x) || !std::isfinite(p.y) || !std::isfinite(p.z)) {
      return "Mesh contains a non-finite vertex position";
    }
  }

  Array<int> first(verts_num, -1);
  Array<int> next(faces.size() * size);
  for (const int f : IndexRange(faces.size())) {
    if (cancel) {
      return "Quad remeshing canceled";
    }
    const Face &face = faces[f];
    for (int i = 0; i < size; i++) {
      const int v = face[i];
      if (v < 0 || v >= verts_num) {
        return "Mesh face references a missing vertex";
      }
      for (int j = 0; j < i; j++) {
        if (face[j] == v) {
          return "Mesh has a repeated vertex in a face";
        }
      }
      next[f * size + i] = first[v];
      first[v] = f * size + i;
    }
    const double3 a(positions[face[0]]);
    const double3 b(positions[face[1]]);
    const double3 c(positions[face[2]]);
    if constexpr (size == 3) {
      if (math::length_squared(math::cross(b - a, c - a)) == 0) {
        return "Remove zero-area triangles before quad remeshing";
      }
    }
    else {
      /* Match the four signed corner tests in tools/quad_remesh/measure.py. */
      const double3 d(positions[face[3]]);
      const double3 normal = math::cross(c - a, d - b);
      if (math::dot(normal, math::cross(b - a, c - b)) <= 0 ||
          math::dot(normal, math::cross(c - b, d - c)) <= 0 ||
          math::dot(normal, math::cross(d - c, a - d)) <= 0 ||
          math::dot(normal, math::cross(a - d, b - a)) <= 0)
      {
        return "Quad remeshing produced a folded or collapsed face";
      }
    }
  }

  Array<Spoke> spokes(verts_num, Spoke{});
  Array<bool> visited(verts_num, false);
  Array<int> border_next(verts_num, -1);
  std::vector<int> stack, neighbors, border;
  for (const int seed : IndexRange(verts_num)) {
    if (visited[seed]) {
      continue;
    }
    if (first[seed] == -1) {
      return "Remove loose vertices before quad remeshing";
    }
    visited[seed] = true;
    stack.push_back(seed);
    int64_t vertices = 0, degrees = 0, corners = 0;
    double volume = 0;
    const double3 origin(positions[seed]);
    border.clear();
    while (!stack.empty()) {
      if (cancel) {
        return "Quad remeshing canceled";
      }
      const int v = stack.back();
      stack.pop_back();
      neighbors.clear();
      int incident = 0;
      for (int i = first[v]; i != -1; i = next[i]) {
        incident++;
        const Face &face = faces[i / size];
        if (i % size == 0) {
          /* A consistently wound, closed component can still be inside out. */
          const double3 a = double3(positions[v]) - origin;
          for (int j = 1; j + 1 < size; j++) {
            const double3 b = double3(positions[face[j]]) - origin;
            const double3 c = double3(positions[face[j + 1]]) - origin;
            volume += math::dot(a, math::cross(b, c));
          }
        }
        const int from = face[(i + (size - 1)) % size];
        const int to = face[(i + 1) % size];
        if (spokes[from].uses++ == 0) {
          neighbors.push_back(from);
        }
        if (spokes[to].uses++ == 0) {
          neighbors.push_back(to);
        }
        spokes[to].outgoing = (spokes[to].outgoing == -1) ? i : -2;
      }

      int start = first[v];
      for (const int n : neighbors) {
        const Spoke &edge = spokes[n];
        if (edge.uses > 2) {
          return "Mesh has a non-manifold edge shared by more than two faces";
        }
        if (edge.uses == 2 && edge.outgoing < 0) {
          return "Mesh has inconsistent face winding";
        }
        if (edge.uses == 1 && edge.outgoing >= 0) {
          if (border_next[v] != -1) {
            return "Mesh has a branching open border";
          }
          border.push_back(v);
          border_next[v] = n;
          start = edge.outgoing;
        }
        if (!visited[n]) {
          visited[n] = true;
          stack.push_back(n);
        }
      }

      /* A manifold vertex has one fan, either a cycle or a chain from border to border.
       * Edge incidence alone misses two otherwise closed shells joined at one vertex. */
      int i = start;
      int fan_size = 0;
      do {
        const int from = faces[i / size][(i + (size - 1)) % size];
        i = spokes[from].outgoing;
        fan_size++;
      } while (i != -1 && i != start);
      if (fan_size != incident) {
        return "Mesh has disconnected face fans at a vertex";
      }
      if (incident == 2 && border_next[v] == -1) {
        const int j = next[start];
        if (size == 3 ||
            faces[start / size][(start + 2) % size] == faces[j / size][(j + 2) % size])
        {
          return "Mesh contains duplicate faces";
        }
      }
      for (const int n : neighbors) {
        spokes[n] = {};
      }
      vertices++;
      degrees += neighbors.size();
      corners += incident;
    }

    Component part;
    part.euler = vertices - degrees / 2 + corners / size;
    part.inverted = border.empty() && volume < 0;
    for (const int v : border) {
      if (border_next[v] == -1) {
        continue;
      }
      part.borders++;
      int i = v;
      do {
        const int n = border_next[i];
        if (n == -1) {
          return "Mesh has a broken open border";
        }
        border_next[i] = -1;
        i = n;
      } while (i != v);
    }
    components.push_back(part);
  }
  std::sort(components.begin(), components.end());
  return {};
}

/* Preserve winding when choosing a canonical starting corner. */
static int4 face_key(const int4 &f)
{
  int i = 0;
  for (int j = 1; j < 4; j++) {
    if (f[j] < f[i]) {
      i = j;
    }
  }
  return int4(f[i], f[(i + 1) % 4], f[(i + 2) % 4], f[(i + 3) % 4]);
}

static std::string check_symmetry(const Result &result, const int axis, const std::atomic_bool &cancel)
{
  if (axis < 0 || axis > 2) {
    return "Invalid symmetry axis";
  }
  /* The mirror is exact. A point on the plane must be its own unique counterpart. */
  Map<float3, int> indices;
  indices.reserve(result.positions.size());
  for (const int v : IndexRange(result.positions.size())) {
    if (!indices.add(result.positions[v], v)) {
      return "Symmetry produced duplicate vertices or an unwelded seam";
    }
  }
  Array<int> mirror(result.positions.size());
  for (const int v : mirror.index_range()) {
    float3 p = result.positions[v];
    p[axis] = -p[axis];
    mirror[v] = indices.lookup_default(p, -1);
    if (mirror[v] == -1) {
      return "Symmetry produced unmatched vertices";
    }
  }
  Set<int4> faces;
  faces.reserve(result.faces.size());
  for (const int4 &f : result.faces) {
    faces.add(face_key(f));
  }
  for (const int4 &f : result.faces) {
    if (cancel) {
      return "Quad remeshing canceled";
    }
    bool positive = false, negative = false;
    for (int i = 0; i < 4; i++) {
      const float x = result.positions[f[i]][axis];
      positive |= x > 0;
      negative |= x < 0;
    }
    if (positive == negative) {
      return "A quad crosses or lies on the symmetry plane";
    }
    const int4 reflected(mirror[f[3]], mirror[f[2]], mirror[f[1]], mirror[f[0]]);
    if (!faces.contains(face_key(reflected))) {
      return "Symmetry produced unmatched faces";
    }
  }
  return {};
}

struct OverlapTest {
  const Result &result;
  const std::atomic_bool &cancel;
  bool found = false;
};

static bool triangles_intersect(const float3 a[3], const float3 b[3])
{
  float3 start, end;
  if (isect_tri_tri_v3(a[0], a[1], a[2], b[0], b[1], b[2], start, end)) {
    return true;
  }
  /* The 3D predicate explicitly excludes coplanar triangles. */
  const double3 origin(a[0]);
  const double3 normal = math::cross(double3(a[1]) - origin, double3(a[2]) - origin);
  for (int i = 0; i < 3; i++) {
    if (math::dot(normal, double3(b[i]) - origin) != 0) {
      return false;
    }
  }
  const int axis = math::dominant_axis(normal);
  auto project = [axis](const float3 &p) { return float2(p[(axis + 1) % 3], p[(axis + 2) % 3]); };
  return isect_tri_tri_v2(
      project(a[0]), project(a[1]), project(a[2]), project(b[0]), project(b[1]), project(b[2]));
}

static bool overlap(void *userdata, int i, int j, int /*thread*/)
{
  auto &test = *static_cast<OverlapTest *>(userdata);
  if (test.found || test.cancel) {
    return true;
  }
  if (i >= j) {
    return false;
  }
  const int4 &a = test.result.faces[i];
  const int4 &b = test.result.faces[j];
  /* As in the comparison tool, neighboring faces are allowed to touch. */
  for (int k = 0; k < 4; k++) {
    if (a[k] == b.x || a[k] == b.y || a[k] == b.z || a[k] == b.w) {
      return false;
    }
  }
  const std::vector<float3> &p = test.result.positions;
  for (int u = 1; u <= 2; u++) {
    const float3 tri_a[3] = {p[a[0]], p[a[u]], p[a[u + 1]]};
    for (int v = 1; v <= 2; v++) {
      const float3 tri_b[3] = {p[b[0]], p[b[v]], p[b[v + 1]]};
      if (triangles_intersect(tri_a, tri_b)) {
        test.found = true;
        return true;
      }
    }
  }
  return false;
}

static std::string check_intersections(const Result &result, const std::atomic_bool &cancel)
{
  std::unique_ptr<BVHTree, BVHTreeDeleter> tree(
      BLI_bvhtree_new(int(result.faces.size()), 0.0f, 4, 6));
  if (!tree) {
    return "Could not check the quad mesh for intersections";
  }
  const std::vector<float3> &p = result.positions;
  for (const int i : IndexRange(result.faces.size())) {
    if (cancel) {
      return "Quad remeshing canceled";
    }
    const int4 &f = result.faces[i];
    const float3 points[4] = {p[f.x], p[f.y], p[f.z], p[f.w]};
    BLI_bvhtree_insert(tree.get(), i, points[0], 4);
  }
  BLI_bvhtree_balance(tree.get());
  /* Serial callback with at most one hit per leaf. Never allocate an array of all pairs. */
  OverlapTest test{result, cancel};
  BLI_bvhtree_overlap_ex(tree.get(), tree.get(), nullptr, overlap, &test, 1, 0);
  if (cancel) {
    return "Quad remeshing canceled";
  }
  return test.found ? "Quad remeshing produced intersecting faces" : "";
}

}  // namespace

std::string validate_input(const Surface &surface, const std::atomic_bool &cancel)
{
  if (!surface.groups.empty() && surface.groups.size() != surface.triangles.size()) {
    return "Face Sets do not match the sculpt triangles";
  }
  std::vector<Component> components;
  return topology(surface.positions, surface.triangles, cancel, components);
}

std::string validate_output(const Surface &surface,
                            const Options &options,
                            const Result &result,
                            const std::atomic_bool &cancel)
{
  if (!result.error.empty()) {
    return result.error;
  }
  if (options.strict && (options.target <= 0 || result.faces.size() > size_t(options.target))) {
    return "Quad remeshing exceeded the strict face limit";
  }
  std::vector<Component> source, output;
  if (std::string error = topology(result.positions, result.faces, cancel, output); !error.empty()) {
    return error;
  }
  if (std::string error = topology(surface.positions, surface.triangles, cancel, source);
      !error.empty())
  {
    return error;
  }
  if (output.size() != source.size()) {
    return "Quad remeshing changed the number of connected parts";
  }
  if (output != source) {
    return "Quad remeshing changed a border, a through-hole or the mesh orientation";
  }
  if (options.symmetry != -1) {
    if (std::string error = check_symmetry(result, options.symmetry, cancel); !error.empty()) {
      return error;
    }
  }
  return check_intersections(result, cancel);
}

}  // namespace blender::ed::object::quad
