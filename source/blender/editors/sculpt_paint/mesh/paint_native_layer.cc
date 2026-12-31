/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "BKE_context.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_library.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_report.hh"
#include "BLI_listbase.hh"
#include "BLI_string_utf8.hh"
#include "BLI_vector.hh"
#include "DEG_depsgraph.hh"
#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_object_types.h"
#include "ED_image.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"

namespace blender {
namespace {

using namespace bke::material_paint;

enum LayerAction {
  AddPaint = 1,
  AddFill,
  AddGroup,
  AddMask,
  AddCanvas,
  Select,
  ToggleLock,
  ToggleClip,
  ToggleHidden,
  Raise,
  Lower,
};

static const char *move_layer(MaterialPaintData &stack, PaintStackItem &layer, bool up)
{
  PaintStackItem *other = up ? layer.next : layer.prev;
  while (other && (other->kind != PAINT_STACK_LAYER || !STREQ(other->parent_uid, layer.parent_uid))) {
    other = up ? other->next : other->prev;
  }
  if (!other) {
    return "No adjacent layer in this group";
  }
  /* Reorder the two roots and their descendants, keeping all child pointers valid. */
  Vector<PaintStackItem *> original;
  Vector<PaintStackItem *> moving;
  for (PaintStackItem &item : stack.items) {
    original.append(&item);
    if (&item == &layer || (&item != &layer && item.parent_uid[0] &&
                            moving.contains(find(stack, item.parent_uid))))
    {
      moving.append(&item);
    }
  }
  for (PaintStackItem *item : moving) {
    BLI_remlink(&stack.items, item);
  }
  PaintStackItem *next = up ? other->next : other;
  for (PaintStackItem *item : moving) {
    BLI_insertlinkbefore(&stack.items, next, item);
  }
  if (const char *error = validate(stack)) {
    stack.items.clear_no_delete();
    for (PaintStackItem *item : original) {
      BLI_addtail(&stack.items, item);
    }
    return error;
  }
  return nullptr;
}

static const char *edit_layer(Main &main, MaterialPaintData &stack, wmOperator &op)
{
  const auto action = LayerAction(RNA_enum_get(op.ptr, "action"));
  const std::string uid = RNA_string_get(op.ptr, "uid");
  const std::string name = RNA_string_get(op.ptr, "name");
  const std::string role = RNA_string_get(op.ptr, "channel");
  PaintStackItem *owner = uid.empty() ? nullptr : find(stack, uid.c_str());
  if (!owner && (!uid.empty() || !ELEM(action, AddPaint, AddFill, AddGroup))) {
    return "Missing paint owner";
  }
  if (action == Select) {
    STRNCPY_UTF8(stack.active_uid, owner->uid);
    return nullptr;
  }
  if (ELEM(action, ToggleLock, ToggleClip, ToggleHidden)) {
    owner->flags ^= action == ToggleLock ? Locked : action == ToggleClip ? Clip : Hidden;
    return nullptr;
  }
  if (ELEM(action, Raise, Lower)) {
    if (owner->kind != PAINT_STACK_LAYER) {
      return "Select a layer to reorder";
    }
    return move_layer(stack, *owner, action == Raise);
  }
  if (owner && (owner->flags & Locked)) {
    return "Paint owner is locked";
  }

  PaintStackItem *last = stack.items.last();
  PaintStackItem *selected = nullptr;
  Image *created = nullptr;
  const auto create = [&]() -> const char * {
    if (ELEM(action, AddPaint, AddFill, AddGroup)) {
      const auto kind = action == AddGroup ? PAINT_STACK_GROUP : PAINT_STACK_LAYER;
      if (const char *error = append(stack, kind, name.c_str(), uid.c_str(), nullptr, nullptr,
                                     nullptr, nullptr, selected))
      {
        return error;
      }
      if (action == AddGroup) {
        return nullptr;
      }
      owner = selected;
      owner->flags = action == AddFill ? Fill : PaintRGB;
      PaintStackItem *color = nullptr;
      for (const char *channel : {"color", "roughness", "metallic", "height"}) {
        PaintStackItem *item;
        if (const char *error = append(stack, PAINT_STACK_CHANNEL, "", owner->uid, nullptr,
                                       channel, nullptr, nullptr, item))
        {
          return error;
        }
        if (STREQ(channel, "color")) {
          color = item;
          RNA_float_get_array(op.ptr, "color", item->value);
        }
        else {
          item->flags |= Locked;
        }
      }
      if (action == AddFill) {
        return nullptr;
      }
      owner = color;
    }
    const auto kind = action == AddMask ? PAINT_STACK_MASK : PAINT_STACK_TARGET;
    if (action == AddCanvas && owner->kind == PAINT_STACK_LAYER) {
      PaintStackItem *channel = nullptr;
      for (PaintStackItem &item : stack.items) {
        if (item.kind == PAINT_STACK_CHANNEL && STREQ(item.parent_uid, owner->uid) &&
            role == item.role)
        {
          channel = &item;
          break;
        }
      }
      if (!channel) {
        if (const char *error = append(stack, PAINT_STACK_CHANNEL, "", owner->uid, nullptr,
                                       role.c_str(), nullptr, nullptr, channel))
        {
          return error;
        }
      }
      owner = channel;
    }
    for (const PaintStackItem &item : stack.items) {
      if (item.kind == kind && STREQ(item.parent_uid, owner->uid)) {
        return "Paint owner already has this canvas";
      }
    }
    const bool mask = kind == PAINT_STACK_MASK;
    const bool height = !mask && STREQ(owner->role, "height");
    const float white[4] = {1, 1, 1, 1};
    const float clear[4] = {};
    created = BKE_image_add_generated(&main, stack.resolution, stack.resolution, name.c_str(),
                                      32, height, IMA_GENTYPE_BLANK, mask ? white : clear,
                                      false, mask || !STREQ(owner->role, "color"), false);
    if (!created) {
      return "Could not allocate canvas";
    }
    const char *error = append(stack, kind, name.c_str(), owner->uid, nullptr, nullptr,
                               created, nullptr, selected);
    if (!error && action == AddCanvas) {
      owner->flags &= ~Locked;
    }
    return error;
  };
  if (const char *error = create()) {
    while (stack.items.last() != last) {
      remove(stack, *stack.items.last());
    }
    if (created) {
      BKE_id_free(&main, created);
    }
    return error;
  }
  if (created) {
    id_us_min(&created->id);
  }
  STRNCPY_UTF8(stack.active_uid, selected->uid);
  return nullptr;
}

static wmOperatorStatus native_layer_exec(bContext *C, wmOperator *op)
{
  Object *ob = CTX_data_active_object(C);
  Material *mat = ob ? BKE_object_material_get(ob, ob->actcol) : nullptr;
  if (!mat || !ID_IS_EDITABLE(mat) || ID_IS_OVERRIDE_LIBRARY(mat)) {
    return OPERATOR_CANCELLED;
  }
  MaterialPaintData &stack = mat->native_paint;
  if (stack.version != format_version || stack.resolution > 8192 || validate(stack)) {
    BKE_report(op->reports, RPT_ERROR, "Initialize a valid native stack up to 8192 square");
    return OPERATOR_CANCELLED;
  }
  if (const char *error = edit_layer(*CTX_data_main(C), stack, *op)) {
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  BKE_texpaint_slot_refresh_cache(CTX_data_scene(C), mat, ob);
  if (Image *image = active_image(stack)) {
    ED_space_image_sync(CTX_data_main(C), image, true);
  }
  DEG_id_tag_update(&mat->id, ID_RECALC_SHADING);
  WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, mat);
  return OPERATOR_FINISHED;
}

}  // namespace

void PAINT_OT_native_layer(wmOperatorType *ot)
{
  static const EnumPropertyItem actions[] = {
      {AddPaint, "PAINT", 0, "Add Paint Layer", ""},
      {AddFill, "FILL", 0, "Add Fill Layer", ""},
      {AddGroup, "GROUP", 0, "Add Group", ""},
      {AddMask, "MASK", 0, "Add Mask", ""},
      {AddCanvas, "CANVAS", 0, "Add Channel Canvas", ""},
      {Select, "SELECT", 0, "Select", ""},
      {ToggleLock, "LOCK", 0, "Toggle Lock", ""},
      {ToggleClip, "CLIP", 0, "Toggle Clipping", ""},
      {ToggleHidden, "HIDE", 0, "Toggle Visibility", ""},
      {Raise, "UP", 0, "Move Up", ""},
      {Lower, "DOWN", 0, "Move Down", ""},
      {0, nullptr, 0, nullptr, nullptr},
  };
  ot->name = "Edit Paint Layer";
  ot->idname = "PAINT_OT_native_layer";
  ot->description = "Edit a native material paint stack";
  ot->exec = native_layer_exec;
  ot->flag = OPTYPE_UNDO | OPTYPE_INTERNAL;
  RNA_def_enum(ot->srna, "action", actions, AddPaint, "Action", "Layer command");
  RNA_def_string(ot->srna, "uid", nullptr, 64, "Item", "Edited item or parent identifier");
  RNA_def_string(ot->srna, "name", "Paint", 64, "Name", "New item name");
  RNA_def_string(ot->srna, "channel", "color", 64, "Channel", "Canvas role");
  static const float color[4] = {0.5f, 0.5f, 0.5f, 1};
  RNA_def_float_color(ot->srna, "color", 4, color, 0, 1, "Color", "Fill color", 0, 1);
}

}  // namespace blender
