/* SPDX-License-Identifier: GPL-2.0-or-later */

#include <xxhash.h>

#include "DNA_mesh_types.h"
#include "DNA_meshdata_types.h"
#include "BLI_generic_virtual_array.hh"
#include "BKE_mesh.hh"
#include "BKE_customdata.hh"
#include "BKE_attribute.hh"
#include "BKE_material_paint.hh"

#include "BKE_idprop.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_main.hh"
#include "BKE_material.hh"
#include "BKE_material_paint_eval.hh"
#include "DNA_object_types.h"
#include "BKE_report.hh"
#include "BLI_listbase.hh"
#include "BLI_map.hh"
#include "BLI_set.hh"
#include "BLI_vector.hh"
#include "BLI_string_utf8.hh"
#include "BLI_uuid.hh"
#include "DNA_image_types.h"
#include "IMB_imbuf_types.hh"
#include "MEM_guardedalloc.h"
#include "material_paint_generator.hh"

namespace blender::bke::material_paint {

bool is_baked_generator(const PaintStackItem &item)
{
  if (generator::accumulation(generator::kind(item)) ||
      ELEM(generator::kind(item),
           generator::Kind::Streaks,
           generator::Kind::Chips,
           generator::Kind::Expose,
           generator::Kind::Oxide,
           generator::Kind::Seam,
           generator::Kind::Highlight))
  {
    return true;
  }
  return item.kind == PAINT_STACK_EFFECT && ELEM(StringRef(item.role),
                                                "MASK.ELEVATION",
                                                "MASK.EDGE_BREAK",
                                                "MASK.EDGE",
                                                "MASK.WEAR",
                                                "MASK.RECESS",
                                                "MASK.DIRT",
                                                "MASK.SLOPE",
                                                "MASK.DIRECTIONAL",
                                                "MASK.THICKNESS",
                                                "MASK.MATERIAL_ID");
}

const char *initialize(Material &material, const int size)
{
  MaterialPaintData &stack = material.native_paint;
  if (stack.version || !stack.items.is_empty() || stack.active_uid[0]) {
    return "Material already has a native paint stack";
  }
  if (size < 1 || size > 8192) {
    return "Invalid native paint resolution";
  }
  IDProperty *props = IDP_ID_system_properties_get(&material.id);
  const IDProperty *legacy = IDP_GetPropertyFromGroup_null(props, "paint_stack");
  if (legacy && legacy->type == IDP_GROUP) {
    const IDProperty *layers = IDP_GetPropertyFromGroup(legacy, "layers");
    if (IDP_group_lookup_int(*legacy, "version").value_or(0) || (layers && layers->len)) {
      return "This material contains unsupported paint data. Start with a new material";
    }
  }
  stack.version = format_version;
  stack.resolution = size;
  return nullptr;
}

PaintStackItem *find(const MaterialPaintData &stack, const char *uid)
{
  for (PaintStackItem &item : stack.items) {
    if (STREQ(item.uid, uid)) {
      return &item;
    }
  }
  return nullptr;
}

static bool locked(const MaterialPaintData &stack, const PaintStackItem *item)
{
  if (set_locked(stack)) {
    return true;
  }
  /* Only follow ancestors toward the start of the list, even for malformed files. */
  for (;;) {
    if (item->flags & Locked) {
      return true;
    }
    if (!item->parent_uid[0]) {
      return false;
    }
    const char *parent = item->parent_uid;
    while ((item = item->prev)) {
      if (STREQ(item->uid, parent)) {
        break;
      }
    }
    if (!item) {
      return true;
    }
  }
}

Image *active_image(const MaterialPaintData &stack)
{
  if (stack.version != format_version || !stack.active_uid[0]) {
    return nullptr;
  }
  const PaintStackItem *item = find(stack, stack.active_uid);
  if (!item || !item->image) {
    return nullptr;
  }
  return locked(stack, item) ? nullptr : item->image;
}

Image *channel_image(const MaterialPaintData &stack, const StringRef role)
{
  if (stack.version != format_version || !stack.active_uid[0]) {
    return nullptr;
  }
  const PaintStackItem *target = find(stack, stack.active_uid);
  const PaintStackItem *active = target && target->kind == PAINT_STACK_TARGET ?
                                     find(stack, target->parent_uid) :
                                     nullptr;
  if (!active || active->kind != PAINT_STACK_CHANNEL) {
    return nullptr;
  }
  for (const PaintStackItem &channel : stack.items) {
    if (channel.kind != PAINT_STACK_CHANNEL || role != channel.role ||
        !STREQ(channel.parent_uid, active->parent_uid))
    {
      continue;
    }
    for (const PaintStackItem &item : stack.items) {
      if (item.kind == PAINT_STACK_TARGET && STREQ(item.parent_uid, channel.uid)) {
        return locked(stack, &item) ? nullptr : item.image;
      }
    }
  }
  return nullptr;
}

bool image_locked(const MaterialPaintData &stack, const Image &image)
{
  for (const PaintStackItem &item : stack.items) {
    if (item.image == &image && (stack.version != format_version || locked(stack, &item))) {
      return true;
    }
  }
  return false;
}

ScalarBrush scalar_brush(Object *object, const Image &image)
{
  for (int slot = 1; object && slot <= object->totcol; slot++) {
    Material *mat = BKE_object_material_get(object, slot);
    if (!mat || mat->native_paint.version != format_version) {
      continue;
    }
    const MaterialPaintData &stack = mat->native_paint;
    for (const PaintStackItem &item : stack.items) {
      if (item.image != &image || item.kind != PAINT_STACK_TARGET) {
        continue;
      }
      const PaintStackItem *channel = find(stack, item.parent_uid);
      if (channel && channel->kind == PAINT_STACK_CHANNEL && !color_channel(channel->role) &&
          !vector_channel(channel->role))
      {
        return STREQ(channel->role, "height") ? ScalarBrush::Height : ScalarBrush::Data;
      }
    }
  }
  return ScalarBrush::None;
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
  const bool in_folder = parent && parent->kind == PAINT_STACK_EFFECT &&
                         STREQ(parent->role, "MASK.FOLDER");
  if (in_folder) {
    if (!((item.kind == PAINT_STACK_EFFECT && StringRef(item.role).startswith("MASK.") &&
           !STREQ(item.role, "MASK.FOLDER")) ||
          (item.kind == PAINT_STACK_REFERENCE &&
           (STREQ(item.role, "coverage") || StringRef(item.role).startswith("anchor.")))))
    {
      return "Mask folders accept only mask effects and anchors";
    }
    /* Anchor order is relative to the owning layer, even for a late folder. */
    parent = seen.lookup(parent->parent_uid);
  }
  if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "MASK.FOLDER") &&
      (!parent || parent->kind != PAINT_STACK_LAYER))
  {
    return "Mask folders require a layer";
  }
  if (item.kind == PAINT_STACK_REFERENCE &&
      (STREQ(item.role, "coverage") || StringRef(item.role).startswith("anchor.")))
  {
    if (!parent || parent->kind != PAINT_STACK_LAYER || !item.source_uid[0]) {
      return "Coverage anchors require a source and a layer owner";
    }
    bool earlier = false;
    for (const PaintStackItem *prior = parent->prev; prior; prior = prior->prev) {
      if (prior->kind == PAINT_STACK_LAYER && STREQ(prior->uid, item.source_uid)) {
        earlier = true;
        break;
      }
    }
    if (!earlier) {
      return "Coverage anchor must reference a lower layer";
    }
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
  if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "CURVE_POINT")) {
    if (!parent || parent->kind != PAINT_STACK_EFFECT || !StringRef(parent->role).endswith(".CURVE")) {
      return "Control points require a curve filter";
    }
    return nullptr;
  }
  if (item.kind == PAINT_STACK_EFFECT && ELEM(StringRef(item.role), "WORLD_X", "WORLD_Y", "WORLD_Z")) {
    if (!parent || parent->kind != PAINT_STACK_EFFECT ||
        !(ELEM(StringRef(parent->role), "MASK.SLOPE", "MASK.HIGHLIGHT", "MASK.DIRECTIONAL",
               "MASK.ELEVATION", "MASK.STREAKS") || generator::accumulation(generator::kind(*parent))))
    {
      return "World transform requires a directional mask";
    }
    return nullptr;
  }
  if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "BOUNDS")) {
    if (!parent || parent->kind != PAINT_STACK_EFFECT ||
        !(STREQ(parent->role, "MASK.ELEVATION") || generator::needs_bounds(generator::kind(*parent))))
    {
      return "Bounds require a position mask";
    }
    return nullptr;
  }
  if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "UV_SETTINGS")) {
    if (!parent || generator::kind(*parent) == generator::Kind::None) {
      return "UV settings require a procedural mask";
    }
    return nullptr;
  }
  if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "BREAKUP")) {
    if (!parent || !((parent->kind == PAINT_STACK_REFERENCE &&
                      (STREQ(parent->role, "coverage") || StringRef(parent->role).startswith("anchor."))) ||
                     (parent->kind == PAINT_STACK_EFFECT &&
                      ELEM(StringRef(parent->role), "MASK.SOURCE", "MASK.LEVEL_MAP")) ||
                     is_baked_generator(*parent) ||
                     generator::kind(*parent) != generator::Kind::None))
    {
      return "Breakup requires a threshold mask";
    }
    return nullptr;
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
      if (parent && parent->kind == PAINT_STACK_GROUP && STREQ(parent->role, "GRAPH_MAPS")) {
        const StringRef role(item.role);
        if (!ELEM(role, "AO", "CURVATURE", "CAVITY", "COVERAGE", "POSITION", "NORMAL",
                  "WORLD_NORMAL", "BENT_NORMAL", "THICKNESS", "HEIGHT", "DISPLACEMENT") &&
            !ELEM(role, "MATERIAL_ID", "OBJECT_ID", "ATTRIBUTE", "SCULPT_MASK", "SCULPT_RELIEF",
                  "SCULPT_COLOR", "LIGHT")) {
          return "Unknown Designer input map";
        }
        break;
      }
      if (parent && parent->kind == PAINT_STACK_GROUP && STREQ(parent->role, "SCULPT_MAPS")) {
        if (!ELEM(StringRef(item.role), "sculpt_relief", "sculpt_tangent", "sculpt_cavity", "sculpt_wear")) {
          return "Unknown sculpt map";
        }
        break;
      }
      if (ELEM(StringRef(item.role), "OUTPUT_IMAGE", "SHADER_BAKE") !=
          (parent && parent->kind == PAINT_STACK_EFFECT && StringRef(parent->role).startswith("OUTPUT.")))
      {
        return "Invalid material output image binding";
      }
      if (ELEM(StringRef(item.role), "PATTERN_IMAGE", "PATTERN_REFERENCE") &&
          (!parent || parent->kind != PAINT_STACK_EFFECT || !STREQ(parent->role, "SURFACE.IMAGE")))
      {
        return "Image pattern inputs require an image source";
      }
      if (STREQ(item.role, "LOCAL_MASK") &&
          (!parent || parent->kind != PAINT_STACK_EFFECT ||
           (!STREQ(parent->role, "BAKED_PATTERN") && !StringRef(parent->role).startswith("SURFACE."))))
      {
        return "A local control mask requires a layer pattern";
      }
      if (!ELEM(StringRef(item.role), "LOCAL_MASK", "PATTERN_IMAGE", "PATTERN_REFERENCE") &&
          ELEM(StringRef(item.role), "SURFACE_COORDS", "SURFACE_NORMALS", "SURFACE_FLOW",
               "SURFACE_CONTROLS", "SURFACE_ORIGINAL") !=
          (parent && parent->kind == PAINT_STACK_EFFECT && StringRef(parent->role).startswith("SURFACE.")))
      {
        return "Invalid surface pattern binding";
      }
      if (ELEM(StringRef(item.role), "UV_TEXTURE", "PROJECTION_COORDS", "PROJECTION_NORMALS") !=
          (parent && parent->kind == PAINT_STACK_EFFECT && StringRef(parent->role).endswith(".UV_FILL")))
      {
        return "Mapped fills require a UV texture";
      }
      if (!parent || !ELEM(parent->kind, PAINT_STACK_CHANNEL, PAINT_STACK_EFFECT) ||
          (parent->kind == PAINT_STACK_EFFECT &&
           (ELEM(StringRef(parent->role),
                 "BREAKUP", "UV_SETTINGS", "BOUNDS", "CURVE_POINT", "WORLD_X", "WORLD_Y", "WORLD_Z") ||
            (generator::kind(*parent) != generator::Kind::None && !is_baked_generator(*parent)))))
      {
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
  if (stack.version != format_version || stack.resolution <= 0 || stack.resolution > 8192) {
    return "Unsupported paint stack version or resolution";
  }
  /* Each of these inputs has exactly one slot in an evaluation pass. Never
   * silently choose the first of two authored sources. */
  Set<std::pair<StringRef, StringRef>> channels;
  Set<StringRef> input_maps;
  Set<StringRef> masks, targets, adjustments, breakup, uv_settings, bounds;
  Set<std::pair<StringRef, StringRef>> inputs;
  Map<StringRef, const PaintStackItem *> seen;
  for (const PaintStackItem &item : stack.items) {
    if (const char *error = validate_item(item, seen)) {
      return error;
    }
    if (item.kind == PAINT_STACK_EFFECT &&
        (StringRef(item.role).startswith("STYLE") || STREQ(item.role, "PIGMENT")) &&
        (seen.lookup(item.parent_uid)->kind != PAINT_STACK_LAYER ||
         !inputs.add({item.parent_uid, item.role})))
    {
      return "Duplicate or misplaced stylization control";
    }
    if (item.kind == PAINT_STACK_EFFECT && StringRef(item.role).startswith("OUTPUT.")) {
      const StringRef role = StringRef(item.role).drop_prefix(7);
      if (role.is_empty() || ELEM(role, "color", "height", "metallic", "roughness", "normal", "normal_dx") ||
          seen.lookup(item.parent_uid)->kind != PAINT_STACK_LAYER ||
          !channels.contains({item.parent_uid, role}) || !inputs.add({item.parent_uid, item.role}))
      {
        return "Invalid or duplicate material output binding";
      }
    }
    if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "RASTER") &&
        (seen.lookup(item.parent_uid)->kind != PAINT_STACK_LAYER ||
         !inputs.add({item.parent_uid, item.role})))
    {
      return "Duplicate or misplaced raster source";
    }
    if (item.kind == PAINT_STACK_CHANNEL && !channels.add({item.parent_uid, item.role})) {
      return "Duplicate channel on a paint layer";
    }
    if (item.kind == PAINT_STACK_MASK && !masks.add(item.parent_uid)) {
      return "Duplicate mask on a paint layer";
    }
    if (item.kind == PAINT_STACK_TARGET) {
      const PaintStackItem &owner = *seen.lookup(item.parent_uid);
      if (owner.kind == PAINT_STACK_GROUP && ELEM(StringRef(owner.role), "SCULPT_MAPS", "GRAPH_MAPS")) {
        if (!input_maps.add(item.role)) {
          return "Duplicate input map";
        }
        seen.add_new(item.uid, &item);
        continue;
      }
      const auto kind = generator::kind(owner);
      if (owner.kind == PAINT_STACK_EFFECT && STREQ(owner.role, "RASTER")) {
        if (!ELEM(StringRef(item.role), "signal", "color", "height", "metallic", "roughness",
                  "tangent_normal") || !inputs.add({item.parent_uid, item.role}))
        {
          return "Invalid or duplicate raster input";
        }
      }
      else if (ELEM(StringRef(item.role), "UV_TEXTURE", "PROJECTION_COORDS", "PROJECTION_NORMALS",
               "SURFACE_COORDS", "SURFACE_NORMALS", "SURFACE_FLOW", "SURFACE_CONTROLS",
               "SURFACE_ORIGINAL", "LOCAL_MASK", "PATTERN_IMAGE", "PATTERN_REFERENCE")) {
        if (!inputs.add({item.parent_uid, item.role})) {
          return "Duplicate projection input";
        }
      }
      else if (generator::accumulation(kind)) {
        const StringRef role(item.role);
        if (!(ELEM(role, "NORMAL", "AO") ||
              (generator::needs_position(kind) && role == "POSITION")) ||
            !inputs.add({item.parent_uid, role}))
        {
          return "Invalid or duplicate accumulation map";
        }
      }
      else if (!targets.add(item.parent_uid)) {
        return "Duplicate canvas on a paint channel";
      }
    }
    if (item.kind == PAINT_STACK_EFFECT &&
        ELEM(StringRef(item.role), "WORLD_X", "WORLD_Y", "WORLD_Z") &&
        !inputs.add({item.parent_uid, item.role}))
    {
      return "Duplicate world transform column";
    }
    if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "BOUNDS") &&
        !bounds.add(item.parent_uid))
    {
      return "Duplicate position bounds";
    }
    if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "UV_SETTINGS") &&
        !uv_settings.add(item.parent_uid))
    {
      return "Duplicate procedural mask settings";
    }
    if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "BREAKUP") &&
        !breakup.add(item.parent_uid))
    {
      return "Duplicate mask breakup";
    }
    if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "ADJUST") &&
        !adjustments.add(item.parent_uid))
    {
      return "Duplicate paint adjustment";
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
  bool float_canvas = false;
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
      float_canvas |= buffer && buffer->float_data();
      const bool mapped = kind == PAINT_STACK_TARGET &&
                          ELEM(StringRef(role), "UV_TEXTURE", "PATTERN_IMAGE", "PATTERN_REFERENCE",
                               "OUTPUT_IMAGE");
      const bool tiled_ok = image->source != IMA_SRC_TILED || STREQ(role, "OUTPUT_IMAGE");
      const bool valid = buffer &&
                         (mapped ? tiled_ok && !BKE_image_is_multiview(image) && buffer->channels == 4 :
                                   buffer->x == stack.resolution && buffer->y == stack.resolution);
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
    /* Generated float buffers already contain associated color. Their packed EXR
     * must not be multiplied by alpha again on the first cold read. */
    if (generated && float_canvas && image->alpha_mode == IMA_ALPHA_STRAIGHT) {
      image->alpha_mode = IMA_ALPHA_PREMUL;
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

bool is_row(const PaintStackItem &item)
{
  return ELEM(item.kind, PAINT_STACK_LAYER, PAINT_STACK_GROUP) &&
         !ELEM(StringRef(item.role), "GRAPH_MAPS", "SCULPT_MAPS");
}

static constexpr const char *already_there = "Already at this position";

/** Validate a prospective order on copies, so that this is safe to call while drawing. */
static const char *validate_order(const MaterialPaintData &stack,
                                  const Span<const PaintStackItem *> order,
                                  const PaintStackItem &moved,
                                  const char *parent_uid)
{
  MaterialPaintData copy;
  copy.version = stack.version;
  copy.resolution = stack.resolution;
  STRNCPY_UTF8(copy.active_uid, stack.active_uid);
  for (const PaintStackItem *item : order) {
    PaintStackItem *duplicate = MEM_new<PaintStackItem>(__func__, dna::shallow_copy(*item));
    if (item == &moved) {
      STRNCPY_UTF8(duplicate->parent_uid, parent_uid);
    }
    BLI_addtail(&copy.items, duplicate);
  }
  const char *error = validate(copy);
  while (PaintStackItem *item = static_cast<PaintStackItem *>(BLI_pophead(&copy.items))) {
    MEM_delete(item);
  }
  return error;
}

static const char *plan_move(const MaterialPaintData &stack,
                             const PaintStackItem &item,
                             const PaintStackItem *target,
                             const MoveLocation location,
                             Vector<const PaintStackItem *> &r_order,
                             const PaintStackItem *&r_parent)
{
  if (!is_row(item) || (target && !is_row(*target))) {
    return "Select a layer or group";
  }
  if (target == &item) {
    return "Cannot move a layer next to itself";
  }
  if (target ? location == MoveLocation::Into && target->kind != PAINT_STACK_GROUP :
               location == MoveLocation::Above)
  {
    return "Choose a group";
  }
  const PaintStackItem *parent = !target                          ? nullptr :
                                 location == MoveLocation::Into   ? target :
                                 target->parent_uid[0]            ? find(stack, target->parent_uid) :
                                                                    nullptr;
  if (locked(stack, &item)) {
    return "Unlock the layer and its parents first";
  }
  for (const PaintStackItem *it = parent; it; it = find(stack, it->parent_uid)) {
    if (it == &item) {
      return "Cannot move a group into itself";
    }
  }
  if (parent && locked(stack, parent)) {
    return "Unlock the destination group first";
  }

  /* Later siblings are higher. Find the neighbors of the gap, ignoring the moved item. */
  const char *parent_uid = parent ? parent->uid : "";
  const PaintStackItem *below = nullptr, *above = nullptr, *current_above = nullptr;
  Vector<const PaintStackItem *> siblings;
  for (const PaintStackItem &it : stack.items) {
    if (is_row(it) && &it != &item) {
      if (STREQ(it.parent_uid, parent_uid)) {
        siblings.append(&it);
      }
    }
  }
  if (location == MoveLocation::Into) {
    below = siblings.is_empty() ? nullptr : siblings.last();
  }
  else if (!target) {
    above = siblings.is_empty() ? nullptr : siblings.first();
  }
  else {
    const int index = siblings.first_index_of(target);
    if (location == MoveLocation::Above) {
      below = target;
      above = index + 1 < siblings.size() ? siblings[index + 1] : nullptr;
    }
    else {
      above = target;
      below = index > 0 ? siblings[index - 1] : nullptr;
    }
  }
  if (STREQ(item.parent_uid, parent_uid)) {
    for (const PaintStackItem *it = item.next; it && !current_above; it = it->next) {
      if (is_row(*it) && STREQ(it->parent_uid, parent_uid)) {
        current_above = it;
      }
    }
    if (current_above == above) {
      return already_there;
    }
  }

  Vector<const PaintStackItem *> moving, rest;
  Set<StringRef> ids;
  for (const PaintStackItem &it : stack.items) {
    if (&it == &item || (it.parent_uid[0] && ids.contains(it.parent_uid))) {
      ids.add(it.uid);
      moving.append(&it);
    }
    else {
      rest.append(&it);
    }
  }
  /* Groups are not stored contiguously, so a gap between two siblings can contain unrelated
   * records. References only work backwards: prefer following everything below the gap and fall
   * back to preceding everything above it. */
  const int last = above ? rest.first_index_of(above) : rest.size();
  const int first = below  ? rest.first_index_of(below) + 1 :
                    parent ? rest.first_index_of(parent) + 1 :
                             0;
  for (const int index : {last, first}) {
    r_order.clear();
    r_order.extend(rest.as_span().take_front(index));
    r_order.extend(moving);
    r_order.extend(rest.as_span().drop_front(index));
    if (!validate_order(stack, r_order, item, parent_uid)) {
      r_parent = parent;
      return nullptr;
    }
  }
  return "Keep a layer above the one it follows";
}

const char *move_check(const MaterialPaintData &stack,
                       const PaintStackItem &item,
                       const PaintStackItem *target,
                       const MoveLocation location)
{
  Vector<const PaintStackItem *> order;
  const PaintStackItem *parent = nullptr;
  return plan_move(stack, item, target, location, order, parent);
}

const char *move(MaterialPaintData &stack,
                 PaintStackItem &item,
                 const PaintStackItem *target,
                 const MoveLocation location)
{
  Vector<const PaintStackItem *> order;
  const PaintStackItem *parent = nullptr;
  if (const char *error = plan_move(stack, item, target, location, order, parent)) {
    return error;
  }
  STRNCPY_UTF8(item.parent_uid, parent ? parent->uid : "");
  stack.items.clear_no_delete();
  for (const PaintStackItem *it : order) {
    BLI_addtail(&stack.items, const_cast<PaintStackItem *>(it));
  }
  return nullptr;
}

PaintStackItem *active_row(const MaterialPaintData &stack)
{
  PaintStackItem *item = find(stack, stack.active_uid);
  while (item && !is_row(*item)) {
    item = find(stack, item->parent_uid);
  }
  return item;
}

Vector<PaintStackItem *> selected_rows(const MaterialPaintData &stack)
{
  const PaintStackItem *active = active_row(stack);
  /* Without the active row, the selection is left over from before it changed. */
  const bool is_valid = active && active->ui_flags & PAINT_STACK_UI_SELECTED;
  const auto chosen = [&](const PaintStackItem &item) {
    return is_row(item) &&
           (&item == active || (is_valid && item.ui_flags & PAINT_STACK_UI_SELECTED));
  };
  Vector<PaintStackItem *> rows;
  for (const PaintStackItem &item : stack.items) {
    if (!chosen(item)) {
      continue;
    }
    const PaintStackItem *parent = find(stack, item.parent_uid);
    while (parent && !chosen(*parent)) {
      parent = find(stack, parent->parent_uid);
    }
    if (!parent) {
      rows.append(const_cast<PaintStackItem *>(&item));
    }
  }
  return rows;
}

void deselect_rows(MaterialPaintData &stack)
{
  for (PaintStackItem &item : stack.items) {
    item.ui_flags &= ~PAINT_STACK_UI_SELECTED;
  }
}

bool is_isolated(const MaterialPaintData &stack)
{
  for (const PaintStackItem &item : stack.items) {
    if (item.ui_flags & PAINT_STACK_UI_ISOLATED_OUT) {
      return true;
    }
  }
  return false;
}

const char *move(MaterialPaintData &stack,
                 const Span<PaintStackItem *> rows,
                 const PaintStackItem *target,
                 const MoveLocation location)
{
  if (rows.size() == 1) {
    return move(stack, *rows[0], target, location);
  }
  if (rows.is_empty() || rows.contains(const_cast<PaintStackItem *>(target))) {
    return "Choose a place outside the selected layers";
  }
  Vector<PaintStackItem *> order;
  Vector<std::string> parents;
  for (PaintStackItem &item : stack.items) {
    order.append(&item);
    parents.append(item.parent_uid);
  }
  /* A layer stays above the one it follows after every single move. Moving the rows in one
   * direction can break that on the way although the result is valid, so try both. */
  const char *error = nullptr;
  for (const bool upwards : {true, false}) {
    error = nullptr;
    PaintStackItem *previous = nullptr;
    for (const int64_t i : rows.index_range()) {
      PaintStackItem *row = rows[upwards ? i : rows.size() - i - 1];
      error = previous ? move(stack, *row, previous, upwards ? MoveLocation::Above : MoveLocation::Below) :
                         move(stack, *row, target, location);
      if (error && StringRef(error) == already_there) {
        error = nullptr;
      }
      if (error) {
        break;
      }
      previous = row;
    }
    if (!error) {
      return nullptr;
    }
    stack.items.clear_no_delete();
    for (const int64_t i : order.index_range()) {
      STRNCPY_UTF8(order[i]->parent_uid, parents[i].c_str());
      BLI_addtail(&stack.items, order[i]);
    }
  }
  return error;
}

/** Use the autosave encoder to keep dirty flags until the file has been replaced.
 * Only the packed list is swapped for serialization. No transient resources enter DNA. */
struct PendingImage {
  Image *image;
  ListBaseT<ImagePackedFile> previous;
};

static void finish_write(PendingImage &pending, const bool commit)
{
  Image &image = *pending.image;
  if (commit) {
    std::swap(image.packedfiles, pending.previous);
  }
  BKE_image_free_packedfiles(&image);
  image.packedfiles = pending.previous;
  if (commit) {
    mark_sources_saved(image);
  }
}

bool write_with_sources(Main &bmain,
                        ReportList *reports,
                        const bool keep_dirty,
                        const FunctionRef<bool()> write)
{
  Set<Image *> sources;
  for (Material &material : bmain.materials) {
    MaterialPaintData &stack = material.native_paint;
    if (ID_IS_LINKED(&material) || material.id.us == 0) {
      continue;
    }
    if (stack.version != format_version) {
      continue;
    }
    if (const char *error = validate(stack)) {
      BKE_reportf(reports, RPT_ERROR, "%s: %s", material.id.name + 2, error);
      return false;
    }
    if (const char *warning = refresh_live(material, true)) {
      /* A damaged optional adapter must never prevent recovery of authored sources. */
      BKE_reportf(reports, RPT_WARNING, "%s: %s. Republish to refresh", material.id.name + 2, warning);
    }
    for (PaintStackItem &item : stack.items) {
      if (item.image && !ID_IS_LINKED(item.image) && !ID_IS_OVERRIDE_LIBRARY(item.image)) {
        sources.add(item.image);
      }
    }
  }
  Vector<PendingImage> pending;
  bool ready = true;
  for (Image *image : sources) {
    if (!BKE_image_is_dirty(image)) {
      continue;
    }
    if (!BKE_image_has_packedfile(image) && !keep_dirty) {
      BKE_reportf(reports,
                  RPT_ERROR,
                  "Save or pack external paint image '%s' before saving the project",
                  image->id.name + 2);
      ready = false;
      break;
    }
    if (BKE_image_is_multiview(image) || !BKE_image_autosave_memorypack(image)) {
      BKE_reportf(reports, RPT_ERROR, "Cannot stage paint image '%s'", image->id.name + 2);
      ready = false;
      break;
    }
    pending.append({image, image->packedfiles});
    image->packedfiles = image->autosave_packedfiles;
    image->autosave_packedfiles.clear_no_delete();
    image->flag &= ~IMA_AUTOSAVE_TEMPPACK;
  }
  const bool saved = ready && write();
  for (PendingImage &entry : pending) {
    finish_write(entry, saved && !keep_dirty);
  }
  return saved;
}

uint64_t surface_hash(const Object &object, const Span<StringRef> attributes)
{
  if (object.type != OB_MESH || !object.data) {
    return 0;
  }
  const Mesh &mesh = *id_cast<const Mesh *>(object.data);
  uint64_t result = mesh.verts_num;
  const auto add = [&](const void *data, const int64_t size) {
    if (data && size) {
      result = XXH3_64bits_withSeed(data, size_t(size), result + 1);
    }
  };
  add(mesh.face_offsets().data(), mesh.face_offsets().size_in_bytes());
  add(mesh.corner_verts().data(), mesh.corner_verts().size_in_bytes());
  const AttributeAccessor accessor = mesh.attributes();
  const auto add_attribute = [&](const StringRef name) {
    const GVArray values = *accessor.lookup(name);
    if (values) {
      const GVArraySpan span(values);
      add(name.data(), name.size());
      add(span.data(), span.size_in_bytes());
    }
  };
  for (const StringRef name : {"position", "sharp_face", "sharp_edge", "custom_normal", "material_index"}) {
    add_attribute(name);
  }
  for (const StringRef name : attributes) {
    add_attribute(name);
  }
  if (const auto *grids = static_cast<const MDisps *>(
          CustomData_get_layer(&mesh.corner_data, CD_MDISPS)))
  {
    for (const int i : IndexRange(mesh.corners_num)) {
      add(grids[i].disps, int64_t(grids[i].totdisp) * sizeof(float[3]));
    }
  }
  return result;
}

}  // namespace blender::bke::material_paint
