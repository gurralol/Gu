/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include <cmath>

#include "DNA_space_types.h"
#include "DNA_windowmanager_types.h"

#include "MEM_guardedalloc.h"
#include "BLI_colorspace.hh"
#include "BLI_listbase.hh"
#include "BLI_string.hh"

#include "BKE_context.hh"
#include "BKE_image.hh"
#include "BKE_image_gpu.hh"
#include "BKE_lib_query.hh"
#include "BKE_lib_remap.hh"
#include "BKE_screen.hh"

#include "BLF_api.hh"
#include "BLO_read_write.hh"
#include "BLT_translation.hh"

#include "ED_screen.hh"
#include "ED_space_api.hh"

#include "GPU_framebuffer.hh"
#include "GPU_immediate.hh"
#include "GPU_immediate_util.hh"
#include "GPU_matrix.hh"
#include "GPU_shader.hh"
#include "GPU_state.hh"
#include "GPU_texture.hh"

#include "UI_interface.hh"
#include "UI_resources.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "references_intern.hh"

namespace blender::ed::references {

static SpaceLink *create(const ScrArea *, const Scene *)
{
  SpaceReferences *space = MEM_new<SpaceReferences>(__func__);
  space->spacetype = SPACE_REFERENCES;
  ARegion *header = BKE_area_region_new();
  header->regiontype = RGN_TYPE_HEADER;
  header->alignment = RGN_ALIGN_TOP;
  BLI_addtail(&space->regionbase, header);
  ARegion *window = BKE_area_region_new();
  window->regiontype = RGN_TYPE_WINDOW;
  BLI_addtail(&space->regionbase, window);
  return reinterpret_cast<SpaceLink *>(space);
}

static void region_init(wmWindowManager *wm, ARegion *region)
{
  wmKeyMap *map = WM_keymap_ensure(
      wm->runtime->defaultconf, "References", SPACE_REFERENCES, RGN_TYPE_WINDOW);
  WM_event_add_keymap_handler(&region->runtime->handlers, map);
}

static void listen(const wmRegionListenerParams *params)
{
  const wmNotifier &note = *params->notifier;
  if (ELEM(note.category, NC_IMAGE, NC_SPACE, NC_ID, NC_SCREEN) ||
      (note.category == NC_WM && note.data == ND_UNDO))
  {
    ED_region_tag_redraw(params->region);
  }
}

static void draw_label(const char *text, const float x, const float y)
{
  const int font = BLF_default();
  BLF_size(font, 12 * UI_SCALE_FAC);
  float color[4];
  ui::theme::get_color_4fv(TH_TEXT, color);
  BLF_color4fv(font, color);
  BLF_position(font, x - BLF_width(font, text, strlen(text)) * 0.5f, y, 0);
  BLF_draw(font, text, strlen(text));
}

struct DrawData {
  gpu::StaticShader shader{"gpu_shader_reference"};
};

static bool active(const ReferenceAdjustments &a)
{
  return a.enabled && (a.shadows != 0 || a.highlights != 0 || a.temperature != 0 ||
                       a.blur > 0 || a.invert || a.mode != 0 || a.black_point != 0 || a.white_point != 1 || a.midtones != 1 ||
                       a.grayscale || a.exposure != 0 || a.brightness != 0 ||
                       a.contrast != 0 || a.gamma != 1 || a.saturation != 1 || a.hue != 0);
}

static void bind_adjustments(const ReferenceAdjustments &a, const bool board)
{
  immUniform4f(board ? "board_levels" : "local_levels", a.black_point, a.white_point, 1.0f / a.midtones, 0);
  immUniform4f(board ? "board_study" : "local_study", float(a.mode), float(a.steps - 1), a.threshold, float(a.invert));
  immUniform4f(board ? "board_tone" : "local_tone", a.shadows, a.highlights, a.temperature, 0);
  immUniform4f(board ? "board_light" : "local_light",
               active(a) ? std::exp2(a.exposure) : 0.0f,
               a.brightness,
               1.0f + a.contrast,
               1.0f / a.gamma);
  immUniform4f(board ? "board_color" : "local_color",
               a.grayscale ? 0.0f : a.saturation,
               a.hue * float(M_PI / 180.0),
               0,
               0);
}

static void draw_image(DrawData &data,
                       const SpaceReferences &space,
                       const ReferenceBoardItem &item,
                       const float w,
                       const float h)
{
  const ReferenceAdjustments &board = space.board->adjustments;
  const ReferenceAdjustments &local = item.adjustments;
  const bool adjusted = !space.show_original && (active(board) || active(local));
  ImageUser user{};
  BKE_imageuser_default(&user);
  gpu::Texture *tex = BKE_image_acquire_gpu_texture(item.image, &user);
  if (!tex) {
    return;
  }
  GPUVertFormat *format = immVertexFormat();
  const uint pos = GPU_vertformat_attr_add(format, "pos", gpu::VertAttrType::SFLOAT_32_32_32);
  const uint uv = GPU_vertformat_attr_add(format, "texCoord", gpu::VertAttrType::SFLOAT_32_32);
  const float radius = std::hypot(local.enabled ? local.blur : 0.0f,
                                  board.enabled ? board.blur : 0.0f);
  if (adjusted && data.shader.get()) {
    immBindShader(data.shader.get());
    /* Use full columns for uniform buffers with std140 alignment. */
    immUniformMatrix4fv("to_rec709", float4x4(colorspace::scene_linear_to_rec709).ptr());
    /* Reuse the image's mip pyramid. Never change sampling on a shared texture. */
    if (radius > 0) {
      void *lock = nullptr;
      ImBuf *buf = BKE_image_acquire_ibuf(item.image, &user, &lock);
      const bool premul = BKE_image_has_gpu_texture_premultiplied_alpha(item.image, buf);
      BKE_image_release_ibuf(item.image, buf, lock);
      immUniform4f("filter_params", radius, float(premul), 0, 0);
    }
    else {
      immUniform4f("filter_params", 0, 0, 0, 0);
    }
    bind_adjustments(local, false);
    bind_adjustments(board, true);
  }
  else {
    immBindBuiltinProgram(GPU_SHADER_3D_IMAGE_SCENE_LINEAR_TO_REC709_SRGB);
  }
  if (adjusted && radius > 0) {
    GPUSamplerState state = GPUSamplerState::default_sampler();
    state.enable_filtering_flag(GPU_SAMPLER_FILTERING_LINEAR | GPU_SAMPLER_FILTERING_MIPMAP);
    immBindTextureSampler("image", tex, state);
  }
  else {
    immBindTexture("image", tex);
  }
  const bool flip = !space.show_original &&
                    ((local.enabled && local.flip) != (board.enabled && board.flip));
  immBegin(GPU_PRIM_TRI_STRIP, 4);
  for (int i = 0; i < 4; i++) {
    immAttr2f(uv, float((i & 1) ^ int(flip)), float(i >> 1));
    immVertex3f(pos, (i & 1) ? w : -w, (i & 2) ? h : -h, 0);
  }
  immEnd();
  immUnbindProgram();
  GPU_texture_free(tex);
}

static void draw_handles(const float w, const float h)
{
  const float r = 4 * UI_SCALE_FAC;
  const float top = h + 24 * UI_SCALE_FAC;
  const uint pos = GPU_vertformat_attr_add(immVertexFormat(), "pos", gpu::VertAttrType::SFLOAT_32_32);
  immBindBuiltinProgram(GPU_SHADER_3D_UNIFORM_COLOR);
  immUniformThemeColor(TH_SELECT);
  imm_draw_box_wire_2d(pos, -w, -h, w, h);
  immBegin(GPU_PRIM_LINES, 2);
  immVertex2f(pos, 0, h);
  immVertex2f(pos, 0, top);
  immEnd();
  for (float x : {-w, w}) {
    for (float y : {-h, h}) {
      immRectf(pos, x - r, y - r, x + r, y + r);
    }
  }
  imm_draw_circle_fill_2d(pos, 0, top, r * 1.4f, 20);
  immUnbindProgram();
}

static void draw(const bContext *C, ARegion *region)
{
  const auto &space = *CTX_wm_area(C)->spacedata.first_as<SpaceReferences>();
  float bg[4];
  ui::theme::get_color_4fv(TH_BACK, bg);
  GPU_clear_color(bg[0], bg[1], bg[2], 1);
  const float cx = region->winx * 0.5f, cy = region->winy * 0.5f;
  if (!space.board || space.board->items.is_empty()) {
    draw_label(IFACE_("Drop images or paste with Ctrl V"), cx, cy);
    return;
  }
  GPU_blend(GPU_BLEND_ALPHA);
  for (const ReferenceBoardItem &item : space.board->items) {
    const float x = cx + (item.position[0] - space.center[0]) * space.zoom;
    const float y = cy + (item.position[1] - space.center[1]) * space.zoom;
    const float w = item.size[0] * space.zoom * 0.5f;
    const float h = item.size[1] * space.zoom * 0.5f;
    const float radius = std::hypot(w, h) + 32 * UI_SCALE_FAC;
    if (std::abs(x - cx) > cx + radius || std::abs(y - cy) > cy + radius) {
      continue;
    }
    GPU_matrix_push();
    GPU_matrix_translate_2f(x, y);
    GPU_matrix_rotate_2d(item.rotation * (180.0f / float(M_PI)));
    if (item.image) {
      if (!region->regiondata) {
        region->flag |= RGN_FLAG_TEMP_REGIONDATA;
        region->regiondata = MEM_new<DrawData>(__func__);
      }
      draw_image(*static_cast<DrawData *>(region->regiondata), space, item, w, h);
    }
    if (item.selected) {
      draw_handles(w, h);
    }
    GPU_matrix_pop();
    if (!item.image) {
      draw_label(IFACE_("Missing image"), x, y);
    }
  }
  GPU_blend(GPU_BLEND_NONE);
}

}  // namespace blender::ed::references

namespace blender {

void ED_spacetype_references()
{
  namespace refs = ed::references;
  auto st = std::make_unique<SpaceType>();
  st->spaceid = SPACE_REFERENCES;
  STRNCPY(st->name, "References");
  st->struct_size = sizeof(SpaceReferences);
  st->create = refs::create;
  st->free = [](SpaceLink *) {};
  st->init = [](wmWindowManager *, ScrArea *) {};
  st->duplicate = [](SpaceLink *sl) {
    auto *copy = MEM_dupalloc(reinterpret_cast<SpaceReferences *>(sl));
    return reinterpret_cast<SpaceLink *>(copy);
  };
  st->id_remap = [](ScrArea *, SpaceLink *sl, const bke::id::IDRemapper &map) {
    auto *space = reinterpret_cast<SpaceReferences *>(sl);
    map.apply(reinterpret_cast<ID **>(&space->board), ID_REMAP_APPLY_ENSURE_REAL);
  };
  st->foreach_id = [](SpaceLink *sl, LibraryForeachIDData *data) {
    auto *space = reinterpret_cast<SpaceReferences *>(sl);
    BKE_LIB_FOREACHID_PROCESS_IDSUPER(
        data, space->board, IDWALK_CB_USER_ONE | IDWALK_CB_DIRECT_WEAK_LINK);
  };
  st->blend_read_data = [](BlendDataReader *, SpaceLink *sl) {
    reinterpret_cast<SpaceReferences *>(sl)->show_original = false;
  };
  st->blend_write = [](BlendWriter *writer, SpaceLink *sl) {
    writer->write_struct_cast<SpaceReferences>(sl);
  };
  st->operatortypes = refs::register_operators;
  st->keymap = [](wmKeyConfig *config) {
    WM_keymap_ensure(config, "References", SPACE_REFERENCES, RGN_TYPE_WINDOW);
  };

  auto *window = MEM_new_zeroed<ARegionType>(__func__);
  window->regionid = RGN_TYPE_WINDOW;
  window->init = refs::region_init;
  window->draw = refs::draw;
  window->free = [](ARegion *region) {
    MEM_delete(static_cast<refs::DrawData *>(region->regiondata));
    region->regiondata = nullptr;
  };
  window->listener = refs::listen;
  window->keymapflag = ED_KEYMAP_UI;
  BLI_addhead(&st->regiontypes, window);

  auto *header = MEM_new_zeroed<ARegionType>(__func__);
  header->regionid = RGN_TYPE_HEADER;
  header->prefsizey = HEADERY;
  header->keymapflag = ED_KEYMAP_UI | ED_KEYMAP_VIEW2D | ED_KEYMAP_HEADER;
  header->init = [](wmWindowManager *, ARegion *region) { ED_region_header_init(region); };
  header->draw = ED_region_header;
  header->listener = refs::listen;
  BLI_addhead(&st->regiontypes, header);
  BKE_spacetype_register(std::move(st));
}

}  // namespace blender
