/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "BKE_material_paint.hh"

#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BLI_listbase.hh"
#include "BLI_map.hh"
#include "BLI_string_utf8.hh"
#include "BLI_uuid.hh"
#include "DNA_image_types.h"
#include "IMB_imbuf_types.hh"
#include "MEM_guardedalloc.h"

namespace blender::bke::material_paint {

PaintStackItem *find(const MaterialPaintData &stack, const char *uid)
{
  for (PaintStackItem &item : stack.items) {
    if (STREQ(item.uid, uid)) {
      return &item;
    }
  }
  return nullptr;
}

static const char *validate_item(const PaintStackItem &item,
                                 const Map<StringRef, const PaintStackItem *> &seen)
{
  if (!item.uid[0] || seen.contains(item.uid)) {
    return "Missing or duplicate paint identifier";
  }
  const PaintStackItem *parent = seen.lookup_default(item.parent_uid, nullptr);
  if (item.parent_uid[0] && !parent) {
    return "Parent must precede its children";
  }
  if (item.source_uid[0] && !seen.contains(item.source_uid)) {
    return "Reference must point to an earlier source";
  }
  if ((item.kind == PAINT_STACK_REFERENCE) != bool(item.source_uid[0])) {
    return "Only references require a source identifier";
  }
  if (item.kind == PAINT_STACK_REFERENCE) {
    for (const PaintStackItem *ancestor = parent; ancestor;
         ancestor = seen.lookup_default(ancestor->parent_uid, nullptr))
    {
      if (STREQ(ancestor->uid, item.source_uid)) {
        return "Paint item cannot reference its owner";
      }
    }
  }
  if (item.image && !ELEM(item.kind, PAINT_STACK_TARGET, PAINT_STACK_MASK)) {
    return "Only masks and targets can own image sources";
  }
  switch (item.kind) {
    case PAINT_STACK_GROUP:
    case PAINT_STACK_LAYER:
      if (parent && parent->kind != PAINT_STACK_GROUP) {
        return "Layers and groups can only be nested in groups";
      }
      break;
    case PAINT_STACK_CHANNEL:
    case PAINT_STACK_MASK:
    case PAINT_STACK_EFFECT:
    case PAINT_STACK_REFERENCE:
      if (!parent || !ELEM(parent->kind, PAINT_STACK_LAYER, PAINT_STACK_GROUP)) {
        return "Expected a layer or group owner";
      }
      if (item.kind == PAINT_STACK_CHANNEL && !item.role[0]) {
        return "A channel requires a role";
      }
      break;
    case PAINT_STACK_TARGET:
      if (!parent || !ELEM(parent->kind, PAINT_STACK_CHANNEL, PAINT_STACK_EFFECT)) {
        return "Paint targets require a channel or effect";
      }
      break;
    default:
      return "Unknown paint item kind";
  }
  if (ELEM(item.kind, PAINT_STACK_TARGET, PAINT_STACK_MASK) && !item.image) {
    return "Missing paint image";
  }
  return nullptr;
}

const char *validate(const MaterialPaintData &stack)
{
  if (stack.version == 0 && stack.items.is_empty() && !stack.active_uid[0]) {
    return nullptr;
  }
  if (stack.version != format_version || stack.resolution <= 0) {
    return "Unsupported paint stack version or resolution";
  }
  Map<StringRef, const PaintStackItem *> seen;
  for (const PaintStackItem &item : stack.items) {
    if (const char *error = validate_item(item, seen)) {
      return error;
    }
    seen.add_new(item.uid, &item);
  }
  if (stack.active_uid[0] && !seen.contains(stack.active_uid)) {
    return "Missing active paint item";
  }
  return nullptr;
}

const char *append(MaterialPaintData &stack,
                   const ePaintStackItemKind kind,
                   const char *name,
                   const char *parent_uid,
                   const char *source_uid,
                   const char *role,
                   Image *image,
                   const char *uid,
                   PaintStackItem *&r_item)
{
  /* RNA supplies null for omitted optional string arguments. */
  name = name ? name : "";
  parent_uid = parent_uid ? parent_uid : "";
  source_uid = source_uid ? source_uid : "";
  role = role ? role : "";
  uid = uid ? uid : "";
  r_item = nullptr;
  if (stack.version != format_version) {
    return "Initialize the paint stack before editing";
  }
  if (strlen(uid) >= sizeof(PaintStackItem::uid) ||
      strlen(parent_uid) >= sizeof(PaintStackItem::parent_uid) ||
      strlen(source_uid) >= sizeof(PaintStackItem::source_uid) ||
      strlen(role) >= sizeof(PaintStackItem::role) || strlen(name) >= sizeof(PaintStackItem::name))
  {
    return "Paint identifier, role or name too long";
  }
  if (image) {
    if (image->tiles.is_empty() || !ELEM(image->source, IMA_SRC_FILE, IMA_SRC_GENERATED, IMA_SRC_TILED))
    {
      return "Expected a paintable image";
    }
    ImageUser user{};
    BKE_imageuser_default(&user);
    for (const ImageTile &tile : image->tiles) {
      user.tile = tile.tile_number;
      void *lock;
      ImBuf *buffer = BKE_image_acquire_ibuf(image, &user, &lock);
      const bool valid = buffer && buffer->x == stack.resolution && buffer->y == stack.resolution;
      BKE_image_release_ibuf(image, buffer, lock);
      if (!valid) {
        return "Missing paint image or dimensions differ from the stack resolution";
      }
    }
  }
  PaintStackItem *item = MEM_new<PaintStackItem>(__func__);
  if (uid[0]) {
    STRNCPY_UTF8(item->uid, uid);
  }
  else {
    BLI_uuid_format(item->uid, BLI_uuid_generate_random());
  }
  STRNCPY_UTF8(item->parent_uid, parent_uid);
  STRNCPY_UTF8(item->source_uid, source_uid);
  STRNCPY_UTF8(item->role, role);
  STRNCPY_UTF8(item->name, name);
  item->kind = kind;
  item->image = image;
  BLI_addtail(&stack.items, item);
  if (const char *error = validate(stack)) {
    BLI_remlink(&stack.items, item);
    MEM_delete(item);
    return error;
  }
  if (image) {
    /* New canvases must survive their first save even before any brush events. Keep
     * existing external file images external unless the owner explicitly packs them. */
    const bool generated = image->source == IMA_SRC_GENERATED ||
                           (image->source == IMA_SRC_TILED && !BKE_image_has_packedfile(image) &&
                            (image->tiles.first()->gen_flag & IMA_GEN_TILE));
    if (generated && !BKE_image_memorypack(image)) {
      BLI_remlink(&stack.items, item);
      MEM_delete(item);
      return "Could not pack new paint canvas";
    }
    id_us_plus(&image->id);
  }
  r_item = item;
  return nullptr;
}

const char *remove(MaterialPaintData &stack, PaintStackItem &item)
{
  if (stack.version != format_version || BLI_findindex(&stack.items, &item) < 0) {
    return "Item does not belong to this paint stack";
  }
  for (const PaintStackItem &other : stack.items) {
    if (STREQ(other.parent_uid, item.uid) || STREQ(other.source_uid, item.uid)) {
      return "Remove dependent paint items first";
    }
  }
  if (STREQ(stack.active_uid, item.uid)) {
    stack.active_uid[0] = '\0';
  }
  if (item.image) {
    id_us_min(&item.image->id);
  }
  BLI_remlink(&stack.items, &item);
  MEM_delete(&item);
  return nullptr;
}

}  // namespace blender::bke::material_paint
