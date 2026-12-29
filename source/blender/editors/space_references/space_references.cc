/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include <cmath>

#include "DNA_image_types.h"
#include "DNA_space_types.h"
#include "DNA_windowmanager_types.h"

#include "MEM_guardedalloc.h"
#include "BLI_array.hh"
#include "BLI_colorspace.hh"
#include "BLI_hash_mm2a.hh"
#include "BLI_listbase.hh"
#include "BLI_math_vector_types.hh"
#include "BLI_string.hh"
#include "BLI_vector.hh"

#include "BKE_colortools.hh"
#include "BKE_context.hh"
#include "BKE_image.hh"
#include "BKE_image_gpu.hh"
#include "BKE_lib_query.hh"
#include "BKE_lib_remap.hh"
#include "BKE_screen.hh"

#include "BLF_api.hh"
#include "BLO_read_write.hh"
#include "BLT_translation.hh"

#include "ED_references.hh"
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
  ARegion *sidebar = BKE_area_region_new();
  sidebar->regiontype = RGN_TYPE_UI;
  sidebar->alignment = RGN_ALIGN_RIGHT;
  sidebar->flag = RGN_FLAG_HIDDEN;
  BLI_addtail(&space->regionbase, sidebar);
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

struct CurveTexture {
  uint32_t key;
  gpu::Texture *texture;
  bool used;
};

static uint32_t curve_key(const CurveMapping &curves)
{
  BLI_HashMurmur2A hash;
  BLI_hash_mm2a_init(&hash, uint32_t(curves.flag));
  for (const CurveMap &channel : curves.cm) {
    BLI_hash_mm2a_add_int(&hash, channel.totpoint);
    BLI_hash_mm2a_add(&hash,
                      reinterpret_cast<const uchar *>(channel.curve),
                      sizeof(CurveMapPoint) * channel.totpoint);
  }
  return BLI_hash_mm2a_end(&hash);
}

struct DrawData {
  gpu::StaticShader shader{"gpu_shader_reference"};
  Histogram histogram{};
  bool requested = false;
  bool valid = false;
  uint32_t key = 0;
  Vector<CurveTexture> tables;

  ~DrawData()
  {
    for (CurveTexture &table : tables) {
      GPU_texture_free(table.texture);
    }
  }

  void release_unused()
  {
    tables.remove_if([](CurveTexture &table) {
      if (!table.used) {
        GPU_texture_free(table.texture);
        return true;
      }
      table.used = false;
      return false;
    });
  }

  gpu::Texture *lookup(CurveMapping *curves, gpu::Texture *fallback)
  {
    if (!curves) {
      return fallback;
    }
    const uint32_t hash = curve_key(*curves);
    for (CurveTexture &table : tables) {
      if (table.key == hash) {
        table.used = true;
        return table.texture;
      }
    }
    BKE_curvemapping_init(curves);
    float4 values[257];
    for (int i = 0; i <= 256; i++) {
      const float3 input(i / 256.0f);
      BKE_curvemapping_evaluateRGBF(curves, values[i], input);
      values[i].w = 1;
    }
    gpu::Texture *texture = GPU_texture_create_2d("Reference Curves",
                                                  257, 1, 1,
                                                  gpu::TextureFormat::SFLOAT_16_16_16_16,
                                                  GPU_TEXTURE_USAGE_SHADER_READ,
                                                  values[0]);
    if (!texture) {
      return fallback;
    }
    GPU_texture_filter_mode(texture, true);
    tables.append({hash, texture, true});
    return texture;
  }
};

static DrawData &draw_data(ARegion &region)
{
  if (!region.regiondata) {
    region.flag |= RGN_FLAG_TEMP_REGIONDATA;
    region.regiondata = MEM_new<DrawData>(__func__);
  }
  return *static_cast<DrawData *>(region.regiondata);
}

static uint32_t histogram_key(const SpaceReferences &space)
{
  BLI_HashMurmur2A hash;
  BLI_hash_mm2a_init(&hash, space.edit_selection);
  auto add = [&](const ReferenceAdjustments &a) {
    BLI_hash_mm2a_add(&hash, reinterpret_cast<const uchar *>(&a), sizeof(a));
    if (a.curves) {
      BLI_hash_mm2a_add_int(&hash, int(curve_key(*a.curves)));
    }
  };
  if (space.board) {
    if (!space.edit_selection) {
      add(space.board->adjustments);
    }
    for (const ReferenceBoardItem &item : space.board->items) {
      if (item.image && (!space.edit_selection || item.selected)) {
        BLI_hash_mm2a_add_int(&hash, item.image->id.session_uid);
        add(item.adjustments);
      }
    }
  }
  return BLI_hash_mm2a_end(&hash);
}

Histogram *histogram_get(ARegion &region, const SpaceReferences &space)
{
  DrawData &data = draw_data(region);
  if (!data.histogram.height) {
    data.histogram.height = int(80 * UI_SCALE_FAC);
    data.histogram.ymax = data.histogram.xmax = 1;
    data.histogram.x_resolution = 256;
    data.histogram.channels = 3;
    data.histogram.mode = HISTO_MODE_LUMA;
  }
  if (!data.valid || data.key != histogram_key(space)) {
    data.requested = true;
    ED_region_tag_redraw(&region);
  }
  return &data.histogram;
}

static void listen(const wmRegionListenerParams *params)
{
  const wmNotifier &note = *params->notifier;
  if (params->region->regiontype == RGN_TYPE_WINDOW && params->region->regiondata &&
      ELEM(note.category, NC_IMAGE, NC_WM))
  {
    static_cast<DrawData *>(params->region->regiondata)->valid = false;
  }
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

static bool active(const ReferenceAdjustments &a)
{
  return a.enabled && (a.false_color || a.curves || a.shadows != 0 || a.highlights != 0 ||
                       a.temperature != 0 || a.blur > 0 || a.invert || a.mode != 0 ||
                       a.black_point != 0 || a.white_point != 1 || a.midtones != 1 ||
                       a.grayscale || a.exposure != 0 || a.brightness != 0 ||
                       a.contrast != 0 || a.gamma != 1 || a.saturation != 1 || a.hue != 0);
}

static void bind_adjustments(const ReferenceAdjustments &a, const bool board)
{
  immUniform4f(board ? "board_levels" : "local_levels",
               a.black_point,
               a.white_point,
               1.0f / a.midtones,
               0);
  immUniform4f(board ? "board_study" : "local_study",
               float(a.mode),
               float(a.steps - 1),
               a.threshold,
               float(a.invert));
  immUniform4f(board ? "board_tone" : "local_tone",
               a.shadows,
               a.highlights,
               a.temperature,
               float(a.curves != nullptr));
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

static bool use_false_color(const ReferenceAdjustments &board, const ReferenceAdjustments &local)
{
  return !(board.enabled && board.grayscale) &&
         ((board.enabled && board.false_color) || (local.enabled && local.false_color));
}

static void draw_image(DrawData &data,
                       const SpaceReferences &space,
                       const ReferenceBoardItem &item,
                       const float w,
                       const float h,
                       const bool histogram = false)
{
  const ReferenceAdjustments &board = space.board->adjustments;
  const ReferenceAdjustments &local = item.adjustments;
  const bool adjusted = histogram || (!space.show_original && (active(board) || active(local)));
  /* filter_params.z selects normal output (0), placement histogram (1)
   * or board histogram (2). The last component enables the diagnostic palette. */
  const float sample_scope = histogram ? (space.edit_selection ? 1.0f : 2.0f) : 0.0f;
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
                                  board.enabled && sample_scope != 1 ? board.blur : 0.0f);
  if (adjusted && data.shader.get()) {
    immBindShader(data.shader.get());
    /* Use full columns for uniform buffers with std140 alignment. */
    immUniformMatrix4fv("to_rec709", float4x4(colorspace::scene_linear_to_rec709).ptr());
    const float palette = use_false_color(board, local) ? 1.0f : 0.0f;
    /* Reuse the image's mip pyramid. Never change sampling on a shared texture. */
    if (radius > 0) {
      void *lock = nullptr;
      ImBuf *buf = BKE_image_acquire_ibuf(item.image, &user, &lock);
      const bool premul = BKE_image_has_gpu_texture_premultiplied_alpha(item.image, buf);
      BKE_image_release_ibuf(item.image, buf, lock);
      immUniform4f("filter_params", radius, float(premul), sample_scope, palette);
    }
    else {
      immUniform4f("filter_params", 0, 0, sample_scope, palette);
    }
    immBindTexture("local_curve", data.lookup(local.curves, tex));
    immBindTexture("board_curve", data.lookup(board.curves, tex));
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
  /* The low two bits of each corner index encode U and V respectively. */
  const int local_flip = local.enabled ? local.flip : 0;
  const int board_flip = board.enabled ? board.flip : 0;
  const int flip = space.show_original ? 0 : (local_flip ^ board_flip);
  immBegin(GPU_PRIM_TRI_STRIP, 4);
  for (int i = 0; i < 4; i++) {
    const int corner = i ^ flip;
    immAttr2f(uv, float(corner & 1), float(corner >> 1));
    immVertex3f(pos, (i & 1) ? w : -w, (i & 2) ? h : -h, 0);
  }
  immEnd();
  immUnbindProgram();
  GPU_texture_free(tex);
}

/* Draw a bounded atlas with the regular shader. A tile contributes one unit
 * regardless of image dimensions or the number of fully transparent samples. */
static void update_histogram(DrawData &data, const SpaceReferences &space)
{
  data.requested = false;
  Histogram &hist = data.histogram;
  std::fill_n(hist.data_luma, 256, 0.0f);
  Vector<const ReferenceBoardItem *> images;
  if (space.board) {
    for (const ReferenceBoardItem &item : space.board->items) {
      if (item.image && (!space.edit_selection || item.selected)) {
        images.append(&item);
      }
    }
  }
  if (images.is_empty()) {
    data.valid = true;
    data.key = histogram_key(space);
    return;
  }
  constexpr int tile = 32;
  constexpr int batch = 32;
  char error[256];
  GPUOffScreen *buffer = GPU_offscreen_create(tile, tile * batch, false,
                                              gpu::TextureFormat::UNORM_8_8_8_8,
                                              GPU_TEXTURE_USAGE_HOST_READ, false, error);
  if (!buffer) {
    return;
  }
  GPU_offscreen_bind(buffer, true);
  GPU_matrix_push_projection();
  GPU_matrix_identity_projection_set();
  GPU_matrix_push();
  GPU_matrix_identity_set();
  const GPUBlend blend = GPU_blend_get();
  GPU_blend(GPU_BLEND_NONE);
  Array<uchar4> pixels(tile * tile * batch);
  for (int64_t start = 0; start < images.size(); start += batch) {
    const int count = int(std::min<int64_t>(batch, images.size() - start));
    GPU_clear_color(0, 0, 0, 0);
    for (int i = 0; i < count; i++) {
      GPU_matrix_push();
      GPU_matrix_translate_2f(0, -1.0f + (2 * i + 1) / float(batch));
      draw_image(data, space, *images[start + i], 1, 1.0f / batch, true);
      GPU_matrix_pop();
    }
    GPU_offscreen_read_color(buffer, GPU_DATA_UBYTE, pixels.data());
    for (int i = 0; i < count; i++) {
      int bins[256] = {};
      int total = 0;
      for (const uchar4 &pixel : pixels.as_span().slice(i * tile * tile, tile * tile)) {
        if (pixel.w != 0) {
          bins[pixel.x]++;
          total++;
        }
      }
      if (total) {
        for (int bin = 0; bin < 256; bin++) {
          hist.data_luma[bin] += float(bins[bin]) / total;
        }
      }
    }
  }
  GPU_blend(blend);
  GPU_matrix_pop();
  GPU_matrix_pop_projection();
  GPU_offscreen_unbind(buffer, true);
  GPU_offscreen_free(buffer);
  const float peak = *std::max_element(hist.data_luma, hist.data_luma + 256);
  if (peak > 0) {
    for (float &value : hist.data_luma) {
      value /= peak;
    }
  }
  data.valid = true;
  data.key = histogram_key(space);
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

static void draw_legend(const ARegion &region)
{
  /* Match the six display-value intervals of gpu_shader_reference. */
  static const float colors[][3] = {{0.19f, 0.16f, 0.58f},
                                    {0.07f, 0.55f, 0.86f},
                                    {0.15f, 0.75f, 0.55f},
                                    {0.94f, 0.87f, 0.28f},
                                    {1.0f, 0.52f, 0.13f},
                                    {0.91f, 0.15f, 0.20f}};
  const float unit = UI_SCALE_FAC;
  const float x = 14 * unit;
  const float width = std::min(region.winx - 2 * x, 240 * unit);
  if (width < 90 * unit) {
    return;
  }
  const uint pos = GPU_vertformat_attr_add(immVertexFormat(), "pos", gpu::VertAttrType::SFLOAT_32_32);
  immBindBuiltinProgram(GPU_SHADER_3D_UNIFORM_COLOR);
  immUniformThemeColor(TH_BACK);
  immRectf(pos, x - 6 * unit, 6 * unit, x + width + 6 * unit, 46 * unit);
  for (int i = 0; i < 6; i++) {
    immUniformColor3fv(colors[i]);
    immRectf(pos, x + width * i / 6, 30 * unit, x + width * (i + 1) / 6, 40 * unit);
  }
  immUnbindProgram();
  draw_label("0%", x + 8 * unit, 12 * unit);
  draw_label("50%", x + width * 0.5f, 12 * unit);
  draw_label("100%", x + width - 15 * unit, 12 * unit);
}

static void draw(const bContext *C, ARegion *region)
{
  const auto &space = *CTX_wm_area(C)->spacedata.first_as<SpaceReferences>();
  if (region->regiondata && draw_data(*region).requested) {
    update_histogram(draw_data(*region), space);
  }
  float bg[4];
  ui::theme::get_color_4fv(TH_BACK, bg);
  GPU_clear_color(bg[0], bg[1], bg[2], 1);
  const float cx = region->winx * 0.5f, cy = region->winy * 0.5f;
  if (!space.board || space.board->items.is_empty()) {
    if (region->regiondata) {
      draw_data(*region).release_unused();
    }
    draw_label(IFACE_("Drop images or paste with Ctrl V"), cx, cy);
    return;
  }
  bool legend = false;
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
      legend |= !space.show_original && use_false_color(space.board->adjustments, item.adjustments);
      draw_image(draw_data(*region), space, item, w, h);
    }
    if (item.selected) {
      draw_handles(w, h);
    }
    GPU_matrix_pop();
    if (!item.image) {
      draw_label(IFACE_("Missing image"), x, y);
    }
  }
  if (legend) {
    draw_legend(*region);
  }
  if (region->regiondata) {
    draw_data(*region).release_unused();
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

  auto *sidebar = MEM_new_zeroed<ARegionType>(__func__);
  sidebar->regionid = RGN_TYPE_UI;
  sidebar->prefsizex = UI_COMPACT_PANEL_WIDTH;
  sidebar->keymapflag = ED_KEYMAP_UI;
  sidebar->init = ED_region_panels_init;
  sidebar->draw = ED_region_panels;
  sidebar->listener = refs::listen;
  sidebar->snap_size = ED_region_generic_panel_region_snap_size;
  BLI_addhead(&st->regiontypes, sidebar);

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
