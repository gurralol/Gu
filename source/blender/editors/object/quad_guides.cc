/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include <algorithm>
#include <array>
#include <cmath>
#include <functional>
#include <limits>
#include <map>
#include <queue>

#include "BLI_math_geom_c.hh"
#include "BLI_math_vector.hh"
#include "BLI_span.hh"

#include "quad_remesh.hh"

namespace blender::ed::object::quad {

namespace {

constexpr double infinity = std::numeric_limits<double>::infinity();

struct Projection {
  double3 point;
  double distance = infinity;
};

static Projection closest_on_stroke(const double3 &point, const Span<float3> stroke)
{
  Projection best;
  for (int i = 1; i < stroke.size(); i++) {
    const double3 a(stroke[i - 1]);
    const double3 edge = double3(stroke[i]) - a;
    const double length_sq = math::length_squared(edge);
    if (length_sq == 0) {
      continue;
    }
    const double t = std::clamp(math::dot(point - a, edge) / length_sq, 0.0, 1.0);
    const double3 closest = a + edge * t;
    const double d = math::distance(point, closest);
    if (d < best.distance) {
      best = {closest, d};
    }
  }
  return best;
}

using Adjacency = std::vector<std::vector<int>>;

static std::vector<int> components(const Adjacency &neighbors)
{
  std::vector<int> component(neighbors.size(), -1);
  std::vector<int> pending;
  for (const int seed : IndexRange(neighbors.size())) {
    if (component[seed] != -1) {
      continue;
    }
    pending.push_back(seed);
    component[seed] = seed;
    while (!pending.empty()) {
      const int i = pending.back();
      pending.pop_back();
      for (const int j : neighbors[i]) {
        if (component[j] == -1) {
          component[j] = seed;
          pending.push_back(j);
        }
      }
    }
  }
  return component;
}

/* Choose the component by surface distance. A vertex of the opposite sheet
 * may be closer than any of the four corners of the quad under the stroke. */
static int closest_component(const Result &result, const Span<int> component, const float3 &point)
{
  if (std::all_of(component.begin(), component.end(), [&](int i) { return i == component[0]; })) {
    return component[0];
  }
  float best = std::numeric_limits<float>::infinity();
  int nearest = -1;
  for (const int4 &face : result.faces) {
    for (int j = 1; j <= 2; j++) {
      float3 p;
      closest_on_tri_to_point_v3(p,
                                 point,
                                 result.positions[face[0]],
                                 result.positions[face[j]],
                                 result.positions[face[j + 1]]);
      const float d = math::distance_squared(p, point);
      if (d < best) {
        best = d;
        nearest = component[face[0]];
      }
    }
  }
  return nearest;
}

/* Follow edges rather than pulling every nearby vertex onto the stroke.
 * Penalize both detours and distance to the guide. */
static bool fit_row(const Span<float3> positions,
                    const Adjacency &neighbors,
                    const Span<int> component,
                    const int part,
                    const int axis,
                    const Span<float3> stroke,
                    const float strength,
                    const std::atomic_bool &cancel,
                    std::map<int, float3> &updates)
{
  const auto closest_vertex = [&](const float3 &point) {
    int nearest = -1;
    double best = infinity;
    for (const int i : positions.index_range()) {
      if (component[i] != part || (axis >= 0 && positions[i][axis] < 0)) {
        continue;
      }
      const double d = math::distance_squared(double3(point), double3(positions[i]));
      if (d < best) {
        nearest = i;
        best = d;
      }
    }
    return nearest;
  };

  const int start = closest_vertex(stroke.first());
  const int end = closest_vertex(stroke.last());
  if (start < 0 || end < 0) {
    return false;
  }
  if (start == end) {
    /* Split a closed stroke into two arcs. A dab shorter than one output edge
     * has no row to align and is safe to ignore. */
    if (stroke.size() > 2) {
      const int mid = stroke.size() / 2;
      if (closest_vertex(stroke[mid]) != start) {
        return fit_row(positions, neighbors, component, part, axis, stroke.take_front(mid + 1),
                       strength, cancel, updates) &&
               fit_row(positions, neighbors, component, part, axis, stroke.drop_front(mid),
                       strength, cancel, updates);
      }
    }
    return true;
  }
  std::vector<double> cost(positions.size(), infinity);
  std::vector<int> previous(positions.size(), -1);
  std::vector<Projection> projected(positions.size());
  using Entry = std::pair<double, int>;
  std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> queue;
  cost[start] = 0;
  projected[start] = closest_on_stroke(double3(positions[start]), stroke);
  queue.emplace(0, start);
  while (!queue.empty()) {
    if (cancel) {
      return false;
    }
    const auto [penalty, i] = queue.top();
    queue.pop();
    if (i == end) {
      break;
    }
    if (penalty != cost[i]) {
      continue;
    }
    for (const int j : neighbors[i]) {
      if (axis >= 0 && positions[j][axis] < 0) {
        continue;
      }
      if (projected[j].distance == infinity) {
        projected[j] = closest_on_stroke(double3(positions[j]), stroke);
      }
      const double d = penalty + math::distance(double3(positions[i]), double3(positions[j])) +
                       projected[j].distance;
      if (d < cost[j]) {
        cost[j] = d;
        previous[j] = i;
        queue.emplace(d, j);
      }
    }
  }
  if (previous[end] == -1) {
    return false;
  }
  for (int i = end; i != -1; i = previous[i]) {
    const double3 p(positions[i]);
    double shortest = infinity;
    for (const int j : neighbors[i]) {
      shortest = std::min(shortest, math::distance(p, double3(positions[j])));
    }
    /* Constrain motion by the incident edges to avoid collapsing a short row. */
    const double t = std::min(double(strength),
                              0.35 * shortest / std::max(projected[i].distance, 1e-12));
    updates[i] = float3(p + t * (projected[i].point - p));
  }
  return true;
}

}  // namespace

std::string fit_guides(const Options &options, Result &result, const std::atomic_bool &cancel)
{
  /* At full strength the solver uses its own curve constraints. */
  if (options.guides.empty() || options.strength <= 0 || options.strength >= 1) {
    return {};
  }
  const int axis = options.symmetry;
  if (axis < -1 || axis > 2 || result.positions.empty() || result.faces.empty()) {
    return "Invalid guide fitting surface";
  }
  Adjacency neighbors(result.positions.size());
  for (const int4 &face : result.faces) {
    if (cancel) {
      return "Quad remeshing canceled";
    }
    for (int j = 0; j < 4; j++) {
      const int a = face[j], b = face[(j + 1) % 4];
      if (a < 0 || b < 0 || a >= int(neighbors.size()) || b >= int(neighbors.size())) {
        return "Invalid guide fitting topology";
      }
      neighbors[a].push_back(b);
      neighbors[b].push_back(a);
    }
  }
  const std::vector<int> component = components(neighbors);
  std::vector<int> mirror;
  if (axis >= 0) {
    /* Establish pairs once before moving any row. A seam sample is its own
     * partner and stays exactly on the mirror plane. */
    std::map<std::array<float, 3>, int> lookup;
    for (const int i : IndexRange(result.positions.size())) {
      const float3 &p = result.positions[i];
      if (p[axis] < 0) {
        lookup.emplace(std::array{p.x, p.y, p.z}, i);
      }
    }
    mirror.resize(result.positions.size(), -1);
    for (const int i : IndexRange(result.positions.size())) {
      float3 p = result.positions[i];
      if (p[axis] > 0) {
        p[axis] = -p[axis];
        const auto match = lookup.find({p.x, p.y, p.z});
        if (match == lookup.end()) {
          return "Cannot match mirrored vertices for guide fitting";
        }
        mirror[i] = match->second;
      }
    }
  }

  for (std::vector<float3> stroke : options.guides) {
    if (cancel) {
      return "Quad remeshing canceled";
    }
    if (stroke.size() < 2) {
      continue;
    }
    if (axis >= 0) {
      for (float3 &p : stroke) {
        p[axis] = std::abs(p[axis]);
      }
    }
    const int part = closest_component(result, component, stroke.front());
    std::map<int, float3> updates;
    if (!fit_row(result.positions,
                 neighbors,
                 component,
                 part,
                 axis,
                 stroke,
                 options.strength,
                 cancel,
                 updates))
    {
      return cancel ? "Quad remeshing canceled" : "Guide does not span a connected row";
    }
    for (auto &[i, p] : updates) {
      if (axis >= 0) {
        if (mirror[i] == -1) {
          p[axis] = 0;
        }
        else {
          float3 reflected = p;
          reflected[axis] = -reflected[axis];
          result.positions[mirror[i]] = reflected;
        }
      }
      result.positions[i] = p;
    }
  }
  return {};
}

}  // namespace blender::ed::object::quad
