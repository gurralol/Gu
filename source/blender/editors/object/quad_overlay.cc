/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include <algorithm>
#include <cmath>

#include "quad_overlay.hh"

#include "BLI_math_vector.hh"
#include "BLI_rect.hh"

#include "DNA_object_types.h"
#include "DNA_screen_types.h"
#include "DNA_userdef_types.h"
#include "DNA_view3d_types.h"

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

struct OverlayState {
  explicit OverlayState(const Surface &surface) : surface(surface) {}
  const Surface &surface;
  bool wire = true;
  gpu::Batch *batch = nullptr;
  const int4 *batch_faces = nullptr;

  ~OverlayState()
  {
    GPU_BATCH_DISCARD_SAFE(batch);
  }
};

Overlay::Overlay(const Surface &surface) : state_(std::make_unique<OverlayState>(surface)) {}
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

void Overlay::draw_view(const bContext *C,
                        const Object &object,
                        const Options & /*options*/,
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
  const float width = GPU_line_width_get();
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
    GPU_line_width(UI_SCALE_FAC);
    GPU_batch_program_set_builtin(state.batch, GPU_SHADER_3D_UNIFORM_COLOR);
    GPU_batch_uniform_4f(state.batch, "color", 0.06f, 0.86f, 0.89f, 1.0f);
    GPU_batch_draw(state.batch);
  }

  ED_view3d_polygon_offset(rv3d, 0.0f);
  GPU_matrix_pop();
  GPU_line_width(width);
  GPU_depth_mask(write_depth);
  GPU_depth_test(depth);
  GPU_blend(blend);
}

void Overlay::draw_pixel(const bContext *C,
                         const Options & /*options*/,
                         const Result *preview,
                         const bool busy,
                         const bool stale,
                         const std::string &message) const
{
  const rcti &rect = *ED_region_visible_rect(CTX_wm_region(C));
  const int font = ui::style_get()->widget.uifont_id;
  BLF_size(font, 13 * UI_SCALE_FAC);
  BLF_position(font, rect.xmin + 12 * UI_SCALE_FAC, rect.ymin + 12 * UI_SCALE_FAC, 0);
  BLF_color3f(font, 1, 1, 1);
  std::string label = "Quad Copy   ";
  if (preview) {
    label += std::to_string(preview->faces.size()) + " quads   ";
  }
  label += busy ? "Solving" : stale ? "Outdated" : "Tab   Toggle wire";
  label += "   " + message;
  BLF_draw(font, label.c_str(), label.size());
}

Action Overlay::event(bContext * /*C*/,
                      const Object & /*object*/,
                      const wmEvent &event,
                      Options & /*options*/,
                      bool /*busy*/)
{
  if (event.val == KM_PRESS && event.type == EVT_TABKEY) {
    state_->wire = !state_->wire;
    return Action::Handled;
  }
  return Action::Pass;
}

}  // namespace blender::ed::object::quad
