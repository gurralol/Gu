/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include "DNA_space_types.h"

#include "BLI_listbase.hh"

#include "BKE_colortools.hh"
#include "BKE_idtype.hh"
#include "BKE_lib_id.hh"
#include "BKE_lib_query.hh"

#include "BLO_read_write.hh"
#include "BLT_translation.hh"

namespace blender {

static void board_init(ID *id)
{
  /* Boards belong to the file, even when no editor is open. */
  id_fake_user_set(id);
  id_cast<ReferenceBoard *>(id)->adjustments = {};
}

static void board_copy(Main *, std::optional<Library *>, ID *dst, const ID *src, int)
{
  ReferenceBoard &board = *id_cast<ReferenceBoard *>(dst);
  BLI_duplicatelist(&board.items, &id_cast<const ReferenceBoard *>(src)->items);
  board.adjustments.curves = BKE_curvemapping_copy(board.adjustments.curves);
  for (ReferenceBoardItem &item : board.items) {
    item.adjustments.curves = BKE_curvemapping_copy(item.adjustments.curves);
  }
}

static void board_free(ID *id)
{
  ReferenceBoard &board = *id_cast<ReferenceBoard *>(id);
  BKE_curvemapping_free(board.adjustments.curves);
  for (ReferenceBoardItem &item : board.items) {
    BKE_curvemapping_free(item.adjustments.curves);
  }
  board.items.free_no_destruct();
}

static void board_foreach_id(ID *id, LibraryForeachIDData *data)
{
  for (ReferenceBoardItem &item : id_cast<ReferenceBoard *>(id)->items) {
    BKE_LIB_FOREACHID_PROCESS_IDSUPER(data, item.image, IDWALK_CB_USER);
  }
}

static void board_write(BlendWriter *writer, ID *id, const void *address)
{
  ReferenceBoard *board = id_cast<ReferenceBoard *>(id);
  writer->write_id_struct(address, board);
  BKE_id_blend_write(writer, id);
  writer->write_struct_list(&board->items);
  if (board->adjustments.curves) {
    BKE_curvemapping_blend_write(writer, board->adjustments.curves);
  }
  for (const ReferenceBoardItem &item : board->items) {
    if (item.adjustments.curves) {
      BKE_curvemapping_blend_write(writer, item.adjustments.curves);
    }
  }
}

static void board_read(BlendDataReader *reader, ID *id)
{
  ReferenceBoard &board = *id_cast<ReferenceBoard *>(id);
  BLO_read_struct_list(reader, ReferenceBoardItem, &board.items);
  const auto read_curves = [&](ReferenceAdjustments &settings) {
    BLO_read_struct(reader, CurveMapping, &settings.curves);
    if (settings.curves) {
      BKE_curvemapping_blend_read(reader, settings.curves);
    }
  };
  read_curves(board.adjustments);
  for (ReferenceBoardItem &item : board.items) {
    read_curves(item.adjustments);
  }
  /* Files predating adjustments have zero-filled fields. Gamma is strictly positive. */
  if (board.adjustments.gamma == 0) {
    board.adjustments = {};
    for (ReferenceBoardItem &item : board.items) {
      item.adjustments = {};
    }
  }
}

IDTypeInfo IDType_ID_RB = {
    .id_code = ReferenceBoard::id_type,
    .id_filter = FILTER_ID_RB,
    .dependencies_id_types = FILTER_ID_IM,
    .main_listbase_index = INDEX_ID_RB,
    .struct_size = sizeof(ReferenceBoard),
    .name = "ReferenceBoard",
    .name_plural = N_("reference_boards"),
    .translation_context = "ReferenceBoard",
    .flags = IDTYPE_FLAGS_NO_ANIMDATA,
    .asset_type_info = nullptr,
    .init_data = board_init,
    .copy_data = board_copy,
    .free_data = board_free,
    .make_local = nullptr,
    .foreach_id = board_foreach_id,
    .foreach_cache = nullptr,
    .foreach_path = nullptr,
    .foreach_working_space_color = nullptr,
    .foreach_asset_weak_reference = nullptr,
    .owner_pointer_get = nullptr,
    .blend_write = board_write,
    .blend_read_data = board_read,
    .blend_read_after_liblink = nullptr,
    .blend_read_undo_preserve = nullptr,
    .lib_override_apply_post = nullptr,
};

}  // namespace blender
