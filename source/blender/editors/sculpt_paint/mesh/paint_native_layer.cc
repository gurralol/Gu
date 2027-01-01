/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "ANIM_action.hh"
#include "ANIM_action_iterators.hh"
#include "BKE_context.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_idprop.hh"
#include "BKE_lib_remap.hh"
#include "BKE_library.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_node.hh"
#include "BKE_node_runtime.hh"
#include "IMB_imbuf_types.hh"
#include "BKE_report.hh"
#include "BLI_listbase.hh"
#include "BLI_map.hh"
#include "BLI_math_matrix.hh"
#include "BLI_string_utils.hh"
#include "BLI_string_utf8.hh"
#include "BLI_vector.hh"

#include "BLT_translation.hh"
#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_build.hh"
#include "DNA_anim_types.h"
#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_object_types.h"
#include "ED_image.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"
#include "paint_native_region.hh"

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
  AddSteel,
  UpdateSteel,
  AddWear,
  AddFolder,
  MoveMask,
  InsertPoint,
  RemovePoint,
  ChangeHandle,
  ToggleExtend,
  AddPattern,
  SnapshotCopy,
  UpdateAsset,
  ResetAsset,
  DisconnectAsset,
  AddPatternLayer,
  AddStyle,
  InstallGraph,
  InstallGraphMask,
  BindGraphMap,
  AddOutput,
  BindSurface,
  ShelfMask,
  ShelfMaterial,
  RenameLayer,
  DeleteLayer,
  ReparentLayer,
  MoveLayer,
  GroupRows,
  Isolate,
  ShowAll,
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
  while (other && (!is_row(*other) || !STREQ(other->parent_uid, layer.parent_uid))) {
    other = up ? other->next : other->prev;
  }
  if (!other) {
    return "No adjacent layer in this group";
  }
  return move(stack, layer, other, up ? MoveLocation::Above : MoveLocation::Below);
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
  if (!is_row(layer)) {
    return "Select a layer or group to duplicate";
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
  if (!selected || layer.kind == PAINT_STACK_GROUP) {
    selected = copied.lookup(layer.uid);
  }
  STRNCPY_UTF8(stack.active_uid, selected->uid);
  return nullptr;
}

/* The baseline contains only managed settings, never library pointers or paint buffers.
 * Keys are ordered so that moving or deleting a managed effect cannot silently retarget it. */
constexpr char baseline_key[] = "_gu_native_asset_v1";

struct AssetSettings {
  float values[5];
  int flags, blend;
};

static AssetSettings settings_of(const PaintStackItem &item)
{
  return {{item.value[0], item.value[1], item.value[2], item.value[3], item.opacity},
          item.flags, item.blend};
}

static void set_settings(PaintStackItem &item, const AssetSettings &settings)
{
  std::copy_n(settings.values, 4, item.value);
  item.opacity = settings.values[4];
  item.flags = settings.flags;
  item.blend = settings.blend;
}

static void mark_revision(Material &material, const int revision)
{
  IDPropertyTemplate value{};
  IDProperty *baseline = IDP_New(IDP_GROUP, &value, baseline_key);
  IDP_AddToGroup(baseline, IDP_NewInt(revision, "revision"));
  int i = 0;
  for (const PaintStackItem &item : material.native_paint.items) {
    IDProperty *entry = IDP_New(IDP_GROUP, &value, std::to_string(i++));
    IDP_AddToGroup(baseline, entry);
    IDP_AddToGroup(entry, IDP_NewString(item.uid, "uid"));
    IDP_AddToGroup(entry, IDP_NewString(item.parent_uid, "parent"));
    IDP_AddToGroup(entry, IDP_NewString(item.source_uid, "source"));
    IDP_AddToGroup(entry, IDP_NewString(item.role, "role"));
    IDP_AddToGroup(entry, IDP_NewInt(item.kind, "kind"));
    IDP_AddToGroup(entry, IDP_NewInt(item.flags, "flags"));
    IDP_AddToGroup(entry, IDP_NewInt(item.blend, "blend"));
    value.array.type = IDP_FLOAT;
    value.array.len = 5;
    IDProperty *params = IDP_New(IDP_ARRAY, &value, "params");
    const AssetSettings settings = settings_of(item);
    std::copy_n(settings.values, 5, IDP_array_float_get(params));
    IDP_AddToGroup(entry, params);
  }
  IDP_AddToGroup(baseline, IDP_NewInt(i, "count"));
  IDP_ReplaceInGroup(IDP_EnsureProperties(&material.id), baseline);
}

static bool baseline_settings(const IDProperty &entry,
                              const PaintStackItem &item,
                              AssetSettings &settings)
{
  if (entry.type != IDP_GROUP || IDP_group_lookup_string(entry, "uid") != StringRef(item.uid) ||
      IDP_group_lookup_string(entry, "parent") != StringRef(item.parent_uid) ||
      IDP_group_lookup_string(entry, "source") != StringRef(item.source_uid) ||
      IDP_group_lookup_string(entry, "role") != StringRef(item.role) ||
      IDP_group_lookup_int(entry, "kind") != item.kind)
  {
    return false;
  }
  const auto params = IDP_group_lookup_float_array(entry, "params", 5);
  const auto blend = IDP_group_lookup_int(entry, "blend");
  const auto flags = IDP_group_lookup_int(entry, "flags");
  if (!params || !flags || !blend || *blend < 0 || *blend > 5 || *flags < 0 || *flags >= 512 ||
      (*params)[4] < 0 || (*params)[4] > 1)
  {
    return false;
  }
  for (const float v : *params) {
    if (!std::isfinite(v)) {
      return false;
    }
  }
  std::copy_n(params->data(), 5, settings.values);
  settings.flags = *flags;
  settings.blend = *blend;
  return true;
}

static const char *apply_revision(Main &main, Material &local, wmOperator &op, const LayerAction action)
{
  IDProperty *base = IDP_GetPropertyFromGroup_null(local.id.properties, baseline_key);
  if (!base || base->type != IDP_GROUP) {
    return "Select a versioned native paint asset";
  }
  if (action == DisconnectAsset) {
    IDP_FreeFromGroup(local.id.properties, base);
    return nullptr;
  }
  const int count = IDP_group_lookup_int(*base, "count").value_or(0);
  const int revision = IDP_group_lookup_int(*base, "revision").value_or(0);
  MaterialPaintData &stack = local.native_paint;
  if (count < 1 || count > BLI_listbase_count(&stack.items) || revision < 1) {
    return "Missing managed entries or invalid asset revision";
  }
  const Material *incoming = nullptr;
  const IDProperty *next = base;
  if (action == UpdateAsset) {
    const int uid = RNA_int_get(op.ptr, "asset_material_uid");
    incoming = id_cast<Material *>(BKE_libblock_find_session_uid(&main, ID_MA, uid));
    if (!incoming || incoming == &local || incoming->native_paint.resolution != stack.resolution ||
        validate(incoming->native_paint))
    {
      return "Select another compatible material revision";
    }
    next = IDP_GetPropertyFromGroup_null(incoming->id.properties, baseline_key);
    if (!next || next->type != IDP_GROUP ||
        IDP_group_lookup_int(*next, "revision").value_or(0) <= revision ||
        IDP_group_lookup_int(*next, "count") != count ||
        BLI_listbase_count(&incoming->native_paint.items) != count)
    {
      return "Select a newer revision with matching structure";
    }
  }
  struct Change {
    PaintStackItem *item;
    AssetSettings current, updated, baseline;
  };
  Vector<Change> changes;
  PaintStackItem *cursor = stack.items.first();
  const PaintStackItem *source = incoming ? incoming->native_paint.items.first() : nullptr;
  for (int i = 0; i < count; i++) {
    const std::string key = std::to_string(i);
    const IDProperty *old = IDP_GetPropertyFromGroup(base, key);
    const IDProperty *target = IDP_GetPropertyFromGroup(next, key);
    if (!old || old->type != IDP_GROUP || !target) {
      return "Missing asset settings";
    }
    const auto uid = IDP_group_lookup_string(*old, "uid");
    while (cursor && uid != StringRef(cursor->uid)) {
      cursor = cursor->next;
    }
    AssetSettings previous, updated;
    if (!cursor || !baseline_settings(*old, *cursor, previous) ||
        !baseline_settings(*target, *cursor, updated) ||
        (incoming && (!source || !baseline_settings(*target, *source, updated))))
    {
      return "Asset layout changed. Append separately to preserve local work";
    }
    /* The parameters identifying the preserved Cycles signal travel with its pixels. */
    if (cursor->kind == PAINT_STACK_TARGET && STREQ(cursor->role, "SURFACE_ORIGINAL")) {
      updated = previous;
    }
    const AssetSettings baseline = updated;
    const AssetSettings current = settings_of(*cursor);
    if ((previous.flags ^ updated.flags) & (Fill | PaintRGB | Associated | SignedNormal)) {
      return "Asset channel storage changed. Append separately";
    }
    if (incoming) {
      /* Compare each component independently. A locally changed flag or color component
       * takes precedence even if the same field changed in the new library revision. */
      for (int j = 0; j < 5; j++) {
        if (previous.values[j] != current.values[j]) {
          updated.values[j] = current.values[j];
        }
      }
      const int changed = previous.flags ^ current.flags;
      updated.flags = (updated.flags & ~changed) | (current.flags & changed);
      if (previous.blend != current.blend) {
        updated.blend = current.blend;
      }
      source = source->next;
    }
    changes.append({cursor, current, updated, baseline});
    cursor = cursor->next;
  }
  for (const Change &change : changes) {
    set_settings(*change.item, change.updated);
  }
  if (const char *error = validate(stack)) {
    for (const Change &change : changes) {
      set_settings(*change.item, change.current);
    }
    return error;
  }
  if (incoming) {
    /* Import typed settings only. Extra custom properties and external ID links on
     * the incoming material must never become dependencies of the local asset. */
    IDP_int_set(IDP_GetPropertyFromGroup(base, "revision"),
                *IDP_group_lookup_int(*next, "revision"));
    for (const int64_t i : changes.index_range()) {
      IDProperty *entry = IDP_GetPropertyFromGroup(base, std::to_string(i));
      const AssetSettings &settings = changes[i].baseline;
      IDP_int_set(IDP_GetPropertyFromGroup(entry, "flags"), settings.flags);
      IDP_int_set(IDP_GetPropertyFromGroup(entry, "blend"), settings.blend);
      IDProperty *params = IDP_GetPropertyFromGroup(entry, "params");
      std::copy_n(settings.values, 5, IDP_array_float_get(params));
    }
  }
  return nullptr;
}

static const char *copy_material_images(Main &main,
                                        Material &source,
                                        const char *name,
                                        const bool include_sources,
                                        Material *&result,
                                        Vector<ID *> &ids)
{
  Vector<Image *> images;
  Set<Image *> seen;
  if (include_sources) {
    for (const PaintStackItem &item : source.native_paint.items) {
      if (item.image && seen.add(item.image)) {
        images.append(item.image);
      }
    }
  }
  /* A copied material tree otherwise shares the live outputs, preventing updates
   * on both materials. Leave the artist's unrelated shader textures alone. */
  if (source.nodetree) {
    for (const bNode &node : source.nodetree->nodes) {
      if (!node.prop || !node.id || GS(node.id->name) != ID_IM ||
          !node.is_type("ShaderNodeTexImage"_ustr)) {
        continue;
      }
      const int role = IDP_group_lookup_int(*node.prop, output_tag).value_or(0);
      if (!role) {
        continue;
      }
      Image *image = id_cast<Image *>(node.id);
      if (!node.id->properties ||
          IDP_group_lookup_int(*node.id->properties, output_tag) != role ||
          BKE_image_is_dirty(image) || !seen.add(image)) {
        return "Restore the generated shader outputs before taking a snapshot";
      }
      images.append(image);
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
  for (Image *image : images) {
    Image *copy = native_copy_canvas(main, *image);
    if (!copy) {
      Set<ID *> discard;
      for (ID *id : ids) {
        discard.add(id);
      }
      BKE_id_multi_delete(&main, discard);
      return "Unable to preserve packed paint data";
    }
    remapper.add(&image->id, &copy->id);
    ids.append(&copy->id);
  }
  result = id_cast<Material *>(BKE_id_copy(&main, &source.id));
  /* A brush setting of the artist, not part of the paint. */
  if (Image *&limit = result->native_paint.limit_image) {
    id_us_min(&limit->id);
    limit = nullptr;
    result->native_paint.limit_kind = MATERIAL_PAINT_LIMIT_NONE;
  }
  BKE_id_rename(main, result->id, name);
  ids.append(&result->id);
  BKE_libblock_relink_multiple(&main, ids, ID_REMAP_TYPE_REMAP, remapper, ID_REMAP_SKIP_USER_CLEAR);
  for (ID *id : ids) {
    id_us_min(id);
  }
  return nullptr;
}

/** Copy a complete authored stack without switching the artist's material. The library
 * writer serializes packed files, so snapshot dirty pixels and all replay bases first. */
static const char *snapshot_copy(Main &main, Scene *scene, Material &source, const char *name, int revision)
{
  if (!name[0] || BKE_libblock_find_name(&main, ID_MA, name)) {
    return "Choose an unused material name";
  }
  Vector<ID *> ids;
  Material *result = nullptr;
  if (const char *error = copy_material_images(main, source, name, true, result, ids)) {
    return error;
  }
  result->native_paint.flags &= ~MATERIAL_PAINT_LOCKED;
  if (revision > 0) {
    mark_revision(*result, revision);
  }
  /* Pending live pixels may be newer than their packed bytes. Evaluate only
   * against the copied sources, leaving the original revision untouched. */
  if (const char *error = refresh_live(*result, true)) {
    Set<ID *> discard;
    for (ID *id : ids) {
      discard.add(id);
    }
    BKE_id_multi_delete(&main, discard);
    return error;
  }
  id_fake_user_set(&result->id);
  BKE_texpaint_slot_refresh_cache(scene, result, nullptr);
  DEG_id_tag_update(&result->id, ID_RECALC_SHADING);
  return nullptr;
}

/* A merged copy retains hidden originals. Animating their visibility would
 * composite them over the bake again. Flatten removes every original path. */
static bool bake_animation_conflict(Material &source, const bool merge)
{
  if (!source.adt) {
    return false;
  }
  bool conflict = false;
  const auto check = [&](const FCurve &curve) {
    const StringRef path = curve.rna_path();
    if (path.startswith("native_paint.entries[") && (!merge || path.endswith(".hidden"))) {
      conflict = true;
    }
  };
  for (const FCurve &driver : source.adt->drivers) {
    check(driver);
  }
  animrig::foreach_action_slot_use(source.id, [&](animrig::Action &action, animrig::slot_handle_t slot) {
    animrig::foreach_fcurve_in_action_slot(action, slot, check);
    return !conflict;
  });
  if (source.adt->tmpact) {
    animrig::foreach_fcurve_in_action_slot(
        source.adt->tmpact->wrap(), source.adt->tmp_slot_handle, check);
  }
  return conflict;
}

static const char *flatten_copy(
    Main &main, Scene *scene, Material &source, const bool merge, const char *name)
{
  const MaterialPaintData &input = source.native_paint;
  if (!name[0] || BKE_libblock_find_name(&main, ID_MA, name)) {
    return "Choose an unused material name";
  }
  if (bake_animation_conflict(source, merge)) {
    return merge ? "Remove animated paint visibility before merging" :
                   "Use Merge Visible to keep animated paint layers";
  }
  Vector<const char *> roles;
  if (const char *error = output_roles(input, roles)) {
    return error;
  }
  Material *result = nullptr;
  Vector<ID *> ids;
  if (const char *error = copy_material_images(main, source, name, merge, result, ids)) {
    return error;
  }
  MaterialPaintData &stack = result->native_paint;
  stack.flags &= ~MATERIAL_PAINT_LOCKED;
  Vector<Image *> created;
  const auto bake = [&]() -> const char * {
    if (merge) {
      for (PaintStackItem &item : stack.items) {
        if (item.kind == PAINT_STACK_LAYER) {
          item.flags |= Hidden;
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
      /* The renderer receives only opted-in contributions. The exported
       * channel also includes its default and any export-only layers. */
      const std::string key = std::string("OUTPUT.") + role;
      const PaintStackItem *base = nullptr;
      bool live = false, separate = STREQ(role, "tangent_normal");
      for (const PaintStackItem &item : input.items) {
        if (item.kind == PAINT_STACK_EFFECT && item.role == key) {
          if (!base) {
            base = &item;
          }
          live |= (item.flags & ShaderOutput) != 0;
          separate |= !(item.flags & ShaderOutput);
        }
        if (item.kind == PAINT_STACK_TARGET && STREQ(item.role, "SHADER_BAKE")) {
          const auto *binding = find(input, item.parent_uid);
          separate |= binding && binding->role == key;
        }
      }
      PaintStackItem *binding = nullptr;
      if (base && live) {
        if (const char *error = append(stack, PAINT_STACK_EFFECT, "", layer->uid, nullptr,
                                       key.c_str(), nullptr, nullptr, binding)) {
          return error;
        }
        std::copy_n(base->value, 4, binding->value);
        binding->flags |= ShaderOutput;
      }
      const std::string shader_role = std::string("shader.") + role;
      const auto plane = [&](const char *evaluation, PaintStackItem &parent, const char *kind,
                             PaintStackItem *&target) -> const char * {
        Image *image = nullptr;
        const char *error = bake_output(main, input, evaluation, role, image);
        if (image) {
          created.append(image);
        }
        if (error) {
          return error;
        }
        return append(stack, PAINT_STACK_TARGET, role, parent.uid, nullptr, kind, image, nullptr, target);
      };
      PaintStackItem *target = nullptr;
      if (const char *error = plane(binding && !separate ? shader_role.c_str() : role,
                                    *channel, nullptr, target)) {
        return error;
      }
      if (binding && separate) {
        PaintStackItem *baked = nullptr;
        if (const char *error = plane(shader_role.c_str(), *binding, "SHADER_BAKE", baked)) {
          return error;
        }
        /* An edit to one of these different composites cannot update the other.
         * Further edits belong on a new layer above the frozen pair. */
        target->flags |= Locked;
        baked->flags |= Locked;
      }
      const bool color = STREQ(role, "color");
      if (color) {
        STRNCPY_UTF8(stack.active_uid, target->uid);
      }
    }
    return validate(stack);
  };
  const char *error = bake();
  if (!error) {
    error = refresh_live(*result, true);
  }
  if (error) {
    Set<ID *> discard;
    for (ID *id : ids) {
      discard.add(id);
    }
    for (Image *image : created) {
      discard.add(&image->id);
    }
    BKE_id_multi_delete(&main, discard);
    return error;
  }
  for (Image *image : created) {
    id_us_min(&image->id);
  }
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
                               wmOperator &op,
                               const bool preset = false)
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
  const std::string uid = preset ? "" : RNA_string_get(op.ptr, "source_uid");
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
    if (!channel_pattern(effect) || ELEM(StringRef(effect), "BAKED_PATTERN", "SURFACE.IMAGE")) {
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
  link->value[0] = link->value[1] = link->value[2] = preset ? .023f : 0;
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

/* A graph instance owns a paintable veil and five packed generated planes. Switching
 * generated revisions must leave the veil, its stroke history and masks in place. */
static const char *check_graph_image(MaterialPaintData &stack, Image *image)
{
  Set<int> numbers;
  for (const PaintStackItem &item : stack.items) {
    if (item.image && item.image->source == IMA_SRC_TILED) {
      for (const ImageTile &tile : item.image->tiles) {
        numbers.add(tile.tile_number);
      }
    }
  }
  if (numbers.is_empty()) {
    numbers.add(1001);
  }
  if (!image || image->id.lib || BKE_image_is_multiview(image) ||
      BKE_image_is_dirty(image) || image->alpha_mode != IMA_ALPHA_CHANNEL_PACKED ||
      BLI_listbase_count(&image->packedfiles) != numbers.size() ||
      BLI_listbase_count(&image->tiles) != numbers.size())
  {
    return "Stage separate packed graph planes before applying";
  }
  ImageUser user{};
  BKE_imageuser_default(&user);
  for (const ImageTile &tile : image->tiles) {
    user.tile = tile.tile_number;
    ImBuf *buf = BKE_image_acquire_ibuf(image, &user, nullptr);
    const bool valid = numbers.contains(user.tile) && buf && buf->float_data() && buf->channels == 4 &&
                       buf->x == stack.resolution && buf->y == stack.resolution;
    BKE_image_release_ibuf(image, buf, nullptr);
    if (!valid) {
      return "Graph tiles must match the native material";
    }
  }
  return nullptr;
}

static const char *bind_graph_map(Main &main, MaterialPaintData &stack, wmOperator &op)
{
  const int session = RNA_int_get(op.ptr, "map_image_uid");
  const std::string role = RNA_string_get(op.ptr, "channel");
  Image *image = id_cast<Image *>(BKE_libblock_find_session_uid(&main, ID_IM, session));
  if (const char *error = check_graph_image(stack, image)) {
    return error;
  }
  /* Masks keep their own reference to the map that they read. */
  const auto replaceable = [&](const Image &old) {
    const IDProperty *props = old.id.properties;
    return props && (IDP_GetPropertyFromGroup_null(props, "gu_map_signature") ||
                     IDP_GetPropertyFromGroup_null(props, "gu_bake"));
  };
  for (PaintStackItem &item : stack.items) {
    const auto *parent = find(stack, item.parent_uid);
    if (item.kind == PAINT_STACK_TARGET && role == item.role && item.image && item.image != image &&
        parent && parent->kind == PAINT_STACK_EFFECT && replaceable(*item.image))
    {
      id_us_plus(&image->id);
      id_us_min(&item.image->id);
      item.image = image;
    }
  }
  PaintStackItem *group = nullptr;
  for (PaintStackItem &item : stack.items) {
    if (item.kind == PAINT_STACK_GROUP && STREQ(item.role, "GRAPH_MAPS")) {
      group = &item;
    }
    if (item.kind != PAINT_STACK_TARGET || role != item.role) {
      continue;
    }
    const auto *parent = find(stack, item.parent_uid);
    if (parent && parent->kind == PAINT_STACK_GROUP && STREQ(parent->role, "GRAPH_MAPS")) {
      id_us_plus(&image->id);
      id_us_min(&item.image->id);
      item.image = image;
      item.flags &= ~Hidden;
      item.flags |= Locked;
      return nullptr;
    }
  }
  const bool create = !group;
  if (create) {
    if (const char *error = append(stack, PAINT_STACK_GROUP, "Mesh Maps", nullptr, nullptr,
                                   "GRAPH_MAPS", nullptr, nullptr, group)) {
      return error;
    }
    group->flags |= Locked;
  }
  PaintStackItem *target = nullptr;
  if (const char *error = append(stack, PAINT_STACK_TARGET, role.c_str(), group->uid, nullptr,
                                 role.c_str(), image, nullptr, target)) {
    if (create) {
      remove(stack, *group);
    }
    return error;
  }
  target->flags |= Locked;
  return nullptr;
}

/* Same order as material_channels.BUILTIN. Validate each staged role before attaching it. */
static constexpr struct {
  const char *role;
  float defaults[4];
} material_outputs[] = {
    {"opacity", {1.0f, 1.0f, 1.0f, 1.0f}},
    {"emission", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"tangent_normal", {0.5f, 0.5f, 1.0f, 1.0f}},
    {"ao", {1.0f, 1.0f, 1.0f, 1.0f}},
    {"specular", {0.5f, 0.5f, 0.5f, 1.0f}},
    {"specular_tint", {1.0f, 1.0f, 1.0f, 1.0f}},
    {"subsurface", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"subsurface_radius", {1.0f, 0.2f, 0.1f, 1.0f}},
    {"subsurface_scale", {0.05f, 0.05f, 0.05f, 1.0f}},
    {"subsurface_ior", {1.4f, 1.4f, 1.4f, 1.0f}},
    {"subsurface_anisotropy", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"transmission", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"dispersion_scale", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"dispersion_abbe", {20.0f, 20.0f, 20.0f, 1.0f}},
    {"thin_wall", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"ior", {1.5f, 1.5f, 1.5f, 1.0f}},
    {"diffuse_roughness", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"anisotropic", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"anisotropic_rotation", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"tangent", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"coat", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"coat_roughness", {0.03f, 0.03f, 0.03f, 1.0f}},
    {"coat_ior", {1.5f, 1.5f, 1.5f, 1.0f}},
    {"coat_tint", {1.0f, 1.0f, 1.0f, 1.0f}},
    {"coat_normal", {0.5f, 0.5f, 1.0f, 1.0f}},
    {"sheen", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"sheen_roughness", {0.5f, 0.5f, 0.5f, 1.0f}},
    {"sheen_tint", {1.0f, 1.0f, 1.0f, 1.0f}},
    {"emission_strength", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"thin_film_thickness", {0.0f, 0.0f, 0.0f, 1.0f}},
    {"thin_film_ior", {1.33f, 1.33f, 1.33f, 1.0f}},
};

static const char *install_graph(Main &main, MaterialPaintData &stack, wmOperator &op)
{
  const std::string uid = RNA_string_get(op.ptr, "uid");
  const std::string name = RNA_string_get(op.ptr, "name");
  const char *roles[] = {"color", "roughness", "metallic", "height", "signal"};
  const bool mask = RNA_enum_get(op.ptr, "action") == InstallGraphMask;
  constexpr int count = 5 + ARRAY_SIZE(material_outputs);
  int ids[count]{};
  RNA_int_get_array(op.ptr, "graph_images", ids);
  if (!mask) {
    RNA_int_get_array(op.ptr, "graph_outputs", ids + 5);
  }
  Image *images[count]{};
  Set<int> used;
  for (int i = mask ? 4 : 0; i < count; i++) {
    if (i >= 5 && !ids[i]) {
      continue;
    }
    Image *image = images[i] = id_cast<Image *>(BKE_libblock_find_session_uid(&main, ID_IM, ids[i]));
    if (!used.add(ids[i])) {
      return "Stage separate graph planes before applying";
    }
    if (const char *error = check_graph_image(stack, image)) {
      return error;
    }
    if (i >= 5 && (!image->id.properties ||
                   IDP_group_lookup_string(*image->id.properties, "_gu_generated_field") !=
                       StringRef(material_outputs[i - 5].role))) {
      return "Unexpected Designer output role";
    }
  }
  const auto source = [](Image *image) -> ID * {
    IDProperty *id = IDP_GetPropertyFromGroup_null(image->id.properties, "graph_source");
    return id && id->type == IDP_ID ? IDP_ID_get(id) : nullptr;
  };
  ID *tree = source(images[4]);
  if (!tree || GS(tree->name) != ID_NT) {
    return "Missing Designer graph";
  }
  const auto replace = [&](PaintStackItem **targets) {
    Set<ID *> previous;
    for (int i = mask ? 4 : 0; i < count; i++) {
      if (!images[i]) {
        continue;
      }
      ID *old = &targets[i]->image->id;
      id_us_plus(&images[i]->id);
      id_us_min(old);
      targets[i]->image = images[i];
      if (!old->lib && IDP_GetPropertyFromGroup_null(old->properties, "_gu_generated_field")) {
        previous.add(old);
      }
    }
    /* Retain fields shared with other materials, pinned as assets or kept by the artist. */
    Set<ID *> retired;
    for (ID *old : previous) {
      if (old->us == 0) {
        retired.add(old);
      }
    }
    if (!retired.is_empty()) {
      BKE_id_multi_delete(&main, retired);
    }
  };
  if (mask) {
    PaintStackItem *layer = find(stack, uid.c_str());
    if (!layer || layer->kind != PAINT_STACK_LAYER || (layer->flags & Locked)) {
      return "Select an unlocked paint layer for the mask";
    }
    const std::string effect_id = RNA_string_get(op.ptr, "source_uid");
    if (effect_id.empty()) {
      PaintStackItem *effect = nullptr, *target = nullptr;
      if (const char *error = append(stack, PAINT_STACK_EFFECT, name.c_str(), uid.c_str(), nullptr,
                                     "MASK.GRAPH", nullptr, nullptr, effect)) {
        return error;
      }
      if (const char *error = append(stack, PAINT_STACK_TARGET, "Generated Mask", effect->uid,
                                     nullptr, nullptr, images[4], nullptr, target)) {
        remove(stack, *effect);
        return error;
      }
      target->flags |= Locked;
      return nullptr;
    }
    const PaintStackItem *effect = find(stack, effect_id.c_str());
    if (!effect || !STREQ(effect->role, "MASK.GRAPH") || effect->kind != PAINT_STACK_EFFECT ||
        (effect->flags & Locked)) {
      return "Restore the original Designer mask";
    }
    const PaintStackItem *parent = find(stack, effect->parent_uid);
    if (parent && STREQ(parent->role, "MASK.FOLDER") && !(parent->flags & Locked)) {
      parent = find(stack, parent->parent_uid);
    }
    if (parent != layer) {
      return "Choose the layer that owns this mask";
    }
    for (PaintStackItem &item : stack.items) {
      if (item.kind == PAINT_STACK_TARGET && STREQ(item.parent_uid, effect->uid) &&
          source(item.image) == tree && (item.flags & Locked) && !BKE_image_is_dirty(item.image) &&
          !IDP_GetPropertyFromGroup_null(item.image->id.properties, "_gu_native_dabs")) {
        PaintStackItem *targets[count]{};
        targets[4] = &item;
        replace(targets);
        return nullptr;
      }
    }
    return "Missing or changed Designer mask";
  }
  if (!uid.empty()) {
    PaintStackItem *layer = find(stack, uid.c_str());
    if (!layer || layer->kind != PAINT_STACK_LAYER || !STREQ(layer->role, "DESIGNER") ||
        (layer->flags & Locked))
    {
      return "Select an unlocked Designer layer";
    }
    PaintStackItem *targets[count]{};
    for (PaintStackItem &item : stack.items) {
      if (item.kind != PAINT_STACK_TARGET) {
        continue;
      }
      const PaintStackItem *owner = find(stack, item.parent_uid);
      if (!owner || owner->kind != PAINT_STACK_EFFECT ||
          !STREQ(owner->parent_uid, layer->uid)) {
        continue;
      }
      if (STREQ(item.role, "OUTPUT_IMAGE") && StringRef(owner->role).startswith("OUTPUT.")) {
        for (int i = 5; i < count; i++) {
          if (STREQ(owner->role + 7, material_outputs[i - 5].role)) {
            if (targets[i]) {
              return "Duplicate Designer output";
            }
            targets[i] = &item;
          }
        }
      }
      if (!STREQ(owner->role, "RASTER")) {
        continue;
      }
      for (int i = 0; i < 5; i++) {
        if (STREQ(roles[i], item.role)) {
          targets[i] = &item;
        }
      }
    }
    for (int i = 0; i < count; i++) {
      PaintStackItem *target = targets[i];
      if (!images[i] && !target) {
        continue;
      }
      if (!images[i] || !target || !target->image) {
        return "Restore the original Designer outputs before regenerating";
      }
      if (BKE_image_is_dirty(target->image) || !(target->flags & Locked) ||
          IDP_GetPropertyFromGroup_null(target->image->id.properties, "_gu_native_dabs")) {
        return "Restore the original generated fields before regenerating";
      }
    }
    if (source(targets[4]->image) != tree) {
      return "Restore the original Designer graph";
    }
    replace(targets);
    return nullptr;
  }
  PaintStackItem *last = stack.items.last(), *canvas = nullptr;
  Image *veil = nullptr;
  const auto install = [&]() -> const char * {
    PaintStackItem *layer = nullptr, *raster = nullptr;
    if (const char *error = append(stack, PAINT_STACK_LAYER, name.c_str(), nullptr, nullptr,
                                   "DESIGNER", nullptr, nullptr, layer)) {
      return error;
    }
    if (const char *error = append(stack, PAINT_STACK_EFFECT, "Raster", layer->uid, nullptr,
                                   "RASTER", nullptr, nullptr, raster)) {
      return error;
    }
    for (int i = 0; i < 5; i++) {
      PaintStackItem *target = nullptr;
      if (const char *error = append(stack, PAINT_STACK_TARGET, roles[i], raster->uid, nullptr,
                                     roles[i], images[i], nullptr, target)) {
        return error;
      }
      target->flags |= Locked;
      if (i == 4) {
        break;
      }
      PaintStackItem *channel = nullptr;
      if (const char *error = append(stack, PAINT_STACK_CHANNEL, "", layer->uid, nullptr,
                                     roles[i], nullptr, nullptr, channel)) {
        return error;
      }
      if (!i) {
        const float white[4] = {1, 1, 1, 1};
        if (const char *error = create_canvas(main, stack, "Graph Coverage", false, true, white, veil)) {
          return error;
        }
        if (const char *error = append(stack, PAINT_STACK_TARGET, "Coverage", channel->uid, nullptr,
                                       nullptr, veil, nullptr, canvas)) {
          return error;
        }
      }
    }
    for (int i = 5; i < count; i++) {
      if (!images[i]) {
        continue;
      }
      const auto &output = material_outputs[i - 5];
      PaintStackItem *channel = nullptr, *binding = nullptr, *target = nullptr;
      if (const char *error = append(stack, PAINT_STACK_CHANNEL, output.role, layer->uid, nullptr,
                                     output.role, nullptr, nullptr, channel)) {
        return error;
      }
      const std::string role = std::string("OUTPUT.") + output.role;
      if (const char *error = append(stack, PAINT_STACK_EFFECT, "", layer->uid, nullptr,
                                     role.c_str(), nullptr, nullptr, binding)) {
        return error;
      }
      std::copy_n(output.defaults, 4, binding->value);
      if (const char *error = append(stack, PAINT_STACK_TARGET, output.role, binding->uid, nullptr,
                                     "OUTPUT_IMAGE", images[i], nullptr, target)) {
        return error;
      }
      target->flags |= Locked;
      target->value[0] = 1;
    }
    return nullptr;
  };
  if (const char *error = install()) {
    while (stack.items.last() != last) {
      remove(stack, *stack.items.last());
    }
    if (veil) {
      BKE_id_free(&main, veil);
    }
    return error;
  }
  id_us_min(&veil->id);
  STRNCPY_UTF8(stack.active_uid, canvas->uid);
  return nullptr;
}

/* All recipe entries are appended before moving the finished subtree into place.
 * edit_layer rolls back the entire tail and the scratch canvas on any failure. */
/** Core shelf presets use the same editable entries as migrated generator masks. */
struct ShelfInputs {
  enum MapIndex { Curvature, Cavity, AO, Normal, Position, Count };
  const char *roles[Count] = {"CURVATURE", "CAVITY", "AO", "NORMAL", "POSITION"};
  Image *images[Count] = {};
  float3x3 world;
  float3 bounds;
  float reference;

  const char *read(Main &main, MaterialPaintData &stack, Object &object, wmOperator &op)
  {
    int ids[Count];
    RNA_int_get_array(op.ptr, "shelf_maps", ids);
    for (int i = 0; i < Count; i++) {
      if (!ids[i]) {
        continue;
      }
      images[i] = id_cast<Image *>(BKE_libblock_find_session_uid(&main, ID_IM, ids[i]));
      if (const char *error = check_graph_image(stack, images[i])) {
        return error;
      }
    }
    world = float3x3(object.object_to_world());
    RNA_float_get_array(op.ptr, "extent", &bounds.x);
    reference = RNA_float_get(op.ptr, "reference_size");
    if (!(reference > 0 && std::isfinite(reference))) {
      return "Choose a mesh with a nonzero reference size";
    }
    return nullptr;
  }

  const char *mask(MaterialPaintData &stack, PaintStackItem &owner, const StringRef kind,
                   const int seed, const float size) const
  {
    struct Preset {
      const char *key;
      const char *name;
      MapIndex map;
      float threshold, width, breakup;
      bool uv;
    };
    static constexpr Preset presets[] = {
        {"RUNOFF", "Runoff", Normal, .62f, .2f, 0, true},
        {"CHIPS", "Paint Chips", Curvature, .59f, .035f, 0, true},
        {"EXPOSE", "Metal Exposure", Curvature, .61f, .12f, 0, true},
        {"SCRATCH", "Scratches", Count, .28f, .3f, 0, true},
        {"PORES", "Pores", Count, .5f, .55f, 0, true},
        {"WOOD", "Wood Grain", Count, .5f, .55f, 0, true},
        {"EDGE", "Edge Band", Curvature, .59f, .075f, 0, false},
        {"RECESS", "Recess Depth", Cavity, .16f, .15f, 0, false},
        {"SLOPE", "Slope", Normal, .78f, .42f, 0, false},
        {"ELEVATION", "Elevation", Position, .5f, .8f, 0, false},
        {"EDGE_BREAK", "Curvature Breakup", Curvature, .57f, .09f, .32f, false},
        {"STREAKS", "Directional Streaks", Position, .7f, .3f, 0, true},
        {"WEAR", "Convex Wear", Curvature, .56f, .05f, .16f, false},
        {"DIRT", "Cavity Dirt", Cavity, .14f, .28f, .18f, false},
        {"DUST", "Upward Dust", Normal, .73f, .38f, 0, true},
        {"OXIDE", "Patchy Oxidation", Cavity, .56f, .17f, 0, true},
        {"SEAM", "Thread Abrasion", Curvature, .5f, .55f, 0, true},
        {"HIGHLIGHT", "Painted Highlight", Normal, .78f, .14f, 0, true},
    };
    const Preset *preset = nullptr;
    for (const Preset &candidate : presets) {
      if (kind == candidate.key) {
        preset = &candidate;
        break;
      }
    }
    if (!preset || (preset->map != Count && !images[preset->map]) ||
        (kind == "RUNOFF" && !images[Position])) {
      return "Select a supported shelf preset with current mesh maps";
    }
    const std::string role = std::string("MASK.") + preset->key;
    PaintStackItem *mask = nullptr;
    if (const char *error = append(stack, PAINT_STACK_EFFECT, preset->name, owner.uid,
                                   nullptr, role.c_str(), nullptr, nullptr, mask)) {
      return error;
    }
    mask->value[0] = preset->threshold;
    mask->value[1] = preset->width;
    const auto control = [&](const char *name, const float4 value, float opacity = 1) -> const char * {
      PaintStackItem *item = nullptr;
      if (const char *error = append(stack, PAINT_STACK_EFFECT, name, mask->uid,
                                     nullptr, name, nullptr, nullptr, item)) {
        return error;
      }
      std::copy_n(&value.x, 4, item->value);
      item->opacity = opacity;
      return nullptr;
    };
    const auto input = [&](MapIndex index) -> const char * {
      PaintStackItem *target = nullptr;
      if (const char *error = append(stack, PAINT_STACK_TARGET, roles[index], mask->uid,
                                     nullptr, roles[index], images[index], nullptr, target)) {
        return error;
      }
      target->flags |= Locked;
      target->value[2] = 1;
      return nullptr;
    };
    if (preset->map != Count) {
      if (const char *error = input(preset->map)) {
        return error;
      }
    }
    if (kind == "RUNOFF") {
      if (const char *error = input(Position)) {
        return error;
      }
    }
    if (ELEM(kind, "DUST", "RUNOFF") && images[AO]) {
      if (const char *error = input(AO)) {
        return error;
      }
    }
    if (ELEM(preset->map, Normal, Position)) {
      const float det = math::determinant(world);
      if (!std::isfinite(det) || det == 0) {
        return "Choose an invertible transform for the world-space mask";
      }
      const char *axes[] = {"WORLD_X", "WORLD_Y", "WORLD_Z"};
      for (int i = 0; i < 3; i++) {
        if (const char *error = control(axes[i], float4(world[i], 0))) {
          return error;
        }
      }
    }
    if (kind == "ELEVATION") {
      if (const char *error = control("BOUNDS", float4(bounds, 0))) {
        return error;
      }
    }
    const double frequency = std::min(4096.0, double(reference) / size);
    const float4 uv(float(frequency), seed, 0, float(frequency - float(frequency)));
    if (preset->uv) {
      if (const char *error = control("UV_SETTINGS", uv)) {
        return error;
      }
    }
    if (preset->breakup) {
      return control("BREAKUP", kind == "EDGE_BREAK" ? uv : float4(8, seed, 0, 0), preset->breakup);
    }
    return nullptr;
  }

  const char *material(MaterialPaintData &stack, PaintStackItem &sibling, const StringRef key,
                       PaintStackItem *&selected) const
  {
    struct Layer {
      const char *name;
      float3 color;
      float roughness, metallic, height;
      const char *effects[2];
    };
    struct Recipe {
      const char *key;
      const char *name;
      Layer layers[4];
    };
    /* Versioned core values. Compare with the legacy pack in native_mesh_maps. */
    static const Recipe recipes[] = {
      {"offline-smart-002", "Tarnished Brass", {
          {"Burnished brass", {0.76f, 0.46f, 0.125f}, 0.29f, 1.0f, 0.0f, {}},
          {"Verdigris", {0.047f, 0.21f, 0.155f}, 0.88f, 0.04f, 0.043f, {"OXIDE"}},
          {"Dark deposits", {0.042f, 0.018f, 0.008f}, 0.73f, 0.1f, 0.025f, {"DIRT"}},
          {"Polished edges", {0.93f, 0.69f, 0.25f}, 0.2f, 1.0f, -0.03f, {"EXPOSE"}},
      }},
      {"offline-smart-003", "Worn Satchel Leather", {
          {"Oiled hide", {0.17f, 0.044f, 0.017f}, 0.49f, 0.0f, 0.0f, {}},
          {"Pitted grain", {0.11f, 0.018f, 0.009f}, 0.78f, 0.0f, -0.014f, {"PORES"}},
          {"Faded seams", {0.46f, 0.22f, 0.074f}, 0.71f, 0.0f, 0.028f, {"SEAM"}},
          {"Crease dye", {0.05f, 0.01f, 0.004f}, 0.57f, 0.0f, -0.02f, {"DIRT"}},
      }},
      {"offline-smart-004", "Dusty Stone", {
          {"Limestone", {0.38f, 0.32f, 0.24f}, 0.76f, 0.0f, 0.0f, {}},
          {"Mineral veins", {0.19f, 0.145f, 0.092f}, 0.61f, 0.0f, -0.014f, {"STREAKS"}},
          {"Deposits", {0.14f, 0.096f, 0.049f}, 0.87f, 0.0f, 0.01f, {"DIRT"}},
          {"Chalk dust", {0.69f, 0.59f, 0.43f}, 0.94f, 0.0f, 0.027f, {"DUST"}},
      }},
      {"offline-smart-005", "Glazed Pottery", {
          {"Fired clay", {0.42f, 0.105f, 0.055f}, 0.81f, 0.0f, 0.0f, {}},
          {"Celadon glaze", {0.045f, 0.28f, 0.22f}, 0.18f, 0.0f, 0.04f, {"ELEVATION"}},
          {"Glaze drips", {0.032f, 0.153f, 0.125f}, 0.15f, 0.0f, 0.06f, {"RUNOFF", "ELEVATION"}},
          {"Glaze chips", {0.59f, 0.34f, 0.2f}, 0.73f, 0.0f, -0.05f, {"CHIPS"}},
      }},
      {"offline-smart-006", "Hand-Painted Wood", {
          {"Heartwood", {0.19f, 0.062f, 0.022f}, 0.56f, 0.0f, 0.0f, {}},
          {"Growth rings", {0.36f, 0.14f, 0.037f}, 0.43f, 0.0f, 0.014f, {"WOOD"}},
          {"Cuts", {0.074f, 0.023f, 0.008f}, 0.72f, 0.0f, -0.03f, {"SCRATCH"}},
          {"Dry brush", {0.54f, 0.29f, 0.084f}, 0.41f, 0.0f, 0.022f, {"HIGHLIGHT", "WOOD"}},
      }},
    };
    for (const Recipe &recipe : recipes) {
      if (recipe.key != key) {
        continue;
      }
      PaintStackItem *folder = nullptr;
      if (const char *error = append(stack, PAINT_STACK_GROUP, recipe.name, sibling.parent_uid,
                                     nullptr, recipe.key, nullptr, nullptr, folder)) {
        return error;
      }
      int seed = 7;
      for (const Layer &layer : recipe.layers) {
        if (const char *error = append(stack, PAINT_STACK_LAYER, layer.name, folder->uid,
                                       nullptr, nullptr, nullptr, nullptr, selected)) {
          return error;
        }
        selected->flags = Fill;
        const float3 values[] = {layer.color, float3(layer.roughness), float3(layer.metallic),
                                 float3(layer.height)};
        const char *channels[] = {"color", "roughness", "metallic", "height"};
        for (int i = 0; i < 4; i++) {
          PaintStackItem *channel = nullptr;
          if (const char *error = append(stack, PAINT_STACK_CHANNEL, "", selected->uid, nullptr,
                                         channels[i], nullptr, nullptr, channel)) {
            return error;
          }
          std::copy_n(&values[i].x, 3, channel->value);
        }
        for (const char *effect : layer.effects) {
          if (effect) {
            if (const char *error = mask(stack, *selected, effect, seed,
                                         std::max(.00001f, float(double(reference) / 25)))) {
              return error;
            }
          }
        }
        seed += 17;
      }
      return move_subtree(stack, *folder, &sibling, true);
    }
    return "Unknown core smart material";
  }
};

static const char *add_steel(Main &main,
                             MaterialPaintData &stack,
                             wmOperator &op,
                             PaintStackItem *layer,
                             PaintStackItem *&selected,
                             Image *&created)
{
  const bool mask = RNA_enum_get(op.ptr, "action") == AddWear;
  if (!layer || layer->kind != PAINT_STACK_LAYER || (mask && (layer->flags & (Hidden | Locked)))) {
    return "Select a visible unlocked paint layer";
  }
  const float wear = RNA_float_get(op.ptr, "wear");
  const float dirt = RNA_float_get(op.ptr, "dirt");
  const float scale = RNA_float_get(op.ptr, "scale");
  const float seed = RNA_int_get(op.ptr, "seed");
  float4 color;
  RNA_float_get_array(op.ptr, "color", &color.x);
  int ids[3];
  RNA_int_get_array(op.ptr, "recipe_maps", ids);
  Image *maps[3]{};
  const char *names[] = {"CURVATURE", "CAVITY", "AO"};
  for (int i = 0; i < (mask ? 1 : 3); i++) {
    maps[i] = id_cast<Image *>(BKE_libblock_find_session_uid(&main, ID_IM, ids[i]));
    if (const char *error = check_graph_image(stack, maps[i])) {
      return error;
    }
  }
  PaintStackItem *inputs = nullptr;
  for (int i = 0; i < (mask ? 1 : 3); i++) {
    bool found = false;
    for (PaintStackItem &item : stack.items) {
      if (item.kind == PAINT_STACK_GROUP && STREQ(item.role, "GRAPH_MAPS")) {
        inputs = &item;
      }
      if (item.kind == PAINT_STACK_TARGET && STREQ(item.role, names[i]) &&
          STREQ(find(stack, item.parent_uid)->role, "GRAPH_MAPS")) {
        found = true;
        break;
      }
    }
    if (found) {
      continue;
    }
    if (!inputs) {
      if (const char *error = append(stack, PAINT_STACK_GROUP, "Mesh Maps", nullptr, nullptr,
                                     "GRAPH_MAPS", nullptr, nullptr, inputs)) {
        return error;
      }
      inputs->flags |= Locked;
    }
    PaintStackItem *input = nullptr;
    if (const char *error = append(stack, PAINT_STACK_TARGET, names[i], inputs->uid, nullptr,
                                   names[i], maps[i], nullptr, input)) {
      return error;
    }
    input->flags |= Locked;
  }
  const auto effect = [&](PaintStackItem &owner, const bool cavity) -> const char * {
    const char *name = cavity ? "Cavities" : "Convex Wear";
    PaintStackItem *levels = nullptr, *target = nullptr, *noise = nullptr;
    if (const char *error = append(stack, PAINT_STACK_EFFECT, name, owner.uid, nullptr,
                                   "MASK.LEVEL_MAP", nullptr, nullptr, levels)) {
      return error;
    }
    levels->opacity = cavity ? dirt : std::min(1.0f, 2 * wear);
    levels->value[0] = cavity ? .036f : .61f - .125f * wear;
    levels->value[1] = cavity ? .13f : mask ? .055f : .042f;
    levels->value[3] = 1;
    const int index = cavity ? 1 : 0;
    if (const char *error = append(stack, PAINT_STACK_TARGET, name, levels->uid, nullptr,
                                   names[index], maps[index], nullptr, target)) {
      return error;
    }
    target->flags |= Locked;
    target->value[0] = mask ? 0 : cavity ? 2 : 1;
    if (const char *error = append(stack, PAINT_STACK_EFFECT, "Breakup", levels->uid, nullptr,
                                   "BREAKUP", nullptr, nullptr, noise)) {
      return error;
    }
    noise->value[0] = scale;
    noise->value[1] = seed;
    noise->opacity = cavity ? .28f : mask ? RNA_float_get(op.ptr, "noise") : .19f;
    return nullptr;
  };
  if (mask) {
    selected = find(stack, stack.active_uid);
    if (!selected) {
      selected = layer;
    }
    return effect(*layer, false);
  }
  PaintStackItem *folder = nullptr;
  if (const char *error = append(stack, PAINT_STACK_GROUP, "Weathered Painted Steel",
                                 layer->parent_uid, nullptr, "STEEL", nullptr, nullptr, folder)) {
    return error;
  }
  folder->value[0] = wear;
  folder->value[1] = dirt;
  folder->value[2] = scale;
  folder->value[3] = seed;
  struct Layer {
    const char *name;
    const char *role;
    float3 color;
    float roughness, metallic, height;
  };
  const float3 steel(.36f, .42f, .48f);
  const Layer layers[] = {
      {"Brushed steel", "base", steel, .36f, 1, 0},
      {"Enamel", "coat", color.xyz(), .31f, 0, .04f},
      {"Worn edges", "wear", steel, .48f, 1, -.02f},
      {"Cavity dirt", "dirt", {.06f, .026f, .009f}, .87f, .04f, .06f},
      {"Scratches", "scratch", {.47f, .51f, .55f}, .25f, 1, -.13f},
      {"Scratch edges", "rim", steel, .76f, 1, 0},
  };
  PaintStackItem *scratch = nullptr;
  for (const Layer &spec : layers) {
    PaintStackItem *entry = nullptr;
    if (const char *error = append(stack, PAINT_STACK_LAYER, spec.name, folder->uid, nullptr,
                                   spec.role, nullptr, nullptr, entry)) {
      return error;
    }
    const bool painted = STREQ(spec.role, "scratch");
    const bool rim = STREQ(spec.role, "rim");
    if (!painted) {
      entry->flags |= Fill;
    }
    for (const char *role : {"color", "roughness", "metallic", "height"}) {
      PaintStackItem *channel = nullptr;
      if (const char *error = append(stack, PAINT_STACK_CHANNEL, "", entry->uid, nullptr,
                                     role, nullptr, nullptr, channel)) {
        return error;
      }
      if (rim && !STREQ(role, "roughness")) {
        channel->flags |= Locked;
      }
      channel->value[3] = 1;
      if (!STREQ(role, "color")) {
        const float value = STREQ(role, "height") ? spec.height :
                            STREQ(role, "roughness") ? spec.roughness : spec.metallic;
        std::fill_n(channel->value, 3, value);
        continue;
      }
      std::copy_n(&spec.color.x, 3, channel->value);
      if (painted) {
        scratch = entry;
        const float clear[4] = {};
        if (const char *error = create_canvas(main, stack, spec.name, false, true, clear, created)) {
          return error;
        }
        if (const char *error = append(stack, PAINT_STACK_TARGET, spec.name, channel->uid, nullptr,
                                       nullptr, created, nullptr, selected)) {
          return error;
        }
      }
    }
    if (ELEM(StringRef(spec.role), "wear", "dirt")) {
      if (const char *error = effect(*entry, STREQ(spec.role, "dirt"))) {
        return error;
      }
    }
    if (rim) {
      PaintStackItem *anchor = nullptr;
      if (const char *error = append(stack, PAINT_STACK_REFERENCE, "Scratch border", entry->uid,
                                     scratch->uid, "anchor.coverage", nullptr, nullptr, anchor)) {
        return error;
      }
      anchor->value[0] = .22f;
      anchor->value[1] = .4f;
      anchor->value[2] = 2;
      anchor->value[3] = 1;
    }
  }
  return move_subtree(stack, *folder, layer, true);
}

static const char *update_steel(MaterialPaintData &stack, PaintStackItem &folder, wmOperator &op)
{
  if (folder.kind != PAINT_STACK_GROUP || !STREQ(folder.role, "STEEL") || (folder.flags & Locked)) {
    return "Select an unlocked weathered steel group";
  }
  float4 controls(folder.value);
  const char *names[] = {"wear", "dirt", "scale", "seed"};
  for (int i = 0; i < 4; i++) {
    if (RNA_struct_property_is_set(op.ptr, names[i])) {
      controls[i] = i == 3 ? RNA_int_get(op.ptr, names[i]) : RNA_float_get(op.ptr, names[i]);
    }
  }
  if (!(controls.x >= 0 && controls.x <= 1 && controls.y >= 0 && controls.y <= 1 &&
        std::isfinite(controls.z) && controls.z >= .01f && controls.w >= 0 &&
        controls.w <= 16777215 && std::floor(controls.w) == controls.w)) {
    return "Invalid steel controls";
  }
  /* LEVEL_MAP targets store 1 for wear and 2 for dirt in their first component.
   * Unbound masks, including new ones on the same layer, remain local. */
  struct Binding {
    PaintStackItem *mask, *noise;
    bool dirt;
  };
  Vector<Binding> bindings;
  Vector<PaintStackItem *> coats;
  for (PaintStackItem &entry : stack.items) {
    if (entry.kind != PAINT_STACK_LAYER || !STREQ(entry.parent_uid, folder.uid)) {
      continue;
    }
    for (PaintStackItem &item : stack.items) {
      if (!STREQ(item.parent_uid, entry.uid)) {
        continue;
      }
      if (item.kind == PAINT_STACK_CHANNEL && STREQ(entry.role, "coat") && STREQ(item.role, "color") &&
          RNA_struct_property_is_set(op.ptr, "color")) {
        if (entry.flags & Locked) {
          return "Unlock the enamel layer before changing its color";
        }
        coats.append(&item);
      }
      if (item.kind != PAINT_STACK_EFFECT || !STREQ(item.role, "MASK.LEVEL_MAP")) {
        continue;
      }
      PaintStackItem *target = nullptr, *noise = nullptr;
      for (PaintStackItem &child : stack.items) {
        if (STREQ(child.parent_uid, item.uid)) {
          if (child.kind == PAINT_STACK_TARGET) {
            target = &child;
          }
          else if (STREQ(child.role, "BREAKUP")) {
            noise = &child;
          }
        }
      }
      if (!target || !ELEM(target->value[0], 1, 2)) {
        continue;
      }
      const bool dirt = target->value[0] == 2;
      if (controls[dirt] == folder.value[dirt] && controls.z == folder.value[2] &&
          controls.w == folder.value[3]) {
        continue;
      }
      if ((entry.flags | item.flags) & Locked || (noise && (noise->flags & Locked))) {
        return "Unlock the affected steel layers and masks first";
      }
      bindings.append({&item, noise, dirt});
    }
  }
  for (PaintStackItem *coat : coats) {
    RNA_float_get_array(op.ptr, "color", coat->value);
  }
  for (const Binding &binding : bindings) {
    if (binding.dirt && controls.y != folder.value[1]) {
      binding.mask->opacity = controls.y;
    }
    if (!binding.dirt && controls.x != folder.value[0]) {
      binding.mask->opacity = std::min(1.0f, controls.x * 2);
      binding.mask->value[0] = .61f - .125f * controls.x;
    }
    if (binding.noise) {
      for (int i = 0; i < 2; i++) {
        if (controls[i + 2] != folder.value[i + 2]) {
          binding.noise->value[i] = controls[i + 2];
        }
      }
    }
  }
  std::copy_n(&controls.x, 4, folder.value);
  return nullptr;
}

/** Parents and referenced sources precede their dependents in a valid stack.
 * Preflight every subtree before releasing any image users. */
static const char *delete_rows(MaterialPaintData &stack, const Span<PaintStackItem *> rows)
{
  Vector<PaintStackItem *> items;
  Set<StringRef> ids;
  for (PaintStackItem &item : stack.items) {
    if (rows.contains(&item) || ids.contains(item.parent_uid)) {
      if (ELEM(item.kind, PAINT_STACK_LAYER, PAINT_STACK_GROUP) && item.flags & Locked) {
        return "Unlock the layers in this group first";
      }
      items.append(&item);
      ids.add(item.uid);
    }
    else if (ids.contains(item.source_uid)) {
      return "Remove references to this layer first";
    }
  }
  while (!items.is_empty()) {
    if (const char *error = remove(stack, *items.pop_last())) {
      return error;
    }
  }
  if (!stack.active_uid[0]) {
    for (const PaintStackItem &item : stack.items) {
      if (item.kind == PAINT_STACK_LAYER) {
        STRNCPY_UTF8(stack.active_uid, item.uid);
      }
    }
  }
  return nullptr;
}

/** Copy every row and place each copy right above its original. */
static const char *duplicate_rows(Main &main, MaterialPaintData &stack, const Span<PaintStackItem *> rows)
{
  const std::string active = stack.active_uid;
  PaintStackItem *original_last = stack.items.last();
  Vector<PaintStackItem *> copies;
  const char *error = nullptr;
  for (PaintStackItem *row : rows) {
    PaintStackItem *last = stack.items.last();
    error = duplicate_layer(main, stack, *row);
    if (error) {
      break;
    }
    PaintStackItem *copy = last->next;
    copies.append(copy);
    BLI_uniquename_cb(
        [&](const StringRefNull name) {
          for (const PaintStackItem &item : stack.items) {
            if (&item != copy && is_row(item) && name == item.name) {
              return true;
            }
          }
          return false;
        },
        "Layer", '.', copy->name, sizeof(copy->name));
    copy->ui_flags = row->ui_flags & PAINT_STACK_UI_COLLAPSED;
  }
  if (error) {
    /* Copies are new, so that nothing refers to them. */
    for (PaintStackItem *item = original_last->next; item; item = item->next) {
      item->flags &= ~Locked;
    }
    Set<Image *> images;
    for (PaintStackItem *item = original_last->next; item; item = item->next) {
      if (item->image) {
        images.add(item->image);
      }
    }
    delete_rows(stack, copies);
    for (Image *image : images) {
      if (!image->id.us) {
        BKE_id_free(&main, image);
      }
    }
    STRNCPY_UTF8(stack.active_uid, active.c_str());
    return error;
  }
  for (const int64_t i : rows.index_range()) {
    /* The copy may have to stay at the top, when it follows a layer in between. */
    move(stack, *copies[i], rows[i], MoveLocation::Above);
  }
  deselect_rows(stack);
  if (copies.size() > 1) {
    for (PaintStackItem *copy : copies) {
      copy->ui_flags |= PAINT_STACK_UI_SELECTED;
    }
  }
  return nullptr;
}

static const char *group_rows(MaterialPaintData &stack,
                              const Span<PaintStackItem *> rows,
                              const std::string &name)
{
  PaintStackItem &top = *rows.last();
  PaintStackItem *group = nullptr;
  if (const char *error = append(stack, PAINT_STACK_GROUP, name.c_str(), top.parent_uid, nullptr, nullptr,
                                 nullptr, nullptr, group))
  {
    return error;
  }
  /* The group is empty, so that it can go anywhere. */
  move(stack, *group, &top, MoveLocation::Above);
  if (const char *error = move(stack, rows, group, MoveLocation::Into)) {
    remove(stack, *group);
    return error;
  }
  return nullptr;
}

static void show_isolated(MaterialPaintData &stack)
{
  for (PaintStackItem &item : stack.items) {
    if (item.ui_flags & PAINT_STACK_UI_ISOLATED_OUT) {
      item.ui_flags &= ~PAINT_STACK_UI_ISOLATED_OUT;
      item.flags &= ~Hidden;
    }
  }
}

/** Hide every other row and remember which ones were visible. */
static void isolate_rows(MaterialPaintData &stack, const Span<PaintStackItem *> rows)
{
  show_isolated(stack);
  Set<const PaintStackItem *> keep;
  for (PaintStackItem *row : rows) {
    row->flags &= ~Hidden;
    for (PaintStackItem *item = row; item; item = find(stack, item->parent_uid)) {
      keep.add(item);
      /* A clipped layer only shows inside the layer below. */
      for (PaintStackItem *below = item; below && below->flags & Clip;) {
        const char *parent_uid = below->parent_uid;
        do {
          below = below->prev;
        } while (below && !(is_row(*below) && STREQ(below->parent_uid, parent_uid)));
        if (below) {
          keep.add(below);
        }
      }
    }
  }
  for (PaintStackItem &item : stack.items) {
    if (!is_row(item) || keep.contains(&item) || item.flags & Hidden) {
      continue;
    }
    const PaintStackItem *parent = find(stack, item.parent_uid);
    if (parent && !keep.contains(parent)) {
      /* Hiding the group is enough, or the whole group stays visible. */
      continue;
    }
    while (parent && !rows.contains(const_cast<PaintStackItem *>(parent))) {
      parent = find(stack, parent->parent_uid);
    }
    if (!parent) {
      item.flags |= Hidden;
      item.ui_flags |= PAINT_STACK_UI_ISOLATED_OUT;
    }
  }
}

/** Commands for all rows that are selected in the layer list. */
static const char *edit_selected(Main &main, Material &material, wmOperator &op, const LayerAction action)
{
  MaterialPaintData &stack = material.native_paint;
  const Vector<PaintStackItem *> rows = selected_rows(stack);
  if (rows.is_empty()) {
    return "Select a layer or group";
  }
  const PaintStackItem *active = active_row(stack);
  if (action == Isolate) {
    isolate_rows(stack, rows);
    return nullptr;
  }
  if (ELEM(action, ToggleHidden, ToggleLock)) {
    const int flag = action == ToggleHidden ? Hidden : Locked;
    const bool enable = !((active ? active : rows.last())->flags & flag);
    for (PaintStackItem *row : rows) {
      SET_FLAG_FROM_TEST(row->flags, enable, flag);
    }
    return nullptr;
  }
  if (action == Duplicate) {
    return duplicate_rows(main, stack, rows);
  }
  for (const PaintStackItem *row : rows) {
    for (const PaintStackItem *it = row; it; it = find(stack, it->parent_uid)) {
      if (it->flags & Locked) {
        return "Unlock the layers and their parents first";
      }
    }
  }
  if (action == GroupRows) {
    return group_rows(stack, rows, RNA_string_get(op.ptr, "name"));
  }
  if (action == MoveLayer) {
    const std::string uid = RNA_string_get(op.ptr, "source_uid");
    const PaintStackItem *target = uid.empty() ? nullptr : find(stack, uid.c_str());
    if (!uid.empty() && !target) {
      return "Missing destination layer";
    }
    return move(stack, rows, target, MoveLocation(RNA_enum_get(op.ptr, "location")));
  }
  if (action == DeleteLayer) {
    if (bake_animation_conflict(material, false)) {
      return "Remove paint animation before deleting layers";
    }
    return delete_rows(stack, rows);
  }
  if (ELEM(action, Raise, Lower)) {
    /* Start at the end that moves ahead, so that the rows do not change places. */
    Vector<PaintStackItem *> order, moving = rows;
    for (PaintStackItem &item : stack.items) {
      order.append(&item);
    }
    if (action == Raise) {
      std::reverse(moving.begin(), moving.end());
    }
    for (PaintStackItem *row : moving) {
      if (const char *error = move_layer(stack, *row, action == Raise)) {
        stack.items.clear_no_delete();
        for (PaintStackItem *item : order) {
          BLI_addtail(&stack.items, item);
        }
        return error;
      }
    }
    return nullptr;
  }
  return "This command works on one layer";
}

static const char *edit_layer(bContext *C, Object &object, Material &material, wmOperator &op)
{
  Main &main = *CTX_data_main(C);
  MaterialPaintData &stack = material.native_paint;
  auto action = LayerAction(RNA_enum_get(op.ptr, "action"));
  if (action == BindGraphMap) {
    return bind_graph_map(main, stack, op);
  }
  if (ELEM(action, InstallGraph, InstallGraphMask)) {
    return install_graph(main, stack, op);
  }
  if (action == ShowAll) {
    show_isolated(stack);
    return nullptr;
  }
  if (ELEM(action, GroupRows, Isolate) || RNA_boolean_get(op.ptr, "selected")) {
    return edit_selected(main, material, op, action);
  }
  Vector<int> tiles;
  if (action == Start) {
    if (const char *error = native_parse_tiles(RNA_string_get(op.ptr, "tiles"), tiles)) {
      return error;
    }
    action = AddPaint;
  }
  const std::string uid = RNA_string_get(op.ptr, "uid");
  const std::string name = RNA_string_get(op.ptr, "name");
  const std::string role = RNA_string_get(op.ptr, "channel");
  PaintStackItem *owner = uid.empty() ? nullptr : find(stack, uid.c_str());
  if (!owner && (!uid.empty() || !ELEM(action, AddPaint, AddFill, AddGroup, AddPatternLayer, AddStyle))) {
    return "Missing paint owner";
  }
  if (action == UpdateSteel) {
    return update_steel(stack, *owner, op);
  }
  if (action == AddStyle && owner) {
    return "Add stylization at the top level";
  }
  if (action == Duplicate) {
    return duplicate_rows(main, stack, {owner});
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
  if (ELEM(action, Raise, Lower, RenameLayer, DeleteLayer, ReparentLayer, MoveLayer)) {
    if (!ELEM(owner->kind, PAINT_STACK_LAYER, PAINT_STACK_GROUP)) {
      return "Select a layer or group";
    }
    for (const PaintStackItem *it = owner; it; it = find(stack, it->parent_uid)) {
      if (it->flags & Locked) {
        return "Unlock the layer and its parents first";
      }
    }
    if (action == RenameLayer) {
      if (name.empty()) {
        return "Enter a layer name";
      }
      STRNCPY_UTF8(owner->name, name.c_str());
      return nullptr;
    }
    if (action == ReparentLayer) {
      const std::string group = RNA_string_get(op.ptr, "source_uid");
      const PaintStackItem *parent = group.empty() ? nullptr : find(stack, group.c_str());
      if (!group.empty() && !parent) {
        return "Choose a group";
      }
      return move(stack, *owner, parent, MoveLocation::Into);
    }
    if (action == MoveLayer) {
      const std::string target_uid = RNA_string_get(op.ptr, "source_uid");
      const PaintStackItem *target = target_uid.empty() ? nullptr : find(stack, target_uid.c_str());
      if (!target_uid.empty() && !target) {
        return "Missing destination layer";
      }
      return move(stack, *owner, target, MoveLocation(RNA_enum_get(op.ptr, "location")));
    }
    if (action == DeleteLayer) {
      if (bake_animation_conflict(material, false)) {
        return "Remove paint animation before deleting layers";
      }
      return delete_rows(stack, {owner});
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
    if (ELEM(action, ShelfMask, ShelfMaterial)) {
      for (PaintStackItem *item = owner; item; item = find(stack, item->parent_uid)) {
        if (item->flags & (Hidden | Locked)) {
          return "Show and unlock the selected layer and its parents";
        }
      }
      if (!owner || owner->kind != PAINT_STACK_LAYER) {
        return "Select a paint layer for the shelf mask";
      }
      ShelfInputs inputs;
      if (const char *error = inputs.read(main, stack, object, op)) {
        return error;
      }
      if (action == ShelfMaterial) {
        return inputs.material(stack, *owner, RNA_string_get(op.ptr, "effect"), selected);
      }
      selected = find(stack, stack.active_uid);
      if (!selected) {
        selected = owner;
      }
      return inputs.mask(stack, *owner, RNA_string_get(op.ptr, "effect"), 7, .1f);
    }
    if (ELEM(action, AddSteel, AddWear)) {
      return add_steel(main, stack, op, owner, selected, created);
    }
    if (ELEM(action, AddPaint, AddFill, AddGroup, AddPatternLayer, AddStyle)) {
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
      owner->flags = action == AddPaint ? PaintRGB : Fill;
      PaintStackItem *color = nullptr;
      const bool material_fill = action == AddFill && RNA_boolean_get(op.ptr, "material_fill");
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
        else if (material_fill) {
          const float value = RNA_float_get(op.ptr, channel);
          std::fill_n(item->value, 3, value);
          item->value[3] = 1;
        }
        else {
          item->flags |= Locked;
          if (action == AddFill && STREQ(channel, "roughness")) {
            /* Zero would turn the surface into a mirror as soon as the channel is enabled. */
            std::fill_n(item->value, 3, 0.5f);
          }
        }
      }
      if (action == AddStyle) {
        struct Control {
          const char *role;
          float4 value;
          float opacity;
        };
        const Control controls[] = {
            {"STYLE", {1.1f, .35f, 12, .7f}, 1},
            {"STYLE_BRUSH", {9, 17, .45f, 0}, .65f},
            {"STYLE_PALETTE", {0, 0, 0, 0}, 0},
            {"STYLE_SHADOW", {.02f, .03f, .08f, 1}, 1},
            {"STYLE_MIDDLE", {.42f, .18f, .09f, 1}, 1},
            {"STYLE_LIGHT", {1, .84f, .5f, 1}, 1},
            {"STYLE_RELIEF", {0, 0, 0, 0}, 0},
            {"STYLE_SHADE", {.3f, .37f, .6f, 1}, 0},
        };
        for (const Control &control : controls) {
          PaintStackItem *item = nullptr;
          if (const char *error = append(stack, PAINT_STACK_EFFECT, control.role, owner->uid,
                                         nullptr, control.role, nullptr, nullptr, item))
          {
            return error;
          }
          std::copy_n(&control.value.x, 4, item->value);
          item->opacity = control.opacity;
        }
        return nullptr;
      }
      if (action == AddPatternLayer) {
        const std::string effect = RNA_string_get(op.ptr, "effect");
        if (!StringRef(effect).startswith("SURFACE.") || !channel_pattern(effect) || effect == "SURFACE.IMAGE") {
          return "Choose a supported surface pattern";
        }
        PaintStackItem *source = nullptr;
        if (const char *error = append(stack, PAINT_STACK_EFFECT, effect.c_str() + 8,
                                       owner->uid, nullptr, effect.c_str(), nullptr, nullptr, source))
        {
          return error;
        }
        source->value[0] = .12f;
        source->value[1] = 7;
        source->value[3] = 0;
        const float white[4] = {1, 1, 1, 1};
        if (const char *error = create_canvas(main, stack, "Local Mask", false, true, white, created)) {
          return error;
        }
        PaintStackItem *local = nullptr;
        if (const char *error = append(stack, PAINT_STACK_TARGET, "Local Mask", source->uid,
                                       nullptr, "LOCAL_MASK", created, nullptr, local))
        {
          return error;
        }
        local->flags |= Locked;
        for (const char *key : {"local.color", "local.roughness", "local.metallic", "local.height"}) {
          PaintStackItem *link = nullptr;
          if (const char *error = append(stack, PAINT_STACK_REFERENCE, "Response", owner->uid,
                                         source->uid, key, nullptr, nullptr, link))
          {
            return error;
          }
        }
        return nullptr;
      }
      if (action == AddFill) {
        if (RNA_boolean_get(op.ptr, "pattern_fill")) {
          if (const char *error = add_pattern(stack, *owner, "color", op, true)) {
            return error;
          }
          const PaintStackItem &link = *stack.items.last();
          PaintStackItem *pattern = find(stack, link.source_uid);
          if (StringRef(pattern->role).startswith("SURFACE.")) {
            if (const char *error = native_surface_bind(C, object, material, pattern->uid, 2)) {
              return error;
            }
            created = stack.items.last()->image;
            id_us_plus(&created->id);
          }
        }
        const std::string above = RNA_string_get(op.ptr, "source_uid");
        if (!above.empty()) {
          PaintStackItem *sibling = find(stack, above.c_str());
          if (!sibling || sibling->kind != PAINT_STACK_LAYER || sibling == owner ||
              !STREQ(sibling->parent_uid, owner->parent_uid)) {
            return "Choose a paint layer in the same group";
          }
          return move_subtree(stack, *owner, sibling, true);
        }
        return nullptr;
      }
      owner = color;
    }
    if (action == AddOutput) {
      if (owner->kind != PAINT_STACK_LAYER || STREQ(owner->role, "DESIGNER")) {
        return "Choose an ordinary paint or fill layer";
      }
      for (const PaintStackItem *it = owner; it; it = find(stack, it->parent_uid)) {
        if (it->flags & Locked) {
          return "Unlock the layer and its groups first";
        }
      }
      const float *defaults = nullptr;
      for (const auto &output : material_outputs) {
        if (role == output.role) {
          defaults = output.defaults;
          break;
        }
      }
      if (!defaults) {
        return "Unknown optional channel";
      }
      PaintStackItem *channel = nullptr, *binding = nullptr;
      if (const char *error = append(stack, PAINT_STACK_CHANNEL, name.c_str(), owner->uid, nullptr,
                                     role.c_str(), nullptr, nullptr, channel)) {
        return error;
      }
      const std::string key = "OUTPUT." + role;
      if (const char *error = append(stack, PAINT_STACK_EFFECT, "", owner->uid, nullptr,
                                     key.c_str(), nullptr, nullptr, binding)) {
        return error;
      }
      std::copy_n(defaults, 4, channel->value);
      std::copy_n(defaults, 4, binding->value);
      if (role != "ao") {
        binding->flags |= ShaderOutput;
      }
      if (owner->flags & Fill) {
        selected = owner;
        return nullptr;
      }
      channel->value[3] = RNA_float_get(op.ptr, "range_max");
      owner = channel;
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
    if (const char *error = create_canvas(main, stack, name.c_str(), height || (vector && action != AddOutput),
                                           mask || !color_channel(owner->role),
                                           mask ? white : clear, created, tiles))
    {
      return error;
    }
    if (vector && action != AddOutput) {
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

/** One operator carries all commands, so describe the command of the button. */
static std::string native_layer_description(bContext *C, wmOperatorType * /*ot*/, PointerRNA *ptr)
{
  PropertyRNA *prop = RNA_struct_find_property(ptr, "action");
  EnumPropertyItem item;
  if (!RNA_property_enum_item_from_value(C, ptr, prop, RNA_property_enum_get(ptr, prop), &item)) {
    return "";
  }
  return item.description && item.description[0] ? TIP_(item.description) : TIP_(item.name);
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
  /* Selecting and making independent copies leave the paint as it is. */
  if (set_locked(stack) && !ELEM(action, Select, SnapshotCopy, MergeVisible, Flatten)) {
    BKE_report(op->reports, RPT_ERROR, set_locked_message);
    return OPERATOR_CANCELLED;
  }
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
    if (const char *error = snapshot_copy(*CTX_data_main(C), CTX_data_scene(C), *mat, name.c_str(), RNA_int_get(op->ptr, "asset_revision"))) {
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
  const char *error = action == BindSurface ?
                          native_surface_bind(C, *ob, *mat, RNA_string_get(op->ptr, "uid").c_str(),
                                              RNA_enum_get(op->ptr, "mapping")) :
                      ELEM(action, UpdateAsset, ResetAsset, DisconnectAsset) ?
                          apply_revision(*CTX_data_main(C), *mat, *op, action) :
                          edit_layer(C, *ob, *mat, *op);
  if (error) {
    if (action == Start) {
      stack.version = 0;
      stack.resolution = 0;
    }
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  if (ELEM(action, DeleteLayer, InstallGraph, InstallGraphMask, BindGraphMap, BindSurface, ShelfMask, ShelfMaterial) ||
      (action == AddFill && RNA_boolean_get(op->ptr, "pattern_fill"))) {
    DEG_relations_tag_update(CTX_data_main(C));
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

void native_forget_options(wmOperatorType *ot)
{
  PointerRNA ptr = RNA_pointer_create_discrete(nullptr, ot->srna, nullptr);
  RNA_STRUCT_BEGIN (&ptr, prop) {
    RNA_def_property_flag(prop, PROP_SKIP_SAVE);
  }
  RNA_STRUCT_END;
}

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
      {UpdateAsset, "UPDATE_ASSET", 0, "Update Asset Settings", "Preserve local overrides and images"},
      {ResetAsset, "RESET_ASSET", 0, "Reset Asset Settings", "Restore the last revision's settings"},
      {DisconnectAsset, "LOCAL_ASSET", 0, "Make Local", "Forget the library settings baseline"},
      {SnapshotCopy, "SNAPSHOT", 0, "Snapshot to Copy", ""},
      {ShelfMaterial, "SHELF_MATERIAL", 0, "Add Smart Material", ""},
      {ShelfMask, "SHELF_MASK", 0, "Add Shelf Mask", ""},
      {BindSurface, "BIND_SURFACE", 0, "Bind Pattern Coordinates", ""},
      {BindGraphMap, "BIND_MAP", 0, "Bind Mesh Map", ""},
      {InstallGraphMask, "GRAPH_MASK", 0, "Install Designer Mask", ""},
      {InstallGraph, "GRAPH", 0, "Install Designer Fields", ""},
      {AddStyle, "STYLE", 0, "Add Stylization Layer", ""},
      {AddPatternLayer, "PATTERN_LAYER", 0, "Add Pattern Layer", ""},
      {AddPattern, "PATTERN", 0, "Add Channel Pattern", ""},
      {UpdateSteel, "UPDATE_STEEL", 0, "Edit Steel Settings", ""},
      {AddSteel, "STEEL", 0, "Weathered Painted Steel", ""},
      {AddWear, "WEAR", 0, "Convex Wear", ""},
      {AddGenerator, "GENERATOR", 0, "Add Procedural Mask", ""},
      {AddFilter, "FILTER", 0, "Add Filter", ""},
      {AddAnchor, "ANCHOR", 0, "Add Anchor", ""},
      {AddNoise, "BREAKUP", 0, "Add Mask Breakup", ""},
      {RemoveEffect, "REMOVE_EFFECT", 0, "Remove Effect", ""},
      {AddOutput, "OUTPUT", 0, "Add Material Channel", ""},
      {AddCanvas, "CANVAS", 0, "Add Channel Canvas", ""},
      {Select, "SELECT", 0, "Select", ""},
      {ToggleLock, "LOCK", 0, "Toggle Lock", ""},
      {ToggleClip, "CLIP", 0, "Toggle Clipping", ""},
      {ToggleHidden, "HIDE", 0, "Toggle Visibility", ""},
      {RenameLayer, "RENAME", 0, "Rename Layer", ""},
      {DeleteLayer, "DELETE", 0, "Delete Layer or Group", ""},
      {ReparentLayer, "REPARENT", 0, "Move to Group", ""},
      {MoveLayer, "MOVE", 0, "Move Layer", "Place a layer or group relative to another one"},
      {GroupRows, "GROUP_ROWS", 0, "Group Selected", "Put the selected layers in a new group"},
      {Isolate, "ISOLATE", 0, "Isolate", "Hide all layers except the selected ones"},
      {ShowAll, "SHOW_ALL", 0, "Show All Layers", "Show the layers hidden by Isolate"},
      {Raise, "UP", 0, "Move Up", ""},
      {MergeVisible, "MERGE", 0, "Merge Visible to Copy", ""},
      {Flatten, "FLATTEN", 0, "Flatten to Copy", ""},
      {Duplicate, "DUPLICATE", 0, "Duplicate Layer", "Copy layers and groups with their paint"},
      {Lower, "DOWN", 0, "Move Down", ""},
      {0, nullptr, 0, nullptr, nullptr},
  };
  ot->name = "Edit Paint Layer";
  ot->idname = "PAINT_OT_native_layer";
  ot->description = "Edit a native material paint stack";
  ot->exec = native_layer_exec;
  ot->get_description = native_layer_description;
  ot->flag = OPTYPE_UNDO | OPTYPE_INTERNAL;
  static const EnumPropertyItem mappings[] = {
      {0, "UV", 0, "UV", ""},
      {2, "OBJECT", 0, "Object", ""},
      {3, "TRIPLANAR", 0, "Triplanar", ""},
      {0, nullptr, 0, nullptr, nullptr},
  };
  RNA_def_enum(ot->srna, "mapping", mappings, 2, "Coordinates", "Bind evaluated mesh coordinates");
  static const EnumPropertyItem locations[] = {
      {int(MoveLocation::Above), "ABOVE", 0, "Above", ""},
      {int(MoveLocation::Below), "BELOW", 0, "Below", "Without a target, the bottom of the stack"},
      {int(MoveLocation::Into), "INTO", 0, "Into", "Without a target, the top of the stack"},
      {0, nullptr, 0, nullptr, nullptr},
  };
  RNA_def_enum(ot->srna, "location", locations, 0, "Location", "Destination next to the source item");
  RNA_def_enum(ot->srna, "action", actions, AddPaint, "Action", "Layer command");
  RNA_def_int(ot->srna, "resolution", 2048, 32, 8192, "Resolution", "Canvas size", 32, 8192);
  RNA_def_string(ot->srna, "tiles", nullptr, 1024, "Tiles", "UDIM numbers for a new stack, 1001 when empty");
  RNA_def_boolean(ot->srna, "selected", false, "Selected", "Edit all selected layers and groups");
  RNA_def_string(ot->srna, "uid", nullptr, 64, "Item", "Edited item or parent identifier");
  RNA_def_string(ot->srna, "name", "Paint", 64, "Name", "New item name");
  RNA_def_string(ot->srna, "source_uid", nullptr, 64, "Source", "Lower layer for an anchor");
  RNA_def_int_array(ot->srna, "graph_images", 5, nullptr, 0, INT_MAX, "Graph Fields", "", 0, INT_MAX);
  RNA_def_int_array(ot->srna, "graph_outputs", 31, nullptr, 0, INT_MAX, "Material Fields", "", 0, INT_MAX);
  RNA_def_int(ot->srna, "map_image_uid", 0, 0, INT_MAX, "Mesh Map Image", "", 0, INT_MAX);
  RNA_def_int(ot->srna, "asset_revision", 0, 0, INT_MAX, "Revision", "", 0, INT_MAX);
  RNA_def_int(ot->srna, "asset_material_uid", 0, 0, INT_MAX, "Asset Material", "", 0, INT_MAX);
  RNA_def_int_array(ot->srna, "shelf_maps", 5, nullptr, 0, INT_MAX, "Shelf Maps", "", 0, INT_MAX);
  RNA_def_float_vector(ot->srna, "extent", 3, nullptr, 0, FLT_MAX, "Extent", "", 0, 1000);
  RNA_def_float(ot->srna, "reference_size", 1, 0, FLT_MAX, "Reference Size", "", 0, 1000);
  RNA_def_int_array(ot->srna, "recipe_maps", 3, nullptr, 0, INT_MAX, "Mesh Inputs", "", 0, INT_MAX);
  RNA_def_float(ot->srna, "wear", .39f, 0, 1, "Wear", "", 0, 1);
  RNA_def_float(ot->srna, "dirt", .35f, 0, 1, "Dirt", "", 0, 1);
  RNA_def_float(ot->srna, "noise", .16f, 0, 1, "Noise", "", 0, 1);
  RNA_def_float(ot->srna, "scale", 48, .01f, FLT_MAX, "Scale", "", .01f, 100);
  RNA_def_int(ot->srna, "seed", 7, 0, 16777215, "Seed", "", 0, 100);
  RNA_def_boolean(ot->srna, "material_fill", false, "Fill Material Channels", "");
  RNA_def_float(ot->srna, "roughness", 0.5f, 0, 1, "Roughness", "", 0, 1);
  RNA_def_float(ot->srna, "metallic", 0, 0, 1, "Metallic", "", 0, 1);
  RNA_def_float(ot->srna, "height", 0, -FLT_MAX, FLT_MAX, "Height", "", -1, 1);
  RNA_def_boolean(ot->srna, "pattern_fill", false, "Use Shelf Pattern", "");
  RNA_def_boolean(ot->srna, "pattern_mask", false, "Use Pattern as Mask", "");
  RNA_def_string(ot->srna, "effect", "LEVELS", 32, "Effect", "Native filter or generator type");
  RNA_def_float(ot->srna, "range_max", 1, 0.0001f, 1e6f, "White Value", "", 0, 1000);
  RNA_def_string(ot->srna, "channel", "color", 64, "Channel", "Canvas role");
  static const float color[4] = {0.5f, 0.5f, 0.5f, 1};
  RNA_def_float_color(ot->srna, "color", 4, color, 0, 1, "Color", "Fill color", 0, 1);
  native_forget_options(ot);
}

}  // namespace blender
