/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "BKE_context.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_idprop.hh"
#include "BKE_lib_remap.hh"
#include "BKE_library.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "IMB_imbuf_types.hh"
#include "BKE_report.hh"
#include "BLI_listbase.hh"
#include "BLI_map.hh"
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
  Duplicate,
  MergeVisible,
  Flatten,
  Start,
  AddFilter,
  AddAnchor,
  RemoveEffect,
  AddPaintEffect,
  AddNoise,
  AddGenerator,
  AddFolder,
  MoveMask,
  InsertPoint,
  RemovePoint,
  ChangeHandle,
  ToggleExtend,
  AddPattern,
  SnapshotCopy,
};

/* Move an entire subtree, preserving child order and external pointers. */
static const char *move_subtree(MaterialPaintData &stack,
                                PaintStackItem &layer,
                                PaintStackItem *other,
                                const bool after)
{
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
  PaintStackItem *next = other && after ? other->next : other;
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

static const char *move_layer(MaterialPaintData &stack, PaintStackItem &layer, bool up)
{
  PaintStackItem *other = up ? layer.next : layer.prev;
  while (other && (other->kind != PAINT_STACK_LAYER || !STREQ(other->parent_uid, layer.parent_uid))) {
    other = up ? other->next : other->prev;
  }
  if (!other) {
    return "No adjacent layer in this group";
  }
  return move_subtree(stack, layer, other, up);
}

}  // namespace

Image *native_copy_canvas(Main &main, Image &image)
{
  if (!BKE_image_has_packedfile(&image) || BKE_image_is_multiview(&image)) {
    return nullptr;
  }
  /* A regular ID copy only contains the last packed revision. Snapshot newer pixels
   * without clearing the source's dirty flag or replacing its last good revision. */
  const bool dirty = BKE_image_is_dirty(&image);
  if (dirty && !BKE_image_autosave_memorypack(&image)) {
    return nullptr;
  }
  Image *copy = id_cast<Image *>(BKE_id_copy(&main, &image.id));
  if (dirty) {
    BKE_image_clear_autosave(&image);
    BKE_image_free_packedfiles(copy);
    std::swap(copy->packedfiles, copy->autosave_packedfiles);
  }
  BKE_image_clear_autosave(copy);
  return copy;
}

namespace {

static const char *duplicate_layer(Main &main, MaterialPaintData &stack, PaintStackItem &layer)
{
  if (layer.kind != PAINT_STACK_LAYER) {
    return "Select a layer to duplicate";
  }
  Map<StringRef, PaintStackItem *> copied;
  Map<Image *, Image *> images;
  PaintStackItem *last = stack.items.last();
  PaintStackItem *selected = nullptr;
  const auto duplicate = [&]() -> const char * {
    for (PaintStackItem *item = &layer; item; item = item->next) {
      PaintStackItem *parent = copied.lookup_default(item->parent_uid, nullptr);
      if (item == &layer || parent) {
        Image *image = nullptr;
        if (item->image) {
          image = images.lookup_or_add_cb(item->image,
                                          [&]() { return native_copy_canvas(main, *item->image); });
          if (!image) {
            return "Cannot copy this canvas, check packed tiles";
          }
        }
        PaintStackItem *copy;
        PaintStackItem *source = copied.lookup_default(item->source_uid, nullptr);
        if (const char *error = append(stack,
                                       item->kind,
                                       item->name,
                                       parent ? parent->uid : item->parent_uid,
                                       source ? source->uid : item->source_uid,
                                       item->role,
                                       image,
                                       nullptr,
                                       copy))
        {
          return error;
        }
        copied.add_new(item->uid, copy);
        copy->flags = item->flags;
        copy->opacity = item->opacity;
        copy->blend = item->blend;
        std::copy_n(item->value, 4, copy->value);
        if (STREQ(stack.active_uid, item->uid) || (!selected && image)) {
          selected = copy;
        }
      }
      if (item == last) {
        break;
      }
    }
    return nullptr;
  };
  if (const char *error = duplicate()) {
    while (stack.items.last() != last) {
      remove(stack, *stack.items.last());
    }
    for (Image *image : images.values()) {
      if (image) {
        BKE_id_free(&main, image);
      }
    }
    return error;
  }
  for (Image *image : images.values()) {
    id_us_min(&image->id);
  }
  if (!selected) {
    selected = copied.lookup(layer.uid);
  }
  STRNCPY_UTF8(stack.active_uid, selected->uid);
  return nullptr;
}

/** Copy a complete authored stack without switching the artist's material. The library
 * writer serializes packed files, so snapshot dirty pixels and all replay bases first. */
static const char *snapshot_copy(Main &main, Scene *scene, Material &source, const char *name)
{
  if (!name[0] || BKE_libblock_find_name(&main, ID_MA, name)) {
    return "Choose an unused material name";
  }
  Vector<Image *> images;
  Set<Image *> seen;
  for (const PaintStackItem &item : source.native_paint.items) {
    if (item.image && seen.add(item.image)) {
      images.append(item.image);
    }
  }
  for (int i = 0; i < images.size(); i++) {
    Image *image = images[i];
    if (ID_IS_LINKED(image) || !BKE_image_has_packedfile(image) ||
        BLI_listbase_count(&image->tiles) != BLI_listbase_count(&image->packedfiles))
    {
      return "Pack all paint and recorded original tiles before saving this asset";
    }
    const IDProperty *history = IDP_GetPropertyFromGroup_null(image->id.properties, "_gu_native_dabs");
    if (history) {
      const IDProperty *base = history->type == IDP_GROUP ? IDP_GetPropertyFromGroup(history, "base") : nullptr;
      ID *id = base && base->type == IDP_ID ? IDP_ID_get(base) : nullptr;
      if (!id || GS(id->name) != ID_IM || id == &image->id) {
        return "Missing recorded original";
      }
      if (seen.add(id_cast<Image *>(id))) {
        images.append(id_cast<Image *>(id));
      }
    }
  }
  bke::id::IDRemapper remapper;
  Vector<ID *> ids;
  for (Image *image : images) {
    Image *copy = native_copy_canvas(main, *image);
    if (!copy) {
      for (ID *id : ids) {
        BKE_id_free(&main, id);
      }
      return "Unable to preserve packed paint data";
    }
    remapper.add(&image->id, &copy->id);
    ids.append(&copy->id);
  }
  Material *result = id_cast<Material *>(BKE_id_copy(&main, &source.id));
  BKE_id_rename(main, result->id, name);
  ids.append(&result->id);
  BKE_libblock_relink_multiple(&main, ids, ID_REMAP_TYPE_REMAP, remapper, ID_REMAP_SKIP_USER_CLEAR);
  for (ID *id : ids) {
    id_us_min(id);
  }
  id_fake_user_set(&result->id);
  BKE_texpaint_slot_refresh_cache(scene, result, nullptr);
  DEG_id_tag_update(&result->id, ID_RECALC_SHADING);
  return nullptr;
}

static const char *flatten_copy(
    Main &main, Scene *scene, Material &source, const bool merge, const char *name)
{
  const MaterialPaintData &input = source.native_paint;
  if (!name[0] || BKE_libblock_find_name(&main, ID_MA, name)) {
    return "Choose an unused material name";
  }
  Vector<const char *> roles;
  if (const char *error = output_roles(input, roles)) {
    return error;
  }
  Material *result = id_cast<Material *>(BKE_id_copy(&main, &source.id));
  BKE_id_rename(main, result->id, name);
  MaterialPaintData &stack = result->native_paint;
  Vector<Image *> created;
  const auto bake = [&]() -> const char * {
    if (merge) {
      Map<Image *, Image *> copies;
      for (PaintStackItem &item : stack.items) {
        if (item.kind == PAINT_STACK_LAYER) {
          item.flags |= Hidden;
        }
        if (item.image) {
          Image *copy = copies.lookup_or_add_cb(item.image, [&]() {
            Image *duplicate = native_copy_canvas(main, *item.image);
            if (duplicate) {
              created.append(duplicate);
            }
            return duplicate;
          });
          if (!copy) {
            return "Cannot preserve the original paint canvases";
          }
          id_us_min(&item.image->id);
          item.image = copy;
          id_us_plus(&copy->id);
        }
      }
    }
    else {
      while (PaintStackItem *item = stack.items.last()) {
        if (const char *error = remove(stack, *item)) {
          return error;
        }
      }
    }
    PaintStackItem *layer;
    if (const char *error = append(stack, PAINT_STACK_LAYER, name, nullptr, nullptr, nullptr,
                                   nullptr, nullptr, layer))
    {
      return error;
    }
    layer->flags = PaintRGB;
    for (const char *role : roles) {
      PaintStackItem *channel;
      if (const char *error = append(stack, PAINT_STACK_CHANNEL, "", layer->uid, nullptr, role,
                                     nullptr, nullptr, channel))
      {
        return error;
      }
      Image *image;
      const char *error = bake_output(main, input, role, role, image);
      if (image) {
        created.append(image);
      }
      if (error) {
        return error;
      }
      const bool color = STREQ(role, "color");
      PaintStackItem *target;
      if (const char *message = append(stack, PAINT_STACK_TARGET, role, channel->uid, nullptr,
                                       nullptr, image, nullptr, target))
      {
        return message;
      }
      if (color) {
        STRNCPY_UTF8(stack.active_uid, target->uid);
      }
    }
    return validate(stack);
  };
  if (const char *error = bake()) {
    BKE_id_free(&main, result);
    for (Image *image : created) {
      BKE_id_free(&main, image);
    }
    return error;
  }
  for (Image *image : created) {
    id_us_min(&image->id);
  }
  id_us_min(&result->id);
  id_fake_user_set(&result->id);
  BKE_texpaint_slot_refresh_cache(scene, result, nullptr);
  DEG_id_tag_update(&result->id, ID_RECALC_SHADING);
  return nullptr;
}

static bool has_channel(const MaterialPaintData &stack,
                        const PaintStackItem &layer,
                        const StringRef role)
{
  for (const PaintStackItem &item : stack.items) {
    if (item.kind == PAINT_STACK_CHANNEL && STREQ(item.parent_uid, layer.uid) && role == item.role) {
      return true;
    }
  }
  return false;
}

static const char *add_effect(MaterialPaintData &stack,
                              PaintStackItem &layer,
                              const StringRef role,
                              wmOperator &op,
                              const bool anchor)
{
  if (layer.kind != PAINT_STACK_LAYER) {
    return "Select a paint layer";
  }
  PaintStackItem *item = nullptr;
  if (anchor) {
    const std::string uid = RNA_string_get(op.ptr, "source_uid");
    const PaintStackItem *source = find(stack, uid.c_str());
    if (!source || source->kind != PAINT_STACK_LAYER ||
        !has_channel(stack, *source, role == "coverage" ? StringRef("color") : role))
    {
      return "Select an existing channel on a lower layer";
    }
    const std::string key = "anchor." + std::string(role);
    if (const char *error = append(stack, PAINT_STACK_REFERENCE, "Anchor", layer.uid, source->uid,
                                   key.c_str(), nullptr, nullptr, item))
    {
      return error;
    }
    item->value[0] = 0.5f;
    item->value[1] = 0.2f;
    item->value[3] = 1;
    return nullptr;
  }
  if (role != "MASK" && !has_channel(stack, layer, role)) {
    return "Select an existing channel or the layer mask";
  }
  const std::string kind = RNA_string_get(op.ptr, "effect");
  if (!ELEM(kind, "FILL", "LEVELS", "COLOR", "BLUR", "SHARPEN", "CURVE")) {
    return "Unsupported paint filter";
  }
  const std::string key = std::string(role) + "." + kind;
  if (const char *error = append(stack, PAINT_STACK_EFFECT, kind.c_str(), layer.uid, nullptr,
                                 key.c_str(), nullptr, nullptr, item))
  {
    return error;
  }
  if (kind == "CURVE") {
    item->value[0] = 1;
    for (int i = 0; i < 2; i++) {
      PaintStackItem *point = nullptr;
      if (const char *error = append(stack, PAINT_STACK_EFFECT, "Point", item->uid, nullptr,
                                     "CURVE_POINT", nullptr, nullptr, point))
      {
        while (stack.items.last() != item) {
          remove(stack, *stack.items.last());
        }
        remove(stack, *item);
        return error;
      }
      point->value[0] = point->value[1] = float(i);
    }
  }
  else if (kind == "FILL") {
    item->value[0] = item->value[1] = item->value[2] = 0.5f;
  }
  else if (ELEM(kind, "BLUR", "SHARPEN")) {
    item->value[0] = 2;
    item->value[1] = 1;
  }
  else {
    item->value[1] = item->value[2] = 1;
  }
  return nullptr;
}

static const char *add_pattern(MaterialPaintData &stack,
                               PaintStackItem &layer,
                               const std::string &role,
                               wmOperator &op)
{
  if (layer.kind != PAINT_STACK_LAYER || !has_channel(stack, layer, role) ||
      vector_channel(role) || role.size() > 58)
  {
    return "Select a color or scalar channel";
  }
  const std::string mask = role + ".mask";
  for (const PaintStackItem &entry : stack.items) {
    if (entry.kind == PAINT_STACK_REFERENCE && STREQ(entry.parent_uid, layer.uid) &&
        (role == entry.role || mask == entry.role))
    {
      return "Remove the current pattern link on this channel first";
    }
  }
  const std::string uid = RNA_string_get(op.ptr, "source_uid");
  const std::string effect = RNA_string_get(op.ptr, "effect");
  PaintStackItem *source = nullptr;
  if (!uid.empty()) {
    source = find(stack, uid.c_str());
    if (!source || source->kind != PAINT_STACK_EFFECT || !channel_pattern(source->role) ||
        !STREQ(source->parent_uid, layer.uid))
    {
      return "Select a channel pattern on the same layer";
    }
  }
  else {
    if (!channel_pattern(effect) || effect == "BAKED_PATTERN") {
      return "Choose a supported procedural channel pattern";
    }
    const bool surface = StringRef(effect).startswith("SURFACE.");
    if (const char *error = append(stack, PAINT_STACK_EFFECT, effect.c_str() + (surface ? 8 : 0),
                                   layer.uid, nullptr, effect.c_str(), nullptr, nullptr, source))
    {
      return error;
    }
    source->value[0] = surface ? .12f : 8;
    source->value[1] = surface ? 7 : 0;
    source->value[3] = 0;
  }
  PaintStackItem *link = nullptr;
  const std::string &key = RNA_boolean_get(op.ptr, "pattern_mask") ? mask : role;
  if (const char *error = append(stack, PAINT_STACK_REFERENCE, "Pattern", layer.uid, source->uid,
                                 key.c_str(), nullptr, nullptr, link))
  {
    if (uid.empty()) {
      remove(stack, *source);
    }
    return error;
  }
  link->value[0] = link->value[1] = link->value[2] = 0;
  return nullptr;
}

static const char *add_generator(MaterialPaintData &stack,
                                 PaintStackItem &layer,
                                 const std::string &kind)
{
  if (layer.kind != PAINT_STACK_LAYER) {
    return "Select a paint layer";
  }
  static constexpr struct {
    const char *kind;
    const char *name;
    float threshold, width;
  } presets[] = {
      {"NOISE", "Noise", 0.5f, 1.0f},
      {"SCRATCH", "Scratches", 0.28f, 0.3f},
      {"SKIN", "Skin Variation", 0.5f, 0.42f},
      {"PORES", "Pores", 0.5f, 0.55f},
      {"VEINS", "Veins", 0.5f, 0.55f},
      {"RIDGES", "Scale Ridges", 0.5f, 0.55f},
      {"WEAVE", "Fabric Weave", 0.5f, 0.55f},
      {"WOOD", "Wood Grain", 0.5f, 0.55f},
  };
  for (const auto &preset : presets) {
    if (kind != preset.kind) {
      continue;
    }
    PaintStackItem *mask = nullptr;
    const std::string key = "MASK." + kind;
    if (const char *error = append(stack, PAINT_STACK_EFFECT, preset.name, layer.uid, nullptr,
                                   key.c_str(), nullptr, nullptr, mask))
    {
      return error;
    }
    PaintStackItem *settings = nullptr;
    if (const char *error = append(stack, PAINT_STACK_EFFECT, "UV Settings", mask->uid, nullptr,
                                   "UV_SETTINGS", nullptr, nullptr, settings))
    {
      remove(stack, *mask);
      return error;
    }
    mask->value[0] = preset.threshold;
    mask->value[1] = preset.width;
    mask->value[3] = 1;
    settings->value[0] = 8;
    settings->value[1] = 7;
    return nullptr;
  }
  return "Unknown procedural mask";
}

static const char *edit_layer(Main &main, MaterialPaintData &stack, wmOperator &op)
{
  auto action = LayerAction(RNA_enum_get(op.ptr, "action"));
  if (action == Start) {
    action = AddPaint;
  }
  const std::string uid = RNA_string_get(op.ptr, "uid");
  const std::string name = RNA_string_get(op.ptr, "name");
  const std::string role = RNA_string_get(op.ptr, "channel");
  PaintStackItem *owner = uid.empty() ? nullptr : find(stack, uid.c_str());
  if (!owner && (!uid.empty() || !ELEM(action, AddPaint, AddFill, AddGroup))) {
    return "Missing paint owner";
  }
  if (action == Duplicate) {
    return duplicate_layer(main, stack, *owner);
  }
  if (action == Select) {
    if (owner->kind == PAINT_STACK_LAYER && !(owner->flags & Fill)) {
      for (PaintStackItem &item : stack.items) {
        if (item.kind == PAINT_STACK_TARGET) {
          const PaintStackItem *channel = find(stack, item.parent_uid);
          if (STREQ(channel->parent_uid, owner->uid) && STREQ(channel->role, "color")) {
            owner = &item;
            break;
          }
        }
      }
    }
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

  /* Effects do not change the active paint canvas. */
  if (ELEM(action, InsertPoint, RemovePoint, ChangeHandle, ToggleExtend)) {
    const bool point = STREQ(owner->role, "CURVE_POINT");
    PaintStackItem *curve = point ? find(stack, owner->parent_uid) : owner;
    if (!curve || curve->kind != PAINT_STACK_EFFECT || !StringRef(curve->role).endswith(".CURVE") ||
        point != ELEM(action, RemovePoint, ChangeHandle))
    {
      return "Select a response curve or control point";
    }
    for (const PaintStackItem *it = curve; it; it = find(stack, it->parent_uid)) {
      if (it->flags & Locked) {
        return "Curve owner is locked";
      }
    }
    if (action == ChangeHandle) {
      owner->value[2] = owner->value[2] == 0 ? 1 : owner->value[2] == 1 ? 2 : 0;
      return nullptr;
    }
    if (action == ToggleExtend) {
      curve->value[0] = !curve->value[0];
      return nullptr;
    }
    Vector<float2> points;
    for (const PaintStackItem &it : stack.items) {
      if (STREQ(it.parent_uid, curve->uid) && STREQ(it.role, "CURVE_POINT")) {
        points.append(float2(it.value));
      }
    }
    if (action == RemovePoint) {
      return points.size() > 2 ? remove(stack, *owner) : "Keep at least two curve points";
    }
    if (points.size() < 2 || points.size() >= 1024) {
      return "Cannot subdivide this curve";
    }
    std::sort(points.begin(), points.end(), [](const float2 a, const float2 b) { return a.x < b.x; });
    float width = 0;
    float2 center(0);
    for (int i = 1; i < points.size(); i++) {
      const float gap = points[i].x - points[i - 1].x;
      if (gap > width) {
        width = gap;
        center = (points[i] + points[i - 1]) * 0.5f;
      }
    }
    if (width <= 1e-6f) {
      return "No space for another curve point";
    }
    PaintStackItem *added = nullptr;
    if (const char *error = append(stack, PAINT_STACK_EFFECT, "Point", curve->uid, nullptr,
                                   "CURVE_POINT", nullptr, nullptr, added))
    {
      return error;
    }
    added->value[0] = center.x;
    added->value[1] = center.y;
    return nullptr;
  }
  if (action == AddFolder) {
    PaintStackItem *folder = nullptr;
    return append(stack, PAINT_STACK_EFFECT, name.c_str(), owner->uid, nullptr,
                  "MASK.FOLDER", nullptr, nullptr, folder);
  }
  if (action == MoveMask) {
    const bool anchor = owner->kind == PAINT_STACK_REFERENCE &&
                        (STREQ(owner->role, "coverage") || StringRef(owner->role).startswith("anchor."));
    const bool mask = owner->kind == PAINT_STACK_EFFECT &&
                      StringRef(owner->role).startswith("MASK.") && !STREQ(owner->role, "MASK.FOLDER");
    const PaintStackItem *parent = find(stack, owner->parent_uid);
    if ((!anchor && !mask) || !parent || (parent->flags & Locked)) {
      return "Select an unlocked mask effect";
    }
    const PaintStackItem *layer = parent->kind == PAINT_STACK_LAYER ?
                                      parent : find(stack, parent->parent_uid);
    const std::string folder = RNA_string_get(op.ptr, "source_uid");
    const PaintStackItem *dest = folder.empty() ? layer : find(stack, folder.c_str());
    if (!layer || layer->kind != PAINT_STACK_LAYER || (layer->flags & Locked) ||
        !dest || dest == parent || (dest->flags & Locked) ||
        (dest != layer && (dest->kind != PAINT_STACK_EFFECT ||
                           !STREQ(dest->role, "MASK.FOLDER") || !STREQ(dest->parent_uid, layer->uid))))
    {
      return "Choose an unlocked mask folder on the same layer";
    }
    /* Append after existing members, including when the folder follows the mask. */
    STRNCPY_UTF8(owner->parent_uid, dest->uid);
    if (const char *error = move_subtree(stack, *owner, nullptr, false)) {
      STRNCPY_UTF8(owner->parent_uid, parent->uid);
      return error;
    }
    return nullptr;
  }
  if (action == AddPattern) {
    return add_pattern(stack, *owner, role, op);
  }
  if (action == AddGenerator) {
    return add_generator(stack, *owner, RNA_string_get(op.ptr, "effect"));
  }
  if (ELEM(action, AddFilter, AddAnchor)) {
    return add_effect(stack, *owner, role, op, action == AddAnchor);
  }
  if (ELEM(action, RemoveEffect, AddNoise)) {
    const PaintStackItem *layer = find(stack, owner->parent_uid);
    if (layer && layer->kind == PAINT_STACK_EFFECT && STREQ(layer->role, "MASK.FOLDER") &&
        !(layer->flags & Locked))
    {
      layer = find(stack, layer->parent_uid);
    }
    if (!layer || layer->kind != PAINT_STACK_LAYER || (layer->flags & Locked) ||
        !ELEM(owner->kind, PAINT_STACK_EFFECT, PAINT_STACK_REFERENCE))
    {
      return "Select an effect on an unlocked layer";
    }
    if (action == AddNoise) {
      PaintStackItem *settings = nullptr;
      if (const char *error = append(stack, PAINT_STACK_EFFECT, "Breakup", owner->uid, nullptr,
                                     "BREAKUP", nullptr, nullptr, settings))
      {
        return error;
      }
      settings->value[0] = 8;
      settings->value[1] = 7;
      settings->opacity = .25f;
      return nullptr;
    }
    /* Reject external dependents before detaching the first source. */
    Vector<PaintStackItem *> children;
    for (PaintStackItem &item : stack.items) {
      if (STREQ(item.parent_uid, owner->uid)) {
        children.append(&item);
      }
    }
    if (STREQ(owner->role, "MASK.FOLDER") && !children.is_empty()) {
      return "Remove mask folder members first";
    }
    for (const PaintStackItem &item : stack.items) {
      if (STREQ(item.source_uid, owner->uid)) {
        return "Remove dependent paint items first";
      }
      for (const PaintStackItem *child : children) {
        if (STREQ(item.source_uid, child->uid) || STREQ(item.parent_uid, child->uid)) {
          return "Remove dependent paint items first";
        }
      }
    }
    for (PaintStackItem *child : children) {
      if (const char *error = remove(stack, *child)) {
        return error;
      }
    }
    if (const char *error = remove(stack, *owner)) {
      return error;
    }
    if (!stack.active_uid[0]) {
      STRNCPY_UTF8(stack.active_uid, layer->uid);
    }
    return nullptr;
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
    if (action == AddPaintEffect) {
      if (owner->kind != PAINT_STACK_LAYER) {
        return "Select a layer for the mask effect";
      }
      PaintStackItem *effect = nullptr;
      if (const char *error = append(stack, PAINT_STACK_EFFECT, name.c_str(), owner->uid,
                                     nullptr, "MASK.PAINT", nullptr, nullptr, effect))
      {
        return error;
      }
      owner = effect;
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
    const bool mask = kind == PAINT_STACK_MASK || action == AddPaintEffect;
    const bool height = !mask && STREQ(owner->role, "height");
    const bool vector = !mask && vector_channel(owner->role);
    const float white[4] = {1, 1, 1, 1};
    const float clear[4] = {};
    if (const char *error = create_canvas(main, stack, name.c_str(), height || vector,
                                           mask || !color_channel(owner->role),
                                           mask ? white : clear, created))
    {
      return error;
    }
    if (vector) {
      created->alpha_mode = IMA_ALPHA_CHANNEL_PACKED;
    }
    const char *error = append(stack, kind, name.c_str(), owner->uid, nullptr, nullptr,
                               created, nullptr, selected);
    if (!error && action == AddCanvas) {
      if (height) {
        selected->flags |= Associated;
      }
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
  const auto action = LayerAction(RNA_enum_get(op->ptr, "action"));
  MaterialPaintData &stack = mat->native_paint;
  if (action == Start) {
    if (const char *error = initialize(*mat, RNA_int_get(op->ptr, "resolution"))) {
      BKE_report(op->reports, RPT_ERROR, error);
      return OPERATOR_CANCELLED;
    }
  }
  if (stack.version != format_version || stack.resolution > 8192 || validate(stack)) {
    BKE_report(op->reports, RPT_ERROR, "Initialize a valid native stack up to 8192 square");
    return OPERATOR_CANCELLED;
  }
  if (action == SnapshotCopy) {
    const std::string name = RNA_string_get(op->ptr, "name");
    if (const char *error = snapshot_copy(*CTX_data_main(C), CTX_data_scene(C), *mat, name.c_str())) {
      BKE_report(op->reports, RPT_ERROR, error);
      return OPERATOR_CANCELLED;
    }
    WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, nullptr);
    return OPERATOR_FINISHED;
  }
  if (ELEM(action, MergeVisible, Flatten)) {
    const std::string name = RNA_string_get(op->ptr, "name");
    if (const char *error = flatten_copy(
            *CTX_data_main(C), CTX_data_scene(C), *mat, action == MergeVisible, name.c_str()))
    {
      BKE_report(op->reports, RPT_ERROR, error);
      return OPERATOR_CANCELLED;
    }
    WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, nullptr);
    return OPERATOR_FINISHED;
  }
  if (const char *error = edit_layer(*CTX_data_main(C), stack, *op)) {
    if (action == Start) {
      stack.version = 0;
      stack.resolution = 0;
    }
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  BKE_texpaint_slot_refresh_cache(CTX_data_scene(C), mat, ob);
  if (Image *image = active_image(stack)) {
    ED_space_image_sync(CTX_data_main(C), image, true);
  }
  if (const char *warning = refresh_live(*mat)) {
    BKE_report(op->reports, RPT_WARNING, warning);
  }
  DEG_id_tag_update(&mat->id, ID_RECALC_SHADING);
  WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, mat);
  return OPERATOR_FINISHED;
}

}  // namespace

void PAINT_OT_native_layer(wmOperatorType *ot)
{
  static const EnumPropertyItem actions[] = {
      {Start, "START", 0, "Start Native Paint", "Initialize a new stack and add a paint canvas"},
      {AddPaint, "PAINT", 0, "Add Paint Layer", ""},
      {AddFill, "FILL", 0, "Add Fill Layer", ""},
      {AddGroup, "GROUP", 0, "Add Group", ""},
      {AddMask, "MASK", 0, "Add Mask", ""},
      {AddPaintEffect, "PAINT_MASK", 0, "Add Paint Mask Effect", ""},
      {InsertPoint, "INSERT_POINT", 0, "Add Curve Point", "Split the widest interval"},
      {RemovePoint, "REMOVE_POINT", 0, "Remove Curve Point", ""},
      {ChangeHandle, "CHANGE_HANDLE", 0, "Cycle Curve Handle", ""},
      {ToggleExtend, "TOGGLE_EXTEND", 0, "Toggle Extension", ""},
      {AddFolder, "MASK_FOLDER", 0, "Add Mask Folder", ""},
      {MoveMask, "MOVE_MASK", 0, "Move Mask", "Append to a mask folder or the layer"},
      {SnapshotCopy, "SNAPSHOT", 0, "Snapshot to Copy", ""},
      {AddPattern, "PATTERN", 0, "Add Channel Pattern", ""},
      {AddGenerator, "GENERATOR", 0, "Add Procedural Mask", ""},
      {AddFilter, "FILTER", 0, "Add Filter", ""},
      {AddAnchor, "ANCHOR", 0, "Add Anchor", ""},
      {AddNoise, "BREAKUP", 0, "Add Mask Breakup", ""},
      {RemoveEffect, "REMOVE_EFFECT", 0, "Remove Effect", ""},
      {AddCanvas, "CANVAS", 0, "Add Channel Canvas", ""},
      {Select, "SELECT", 0, "Select", ""},
      {ToggleLock, "LOCK", 0, "Toggle Lock", ""},
      {ToggleClip, "CLIP", 0, "Toggle Clipping", ""},
      {ToggleHidden, "HIDE", 0, "Toggle Visibility", ""},
      {Raise, "UP", 0, "Move Up", ""},
      {MergeVisible, "MERGE", 0, "Merge Visible to Copy", ""},
      {Flatten, "FLATTEN", 0, "Flatten to Copy", ""},
      {Duplicate, "DUPLICATE", 0, "Duplicate Layer", ""},
      {Lower, "DOWN", 0, "Move Down", ""},
      {0, nullptr, 0, nullptr, nullptr},
  };
  ot->name = "Edit Paint Layer";
  ot->idname = "PAINT_OT_native_layer";
  ot->description = "Edit a native material paint stack";
  ot->exec = native_layer_exec;
  ot->flag = OPTYPE_UNDO | OPTYPE_INTERNAL;
  RNA_def_enum(ot->srna, "action", actions, AddPaint, "Action", "Layer command");
  RNA_def_int(ot->srna, "resolution", 2048, 32, 8192, "Resolution", "Canvas size", 32, 8192);
  RNA_def_string(ot->srna, "uid", nullptr, 64, "Item", "Edited item or parent identifier");
  RNA_def_string(ot->srna, "name", "Paint", 64, "Name", "New item name");
  RNA_def_string(ot->srna, "source_uid", nullptr, 64, "Source", "Lower layer for an anchor");
  RNA_def_boolean(ot->srna, "pattern_mask", false, "Use Pattern as Mask", "");
  RNA_def_string(ot->srna, "effect", "LEVELS", 32, "Effect", "Native filter or generator type");
  RNA_def_string(ot->srna, "channel", "color", 64, "Channel", "Canvas role");
  static const float color[4] = {0.5f, 0.5f, 0.5f, 1};
  RNA_def_float_color(ot->srna, "color", 4, color, 0, 1, "Color", "Fill color", 0, 1);
}

}  // namespace blender
