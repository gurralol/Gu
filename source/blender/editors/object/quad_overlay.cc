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

#include "BLF_api.hh"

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

enum class Tool { Inspect, Guide, Density };
enum class Button {
  None,
  Stroke,
  Less,
  Target,
  More,
  Strict,
  Adaptivity,
  FaceSets,
  X,
  Y,
  Z,
  Wire,
  Inspect,
  Guide,
  Density,
  Strength,
  Radius,
  UndoGuide,
  Clear,
  Retry,
  Keep,
  Discard,
};

struct OverlayState {
  explicit OverlayState(const Surface &surface) : surface(surface) {}
  const Surface &surface;
  bool modifier = false;
  bool wire = true;
  gpu::Batch *batch = nullptr;
  const int4 *batch_faces = nullptr;
  std::unique_ptr<BVHTree, BVHTreeDeleter> tree;
  Set<int> painted_tris;

  Tool tool = Tool::Inspect;
  Button drag = Button::None;
  float2 cursor = float2(-1.0f);
  float2 last_sample = float2(0.0f);
  std::optional<float3> last_hit;
  bool extending_guide = false;
  float radius = 32.0f;
  bool can_keep = false;
  int initial_target = 0;

  ~OverlayState()
  {
    GPU_BATCH_DISCARD_SAFE(batch);
  }
};

Overlay::Overlay(const Surface &surface, const Options &options, const bool modifier)
    : state_(std::make_unique<OverlayState>(surface))
{
  state_->modifier = modifier;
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

/* Drawing and picking use the same coordinates, including when a toolbar or sidebar overlaps
 * the region. Shrink the panel only if the viewport is too small to fit at the user's scale. */
struct Panel {
  float scale, left, bottom;
  rctf bounds;

  explicit Panel(ARegion *region)
  {
    const rcti &visible = *ED_region_visible_rect(region);
    scale = std::min({float(UI_SCALE_FAC),
                      std::max(1, BLI_rcti_size_x(&visible)) / 324.0f,
                      std::max(1, BLI_rcti_size_y(&visible)) / 312.0f});
    left = visible.xmin + 12 * scale;
    bottom = visible.ymin + 12 * scale;
    bounds = rect(0, 0, 300, 288);
  }

  rctf rect(float x, float y, float width, float height = 24) const
  {
    return {left + x * scale,
            left + (x + width) * scale,
            bottom + y * scale,
            bottom + (y + height) * scale};
  }

  template<typename Fn>
  void buttons(const OverlayState &state, const Options &options, const bool busy, Fn fn) const
  {
    const bool density = state.tool == Tool::Density;
    auto add = [&](Button id,
                   int x,
                   int y,
                   int w,
                   const std::string &title,
                   bool selected = false,
                   float fill = 0.0f,
                   bool enabled = true) {
      const bool available = enabled && (!busy || ELEM(id, Button::Discard, Button::Wire));
      fn(id, rect(x, y, w), title, selected, fill, available);
    };
    add(Button::Less, 12, 224, 25, "-");
    add(Button::Target, 39, 224, 109, "Target  " + std::to_string(options.target));
    add(Button::More, 150, 224, 25, "+");
    add(Button::Strict, 179, 224, 109, options.strict ? "Strict limit" : "Adaptive count",
        options.strict);
    add(Button::Adaptivity,
        12,
        196,
        163,
        "Adaptivity  " + std::to_string(int(std::round(options.adaptivity * 100))) + "%",
        false,
        options.adaptivity);
    add(Button::FaceSets, 179, 196, 109, "Face Sets", options.face_sets);
    add(Button::X, 76, 168, 31, "+X", options.symmetry == 0);
    add(Button::Y, 110, 168, 31, "+Y", options.symmetry == 1);
    add(Button::Z, 144, 168, 31, "+Z", options.symmetry == 2);
    add(Button::Wire, 179, 168, 109, "Wire   Tab", state.wire);

    add(Button::Inspect, 12, 132, 76, "Inspect", state.tool == Tool::Inspect);
    add(Button::Guide, 92, 132, 95, "Guide   G", state.tool == Tool::Guide);
    add(Button::Density, 191, 132, 97, "Density   D", density);
    if (density) {
      add(Button::Radius,
          12,
          104,
          163,
          "Radius  " + std::to_string(int(state.radius)) + " px",
          false,
          (state.radius - 6) / 122);
    }
    else {
      add(Button::Strength,
          12,
          104,
          163,
          "Strength  " + std::to_string(int(std::round(options.strength * 100))) + "%",
          false,
          options.strength);
      add(Button::UndoGuide, 179, 104, 52, "Undo", false, 0, !options.guides.empty());
    }
    const bool painted = density ? !options.density.empty() : !options.guides.empty();
    add(Button::Clear,
        density ? 179 : 235,
        104,
        density ? 109 : 53,
        density ? "Clear paint" : "Clear",
        false,
        0,
        painted);

    add(Button::Discard, 12, 14, 77, busy ? "Cancel" : "Discard");
    add(Button::Retry, 93, 14, 85, "Retry   R", !state.can_keep);
    add(Button::Keep,
        182,
        14,
        106,
        state.modifier ? "Update" : "Keep Copy",
        true,
        0,
        state.can_keep);
  }
};

void Overlay::draw_pixel(const bContext *C,
                         const Options &options,
                         const Result *preview,
                         const bool busy,
                         const bool stale,
                         const std::string &message) const
{
  OverlayState &state = *state_;
  state.can_keep = preview && !preview->faces.empty() && !stale && !busy;
  const Panel panel(CTX_wm_region(C));
  const float scale = panel.scale;
  const GPUBlend blend = GPU_blend_get();
  GPU_blend(GPU_BLEND_ALPHA);
  if (!busy && state.tool == Tool::Density && !BLI_rctf_isect_pt_v(&panel.bounds, state.cursor)) {
    const uint pos = GPU_vertformat_attr_add(
        immVertexFormat(), "pos", gpu::VertAttrType::SFLOAT_32_32);
    immBindBuiltinProgram(GPU_SHADER_3D_UNIFORM_COLOR);
    immUniformColor4f(1.0f, 0.7f, 0.3f, 0.9f);
    imm_draw_circle_wire_2d(pos, state.cursor.x, state.cursor.y, state.radius * UI_SCALE_FAC, 64);
    immUnbindProgram();
  }

  const int font = ui::style_get()->widget.uifont_id;
  const float4 white(0.96f, 0.97f, 1.0f, 1.0f);
  const float4 muted(0.73f, 0.76f, 0.81f, 1.0f);
  const float4 amber(1.0f, 0.75f, 0.30f, 1.0f);
  auto label = [&](const rctf &rect,
                   const std::string &text,
                   const float4 color,
                   float size = 12.0f,
                   int align = 0) {
    BLF_size(font, size * scale);
    const float max_width = BLI_rctf_size_x(&rect);
    float width;
    const size_t len = BLF_width_to_strlen(font, text.c_str(), text.size(), max_width, &width);
    const float offset = (max_width - width) * (align + 1) * 0.5f;
    BLF_position(font, rect.xmin + offset, BLI_rctf_cent_y(&rect) - size * scale * 0.36f, 0);
    BLF_color4fv(font, color);
    BLF_draw(font, text.c_str(), len);
  };

  ui::draw_roundbox_corner_set(ui::CNR_ALL);
  ui::draw_roundbox_4fv(&panel.bounds, true, 9 * scale, float4(0.095f, 0.10f, 0.12f, 0.97f));
  label(panel.rect(13, 256, 114), state.modifier ? "Quad Remesh" : "Quad Copy", white, 15, -1);
  std::string status = preview ? std::to_string(preview->faces.size()) + " quads" : "";
  if (busy) {
    status += "   Solving...";
  }
  else if (stale) {
    status += "   Outdated";
  }
  label(panel.rect(127, 256, 160), status, stale ? amber : muted, 12, 1);
  label(panel.rect(13, 168, 60), "Mirror", muted, 12, -1);
  panel.buttons(state, options, busy, [&](Button id,
                                         const rctf &rect,
                                         const std::string &text,
                                         bool selected,
                                         float fill,
                                         bool enabled) {
    float4 color = selected && enabled ? float4(0.13f, 0.38f, 0.65f, 1.0f) :
                                         float4(0.225f, 0.235f, 0.25f, 1.0f);
    if (enabled && (state.drag == id || BLI_rctf_isect_pt_v(&rect, state.cursor))) {
      color += float4(0.08f, 0.08f, 0.08f, 0.0f);
    }
    ui::draw_roundbox_4fv(&rect, true, 4 * scale, color);
    if (enabled && fill > 0.0f) {
      rctf bar = rect;
      bar.xmax = bar.xmin + BLI_rctf_size_x(&rect) * fill;
      ui::draw_roundbox_4fv(&bar, true, 4 * scale, float4(0.13f, 0.36f, 0.58f, 1.0f));
    }
    label(rect, text, enabled ? white : float4(0.48f, 0.50f, 0.54f, 1.0f));
  });

  std::string hint = "Drag target to adjust   /   Shift for precision";
  if (state.tool == Tool::Guide) {
    hint = "Draw on sculpt   /   Ctrl erases   /   " + std::to_string(options.guides.size()) +
           " guides";
  }
  if (state.tool == Tool::Density) {
    hint = "Paint dense   /   Ctrl sparse   /   Shift erase";
  }
  label(panel.rect(13, 76, 274), hint, muted, 11, -1);
  const char *keep_hint = state.modifier ? "Enter updates the modifier" :
                                          "Enter keeps a separate copy";
  const std::string note = busy ? "Esc cancels the solve" :
                           state.can_keep ? keep_hint : "Retry to update the preview";
  if (message.empty()) {
    label(panel.rect(13, 49, 274), note, stale ? amber : muted, 12, -1);
  }
  else {
    BLF_size(font, 11 * scale);
    size_t split = BLF_width_to_strlen(font, message.c_str(), message.size(), 274 * scale, nullptr);
    if (split < message.size()) {
      const size_t space = message.rfind(' ', split);
      if (space != std::string::npos && space > 0) {
        split = space + 1;
      }
      label(panel.rect(13, 55, 274), message.substr(0, split), amber, 11, -1);
      label(panel.rect(13, 41, 274), message.substr(split), amber, 11, -1);
    }
    else {
      label(panel.rect(13, 49, 274), message, stale ? amber : muted, 11, -1);
    }
  }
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

static Action activate(OverlayState &state,
                       Options &options,
                       const Button button,
                       const bool busy,
                       const bool precision,
                       const float factor)
{
  switch (button) {
    case Button::Wire:
      state.wire = !state.wire;
      return Action::Handled;
    case Button::Inspect:
    case Button::Guide:
    case Button::Density: {
      const Tool tool = button == Button::Guide ? Tool::Guide :
                        button == Button::Density ? Tool::Density : Tool::Inspect;
      state.tool = state.tool == tool ? Tool::Inspect : tool;
      return Action::Handled;
    }
    case Button::Less:
    case Button::More: {
      const int delta = precision ? 1 : std::max(1, options.target / 10);
      const int value = options.target + (button == Button::More ? delta : -delta);
      options.target = std::clamp(value, 50, 1000000);
      break;
    }
    case Button::Target: {
      const float delta = (state.cursor.x - state.last_sample.x) / UI_SCALE_FAC;
      const float value = precision ? state.initial_target + delta :
                                      state.initial_target * std::exp2(delta / 100.0f);
      const int target = int(std::round(std::clamp(value, 50.0f, 1000000.0f)));
      if (options.target == target) {
        return Action::Handled;
      }
      options.target = target;
      break;
    }
    case Button::Strict:
      options.strict = !options.strict;
      break;
    case Button::Adaptivity:
      options.adaptivity = factor;
      break;
    case Button::FaceSets:
      options.face_sets = !options.face_sets;
      break;
    case Button::X:
    case Button::Y:
    case Button::Z: {
      const int axis = int(button) - int(Button::X);
      options.symmetry = options.symmetry == axis ? -1 : axis;
      break;
    }
    case Button::Strength:
      options.strength = factor;
      break;
    case Button::Radius:
      state.radius = std::round(6 + factor * 122);
      return Action::Handled;
    case Button::UndoGuide:
      if (options.guides.empty()) {
        return Action::Handled;
      }
      options.guides.pop_back();
      break;
    case Button::Clear:
      if (state.tool == Tool::Density) {
        options.density.clear();
        state.painted_tris.clear();
      }
      else {
        options.guides.clear();
      }
      break;
    case Button::Retry:
      return Action::Retry;
    case Button::Discard:
      return busy ? Action::Cancel : Action::Discard;
    case Button::Keep:
      return state.can_keep ? Action::Keep : Action::Handled;
    default:
      return Action::Pass;
  }
  return Action::Changed;
}

static Button shortcut(const wmEvent &event)
{
  switch (event.type) {
    case EVT_TABKEY:
      return Button::Wire;
    case EVT_GKEY:
      return Button::Guide;
    case EVT_DKEY:
      return Button::Density;
    case EVT_FKEY:
      return Button::FaceSets;
    case EVT_AKEY:
      return Button::Strict;
    case EVT_XKEY:
      return Button::X;
    case EVT_YKEY:
      return Button::Y;
    case EVT_ZKEY:
      return Button::Z;
    case EVT_EQUALKEY:
    case EVT_PLUSKEY:
      return Button::More;
    case EVT_MINUSKEY:
      return Button::Less;
    case EVT_BACKSPACEKEY:
      return (event.modifier & KM_SHIFT) ? Button::Clear : Button::UndoGuide;
    default:
      return Button::None;
  }
}

Action Overlay::event(bContext *C,
                      const Object &object,
                      const wmEvent &event,
                      Options &options,
                      const bool busy)
{
  OverlayState &state = *state_;
  ARegion *region = CTX_wm_region(C);
  if (!region || !CTX_wm_region_view3d(C)) {
    return Action::Pass;
  }
  if (busy) {
    state.drag = Button::None;
  }
  const bool precision = event.modifier & KM_SHIFT;
  if (event.type != LEFTMOUSE && !ISMOUSE_MOTION(event.type)) {
    if (event.val != KM_PRESS || state.drag != Button::None || event.flag & WM_EVENT_IS_REPEAT) {
      return Action::Pass;
    }
    if (!busy && ELEM(event.type, EVT_LEFTBRACKETKEY, EVT_RIGHTBRACKETKEY)) {
      const int sign = event.type == EVT_RIGHTBRACKETKEY ? 1 : -1;
      if (state.tool == Tool::Density) {
        state.radius = std::clamp(state.radius + sign * 4, 6.0f, 128.0f);
        return Action::Handled;
      }
      options.strength = std::clamp(options.strength + sign * 0.05f, 0.0f, 1.0f);
      return Action::Changed;
    }
    const Button key = shortcut(event);
    if (key == Button::None) {
      return Action::Pass;
    }
    return busy && key != Button::Wire ? Action::Handled :
                                         activate(state, options, key, busy, precision, 0);
  }

  state.cursor = float2(event.xy[0] - region->winrct.xmin, event.xy[1] - region->winrct.ymin);
  const Panel panel(region);
  const bool on_panel = BLI_rctf_isect_pt_v(&panel.bounds, state.cursor);
  if (event.type == LEFTMOUSE && event.val == KM_RELEASE) {
    const Button drag = state.drag;
    state.drag = Button::None;
    if (drag == Button::Stroke && !on_panel) {
      return stroke(C, object, event, state, options);
    }
    return Action::Handled;
  }
  if (ISMOUSE_MOTION(event.type) && state.drag == Button::None) {
    return Action::Handled;
  }
  if (state.drag == Button::Stroke) {
    if (on_panel || !BLI_rcti_isect_pt_v(&region->winrct, event.xy)) {
      state.last_hit.reset();
      state.last_sample = state.cursor;
      return Action::Handled;
    }
    return stroke(C, object, event, state, options);
  }
  if (on_panel || state.drag != Button::None) {
    Button clicked = Button::None;
    float factor = 0.0f;
    panel.buttons(state, options, busy, [&](Button id,
                                           const rctf &rect,
                                           const std::string &,
                                           bool,
                                           float,
                                           bool enabled) {
      if (enabled && (state.drag == id || (state.drag == Button::None &&
                                           BLI_rctf_isect_pt_v(&rect, state.cursor))))
      {
        clicked = id;
        factor = std::clamp((state.cursor.x - rect.xmin) / BLI_rctf_size_x(&rect), 0.0f, 1.0f);
      }
    });
    if (clicked == Button::None) {
      return Action::Handled;
    }
    if (state.drag == Button::None &&
        ELEM(clicked, Button::Target, Button::Adaptivity, Button::Strength, Button::Radius))
    {
      state.drag = clicked;
      state.initial_target = options.target;
      state.last_sample = state.cursor;
    }
    return activate(state, options, clicked, busy, precision, factor);
  }
  if (!busy && state.tool != Tool::Inspect && event.val == KM_PRESS &&
      BLI_rcti_isect_pt_v(&region->winrct, event.xy))
  {
    state.drag = Button::Stroke;
    state.last_sample = state.cursor;
    state.last_hit.reset();
    return stroke(C, object, event, state, options);
  }
  return Action::Handled;
}

}  // namespace blender::ed::object::quad
