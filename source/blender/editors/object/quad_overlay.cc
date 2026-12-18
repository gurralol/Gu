/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include <algorithm>
#include <cmath>
#include <optional>

#include "quad_overlay.hh"

#include "BLI_kdopbvh.hh"
#include "BLI_math_matrix.hh"
#include "BLI_math_vector.hh"
#include "BLI_rect.hh"
#include "BLI_set.hh"

#include "DNA_object_types.h"
#include "DNA_screen_types.h"
#include "DNA_userdef_types.h"
#include "DNA_view3d_types.h"

#include "BKE_bvhutils.hh"
#include "BKE_context.hh"

#include "ED_screen.hh"
#include "ED_view3d.hh"

#include "GPU_immediate.hh"
#include "GPU_matrix.hh"
#include "GPU_state.hh"

#include "UI_interface.hh"
#include "UI_interface_c.hh"

#include "WM_types.hh"
#include "wm_event_types.hh"

namespace blender::ed::object::quad {

struct OverlayState {
  explicit OverlayState(const Surface &surface) : surface(surface) {}
  const Surface &surface;
  bool wire = true;
  gpu::Batch *batch = nullptr;
  const int4 *batch_faces = nullptr;
  std::unique_ptr<BVHTree, BVHTreeDeleter> tree;
  Set<int> painted_tris;

  Tool tool = Tool::Inspect;
  bool drawing = false;
  bool over_panel = false;
  float2 cursor = float2(-1.0f);
  float2 last_sample = float2(0.0f);
  std::optional<float3> last_hit;
  bool extending_guide = false;
  float radius = 32.0f;

  ~OverlayState()
  {
    GPU_BATCH_DISCARD_SAFE(batch);
  }
};

Overlay::Overlay(const Surface &surface, const Options &options)
    : state_(std::make_unique<OverlayState>(surface))
{
  /* Rebuild the sparse display of saved paint only when the editor opens. */
  if (!options.density.empty()) {
    for (const int index : IndexRange(surface.triangles.size())) {
      const int3 &tri = surface.triangles[index];
      if (options.density[tri[0]] != 1.0f || options.density[tri[1]] != 1.0f ||
          options.density[tri[2]] != 1.0f)
      {
        state_->painted_tris.add(index);
      }
    }
  }
}
Overlay::~Overlay() = default;

/* Upload only when the job hands over a new result. Keep the four outline edges of each
 * quad, so the triangulation used for display never appears in the preview. */
static gpu::Batch *wire_batch(const Result &preview)
{
  GPUVertFormat format{};
  const uint pos = GPU_vertformat_attr_add(&format, "pos", gpu::VertAttrType::SFLOAT_32_32_32);
  gpu::VertBuf *verts = GPU_vertbuf_create_with_format(format);
  GPU_vertbuf_data_alloc(*verts, uint(preview.positions.size()));
  GPU_vertbuf_attr_fill(verts, pos, preview.positions.data());

  GPUIndexBufBuilder edges;
  GPU_indexbuf_init(
      &edges, GPU_PRIM_LINES, uint(preview.faces.size()) * 4, uint(preview.positions.size()));
  for (const int4 &face : preview.faces) {
    for (int i = 0; i < 4; i++) {
      GPU_indexbuf_add_line_verts(&edges, face[i], face[(i + 1) % 4]);
    }
  }
  return GPU_batch_create_ex(GPU_PRIM_LINES,
                             verts,
                             GPU_indexbuf_build(&edges),
                             GPU_BATCH_OWNS_VBO | GPU_BATCH_OWNS_INDEX);
}

static void draw_controls(const OverlayState &state, const Options &options)
{
  const Surface &surface = state.surface;
  if (!state.painted_tris.is_empty() && options.density.size() == surface.positions.size()) {
    GPUVertFormat *format = immVertexFormat();
    const uint pos = GPU_vertformat_attr_add(format, "pos", gpu::VertAttrType::SFLOAT_32_32_32);
    const uint col = GPU_vertformat_attr_add(
        format, "color", gpu::VertAttrType::SFLOAT_32_32_32_32);
    immBindBuiltinProgram(GPU_SHADER_3D_SMOOTH_COLOR);
    immBegin(GPU_PRIM_TRIS, uint(state.painted_tris.size()) * 3);
    for (const int index : state.painted_tris) {
      const int3 &tri = surface.triangles[index];
      for (int i = 0; i < 3; i++) {
        const int v = tri[i];
        const float amount = options.density[v] - 1.0f;
        if (amount > 0) {
          immAttr4f(col, 1.0f, 0.28f, 0.05f, amount * 0.75f);
        }
        else {
          immAttr4f(col, 0.10f, 0.40f, 1.0f, -amount * 1.5f);
        }
        immVertex3fv(pos, surface.positions[v]);
      }
    }
    immEnd();
    immUnbindProgram();
  }

  if (!options.guides.empty()) {
    const uint pos = GPU_vertformat_attr_add(
        immVertexFormat(), "pos", gpu::VertAttrType::SFLOAT_32_32_32);
    GPU_line_width(3.0f);
    immBindBuiltinProgram(GPU_SHADER_3D_UNIFORM_COLOR);
    immUniformColor4f(1.0f, 0.79f, 0.15f, 1.0f);
    for (const auto &guide : options.guides) {
      if (guide.size() < 2) {
        continue;
      }
      immBegin(GPU_PRIM_LINE_STRIP, uint(guide.size()));
      for (const float3 &point : guide) {
        immVertex3fv(pos, point);
      }
      immEnd();
    }
    immUnbindProgram();
  }
}

void Overlay::draw_view(const bContext *C,
                        const Object &object,
                        const Options &options,
                        const Result *preview) const
{
  OverlayState &state = *state_;
  const RegionView3D *rv3d = CTX_wm_region_view3d(C);
  if (!rv3d) {
    return;
  }
  const GPUBlend blend = GPU_blend_get();
  const GPUDepthTest depth = GPU_depth_test_get();
  const bool write_depth = GPU_depth_mask_get();
  /* The setter applies the device pixel scale, the getter returns physical pixels. */
  const float width = GPU_line_width_get() / U.pixelsize;
  GPU_blend(GPU_BLEND_ALPHA);
  GPU_depth_mask(false);
  GPU_depth_test(GPU_DEPTH_LESS_EQUAL);
  GPU_matrix_push();
  GPU_matrix_mul(object.object_to_world().ptr());
  ED_view3d_polygon_offset(rv3d, 3.0f);

  if (state.wire && preview && !preview->faces.empty()) {
    if (state.batch_faces != preview->faces.data()) {
      GPU_BATCH_DISCARD_SAFE(state.batch);
      state.batch = wire_batch(*preview);
      state.batch_faces = preview->faces.data();
    }
    GPU_line_width(1.0f);
    GPU_batch_program_set_builtin(state.batch, GPU_SHADER_3D_UNIFORM_COLOR);
    GPU_batch_uniform_4f(state.batch, "color", 0.06f, 0.86f, 0.89f, 1.0f);
    GPU_batch_draw(state.batch);
  }

  draw_controls(state, options);
  ED_view3d_polygon_offset(rv3d, 0.0f);
  GPU_matrix_pop();
  GPU_line_width(width);
  GPU_depth_mask(write_depth);
  GPU_depth_test(depth);
  GPU_blend(blend);
}

bool Overlay::set_controls(const Tool tool, const bool wire, const int radius)
{
  if (state_->tool == tool && state_->wire == wire && state_->radius == float(radius)) {
    return false;
  }
  state_->tool = tool;
  state_->wire = wire;
  state_->radius = float(radius);
  return true;
}

void Overlay::clear_density(Options &options)
{
  options.density.clear();
  state_->painted_tris.clear();
}

bool Overlay::drawing() const
{
  return state_->drawing;
}

void Overlay::draw_cursor() const
{
  const OverlayState &state = *state_;
  if (state.tool != Tool::Density || state.over_panel || state.cursor.x < 0.0f) {
    return;
  }
  const GPUBlend blend = GPU_blend_get();
  GPU_blend(GPU_BLEND_ALPHA);
  const uint pos = GPU_vertformat_attr_add(
      immVertexFormat(), "pos", gpu::VertAttrType::SFLOAT_32_32);
  immBindBuiltinProgram(GPU_SHADER_3D_UNIFORM_COLOR);
  immUniformColor4f(1.0f, 0.7f, 0.3f, 0.9f);
  imm_draw_circle_wire_2d(pos, state.cursor.x, state.cursor.y, state.radius * UI_SCALE_FAC, 64);
  immUnbindProgram();
  GPU_blend(blend);
}

/* Pick against the immutable snapshot, independently of sculpt masks and display settings.
 * Build the BVH only when the artist actually starts drawing. */
static void ensure_tree(OverlayState &state)
{
  if (state.tree) {
    return;
  }
  const Surface &surface = state.surface;
  state.tree.reset(BLI_bvhtree_new(int(surface.triangles.size()), 0.0f, 4, 6));
  for (int i = 0; i < int(surface.triangles.size()); ++i) {
    const int3 &tri = surface.triangles[i];
    const float3 corners[] = {
        surface.positions[tri.x], surface.positions[tri.y], surface.positions[tri.z]};
    BLI_bvhtree_insert(state.tree.get(), i, corners[0], 3);
  }
  BLI_bvhtree_balance(state.tree.get());
}

static void raycast_triangle(void *data, int index, const BVHTreeRay *ray, BVHTreeRayHit *hit)
{
  const Surface &surface = static_cast<OverlayState *>(data)->surface;
  const int3 &tri = surface.triangles[index];
  const float distance = bke::bvhtree_ray_tri_intersection(ray,
                                                          hit->dist,
                                                          surface.positions[tri.x],
                                                          surface.positions[tri.y],
                                                          surface.positions[tri.z]);
  if (distance >= 0.0f && distance < hit->dist) {
    hit->dist = distance;
    hit->index = index;
  }
}

struct Projection {
  OverlayState &state;
  const Object &object;
  Depsgraph *depsgraph;
  ARegion *region;
  View3D *view;
  RegionView3D *rv3d;

  std::optional<float3> pick(const float2 mouse) const
  {
    float3 start, end, normal;
    if (!ED_view3d_win_to_ray_clipped_ex(
            depsgraph, region, view, mouse, true, nullptr, normal, start, end))
    {
      return std::nullopt;
    }
    const float3 origin = math::transform_point(object.world_to_object(), start);
    const float3 limit = math::transform_point(object.world_to_object(), end);
    BVHTreeRayHit hit{};
    hit.index = -1;
    const float3 direction = math::normalize_and_get_length(limit - origin, hit.dist);
    BLI_bvhtree_ray_cast(
        state.tree.get(), origin, direction, 0.0f, &hit, raycast_triangle, &state);
    if (hit.index == -1) {
      return std::nullopt;
    }
    return origin + direction * hit.dist;
  }

  /* Two lips of a mouth or folds of a sleeve can be closer than the brush radius.
   * Check visibility at the vertex itself before allowing a density dab or erasure. */
  bool visible(const float3 world, const float tolerance) const
  {
    float2 screen;
    if (ED_view3d_project_float_global(region, world, screen, V3D_PROJ_TEST_CLIP_DEFAULT) !=
        V3D_PROJ_RET_OK)
    {
      return false;
    }
    const std::optional<float3> front = pick(screen);
    return !front ||
           math::distance(math::transform_point(object.object_to_world(), *front), world) <
               tolerance;
  }
};

static bool paint_density(const Projection &project,
                          Options &options,
                          const float3 hit,
                          const float pixel,
                          const float value)
{
  OverlayState &state = project.state;
  if (value == 1.0f && options.density.empty()) {
    return false;
  }
  const Object &object = project.object;
  const Surface &surface = state.surface;
  const float3 center = math::transform_point(object.object_to_world(), hit);
  const float radius = state.radius * UI_SCALE_FAC * pixel;
  const float bound = radius * math::length(math::to_scale(float3x3(object.world_to_object())));
  bool changed = false;
  Set<int> visited;
  BLI_bvhtree_range_query_cpp(
      *state.tree, hit, bound, [&](int index, const float3 & /*co*/, float /*dist_sq*/) {
        const int3 &tri = surface.triangles[index];
        for (int i = 0; i < 3; i++) {
          const int v = tri[i];
          if (!visited.add(v)) {
            continue;
          }
          const float3 world = math::transform_point(object.object_to_world(),
                                                     surface.positions[v]);
          const float d = math::distance(center, world) / radius;
          if (d >= 1.0f || !project.visible(world, pixel * 0.25f)) {
            continue;
          }
          if (options.density.empty()) {
            options.density.assign(surface.positions.size(), 1.0f);
          }
          float &weight = options.density[v];
          const float falloff = 1.0f - d * d * (3.0f - 2.0f * d);
          const float target = 1.0f + (value - 1.0f) * falloff;
          if (value == 1.0f || (value > 1.0f ? target > weight : target < weight)) {
            changed |= weight != target;
            weight = target;
          }
        }
        if (!options.density.empty()) {
          if (options.density[tri.x] != 1.0f || options.density[tri.y] != 1.0f ||
              options.density[tri.z] != 1.0f)
          {
            state.painted_tris.add(index);
          }
          else {
            state.painted_tris.remove(index);
          }
        }
      });
  if (state.painted_tris.is_empty()) {
    options.density.clear();
  }
  return changed;
}

static bool sample(const Projection &project,
                   Options &options,
                   const wmEvent &event,
                   const float2 cursor)
{
  OverlayState &state = project.state;
  const std::optional<float3> hit = project.pick(cursor);
  if (!hit) {
    state.last_hit.reset();
    return false;
  }
  const float4x4 &matrix = project.object.object_to_world();
  const float3 world = math::transform_point(matrix, *hit);
  const float pixel = ED_view3d_pixel_size_no_ui_scale(project.rv3d, world);
  const bool invert = event.modifier & KM_CTRL;
  const bool erase = (event.modifier & KM_SHIFT) || event.tablet.active == EVT_TABLET_ERASER;
  if (state.tool == Tool::Density) {
    return paint_density(project, options, *hit, pixel, erase ? 1.0f : invert ? 0.5f : 2.0f);
  }
  if (invert || erase) {
    state.last_hit.reset();
    return std::erase_if(options.guides, [&](const std::vector<float3> &guide) {
      return std::any_of(guide.begin(), guide.end(), [&](const float3 &point) {
        const float3 p = math::transform_point(matrix, point);
        return math::distance(world, p) < pixel * 14 * UI_SCALE_FAC && project.visible(p, pixel);
      });
    }) != 0;
  }
  /* A gap, or a sudden depth jump behind a silhouette, starts a new guide. */
  if (!state.last_hit ||
      math::distance(world, math::transform_point(matrix, *state.last_hit)) >
          pixel * 24 * UI_SCALE_FAC)
  {
    state.last_hit = hit;
    state.extending_guide = false;
    return false;
  }
  if (*state.last_hit == *hit) {
    return false;
  }
  if (!state.extending_guide) {
    options.guides.push_back({*state.last_hit});
    state.extending_guide = true;
  }
  options.guides.back().push_back(*hit);
  state.last_hit = hit;
  return true;
}

static Action stroke(bContext *C,
                     const Object &object,
                     const wmEvent &event,
                     OverlayState &state,
                     Options &options)
{
  const float distance = math::distance(state.cursor, state.last_sample);
  const float spacing = UI_SCALE_FAC * (state.tool == Tool::Guide ? 4.0f : state.radius * 0.3f);
  if (event.type != LEFTMOUSE && distance < spacing) {
    return Action::Handled;
  }
  ensure_tree(state);
  Projection project{state,
                     object,
                     CTX_data_ensure_evaluated_depsgraph(C),
                     CTX_wm_region(C),
                     CTX_wm_view3d(C),
                     CTX_wm_region_view3d(C)};
  const int steps = std::max(1, int(std::ceil(distance / spacing)));
  bool changed = false;
  for (int i = 1; i <= steps; i++) {
    const float2 point = math::interpolate(state.last_sample, state.cursor, float(i) / steps);
    changed |= sample(project, options, event, point);
  }
  state.last_sample = state.cursor;
  return changed ? Action::Changed : Action::Handled;
}

Action Overlay::event(bContext *C,
                      const Object &object,
                      const wmEvent &event,
                      Options &options,
                      const bool over_panel)
{
  OverlayState &state = *state_;
  ARegion *region = CTX_wm_region(C);
  if (event.type != LEFTMOUSE && !ISMOUSE_MOTION(event.type)) {
    return Action::Pass;
  }
  state.cursor = float2(event.xy[0] - region->winrct.xmin, event.xy[1] - region->winrct.ymin);
  state.over_panel = over_panel;
  const bool on_surface = !over_panel && BLI_rcti_isect_pt_v(&region->winrct, event.xy);
  if (event.type == LEFTMOUSE && event.val == KM_RELEASE) {
    const bool finish = state.drawing && on_surface;
    state.drawing = false;
    return finish ? stroke(C, object, event, state, options) : Action::Handled;
  }
  if (!on_surface) {
    state.last_hit.reset();
    state.last_sample = state.cursor;
    return Action::Handled;
  }
  if (event.type == LEFTMOUSE && event.val == KM_PRESS && state.tool != Tool::Inspect) {
    state.drawing = true;
    state.last_sample = state.cursor;
    state.last_hit.reset();
  }
  return state.drawing ? stroke(C, object, event, state, options) : Action::Handled;
}

}  // namespace blender::ed::object::quad
