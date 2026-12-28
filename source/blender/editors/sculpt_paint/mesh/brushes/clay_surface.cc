/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edsculpt
 */

#include "editors/sculpt_paint/mesh/brushes/brushes.hh"

#include <numbers>

#include "DNA_brush_types.h"
#include "DNA_mesh_types.h"
#include "DNA_object_types.h"
#include "DNA_scene_types.h"

#include "BKE_attribute.hh"
#include "BKE_mesh.hh"
#include "BKE_object_types.hh"
#include "BKE_paint_bvh.hh"
#include "BKE_subdiv_ccg.hh"

#include "BLI_math_matrix.hh"
#include "BLI_math_vector.hh"
#include "BLI_task.hh"

#include "PRF_profile.hh"

#include "editors/sculpt_paint/mesh/mesh_brush_common.hh"
#include "editors/sculpt_paint/mesh/sculpt_automask.hh"
#include "editors/sculpt_paint/mesh/sculpt_intern.hh"
#include "editors/sculpt_paint/paint_intern.hh"

#include "bmesh.hh"
#include "sculptgl_tip.hh"

namespace blender::ed::sculpt_paint::brushes::clay {

bool use_topology_island(const Paint &paint, const Object &object, const Brush &brush)
{
  return ELEM(brush.sculpt_brush_type, SCULPT_BRUSH_TYPE_CLAY, SCULPT_BRUSH_TYPE_CLAY_STRIPS) &&
         ELEM(brush.sculpt_settings.profile, SCULPT_FORM_STANDARD, SCULPT_FORM_SCULPTGL_CLAY) &&
         ((brush.mesh_automasking_settings->flags | paint.mesh_automasking_settings->flags) &
          BRUSH_AUTOMASKING_TOPOLOGY) &&
         auto_mask::is_enabled(paint, object, &brush);
}

struct Sample {
  float3 normal = float3(0);
  float3 offset = float3(0);
  float weight = 0.0f;
};

static float3 hit_normal(const Depsgraph &depsgraph, const Object &object)
{
  const SculptSession &ss = *object.runtime->sculpt_session;
  switch (bke::object::pbvh_get(object)->type()) {
    case bke::pbvh::Type::Mesh: {
      if (!ss.active_face_index) {
        return float3(0);
      }
      const Mesh &mesh = *id_cast<const Mesh *>(object.data);
      const Span<int> verts = mesh.corner_verts().slice(mesh.faces()[*ss.active_face_index]);
      return bke::mesh::face_normal_calc(bke::pbvh::vert_positions_eval(depsgraph, object), verts);
    }
    case bke::pbvh::Type::Grids:
      return ss.subdiv_ccg->normals[ss.active_vert_index()];
    case bke::pbvh::Type::BMesh:
      return std::get<BMVert *>(ss.active_vert())->no;
  }
  BLI_assert_unreachable();
  return float3(0);
}

/* Express filter memory in radii, independent of event rate and dab spacing. */
static float retention(const float amount, const float travel)
{
  if (amount <= 0.0f || amount >= 1.0f) {
    return amount;
  }
  return std::exp(-travel * (1.0f - amount) / (0.25f * amount));
}

static float angular_weight(const float cosine, const float limit)
{
  const float t = limit < 0.0f ?
                      1.0f :
                      std::clamp(2.0f * (cosine - limit) / std::max(1.0f - limit, 1e-6f),
                                 0.0f,
                                 1.0f);
  return t * t * (3.0f - 2.0f * t);
}

/* Integrate over faces instead of counting vertices. In particular a densely remeshed
 * patch on one side of the cursor should not pull the entire plane towards it. */
struct Sampler {
  float3 origin;
  float3 reference;
  float normal_radius_sq;
  float center_radius_sq;
  float limit;

  void add(Sample &sum, const float3 &center, const float3 &area_vector) const
  {
    const float3 offset = center - origin;
    const float d = math::length_squared(offset);
    if (d >= std::max(normal_radius_sq, center_radius_sq)) {
      return;
    }
    const float area = math::length(area_vector);
    if (area == 0.0f) {
      return;
    }
    const float cosine = math::dot(reference, area_vector) / area;
    if (cosine <= 0.0f) {
      return;
    }
    const float angular = angular_weight(cosine, limit);
    if (d < normal_radius_sq) {
      sum.normal += area_vector * (angular * math::square(1.0f - d / normal_radius_sq));
    }
    if (d < center_radius_sq) {
      const float weight = area * angular * math::square(1.0f - d / center_radius_sq);
      sum.offset += offset * weight;
      sum.weight += weight;
    }
  }

  void quad(Sample &sum, const float3 &a, const float3 &b, const float3 &c, const float3 &d) const
  {
    add(sum, (a + b + c + d) * 0.25f, math::cross(c - a, d - b));
  }

  void triangle(Sample &sum, const float3 &a, const float3 &b, const float3 &c) const
  {
    add(sum, (a + b + c) / 3.0f, math::cross(b - a, c - a));
  }
};

template<typename SampleNode>
static Sample reduce_samples(const IndexMask &mask, const SampleNode &sample_node)
{
  /* A sampled plane feeds the next dab. Keep its summation order stable on pen replay. */
  return threading::parallel_deterministic_reduce(
      mask.index_range(),
      1,
      Sample{},
      [&](const IndexRange range, Sample sum) {
        mask.slice(range).foreach_index([&](const int i) { sample_node(i, sum); });
        return sum;
      },
      [](const Sample &a, const Sample &b) {
        return Sample{a.normal + b.normal, a.offset + b.offset, a.weight + b.weight};
      });
}

/* SculptGL Brush.stroke and SculptBase.areaNormal/areaCenter (MIT, see
 * tools/sculpt_dev/SculptGL-LICENSE.txt). Sample current vertices, with no radial or
 * texture weighting. Front-face culling applies only to the fitted plane. */
static Sample sample_sculptgl_vertices(const Depsgraph &depsgraph,
                                       Object &object,
                                       const bke::pbvh::IslandFilter &island,
                                       const IndexMask &nodes,
                                       const SculptGLTip &tip,
                                       const float radius,
                                       const float3 &reference,
                                       const float limit)
{
  SculptSession &ss = *object.runtime->sculpt_session;
  const StrokeCache &cache = *ss.cache;
  bke::pbvh::Tree &tree = *bke::object::pbvh_get(object);
  const auto add = [&](Sample &sum, const int index, const float3 &p, const float3 &n, float w) {
    const float3 delta = p - cache.location_symm;
    if (w > 0 && tip.distance_squared(delta) < math::square(radius) &&
        math::dot(n, cache.view_normal_symm) >= 0 && island.contains_vertex(index))
    {
      if (limit >= 0.0f) {
        w *= angular_weight(math::dot(reference, n), limit);
      }
      sum.offset += delta * w;
      sum.normal += n * w;
      sum.weight += w;
    }
  };
  Sample sample;
  switch (tree.type()) {
    case bke::pbvh::Type::Mesh: {
      const MeshAttributeData data(*id_cast<Mesh *>(object.data));
      const Span<float3> positions = bke::pbvh::vert_positions_eval(depsgraph, object);
      const Span<float3> normals = bke::pbvh::vert_normals_eval(depsgraph, object);
      const auto leaves = tree.nodes<bke::pbvh::MeshNode>();
      sample = reduce_samples(nodes, [&](const int i, Sample &sum) {
        const Span<int> verts = leaves[i].verts();
        Array<float, bke::pbvh::MESH_LEAF_LIMIT> weights(verts.size());
        fill_factor_from_hide_and_mask(data.hide_vert, data.mask, verts, weights);
        for (const int j : verts.index_range()) {
          const int v = verts[j];
          add(sum, v, positions[v], normals[v], weights[j]);
        }
      });
      break;
    }
    case bke::pbvh::Type::Grids: {
      const SubdivCCG &ccg = *ss.subdiv_ccg;
      const auto leaves = tree.nodes<bke::pbvh::GridsNode>();
      sample = reduce_samples(nodes, [&](const int i, Sample &sum) {
        const Span<int> grids = leaves[i].grids();
        Array<float> weights(grids.size() * ccg.grid_area);
        fill_factor_from_hide_and_mask(ccg, grids, weights);
        int j = 0;
        for (const int grid : grids) {
          for (const int v : IndexRange(grid * ccg.grid_area, ccg.grid_area)) {
            add(sum, v, ccg.positions[v], ccg.normals[v], weights[j++]);
          }
        }
      });
      break;
    }
    case bke::pbvh::Type::BMesh: {
      MutableSpan leaves = tree.nodes<bke::pbvh::BMeshNode>();
      sample = reduce_samples(nodes, [&](const int i, Sample &sum) {
        const auto &verts = BKE_pbvh_bmesh_node_unique_verts(&leaves[i]);
        Array<float> weights(verts.size());
        fill_factor_from_hide_and_mask(*ss.bm, verts, weights);
        int j = 0;
        for (const BMVert *v : verts) {
          add(sum, BM_elem_index_get(v), v->co, v->no, weights[j++]);
        }
      });
      break;
    }
  }
  return sample;
}

static CursorSampleResult sample_sculptgl(const Depsgraph &depsgraph,
                                          Object &object,
                                          const bke::pbvh::IslandFilter &island,
                                          const IndexMask &nodes,
                                          const Brush &brush,
                                          const float gather_scale)
{
  StrokeCache &cache = *object.runtime->sculpt_session->cache;
  bke::pbvh::update_normals(depsgraph, object, *bke::object::pbvh_get(object));

  /* A circular sample gives an orientation independent of the corners we are about to
   * place. The original round brush uses this sample directly, without a second pass. */
  SculptGLTip &tip = cache.clay.sculptgl_tip;
  tip = SculptGLTip();
  const float roundness = brush.tip_roundness;
  const BrushSculptSettings &settings = brush.sculpt_settings;
  const int4 key(int(cache.mirror_symmetry_pass),
                 cache.radial_symmetry_pass,
                 cache.tile_pass,
                 cache.frame_axis);
  StrokeCache::SculptGLPlane *plane = settings.use_sculptgl_stabilization ?
                                         &cache.sculptgl_planes.lookup_or_add_default(key) :
                                         nullptr;
  float limit = -1.0f;
  float3 reference(0);
  if (plane) {
    if (math::distance_squared(cache.location_symm, plane->location) >
        math::square(2.0f * cache.radius))
    {
      plane->valid = false;
    }
    if (settings.sculptgl_normal_limit > 0) {
      limit = std::max(0.0f, std::cos(settings.sculptgl_normal_limit));
      reference = plane->valid ? plane->normal : cache.initial_normal_symm;
      if (math::is_zero(reference)) {
        reference = cache.view_normal_symm;
      }
    }
  }
  const auto sample_tip = [&](const float radius) {
    return sample_sculptgl_vertices(depsgraph, object, island, nodes, tip, radius, reference, limit);
  };
  Sample sample = sample_tip(cache.radius);
  if (roundness < 1.0f) {
    if (math::is_zero(sample.normal)) {
      /* A coarse or masked surface may have only the corners available. The final
       * sample below still restricts the target to the oriented footprint. */
      sample = sample_tip(cache.radius * gather_scale);
    }
    auto &frame = cache.form_frames.lookup_or_add_default(key);
    if (math::is_zero(sample.normal)) {
      frame.valid = false;
      if (plane) {
        plane->valid = false;
      }
      return {};
    }
    const float3 normal = math::normalize(sample.normal);
    /* Mirror Clay Buildup's tangent heading, reversal handling and travel-based smoothing.
     * Each symmetry pass follows its own surface. The first live dab can use motion from
     * pen-down, while a single replay stamp starts at the resting cursor angle. */
    const bool from_press = cache.first_time && cache.mouse != cache.initial_mouse;
    const float3 delta = cache.location_symm -
                         (from_press ? cache.initial_location_symm : frame.location);
    const bool continuous = frame.valid && math::dot(normal, frame.normal) >= 0.35f &&
                            math::length_squared(delta) <= math::square(2.0f * cache.radius);
    float3 heading = continuous ? frame.heading : float3(0);
    if (continuous || from_press) {
      const float3 tangent = delta - normal * math::dot(delta, normal);
      const float travel = math::length(tangent) / cache.radius;
      if (travel > 1e-5f) {
        float3 axis = math::normalize(tangent);
        if (math::dot(axis, heading) < 0.0f) {
          axis = -axis;
        }
        heading = math::normalize(math::interpolate(axis, heading, std::exp(-travel / 0.12f)));
      }
    }
    frame = {true, cache.location_symm, normal, float3(0), heading};
    const float3 axis = math::is_zero(heading) ? cache.tip_motion_normal_symm : heading;
    tip = SculptGLTip(roundness, normal, axis);
    sample = sample_tip(cache.radius);
  }
  if (sample.weight == 0 || math::is_zero(sample.normal)) {
    if (plane) {
      plane->valid = false;
    }
    return {};
  }
  float3 normal = math::normalize(sample.normal);
  float3 center = cache.location_symm + sample.offset / sample.weight;
  cache.clay.strength = std::abs(cache.bstrength);
  if (plane) {
    /* Filter the fitted surface before adding SculptGL's signed offset. Never feed the
     * offset, tip heading or a different symmetry pass back into the plane history. */
    if (plane->valid && math::dot(normal, plane->normal) >= 0.35f) {
      const float3 delta = cache.location_symm - plane->location;
      const float3 tangent = delta - plane->normal * math::dot(delta, plane->normal);
      const float travel = math::length(tangent) / cache.radius;
      if (settings.sculptgl_stabilize_normal > 0) {
        normal = math::normalize(math::interpolate(
            normal, plane->normal, retention(settings.sculptgl_stabilize_normal, travel)));
      }
      if (settings.sculptgl_stabilize_plane > 0) {
        const float height = math::interpolate(
            math::dot(sample.offset / sample.weight, normal),
            math::dot(plane->center - cache.location_symm, normal),
            retention(settings.sculptgl_stabilize_plane, travel));
        center = cache.location_symm + normal * height;
      }
      const float length = 0.5f * settings.sculptgl_pressure_smoothing;
      if (length > 0 && cache.clay.strength > 0) {
        cache.clay.strength = math::interpolate(
            cache.clay.strength, plane->strength, std::exp(-travel / length));
      }
    }
    /* Keep height at the hit, even on an asymmetric first footprint. */
    const float height = math::dot(center - cache.location_symm, normal);
    *plane = {true,
              cache.location_symm,
              normal,
              cache.location_symm + normal * height,
              cache.clay.strength};
  }
  const float offset = cache.bstrength < 0 ? -0.1f : 0.1f;
  return {nodes, center + normal * (offset * cache.radius), normal};
}

static Sample sample_nodes(const Depsgraph &depsgraph,
                           Object &object,
                           const IndexMask &mask,
                           const Sampler &sampler,
                           const bke::pbvh::IslandFilter &island = {})
{
  SculptSession &ss = *object.runtime->sculpt_session;
  bke::pbvh::Tree &tree = *bke::object::pbvh_get(object);
  switch (tree.type()) {
    case bke::pbvh::Type::Mesh: {
      const Mesh &mesh = *id_cast<Mesh *>(object.data);
      const Span<float3> p = bke::pbvh::vert_positions_eval(depsgraph, object);
      const OffsetIndices faces = mesh.faces();
      const Span<int> verts = mesh.corner_verts();
      const VArraySpan hide = *mesh.attributes().lookup<bool>(".hide_poly", bke::AttrDomain::Face);
      const auto nodes = tree.nodes<bke::pbvh::MeshNode>();
      return reduce_samples(mask, [&](const int i, Sample &sum) {
        for (const int f : nodes[i].faces()) {
          if (!hide.is_empty() && hide[f]) {
            continue;
          }
          const Span<int> v = verts.slice(faces[f]);
          if (!island.contains_vertex(v.first())) {
            continue;
          }
          if (v.size() == 4) {
            sampler.quad(sum, p[v[0]], p[v[1]], p[v[2]], p[v[3]]);
          }
          else {
            for (int j = 2; j < v.size(); j++) {
              sampler.triangle(sum, p[v[0]], p[v[j - 1]], p[v[j]]);
            }
          }
        }
      });
    }
    case bke::pbvh::Type::Grids: {
      const SubdivCCG &ccg = *ss.subdiv_ccg;
      const auto nodes = tree.nodes<bke::pbvh::GridsNode>();
      const int size = ccg.grid_size;
      return reduce_samples(mask, [&](const int i, Sample &sum) {
        for (const int grid : nodes[i].grids()) {
          if (!island.contains_vertex(grid * ccg.grid_area)) {
            continue;
          }
          const Span<float3> p = ccg.positions.as_span().slice(grid * ccg.grid_area, ccg.grid_area);
          for (int y = 0; y < size - 1; y++) {
            for (int x = 0; x < size - 1; x++) {
              const int j = y * size + x;
              if (!ccg.grid_hidden.is_empty()) {
                const auto hidden = ccg.grid_hidden[grid];
                if (hidden[j] || hidden[j + 1] || hidden[j + size] || hidden[j + size + 1]) {
                  continue;
                }
              }
              sampler.quad(sum, p[j], p[j + 1], p[j + size + 1], p[j + size]);
            }
          }
        }
      });
    }
    case bke::pbvh::Type::BMesh: {
      MutableSpan nodes = tree.nodes<bke::pbvh::BMeshNode>();
      return reduce_samples(mask, [&](const int i, Sample &sum) {
        for (const BMFace *f : BKE_pbvh_bmesh_node_faces(&nodes[i])) {
          if (!BM_elem_flag_test(f, BM_ELEM_HIDDEN)) {
            const BMLoop *l = BM_FACE_FIRST_LOOP(f);
            if (!island.contains_vertex(BM_elem_index_get(l->v))) {
              continue;
            }
            sampler.triangle(sum, l->v->co, l->next->v->co, l->prev->v->co);
          }
        }
      });
    }
  }
  BLI_assert_unreachable();
  return {};
}

CursorSampleResult sample_surface(const Depsgraph &depsgraph,
                                  Object &object,
                                  const Brush &brush,
                                  IndexMaskMemory &memory)
{
  SculptSession &ss = *object.runtime->sculpt_session;
  StrokeCache &cache = *ss.cache;
  auto &state = cache.clay;
  const BrushSculptSettings &settings = brush.sculpt_settings;
  const bool form = settings.profile != SCULPT_FORM_STANDARD;
  const bke::pbvh::Tree &tree = *bke::object::pbvh_get(object);
  const float radius = cache.radius;
  if (radius <= 0.0f) {
    state.valid = false;
    return {};
  }
  const auto gather = [&](const float scale) {
    return gather_nodes(tree,
                        eBrushFalloffShape(brush.falloff_shape),
                        false,
                        cache.location_symm,
                        math::square(scale * radius),
                        cache.view_normal_symm,
                        memory);
  };
  const bool sculptgl = settings.profile == SCULPT_FORM_SCULPTGL_CLAY;
  if (sculptgl || stroke_is_main_symmetry_pass(cache)) {
    if (!sculptgl && state.valid && cache.mouse == state.mouse) {
      /* Recasting a ray after deposition can change the hit without any pen travel. */
      state.travel = 0.0f;
      return {};
    }
    /* The plane is fitted before do_brush_action initializes automasking. Use the same
     * stroke island as deposition from the first dab, never indices from live Dyntopo. */
    bke::pbvh::IslandFilter island;
    const Paint &paint = *cache.paint;
    if (use_topology_island(paint, object, brush)) {
      const auto_mask::Cache &mask = auto_mask::stroke_cache_ensure(
          depsgraph, paint, &brush, object);
      island.active = mask.settings.initial_island_nr[cache.mirror_symmetry_pass];
      if (island.active < 0 || !ss.topology_island_cache) {
        state.valid = false;
        return {};
      }
      island.ids = ss.topology_island_cache->vert_island_ids;
    }
    if (sculptgl) {
      /* The corners can reach beyond the circular cursor radius. */
      const float scale = math::interpolate(std::numbers::sqrt2_v<float>, 1.0f, brush.tip_roundness);
      return sample_sculptgl(depsgraph, object, island, gather(scale), brush, scale);
    }
    const float3 delta = cache.location - state.location;
    const bool reset = !state.valid || math::length_squared(delta) > math::square(radius * 2);
    float3 reference = reset ? cache.view_normal : state.normal;
    if (reset && cache.first_time) {
      /* The hover normal can include other sheets and may be absent on replay. */
      const float3 seed = island.ids.is_empty() ? cache.initial_normal :
                                                  hit_normal(depsgraph, object);
      if (!math::is_zero(seed)) {
        reference = seed;
      }
    }
    const float nr = std::max(brush.normal_radius_factor, 0.05f);
    const float cr = std::max(brush.area_radius_factor, 0.05f);
    const IndexMask nodes = gather(std::max(nr, cr));
    const Sampler sampler{cache.location,
                          reference,
                          math::square(nr * radius),
                          math::square(cr * radius),
                          brush.clay_normal_limit > 0 ? std::cos(brush.clay_normal_limit) : -1.0f};
    const Sample sample = sample_nodes(depsgraph, object, nodes, sampler, island);
    float3 normal = math::normalize(sample.normal);
    if (math::is_zero(normal)) {
      /* A small brush may lie between face centers. Avoid reintroducing other islands
       * through the unrestricted area normal in that case. */
      normal = island.ids.is_empty() ?
                   calc_area_normal(depsgraph, brush, object, nodes).value_or(float3(0)) :
                   reference;
    }
    if (math::is_zero(normal)) {
      state.valid = false;
      return {};
    }
    switch (brush.sculpt_plane) {
      case SCULPT_DISP_DIR_VIEW:
        normal = cache.view_normal;
        break;
      case SCULPT_DISP_DIR_X:
        normal = float3(1, 0, 0);
        break;
      case SCULPT_DISP_DIR_Y:
        normal = float3(0, 1, 0);
        break;
      case SCULPT_DISP_DIR_Z:
        normal = float3(0, 0, 1);
        break;
      case SCULPT_DISP_DIR_AREA:
        break;
    }
    const bool restart = reset || math::dot(normal, state.normal) < 0.35f;
    /* A tap deposits the equivalent of one step at 3% diameter spacing. */
    const float3 tangent = delta - state.normal * math::dot(delta, state.normal);
    const float travel = restart ? 0.06f : math::length(tangent) / radius;
    if (!restart) {
      const float keep = brush.flag & BRUSH_ORIGINAL_NORMAL ?
                             1.0f :
                             retention(brush.stabilize_normal, travel);
      normal = math::normalize(math::interpolate(normal, state.normal, keep));
    }
    float height = sample.weight > 0 ? math::dot(sample.offset / sample.weight, normal) : 0.0f;
    if (!restart) {
      height = math::interpolate(height,
                                 math::dot(state.center - cache.location, normal),
                                 brush.flag & BRUSH_ORIGINAL_PLANE ?
                                     1.0f :
                                     retention(brush.stabilize_plane, travel));
    }
    /* A rectangular tip has no preferred sign. Keep its axis continuous through reversals. */
    if (restart) {
      state.direction = float3(0);
    }
    else if (travel > 1e-5f) {
      float3 axis = math::normalize(delta - normal * math::dot(delta, normal));
      if (math::dot(axis, state.direction) < 0.0f) {
        axis = -axis;
      }
      const float smoothing = form ? settings.heading_smoothing : 0.12f;
      const float weight = smoothing > 0.0f ? std::exp(-travel / smoothing) : 0.0f;
      state.direction = math::normalize(math::interpolate(axis, state.direction, weight));
    }
    state.accumulated = restart ? travel : state.accumulated + travel;
    const float taper = form && settings.entry_taper > 0.0f ?
                            std::min(1.0f, state.accumulated / settings.entry_taper) :
                            1.0f;
    const float strength = std::abs(cache.bstrength) * taper;
    const float length = 0.5f * (form ? settings.pressure_smoothing : brush.clay_pressure_smoothing);
    const float keep = restart || length <= 0.0f || strength == 0.0f ?
                           0.0f :
                           std::exp(-travel / length);
    state.strength = math::interpolate(strength, state.strength, keep) * state.gain;
    state.valid = true;
    state.mouse = cache.mouse;
    state.location = cache.location;
    state.center = cache.location + normal * height;
    state.normal = normal;
    state.travel = travel;
  }
  if (!state.valid || state.travel == 0.0f || state.strength == 0.0f) {
    return {};
  }
  const auto transform = [&](const float3 &v) {
    return math::transform_direction(cache.symm_rot_mat, symmetry_flip(v, cache.mirror_symmetry_pass));
  };
  float3 direction = state.direction;
  if (form && settings.tilt > 0 && math::length_squared(cache.tilt) > 1e-5f) {
    const float3 tilted = tilt_apply_to_normal(state.normal, cache, 1.0f);
    float3 axis = math::normalize(tilted - math::dot(tilted, state.normal) * state.normal);
    if (math::dot(axis, direction) < 0.0f) {
      axis = -axis;
    }
    direction = math::normalize(math::interpolate(direction, axis, settings.tilt));
  }
  float3 plane_normal = transform(state.normal);
  float3 plane_center = transform(state.center) + cache.plane_offset;
  state.direction_symm = transform(direction);
  if (form && !stroke_is_main_symmetry_pass(cache) && brush.sculpt_plane == SCULPT_DISP_DIR_AREA) {
    /* Mirror the intent, then fit a local plane. A parallel but offset
     * surface must not be pulled toward the main stroke's height. */
    const float3 location = cache.location_symm;
    const float nr = std::max(brush.normal_radius_factor, .05f);
    const float cr = std::max(brush.area_radius_factor, .05f);
    const auto nodes = gather(std::max(nr, cr));
    const int4 key(int(cache.mirror_symmetry_pass),
                   cache.radial_symmetry_pass,
                   cache.tile_pass,
                   cache.frame_axis);
    auto &frame = cache.form_frames.lookup_or_add_default(key);
    const bool reset = !frame.valid ||
                       math::distance_squared(location, frame.location) > 4 * radius * radius;
    const Sampler local{location,
                        reset ? plane_normal : frame.normal,
                        math::square(nr * radius),
                        math::square(cr * radius),
                        brush.clay_normal_limit > 0 ? std::cos(brush.clay_normal_limit) : -1.0f};
    const Sample sample = sample_nodes(depsgraph, object, nodes, local);
    if (sample.weight > 0 && !math::is_zero(sample.normal)) {
      plane_normal = math::normalize(sample.normal);
      const bool restart = reset || math::dot(plane_normal, frame.normal) < .35f;
      if (!restart) {
        plane_normal = math::normalize(math::interpolate(
            plane_normal,
            frame.normal,
            brush.flag & BRUSH_ORIGINAL_NORMAL ? 1.0f :
                                                 retention(brush.stabilize_normal, state.travel)));
      }
      float height = math::dot(sample.offset / sample.weight, plane_normal);
      if (!restart) {
        height = math::interpolate(height,
                                   math::dot(frame.center - location, plane_normal),
                                   brush.flag & BRUSH_ORIGINAL_PLANE ?
                                       1.0f :
                                       retention(brush.stabilize_plane, state.travel));
      }
      plane_center = location + plane_normal * height;
      frame = {true, location, plane_normal, plane_center};
      const float3 d = state.direction_symm;
      state.direction_symm = math::normalize(d - plane_normal * math::dot(d, plane_normal));
    }
    else {
      frame.valid = false;
    }
  }
  const float3 normal = tilt_apply_to_normal(plane_normal, cache, brush.tilt_strength_factor);
  const float sign = cache.bstrength < 0.0f ? -1.0f : 1.0f;
  const float offset = form ? 0.0f : std::abs(brush_plane_offset_get(brush, ss));
  const float3 center = plane_center + normal * cache.scale * (cache.depth_scale() * offset * sign);
  const bool projected = brush.falloff_shape == PAINT_FALLOFF_SHAPE_TUBE;
  const float4x4 mat = calc_local_matrix(
      brush, cache, projected ? cache.view_normal_symm : normal, center, sign < 0);
  const IndexMask affected = bke::pbvh::search_nodes(
      tree, memory, [&](const bke::pbvh::Node &node) {
        if (node_fully_masked_or_hidden(node)) {
          return false;
        }
        return projected ?
                   node_in_box(mat, node.bounds(), float3(0), float3(1), false) :
                   (form ? node_in_box(mat, node.bounds()) : node_in_box_positive_z(mat, node.bounds()));
      });
  return {affected, center, normal};
}

}  // namespace blender::ed::sculpt_paint::brushes::clay
