/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include <cmath>

#include "DNA_space_types.h"

#include "MEM_guardedalloc.h"
#include "BLI_boxpack_2d.hh"
#include "BLI_listbase.hh"
#include "BLI_math_vector.hh"
#include "BLI_vector.hh"

#include "BKE_colortools.hh"
#include "BKE_context.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_main.hh"
#include "BKE_report.hh"
#include "BKE_screen.hh"

#include "IMB_imbuf.hh"
#include "IMB_imbuf_types.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "io_utils.hh"
#include "references_intern.hh"

namespace blender::ed::references {

static SpaceReferences *space_get(bContext *C)
{
  ScrArea *area = CTX_wm_area(C);
  return area && area->spacetype == SPACE_REFERENCES ?
             area->spacedata.first_as<SpaceReferences>() :
             nullptr;
}

static bool editable(bContext *C)
{
  const auto *space = space_get(C);
  return space && (!space->board || BKE_id_is_editable(CTX_data_main(C), &space->board->id));
}

static ReferenceBoard *new_board(bContext *C, const char *name)
{
  SpaceReferences &space = *space_get(C);
  space.show_original = false;
  space.board = BKE_id_new<ReferenceBoard>(CTX_data_main(C), name);
  /* As in the Image Editor, multiple views collectively ensure one real user. */
  id_us_min(&space.board->id);
  id_us_ensure_real(&space.board->id);
  space.center[0] = space.center[1] = 0;
  space.zoom = 1;
  WM_event_add_notifier(C, NC_SPACE | NA_ADDED, space.board);
  return space.board;
}

static void REFERENCES_OT_new(wmOperatorType *ot)
{
  ot->name = "New Board";
  ot->idname = "REFERENCES_OT_new";
  ot->description = "Create a reference board in this file";
  ot->poll = [](bContext *C) { return space_get(C) != nullptr; };
  ot->exec = [](bContext *C, wmOperator *op) {
    new_board(C, RNA_string_get(op->ptr, "name").c_str());
    return OPERATOR_FINISHED;
  };
  ot->flag = OPTYPE_UNDO;
  RNA_def_string(ot->srna, "name", "Board", MAX_ID_NAME - 2, "Name", "Board name");
}

struct ImportedImage {
  Image *image;
  float aspect;
};

/* Transfer one user to the board. New images already have that user. */
static bool add_image(Main *bmain, Vector<ImportedImage> &batch, Image *image, bool live)
{
  if (!image) {
    return false;
  }
  void *lock = nullptr;
  ImBuf *buf = BKE_image_acquire_ibuf(image, nullptr, &lock);
  const bool valid = buf && buf->x > 0 && buf->y > 0;
  if (valid) {
    if (live) {
      id_us_plus(&image->id);
    }
    batch.append({image, float(buf->x) / buf->y});
  }
  BKE_image_release_ibuf(image, buf, lock);
  if (!valid && !live) {
    BKE_id_free(bmain, image);
  }
  return valid;
}

/* Packing changes the buffer's format and dirty flag. Never pack the source buffer. */
static Image *snapshot(Main *bmain, ImBuf *owned, const char *name)
{
  if (!owned) {
    return nullptr;
  }
  Image *image = BKE_image_add_from_imbuf(bmain, owned, name);
  IMB_freeImBuf(owned);
  if (image && !BKE_image_memorypack(image)) {
    BKE_id_free(bmain, image);
    return nullptr;
  }
  return image;
}

static void pack_selected(ReferenceBoard &board, const float gap)
{
  Vector<ReferenceBoardItem *> items;
  Vector<BoxPack> boxes;
  float2 lo(FLT_MAX), hi(-FLT_MAX);
  for (ReferenceBoardItem &item : board.items) {
    if (!item.selected) {
      continue;
    }
    const float c = std::abs(std::cos(item.rotation)), s = std::abs(std::sin(item.rotation));
    const float2 size(item.size);
    const float2 bounds = size * c + float2(size.y, size.x) * s;
    lo = math::min(lo, float2(item.position) - bounds * 0.5f);
    hi = math::max(hi, float2(item.position) + bounds * 0.5f);
    BoxPack box{};
    box.w = bounds.x + gap;
    box.h = bounds.y + gap;
    box.index = items.size();
    items.append(&item);
    boxes.append(box);
  }
  float2 total;
  BLI_box_pack_2d(boxes.data(), boxes.size(), true, &total.x, &total.y);
  const float2 origin = (lo + hi - total) * 0.5f;
  for (const BoxPack &box : boxes) {
    ReferenceBoardItem &item = *items[box.index];
    item.position[0] = origin.x + box.x + box.w * 0.5f;
    item.position[1] = origin.y + box.y + box.h * 0.5f;
  }
}

static void place_batch(bContext *C, Span<ImportedImage> batch, const float2 anchor)
{
  SpaceReferences &space = *space_get(C);
  ReferenceBoard &board = space.board ? *space.board : *new_board(C, "Board");
  for (ReferenceBoardItem &item : board.items) {
    item.selected = false;
  }

  for (const ImportedImage &entry : batch) {
    auto *item = MEM_new<ReferenceBoardItem>(__func__);
    item->image = entry.image;
    item->selected = 1;
    item->size[0] = space.initial_width;
    item->size[1] = space.initial_width / entry.aspect;
    item->position[0] = anchor.x;
    item->position[1] = anchor.y;
    BLI_addtail(&board.items, item);
  }
  if (batch.size() > 1) {
    pack_selected(board, space.pack_padding);
  }
  WM_event_add_notifier(C, NC_SPACE | NA_EDITED, &board);
}

static wmOperatorStatus import_exec(bContext *C, wmOperator *op)
{
  Main *bmain = CTX_data_main(C);
  const bool link = RNA_boolean_get(op->ptr, "link");
  Vector<ImportedImage> batch;
  if (RNA_boolean_get(op->ptr, "clipboard")) {
    add_image(bmain, batch, snapshot(bmain, WM_clipboard_image_get(), "Clipboard"), false);
  }
  else if (WM_operator_properties_id_lookup_is_set(op->ptr)) {
    Image *source = id_cast<Image *>(
        WM_operator_properties_id_lookup_from_name_or_session_uid(bmain, op->ptr, ID_IM));
    if (source && ELEM(source->source, IMA_SRC_FILE, IMA_SRC_GENERATED) &&
        !BKE_image_is_multiview(source))
    {
      if (link) {
        add_image(bmain, batch, source, true);
      }
      else {
        void *lock = nullptr;
        ImBuf *buf = BKE_image_acquire_ibuf(source, nullptr, &lock);
        ImBuf *copy = buf ? IMB_dupImBuf(buf) : nullptr;
        BKE_image_release_ibuf(source, buf, lock);
        add_image(bmain, batch, snapshot(bmain, copy, "Snapshot"), false);
      }
    }
  }
  else {
    for (const std::string &path : ed::io::paths_from_operator_properties(op->ptr)) {
      Image *image = BKE_image_load(bmain, path.c_str());
      if (image && !link) {
        BKE_image_packfiles(op->reports, image, BKE_main_blendfile_path(bmain));
        if (!BKE_image_has_packedfile(image)) {
          BKE_id_free(bmain, image);
          image = nullptr;
        }
      }
      if (!add_image(bmain, batch, image, false)) {
        BKE_reportf(op->reports, RPT_WARNING, "Could not import '%s'", path.c_str());
      }
    }
  }
  if (batch.is_empty()) {
    BKE_report(op->reports, RPT_WARNING, "No readable still image to add");
    return OPERATOR_CANCELLED;
  }
  float2 anchor(space_get(C)->center);
  if (RNA_struct_property_is_set(op->ptr, "location")) {
    RNA_float_get_array(op->ptr, "location", anchor);
  }
  place_batch(C, batch, anchor);
  return OPERATOR_FINISHED;
}

static wmOperatorStatus import_invoke(bContext *C, wmOperator *op, const wmEvent *event)
{
  if (!RNA_boolean_get(op->ptr, "clipboard") &&
      !WM_operator_properties_id_lookup_is_set(op->ptr) &&
      !RNA_struct_property_is_set(op->ptr, "filepath") &&
      !RNA_struct_property_is_set(op->ptr, "files"))
  {
    return WM_operator_filesel(C, op, event);
  }
  const ARegion *region = CTX_wm_region(C);
  if (region && region->regiontype == RGN_TYPE_WINDOW) {
    const SpaceReferences &space = *space_get(C);
    const float2 anchor = float2(space.center) +
                          (float2(event->mval) - float2(region->winx, region->winy) * 0.5f) /
                              space.zoom;
    RNA_float_set_array(op->ptr, "location", anchor);
  }
  return import_exec(C, op);
}

static void REFERENCES_OT_add(wmOperatorType *ot)
{
  ot->name = "Add Reference Images";
  ot->idname = "REFERENCES_OT_add";
  ot->description = "Place images on the board, embedding independent copies by default";
  ot->poll = editable;
  ot->invoke = import_invoke;
  ot->exec = import_exec;
  ot->flag = OPTYPE_UNDO;
  WM_operator_properties_filesel(ot,
                                 FILE_TYPE_FOLDER | FILE_TYPE_IMAGE,
                                 FILE_SPECIAL,
                                 FILE_OPENFILE,
                                 WM_FILESEL_FILEPATH | WM_FILESEL_DIRECTORY | WM_FILESEL_FILES,
                                 FILE_DEFAULTDISPLAY,
                                 FILE_SORT_DEFAULT);
  WM_operator_properties_id_lookup(ot, true);
  PropertyRNA *prop = RNA_def_boolean(
      ot->srna, "link", false, "Link", "Use an external file or live Blender image");
  RNA_def_property_flag(prop, PROP_SKIP_SAVE);
  prop = RNA_def_boolean(ot->srna, "clipboard", false, "Paste", "Use clipboard pixels");
  RNA_def_property_flag(prop, PROP_HIDDEN | PROP_SKIP_SAVE);
  prop = RNA_def_float_vector(
      ot->srna, "location", 2, nullptr, -FLT_MAX, FLT_MAX, "Location", "Board coordinates", -1000, 1000);
  RNA_def_property_flag(prop, PROP_HIDDEN | PROP_SKIP_SAVE);
}

static bool has_selection(bContext *C)
{
  if (editable(C) && space_get(C)->board) {
    for (const ReferenceBoardItem &item : space_get(C)->board->items) {
      if (item.selected) {
        return true;
      }
    }
  }
  return false;
}

/* Test the separating axes of both rectangles so empty corners of rotated images are ignored. */
static bool box_intersects(const ReferenceBoardItem &item, const float2 center, const float2 half)
{
  const float2 delta = center - float2(item.position);
  const float2 extent = float2(item.size) * 0.5f;
  const float c = std::cos(item.rotation), s = std::sin(item.rotation);
  const float ac = std::abs(c), as = std::abs(s);
  return std::abs(delta.x) <= half.x + ac * extent.x + as * extent.y &&
         std::abs(delta.y) <= half.y + as * extent.x + ac * extent.y &&
         std::abs(c * delta.x + s * delta.y) <= extent.x + ac * half.x + as * half.y &&
         std::abs(c * delta.y - s * delta.x) <= extent.y + as * half.x + ac * half.y;
}

static wmOperatorStatus select_box_exec(bContext *C, wmOperator *op)
{
  const SpaceReferences &space = *space_get(C);
  const ARegion *region = CTX_wm_region(C);
  rcti rect;
  WM_operator_properties_border_to_rcti(op, &rect);
  const float2 lo(rect.xmin, rect.ymin), hi(rect.xmax, rect.ymax);
  const float2 center = float2(space.center) +
                        (lo + hi - float2(region->winx, region->winy)) * (0.5f / space.zoom);
  const float2 half = (hi - lo) * (0.5f / space.zoom);
  const bool extend = RNA_boolean_get(op->ptr, "extend");
  for (ReferenceBoardItem &item : space.board->items) {
    item.selected = (extend && item.selected) || box_intersects(item, center, half);
  }
  WM_event_add_notifier(C, NC_SPACE | NA_EDITED, space.board);
  return OPERATOR_FINISHED;
}

static void REFERENCES_OT_select_box(wmOperatorType *ot)
{
  ot->name = "Box Select";
  ot->idname = "REFERENCES_OT_select_box";
  ot->description = "Select references touched by the rectangle";
  ot->poll = [](bContext *C) {
    return editable(C) && space_get(C)->board && CTX_wm_region(C) &&
           CTX_wm_region(C)->regiontype == RGN_TYPE_WINDOW;
  };
  ot->invoke = WM_gesture_box_invoke;
  ot->modal = WM_gesture_box_modal;
  ot->cancel = WM_gesture_box_cancel;
  ot->exec = select_box_exec;
  ot->flag = OPTYPE_UNDO;
  WM_operator_properties_gesture_box(ot);
  PropertyRNA *prop = RNA_def_boolean(ot->srna, "extend", false, "Extend", "Keep existing selection");
  RNA_def_property_flag(prop, PROP_SKIP_SAVE);
}

static wmOperatorStatus pack_exec(bContext *C, wmOperator *)
{
  auto &space = *space_get(C);
  pack_selected(*space.board, space.pack_padding);
  WM_event_add_notifier(C, NC_SPACE | NA_EDITED, space.board);
  return OPERATOR_FINISHED;
}

static void REFERENCES_OT_pack(wmOperatorType *ot)
{
  ot->name = "Pack Selected";
  ot->idname = "REFERENCES_OT_pack";
  ot->description = "Arrange selected references tightly without resizing or rotating them";
  ot->poll = has_selection;
  ot->exec = pack_exec;
  ot->flag = OPTYPE_UNDO;
}

static void REFERENCES_OT_flip(wmOperatorType *ot)
{
  static const EnumPropertyItem axes[] = {
      {1, "HORIZONTAL", 0, "Horizontal", "Mirror left to right"},
      {2, "VERTICAL", 0, "Vertical", "Mirror top to bottom"},
      {0, nullptr, 0, nullptr, nullptr},
  };
  ot->name = "Flip References";
  ot->idname = "REFERENCES_OT_flip";
  ot->description = "Mirror each selected reference within its own bounds";
  ot->poll = has_selection;
  ot->exec = [](bContext *C, wmOperator *op) {
    SpaceReferences &space = *space_get(C);
    space.show_original = false;
    const int axis = RNA_enum_get(op->ptr, "axis");
    for (ReferenceBoardItem &item : space.board->items) {
      if (item.selected) {
        ReferenceAdjustments &settings = item.adjustments;
        settings.flip = settings.enabled ? (settings.flip ^ axis) : (settings.flip | axis);
        settings.enabled = true;
      }
    }
    WM_event_add_notifier(C, NC_SPACE | NA_EDITED, space.board);
    return OPERATOR_FINISHED;
  };
  ot->flag = OPTYPE_REGISTER | OPTYPE_UNDO;
  RNA_def_enum(ot->srna, "axis", axes, 1, "Axis", "Direction to flip");
}

static void REFERENCES_OT_delete(wmOperatorType *ot)
{
  ot->name = "Remove Selected";
  ot->idname = "REFERENCES_OT_delete";
  ot->description = "Remove selected images from this board";
  ot->poll = has_selection;
  ot->exec = [](bContext *C, wmOperator *) {
    auto &board = *space_get(C)->board;
    for (ReferenceBoardItem &item : board.items.items_mutable()) {
      if (item.selected) {
        if (item.image) {
          id_us_min(&item.image->id);
        }
        BLI_remlink(&board.items, &item);
        BKE_curvemapping_free(item.adjustments.curves);
        MEM_delete(&item);
      }
    }
    WM_event_add_notifier(C, NC_SPACE | NA_EDITED, &board);
    return OPERATOR_FINISHED;
  };
  ot->flag = OPTYPE_UNDO;
}

static bool board_editable(bContext *C)
{
  return editable(C) && space_get(C)->board;
}

static void REFERENCES_OT_grayscale(wmOperatorType *ot)
{
  ot->name = "Black & White";
  ot->idname = "REFERENCES_OT_grayscale";
  ot->description = "Toggle grayscale for the whole reference board";
  ot->poll = board_editable;
  ot->exec = [](bContext *C, wmOperator *) {
    SpaceReferences &space = *space_get(C);
    space.show_original = false;
    ReferenceAdjustments &settings = space.board->adjustments;
    settings.grayscale = !(settings.enabled && settings.grayscale);
    settings.enabled = true;
    WM_event_add_notifier(C, NC_SPACE | NA_EDITED, space.board);
    return OPERATOR_FINISHED;
  };
  ot->flag = OPTYPE_UNDO;
}

static wmOperatorStatus apply_settings(bContext *C,
                                       const ReferenceAdjustments &settings,
                                       const bool all)
{
  SpaceReferences &space = *space_get(C);
  if (space.edit_selection && !all && !has_selection(C)) {
    return OPERATOR_CANCELLED;
  }
  space.show_original = false;
  if (all || !space.edit_selection) {
    BKE_curvemapping_free(space.board->adjustments.curves);
    space.board->adjustments = settings;
  }
  if (all || space.edit_selection) {
    for (ReferenceBoardItem &item : space.board->items) {
      if (all || item.selected) {
        BKE_curvemapping_free(item.adjustments.curves);
        item.adjustments = settings;
      }
    }
  }
  WM_event_add_notifier(C, NC_SPACE | NA_EDITED, space.board);
  return OPERATOR_FINISHED;
}

static wmOperatorStatus reset_exec(bContext *C, wmOperator *op)
{
  return apply_settings(C, {}, RNA_boolean_get(op->ptr, "all"));
}

enum StudyPreset {
  Original,
  Grayscale,
  HighContrast,
  SculptStudy,
  PlaneStudy,
  Silhouette,
  PrimaryForms,
  ShadowDetail,
};

static void REFERENCES_OT_preset(wmOperatorType *ot)
{
  static const EnumPropertyItem presets[] = {
      {Original, "ORIGINAL", 0, "Original", "Reset the chosen scope"},
      {Grayscale, "GRAYSCALE", 0, "Grayscale", "Display luminance"},
      {HighContrast, "HIGH_CONTRAST", 0, "High Contrast", "Separate tones while retaining color"},
      {SculptStudy, "SCULPT_STUDY", 0, "Sculpt Study", "Emphasize form in grayscale"},
      {PlaneStudy, "PLANE_STUDY", 0, "Plane Study", "Separate five tonal planes"},
      {Silhouette, "SILHOUETTE", 0, "Silhouette", "Separate dark and light"},
      {PrimaryForms, "PRIMARY_FORMS", 0, "Primary Forms", "Soften fine detail in grayscale"},
      {ShadowDetail, "SHADOW_DETAIL", 0, "Shadow Detail", "Reveal darker midtones"},
      {0, nullptr, 0, nullptr, nullptr},
  };
  ot->name = "Study Preset";
  ot->idname = "REFERENCES_OT_preset";
  ot->description = "Replace adjustments in the chosen scope";
  ot->poll = board_editable;
  ot->exec = [](bContext *C, wmOperator *op) {
    ReferenceAdjustments settings;
    switch (StudyPreset(RNA_enum_get(op->ptr, "preset"))) {
      case Original:
        break;
      case Grayscale:
        settings.grayscale = true;
        break;
      case HighContrast:
        settings.contrast = 0.4f;
        break;
      case SculptStudy:
        settings.grayscale = true;
        settings.contrast = 0.2f;
        break;
      case PlaneStudy:
        settings.grayscale = true;
        settings.mode = 1;
        break;
      case Silhouette:
        settings.mode = 2;
        break;
      case PrimaryForms:
        settings.grayscale = true;
        settings.blur = 12;
        break;
      case ShadowDetail:
        settings.shadows = 0.6f;
        break;
    }
    return apply_settings(C, settings, false);
  };
  ot->flag = OPTYPE_UNDO;
  RNA_def_enum(ot->srna, "preset", presets, Original, "Study Preset", "");
}

static void REFERENCES_OT_reset_adjustments(wmOperatorType *ot)
{
  ot->name = "Reset Adjustments";
  ot->idname = "REFERENCES_OT_reset_adjustments";
  ot->description = "Restore neutral display settings";
  ot->poll = board_editable;
  ot->invoke = [](bContext *C, wmOperator *op, const wmEvent * /*event*/) {
    if (RNA_boolean_get(op->ptr, "all")) {
      return WM_operator_confirm_message(C, op, "Reset the entire board and all image adjustments?");
    }
    return reset_exec(C, op);
  };
  ot->exec = reset_exec;
  ot->flag = OPTYPE_UNDO;
  RNA_def_boolean(ot->srna, "all", false, "All", "Reset the board and every placement");
}

static void REFERENCES_OT_curves(wmOperatorType *ot)
{
  ot->name = "RGB Curves";
  ot->idname = "REFERENCES_OT_curves";
  ot->description = "Enable, copy or clear curves in the chosen scope";
  ot->poll = board_editable;
  ot->exec = [](bContext *C, wmOperator *op) {
    SpaceReferences &space = *space_get(C);
    Vector<ReferenceAdjustments *> targets;
    if (space.edit_selection) {
      for (ReferenceBoardItem &item : space.board->items) {
        if (item.selected) {
          targets.append(&item.adjustments);
        }
      }
    }
    else {
      targets.append(&space.board->adjustments);
    }
    if (targets.is_empty()) {
      return OPERATOR_CANCELLED;
    }
    const bool clear = RNA_boolean_get(op->ptr, "clear");
    const bool copy = RNA_boolean_get(op->ptr, "copy_to_selected");
    for (ReferenceAdjustments *target : targets) {
      if (clear) {
        BKE_curvemapping_free(target->curves);
        target->curves = nullptr;
      }
      else if (copy && target != targets.first()) {
        BKE_curvemapping_free(target->curves);
        target->curves = BKE_curvemapping_copy(targets.first()->curves);
      }
      else if (!target->curves) {
        target->curves = BKE_curvemapping_add(4, 0, 0, 1, 1);
      }
    }
    space.show_original = false;
    WM_event_add_notifier(C, NC_SPACE | NA_EDITED, space.board);
    return OPERATOR_FINISHED;
  };
  ot->flag = OPTYPE_UNDO;
  PropertyRNA *prop = RNA_def_boolean(ot->srna, "clear", false, "Clear", "Remove RGB curves");
  RNA_def_property_flag(prop, PROP_SKIP_SAVE);
  prop = RNA_def_boolean(ot->srna,
                         "copy_to_selected",
                         false,
                         "Copy",
                         "Copy the first selected curve to all selected images");
  RNA_def_property_flag(prop, PROP_SKIP_SAVE);
}

void register_operators()
{
  WM_operatortype_append(REFERENCES_OT_preset);
  WM_operatortype_append(REFERENCES_OT_curves);
  WM_operatortype_append(REFERENCES_OT_grayscale);
  WM_operatortype_append(REFERENCES_OT_reset_adjustments);
  WM_operatortype_append(REFERENCES_OT_new);
  WM_operatortype_append(REFERENCES_OT_add);
  WM_operatortype_append(REFERENCES_OT_select_box);
  WM_operatortype_append(REFERENCES_OT_pack);
  WM_operatortype_append(REFERENCES_OT_flip);
  WM_operatortype_append(REFERENCES_OT_delete);
}

}  // namespace blender::ed::references
