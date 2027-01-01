/* SPDX-FileCopyrightText: 2027 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edsculpt
 * Change the UDIM layout of a native paint stack.
 */

#include <algorithm>
#include <charconv>

#include "BLI_listbase.hh"
#include "BLI_map.hh"
#include "BLI_set.hh"
#include "BLI_string.hh"
#include "BLI_string_ref.hh"
#include "BLI_string_utf8.hh"
#include "BLI_vector.hh"

#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_object_types.h"

#include "BKE_context.hh"
#include "BKE_idprop.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_library.hh"
#include "BKE_main.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_report.hh"

#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_build.hh"

#include "ED_image.hh"

#include "IMB_colormanagement.hh"
#include "IMB_imbuf.hh"
#include "IMB_imbuf_types.hh"
#include "IMB_partial_update.hh"

#include "RNA_access.hh"
#include "RNA_define.hh"

#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"

namespace blender {

const char *native_parse_tiles(const StringRef text, Vector<int> &tiles)
{
  const char *cursor = text.begin();
  while (cursor != text.end()) {
    if (ELEM(*cursor, ' ', ',', ';')) {
      cursor++;
      continue;
    }
    int number = 0;
    const auto [end, error] = std::from_chars(cursor, text.end(), number);
    if (error != std::errc() || number < 1001 || number > IMA_UDIM_MAX) {
      return "Use UDIM tile numbers between 1001 and 2000, such as 1001, 1002";
    }
    tiles.append_non_duplicates(number);
    cursor = end;
  }
  std::sort(tiles.begin(), tiles.end());
  return nullptr;
}

/** Textures with coordinates of their own do not follow the tiles of the material. */
bool native_follows_tiles(const PaintStackItem &item)
{
  return !ELEM(StringRef(item.role), "UV_TEXTURE", "PATTERN_IMAGE", "PATTERN_REFERENCE", "OUTPUT_IMAGE");
}

/** Masks reveal everything until they are painted. */
bool native_starts_white(const MaterialPaintData &stack, const PaintStackItem &item)
{
  if (item.kind == PAINT_STACK_MASK || STREQ(item.role, "LOCAL_MASK")) {
    return true;
  }
  const PaintStackItem *parent = bke::material_paint::find(stack, item.parent_uid);
  return parent && parent->kind == PAINT_STACK_EFFECT && STREQ(parent->role, "MASK.PAINT");
}

namespace {

constexpr char history_key[] = "_gu_native_dabs";

Image *recorded_base(const Image &image)
{
  const IDProperty *history = IDP_GetPropertyFromGroup_null(image.id.properties, history_key);
  const IDProperty *base = history && history->type == IDP_GROUP ?
                               IDP_GetPropertyFromGroup_null(history, "base") :
                               nullptr;
  ID *id = base && base->type == IDP_ID ? IDP_ID_get(base) : nullptr;
  return id && GS(id->name) == ID_IM ? id_cast<Image *>(id) : nullptr;
}

/** Copy an image, including unsaved pixels, into the new layout and pack it. */
const char *expand(Main &main,
                   const MaterialPaintData &stack,
                   Image &source,
                   const bool white,
                   const Span<int> tiles,
                   Image *&result)
{
  if (ID_IS_LINKED(&source) || BKE_image_is_multiview(&source)) {
    return "Paint canvases must be local images with one view";
  }
  ImageUser user{};
  BKE_imageuser_default(&user);
  user.tile = source.tiles.first()->tile_number;
  ImBuf *first = BKE_image_acquire_ibuf(&source, &user, nullptr);
  const bool valid = first && first->channels == 4;
  const bool floating = valid && first->float_data();
  BKE_image_release_ibuf(&source, first, nullptr);
  if (!valid) {
    return "Restore missing paint canvases first";
  }
  const float fill[4] = {float(white), float(white), float(white), float(white)};
  if (const char *error = bke::material_paint::create_canvas(
          main,
          stack,
          source.id.name + 2,
          floating,
          IMB_colormanagement_space_name_is_data(source.colorspace_settings.name),
          fill,
          result,
          tiles))
  {
    return error;
  }
  STRNCPY_UTF8(result->colorspace_settings.name, source.colorspace_settings.name);
  for (const ImageTile &tile : source.tiles) {
    user.tile = source.source == IMA_SRC_TILED ? tile.tile_number : 1001;
    ImBuf *from = BKE_image_acquire_ibuf(&source, &user, nullptr);
    ImBuf *to = BKE_image_acquire_ibuf(result, &user, nullptr);
    const bool match = from && to && from->x == to->x && from->y == to->y &&
                       from->channels == 4 && to->channels == 4 &&
                       bool(from->float_data()) == floating && bool(to->float_data()) == floating;
    if (match) {
      const int64_t count = int64_t(from->x) * from->y * 4;
      if (floating) {
        std::copy_n(from->float_data(), count, to->float_data_for_write());
      }
      else {
        std::copy_n(from->byte_data(), count, to->byte_data_for_write());
      }
      IMB_partial_update_mark_full(to);
      IMB_mark_dirty(to);
    }
    BKE_image_release_ibuf(&source, from, nullptr);
    BKE_image_release_ibuf(result, to, nullptr);
    if (!match) {
      return "A paint canvas has missing tiles or a different size";
    }
  }
  if (!BKE_image_memorypack(result)) {
    return "Could not pack the new paint tiles";
  }
  result->alpha_mode = source.alpha_mode;
  return nullptr;
}

const char *add_tiles(Main &main, Material &material, const Span<int> tiles)
{
  MaterialPaintData &stack = material.native_paint;
  /* The originals stay untouched until every copy is complete. They are kept without users, so that
   * undo finds their latest pixels. */
  Map<Image *, Image *> images;
  Vector<Image *> sources;
  const auto copy = [&]() -> const char * {
    for (const PaintStackItem &item : stack.items) {
      if (!item.image || !native_follows_tiles(item)) {
        continue;
      }
      for (Image *image = item.image; image && !images.contains(image); image = recorded_base(*image)) {
        Image *result = nullptr;
        const char *error = expand(main, stack, *image, native_starts_white(stack, item), tiles, result);
        if (result) {
          images.add_new(image, result);
          sources.append(image);
        }
        if (error) {
          return error;
        }
      }
    }
    return nullptr;
  };
  if (const char *error = copy()) {
    for (Image *image : images.values()) {
      BKE_id_free(&main, image);
    }
    return error;
  }
  for (Image *source : sources) {
    Image *result = images.lookup(source);
    if (source->id.properties) {
      result->id.properties = IDP_CopyProperty(source->id.properties);
    }
    if (Image *base = recorded_base(*source)) {
      IDProperty *history = IDP_GetPropertyFromGroup(result->id.properties, history_key);
      IDP_AssignID(IDP_GetPropertyFromGroup(history, "base"), &images.lookup(base)->id, 0);
    }
  }
  for (PaintStackItem &item : stack.items) {
    if (item.image && native_follows_tiles(item)) {
      Image *result = images.lookup(item.image);
      id_us_min(&item.image->id);
      id_us_plus(&result->id);
      item.image = result;
    }
  }
  for (Image *image : images.values()) {
    id_us_min(&image->id);
  }
  /* Another material may paint on the same canvas. It keeps the canvas as it is. */
  Set<Image *> shared;
  for (const Material &other : main.materials) {
    for (const PaintStackItem &item : other.native_paint.items) {
      for (Image *image = item.image; image && shared.add(image);) {
        image = recorded_base(*image);
      }
    }
  }
  for (Image *source : sources) {
    if (shared.contains(source)) {
      continue;
    }
    /* Do not keep the original of a replaced recording in the file. */
    if (recorded_base(*source)) {
      IDProperty *history = IDP_GetPropertyFromGroup(source->id.properties, history_key);
      IDP_FreeFromGroup(history, IDP_GetPropertyFromGroup(history, "base"));
    }
    const std::string name = source->id.name + 2;
    BKE_id_rename(main, source->id, name + ".previous");
    BKE_id_rename(main, images.lookup(source)->id, name);
  }
  return nullptr;
}

wmOperatorStatus tiles_exec(bContext *C, wmOperator *op)
{
  Object *ob = CTX_data_active_object(C);
  Material *material = ob ? BKE_object_material_get(ob, ob->actcol) : nullptr;
  if (!material || !ID_IS_EDITABLE(material) || ID_IS_OVERRIDE_LIBRARY(material) ||
      !material->native_paint.version || bke::material_paint::validate(material->native_paint))
  {
    BKE_report(op->reports, RPT_ERROR, "Start painting on this material first");
    return OPERATOR_CANCELLED;
  }
  if (bke::material_paint::set_locked(material->native_paint)) {
    BKE_report(op->reports, RPT_ERROR, bke::material_paint::set_locked_message);
    return OPERATOR_CANCELLED;
  }
  Vector<int> tiles = bke::material_paint::tile_numbers(material->native_paint);
  const int64_t previous = tiles.size();
  if (const char *error = native_parse_tiles(RNA_string_get(op->ptr, "tiles"), tiles)) {
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  if (tiles.size() == previous) {
    BKE_report(op->reports, RPT_ERROR, "The material already has these tiles");
    return OPERATOR_CANCELLED;
  }
  Main &main = *CTX_data_main(C);
  if (const char *error = add_tiles(main, *material, tiles)) {
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  DEG_relations_tag_update(&main);
  BKE_texpaint_slot_refresh_cache(CTX_data_scene(C), material, ob);
  if (Image *image = bke::material_paint::active_image(material->native_paint)) {
    ED_space_image_sync(&main, image, true);
  }
  DEG_id_tag_update(&material->id, ID_RECALC_SHADING);
  WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, material);
  return OPERATOR_FINISHED;
}

}  // namespace

void PAINT_OT_native_tiles(wmOperatorType *ot)
{
  ot->name = "Add UV Tiles";
  ot->idname = "PAINT_OT_native_tiles";
  ot->description = "Extend every canvas of the material with empty UDIM tiles";
  ot->exec = tiles_exec;
  ot->flag = OPTYPE_REGISTER | OPTYPE_UNDO | OPTYPE_INTERNAL;
  RNA_def_string(ot->srna, "tiles", nullptr, 1024, "Tiles", "UDIM numbers to add, such as 1002, 1011");
}

}  // namespace blender
