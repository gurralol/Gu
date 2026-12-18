/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include <algorithm>
#include <climits>
#include <cmath>

#include "quad_remesh.hh"

#include "BLI_array.hh"
#include "BLI_math_vector.hh"

namespace blender::ed::object::quad {

namespace {

struct Component {
  int borders = 0;
  int64_t euler = 0;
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
  return {};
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

}  // namespace blender::ed::object::quad
