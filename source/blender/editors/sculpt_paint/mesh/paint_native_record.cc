/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Editable UV dabs. The original, resolved brush inputs and result travel with the image.
 * Rebuild into private images and switch stack pointers only after every canvas passes.
 * The ordinary image paint undo system remains responsible for freehand brush gestures. */

#include <algorithm>
#include <cmath>

#include "BKE_brush.hh"
#include "BKE_context.hh"
#include "BKE_curve.hh"
#include "BKE_paint.hh"
#include "BKE_paint_types.hh"
#include "BKE_idprop.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_library.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_report.hh"
#include "BLI_array.hh"
#include "BLI_listbase.hh"
#include "BLI_string.hh"
#include "BLI_string_utf8.hh"
#include "BLI_set.hh"
#include "BLI_math_color_c.hh"
#include "BLI_math_vector.hh"
#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_build.hh"
#include "DNA_brush_types.h"
#include "DNA_image_types.h"
#include "DNA_scene_types.h"
#include "DNA_screen_types.h"
#include "DNA_space_types.h"
#include "DNA_material_types.h"
#include "DNA_object_types.h"
#include "ED_image.hh"
#include "ED_screen.hh"
#include "UI_view2d.hh"
#include "IMB_imbuf.hh"
#include "IMB_imbuf_types.hh"
#include "IMB_partial_update.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "RNA_prototypes.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"
#include "paint_native_region.hh"
#include "paint_native_tip.hh"

namespace blender {
namespace {

constexpr char history_key[] = "_gu_native_dabs";
constexpr int max_records = 2048;
constexpr int max_dabs = 32768;
/** A zero scale identifies frozen projected texels (x, y, tile, coverage).
 * Unlike UV dabs these can change strength, but cannot change radius. */
constexpr int max_projected_pixels = 1048576;

enum Action { Draw, Toggle, Edit, Arm, Verify, Repath, Delete };
constexpr char arm_key[] = "_gu_record_canvas";

static bool armed(const Material &material)
{
  const auto &stack = material.native_paint;
  return stack.version && stack.active_uid[0] && material.id.properties &&
         IDP_group_lookup_string(*material.id.properties, arm_key) == StringRef(stack.active_uid);
}

/** Saved arrays contain a header and repeated UV, radius in pixels, pressure quadruplets.
 * Store the resolved color and stamp parameters, never pointers into a mutable brush. */
enum Field { Red, Green, Blue, Strength, Erase, Enabled, Scale, HeaderSize };

/* Version two adds a frozen color per texel after x, y, tile and coverage.
 * Older readers reject the history instead of interpreting colors as dabs. */
constexpr float clone_scale = -1;
constexpr int clone_stride = 7;
/* Version three adds horizontal runs (start, row, tile, length) for solid fills. */
constexpr float run_scale = -2;

static bool valid_stroke(const Span<float> record, const int version)
{
  const int64_t length = record.size() - HeaderSize;
  const bool clone = version >= 2 && record[Scale] == clone_scale;
  const bool runs = version >= 3 && record[Scale] == run_scale;
  const int stride = clone ? clone_stride : 4;
  if (length <= 0 || length % stride || length > max_projected_pixels * stride ||
      !std::all_of(record.begin(), record.end(), [](const float x) { return std::isfinite(x); }))
  {
    return false;
  }
  for (int i = 0; i < Scale; i++) {
    if (record[i] < 0 || record[i] > 1) {
      return false;
    }
  }
  if (record[Scale] == 0 || clone || runs) {
    for (int i = HeaderSize; i < record.size(); i += stride) {
      if (clone && (record[Erase] || math::reduce_min(float3(record.data() + i + 4)) < 0 ||
                    math::reduce_max(float3(record.data() + i + 4)) > 1))
      {
        return false;
      }
      if (record[i] < 0 || record[i] >= 8192 || std::floor(record[i]) != record[i] ||
          record[i + 1] < 0 || record[i + 1] >= 8192 || std::floor(record[i + 1]) != record[i + 1] ||
          record[i + 2] < 1001 || record[i + 2] > IMA_UDIM_MAX ||
          std::floor(record[i + 2]) != record[i + 2] ||
          (runs ? (record[i + 3] < 1 || record[i + 3] != std::floor(record[i + 3]) ||
                   record[i] + record[i + 3] > 8192) :
                  (record[i + 3] < 0 || record[i + 3] > 1)))
      {
        return false;
      }
    }
    return true;
  }
  if (length > max_dabs * 4 || record[Scale] < 0.001f || record[Scale] > 16) {
    return false;
  }
  for (int i = HeaderSize; i < record.size(); i += 4) {
    if (std::abs(record[i]) > 128 || std::abs(record[i + 1]) > 128 || record[i + 2] <= 0 ||
        record[i + 2] > 8192 || record[i + 3] < 0 || record[i + 3] > 1)
    {
      return false;
    }
  }
  return true;
}

static const char *read_records(const IDProperty &history, Vector<Span<float>> &records)
{
  const int version = history.type == IDP_GROUP ?
                          IDP_group_lookup_int(history, "version").value_or(0) :
                          0;
  if (!ELEM(version, 1, 2, 3)) {
    return "Unknown recorded stroke format";
  }
  const int count = IDP_group_lookup_int(history, "count").value_or(-1);
  if (count < 0 || count > max_records) {
    return "Invalid stroke count";
  }
  int64_t total = 0;
  for (int i = 0; i < count; i++) {
    const IDProperty *item = IDP_GetPropertyFromGroup(&history, std::to_string(i));
    if (!item || item->type != IDP_ARRAY || item->subtype != IDP_FLOAT || item->len < HeaderSize) {
      return "Missing stroke data";
    }
    total += item->len;
    if (total > (64LL << 20)) {
      return "Stroke records exceed the 256 MiB budget";
    }
    const Span<float> record(IDP_array_float_get(item), item->len);
    if (!valid_stroke(record, version)) {
      return "Invalid stroke data";
    }
    records.append(record);
  }
  return nullptr;
}

static const char *change_record(wmOperator &op,
                                 IDProperty &history,
                                 const Span<float4> projected,
                                 const Span<float3> colors,
                                 const bool clear = false,
                                 const Span<double> recipe = {})
{
  const int count = *IDP_group_lookup_int(history, "count");
  const Action action = Action(RNA_enum_get(op.ptr, "action"));
  const int index = RNA_int_get(op.ptr, "index");
  if (!recipe.is_empty()) {
    const bool replacing = action == Repath;
    const int slot = replacing ? index : count;
    const std::string key = "path_" + std::to_string(slot);
    if (replacing) {
      const IDProperty *prior = IDP_GetPropertyFromGroup(&history, key);
      if (slot < 0 || slot >= count || !prior || prior->type != IDP_ARRAY ||
          prior->subtype != IDP_DOUBLE || prior->len < 28 || IDP_array_double_get(prior)[0] != 1)
      {
        return "Select a recorded surface path";
      }
    }
    IDPropertyTemplate value{};
    value.array.type = IDP_DOUBLE;
    value.array.len = recipe.size();
    IDProperty *path = IDP_New(IDP_ARRAY, &value, key);
    memcpy(IDP_array_double_get(path), recipe.data(), recipe.size_in_bytes());
    IDP_ReplaceInGroup(&history, path);
    if (replacing) {
      IDProperty *old = IDP_GetPropertyFromGroup(&history, std::to_string(slot));
      const bool sampled = !colors.is_empty();
      if (IDP_array_float_get(old)[Scale] != (sampled ? clone_scale : 0) || projected.is_empty() ||
          (sampled && colors.size() != projected.size())) {
        return "Cannot edit this surface stroke";
      }
      value.array.type = IDP_FLOAT;
      value.array.len = HeaderSize + (sampled ? clone_stride : 4) * projected.size();
      IDProperty *updated = IDP_New(IDP_ARRAY, &value, std::to_string(slot));
      float *record = IDP_array_float_get(updated);
      std::copy_n(IDP_array_float_get(old), HeaderSize, record);
      if (sampled) {
        for (const int64_t i : colors.index_range()) {
          float *dst = record + HeaderSize + clone_stride * i;
          std::copy_n(&projected[i].x, 4, dst);
          std::copy_n(&colors[i].x, 3, dst + 4);
        }
      }
      else {
        memcpy(record + HeaderSize, projected.data(), projected.size_in_bytes());
      }
      IDP_ReplaceInGroup(&history, updated);
      return nullptr;
    }
  }
  if (action == Draw) {
    const int length = projected.is_empty() ? RNA_collection_length(op.ptr, "stroke") :
                                              int(projected.size());
    if (length < 1 || length > (projected.is_empty() ? max_dabs : max_projected_pixels) ||
        count >= max_records)
    {
      return "Use 1 to 32768 dabs per stroke and up to 2048 strokes";
    }
    IDPropertyTemplate value{};
    value.array.type = IDP_FLOAT;
    value.array.len = HeaderSize + (colors.is_empty() ? 4 : clone_stride) * length;
    IDProperty *item = IDP_New(IDP_ARRAY, &value, std::to_string(count));
    if (!IDP_AddToGroup(&history, item)) {
      IDP_FreeProperty(item);
      return "Ambiguous stroke history";
    }
    float *record = IDP_array_float_get(item);
    RNA_float_get_array(op.ptr, "color", record);
    record[Strength] = clear ? 1 : RNA_float_get(op.ptr, "strength");
    record[Erase] = clear || RNA_boolean_get(op.ptr, "erase");
    record[Enabled] = 1;
    record[Scale] = RNA_float_get(op.ptr, "scale");
    if (!colors.is_empty()) {
      BLI_assert(colors.size() == projected.size());
      if (*IDP_group_lookup_int(history, "version") < 2) {
        IDP_int_set(IDP_GetPropertyFromGroup(&history, "version"), 2);
      }
      record[Scale] = clone_scale;
      const float3 tint = (!recipe.is_empty() || RNA_boolean_get(op.ptr, "clone")) ? float3(1) : float3(record);
      for (const int64_t i : colors.index_range()) {
        float *dst = record + HeaderSize + clone_stride * i;
        std::copy_n(&projected[i].x, 4, dst);
        const float3 rgb = colors[i] * tint;
        std::copy_n(&rgb.x, 3, dst + 4);
      }
    }
    else if (!projected.is_empty()) {
      const bool runs = RNA_int_get(op.ptr, "region_face") >= 0 && !RNA_enum_get(op.ptr, "path_tool");
      if (runs) {
        IDP_int_set(IDP_GetPropertyFromGroup(&history, "version"), 3);
      }
      record[Scale] = runs ? run_scale : 0;
      memcpy(record + HeaderSize, projected.data(), projected.size_in_bytes());
    }
    else {
      int i = HeaderSize;
      RNA_BEGIN (op.ptr, sample, "stroke") {
        RNA_float_get_array(&sample, "mouse", record + i);
        record[i + 2] = RNA_float_get(&sample, "size");
        record[i + 3] = RNA_float_get(&sample, "pressure");
        i += 4;
      }
      RNA_END;
    }
    IDP_int_set(IDP_GetPropertyFromGroup(&history, "count"), count + 1);
    return nullptr;
  }
  if (index < 0 || index >= count) {
    return "Select a recorded stroke";
  }
  if (action == Delete) {
    /* Later strokes and their handles move down by one. */
    for (const std::string prefix : {"", "path_"}) {
      if (IDProperty *old = IDP_GetPropertyFromGroup(&history, prefix + std::to_string(index))) {
        IDP_FreeFromGroup(&history, old);
      }
      for (int i = index + 1; i < count; i++) {
        if (IDProperty *later = IDP_GetPropertyFromGroup(&history, prefix + std::to_string(i))) {
          IDP_RemoveFromGroup(&history, later);
          STRNCPY(later->name, (prefix + std::to_string(i - 1)).c_str());
          IDP_AddToGroup(&history, later);
        }
      }
    }
    IDP_int_set(IDP_GetPropertyFromGroup(&history, "count"), count - 1);
    return nullptr;
  }
  IDProperty *item = IDP_GetPropertyFromGroup(&history, std::to_string(index));
  float *record = IDP_array_float_get(item);
  if (action == Toggle) {
    record[Enabled] = !record[Enabled];
  }
  else {
    record[Strength] = RNA_float_get(op.ptr, "strength");
    if (record[Scale] > 0) {
      record[Scale] = RNA_float_get(op.ptr, "scale");
    }
    else if (RNA_float_get(op.ptr, "scale") != 1) {
      return "Stored texel coverage has a fixed radius";
    }
  }
  return nullptr;
}

/** How a recorded color is written. Values are stored as the red component between 0 and 1. */
enum class Ink { Color, Mask, Height };

static float3 ink_color(const Ink ink, const float3 color)
{
  switch (ink) {
    case Ink::Mask:
      return float3(1);
    case Ink::Height:
      return color * 2.0f - 1.0f;
    case Ink::Color:
      break;
  }
  return color;
}

template<typename T>
static void replay(MutableSpan<T> pixels,
                   const Span<Span<float>> strokes,
                   const int size,
                   const int tile,
                   const Ink ink_type)
{
  Array<float> ink(int64_t(size) * size);
  const float2 origin((tile - 1001) % 10, (tile - 1001) / 10);
  constexpr bool floating = std::is_same_v<T, float>;
  for (const Span<float> record : strokes) {
    if (!record[Enabled] || !record[Strength]) {
      continue;
    }
    const auto blend = [&](const int64_t i, const float3 color, const float amount) {
      T *p = pixels.data() + i * 4;
      float4 value = float4(p[0], p[1], p[2], p[3]) / (floating ? 1 : 255);
      const float remaining = 1.0f - amount;
      if (record[Erase]) {
        value.w *= remaining;
        if constexpr (floating) {
          value = float4(value.xyz() * remaining, value.w);
        }
      }
      else {
        const float contribution = remaining * value.w;
        const float alpha = amount + contribution;
        const float3 rgb = value.xyz() * (floating ? remaining : contribution) + color * amount;
        value = float4(floating ? rgb : rgb / alpha, alpha);
      }
      for (int c = 0; c < 4; c++) {
        if constexpr (floating) {
          p[c] = value[c];
        }
        else {
          p[c] = T(std::nearbyint(std::clamp(value[c], 0.0f, 1.0f) * 255));
        }
      }
    };
    if (record[Scale] == run_scale) {
      const float3 color = ink_color(ink_type, float3(record.data()));
      for (int i = HeaderSize; i < record.size(); i += 4) {
        if (int(record[i + 2]) != tile) {
          continue;
        }
        const int offset = int(record[i + 1]) * size + int(record[i]);
        for (int j = 0; j < int(record[i + 3]); j++) {
          blend(offset + j, color, record[Strength]);
        }
      }
      continue;
    }
    if (record[Scale] == clone_scale) {
      for (int i = HeaderSize; i < record.size(); i += clone_stride) {
        const float amount = record[i + 3] * record[Strength];
        if (amount > 0 && int(record[i + 2]) == tile && record[i] < size && record[i + 1] < size) {
          blend(int(record[i + 1]) * size + int(record[i]), float3(record.data() + i + 4), amount);
        }
      }
      continue;
    }
    ink.fill(0);
    for (int i = HeaderSize; i < record.size(); i += 4) {
      if (record[Scale] == 0) {
        if (int(record[i + 2]) == tile && record[i] < size && record[i + 1] < size) {
          ink[int(record[i + 1]) * size + int(record[i])] = record[i + 3] * record[Strength];
        }
        continue;
      }
      const float2 center = (float2(record.data() + i) - origin) * size - 0.5f;
      const float radius = record[i + 2] * record[Scale];
      const float strength = record[i + 3] * record[Strength];
      const int2 first = math::max(int2(0), int2(math::ceil(center - radius)));
      const int2 last = math::min(int2(size - 1), int2(math::floor(center + radius)));
      for (int y = first.y; y <= last.y; y++) {
        for (int x = first.x; x <= last.x; x++) {
          const float d = math::distance(float2(x, y), center) / radius;
          const float weight = std::clamp((1 - d) * std::clamp(radius, 1.0f, 12.0f), 0.0f, 1.0f);
          float &a = ink[y * size + x];
          a += (1 - a) * strength * weight;
        }
      }
    }
    const float3 color = ink_color(ink_type, float3(record.data()));
    for (const int64_t i : ink.index_range()) {
      if (!ink[i]) {
        continue;
      }
      blend(i, color, ink[i]);
    }
  }
}

template<typename T>
static bool rebuild(const T *base,
                    const T *current,
                    T *result,
                    const int size,
                    const int tile,
                    const Ink ink_type,
                    const Span<Span<float>> before,
                    const Span<Span<float>> after)
{
  if (!base || !current) {
    return false;
  }
  /* A read-only migration check compares in scratch space, even for locked targets. */
  const int64_t n = int64_t(size) * size * 4;
  Array<T, 0> scratch(result ? 0 : n);
  MutableSpan<T> data(result ? result : scratch.data(), n);
  data.copy_from(Span<T>(base, n));
  replay(data, before, size, tile, ink_type);
  if (memcmp(data.data(), current, n * sizeof(T))) {
    return false;
  }
  if (!result) {
    return true;
  }
  data.copy_from(Span<T>(base, n));
  replay(data, after, size, tile, ink_type);
  return true;
}

static const char changed_canvas[] =
    "Canvas changed outside the recorded history. Preserve it as a new layer";

static const char *rebuild_tiles(Image &original,
                                  Image &current,
                                  Image *candidate,
                                  const int size,
                                  const Ink ink_type,
                                  const Span<Span<float>> before,
                                  const Span<Span<float>> after)
{
  for (const Span<Span<float>> history : {before, after}) {
    for (const Span<float> record : history) {
      if (record[Scale] != run_scale) {
        continue;
      }
      int tile = -1, end = 0;
      for (int i = HeaderSize; i < record.size(); i += 4) {
        const int number = int(record[i + 2]);
        const int offset = int(record[i + 1]) * size + int(record[i]);
        if (number != tile) {
          const ImageTile *source = BKE_image_get_tile(&original, number);
          if (!source || source->tile_number != number || number < tile) {
            return "Invalid region tile order";
          }
          tile = number;
          end = 0;
        }
        if (offset < end || record[i] + record[i + 3] > size || record[i + 1] >= size) {
          return "Invalid region row interval";
        }
        end = offset + int(record[i + 3]);
      }
    }
  }
  if (BLI_listbase_count(&original.tiles) != BLI_listbase_count(&current.tiles)) {
    return "The recorded tile layout has changed";
  }
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  ImageUser user{};
  BKE_imageuser_default(&user);
  for (const ImageTile &tile : current.tiles) {
    user.tile = tile.tile_number;
    const ImageTile *source = BKE_image_get_tile(&original, user.tile);
    if (!source || source->tile_number != user.tile) {
      return "Missing recorded tile";
    }
    const ImBuf *base = BKE_image_pool_acquire_ibuf(&original, &user, pool.get());
    const ImBuf *active = BKE_image_pool_acquire_ibuf(&current, &user, pool.get());
    ImBuf *out = candidate ? BKE_image_pool_acquire_ibuf(candidate, &user, pool.get()) : nullptr;
    const auto valid = [size](const ImBuf *buf) {
      return buf && buf->x == size && buf->y == size && buf->channels == 4;
    };
    if (!valid(base) || !valid(active) || (candidate && !valid(out)) ||
        bool(active->float_data()) != bool(base->float_data()) ||
        (out && bool(out->float_data()) != bool(active->float_data())))
    {
      return "Cannot read recorded paint tiles";
    }
    const bool match = active->float_data() ?
                           rebuild(base->float_data(), active->float_data(),
                                   out ? out->float_data_for_write() : nullptr,
                                   size, user.tile, ink_type, before, after) :
                           rebuild(base->byte_data(), active->byte_data(),
                                   out ? out->byte_data_for_write() : nullptr,
                                   size, user.tile, ink_type, before, after);
    if (!match) {
      return changed_canvas;
    }
    if (out) {
      IMB_partial_update_mark_full(out);
      IMB_mark_dirty(out);
    }
  }
  return !candidate || BKE_image_memorypack(candidate) ? nullptr :
                                                        "Could not pack the recorded result";
}

static Ink ink_of(const MaterialPaintData &stack, const PaintStackItem &item)
{
  using namespace bke::material_paint;
  const PaintStackItem *parent = find(stack, item.parent_uid);
  if (item.kind == PAINT_STACK_MASK ||
      (parent && parent->kind == PAINT_STACK_EFFECT && STREQ(parent->role, "MASK.PAINT")))
  {
    return Ink::Mask;
  }
  return parent && parent->kind == PAINT_STACK_CHANNEL && STREQ(parent->role, "height") ?
             Ink::Height :
             Ink::Color;
}

}  // namespace

bool native_resize_records(const MaterialPaintData &stack,
                           const PaintStackItem &item,
                           Image &base,
                           Image &new_base,
                           Image &result,
                           const int size,
                           const int new_size)
{
  IDProperty *history = IDP_GetPropertyFromGroup_null(result.id.properties, history_key);
  Vector<Span<float>> records;
  if (!history || history->type != IDP_GROUP || read_records(*history, records)) {
    return false;
  }
  const Ink ink_type = ink_of(stack, item);
  /* Paint that was added by hand is not in the records. */
  if (std::any_of(records.begin(), records.end(), [](const auto &r) { return r[Scale] <= 0; }) ||
      rebuild_tiles(base, *item.image, nullptr, size, ink_type, records, {}))
  {
    return false;
  }
  Array<Vector<float>> scaled(records.size());
  Vector<Span<float>> after;
  const int version = IDP_group_lookup_int(*history, "version").value_or(1);
  for (const int i : records.index_range()) {
    scaled[i].extend(records[i]);
    for (int j = HeaderSize; j < scaled[i].size(); j += 4) {
      scaled[i][j + 2] *= float(new_size) / size;
    }
    if (!valid_stroke(scaled[i], version)) {
      return false;
    }
    after.append(scaled[i]);
  }
  if (rebuild_tiles(new_base, new_base, &result, new_size, ink_type, {}, after)) {
    return false;
  }
  for (const int i : scaled.index_range()) {
    std::copy(scaled[i].begin(),
              scaled[i].end(),
              IDP_array_float_get(IDP_GetPropertyFromGroup(history, std::to_string(i))));
  }
  IDP_AssignID(IDP_GetPropertyFromGroup(history, "base"), &new_base.id, 0);
  return true;
}

namespace {

struct PendingRecord {
  Material *material;
  PaintStackItem *item;
  Image *source;
  Image *candidate;
  Image *new_base;
  bool restarted;
  /** The original of a history that lost its last record. */
  Image *unused_base = nullptr;
};

static const char *stage_record(bContext *C,
                                wmOperator &op,
                                Material &material,
                                const Span<float4> projection,
                                int64_t &remaining_pixels,
                                Vector<PendingRecord> &pending,
                                Span<float3> colors = {},
                                const Span<float4> clear = {},
                                const Span<double> recipe = {})
{
  using namespace bke::material_paint;
  MaterialPaintData &stack = material.native_paint;
  if (const char *error = validate(stack)) {
    return error;
  }
  const bool verify = RNA_enum_get(op.ptr, "action") == Verify;
  const std::string uid = verify ? RNA_string_get(op.ptr, "uid") : stack.active_uid;
  PaintStackItem *item = find(stack, uid.c_str());
  Image *image = verify && item ? item->image : active_image(stack);
  if (!item || !image || !ID_IS_EDITABLE(image) || ID_IS_OVERRIDE_LIBRARY(image)) {
    return "Select an unlocked paint canvas";
  }
  const PaintStackItem *parent = find(stack, item->parent_uid);
  const bool mask = item->kind == PAINT_STACK_MASK ||
                    (parent && parent->kind == PAINT_STACK_EFFECT && STREQ(parent->role, "MASK.PAINT"));
  const bool channel = !mask && parent && parent->kind == PAINT_STACK_CHANNEL;
  const bool value = channel && !color_channel(parent->role) && !vector_channel(parent->role);
  const Ink ink_type = mask ? Ink::Mask : value && STREQ(parent->role, "height") ? Ink::Height : Ink::Color;
  const int kind = RNA_enum_get(op.ptr, "action");
  const bool region = ELEM(kind, Draw, Repath) && RNA_int_get(op.ptr, "region_face") >= 0;
  if (region && (mask || value)) {
    /* The coverage of a decal carries the chosen value. */
    colors = {};
  }
  if (mask && !colors.is_empty()) {
    return "Select a color canvas for sampled colors";
  }
  if (!mask && (!channel || vector_channel(parent->role) ||
                (value && !region && ELEM(kind, Draw, Arm))))
  {
    return "Select a color or mask canvas for recorded dabs";
  }
  if (IDP_GetPropertyFromGroup_null(image->id.properties, "_gu_history")) {
    return "Keep legacy stroke history separate";
  }
  if (RNA_enum_get(op.ptr, "action") == Arm) {
    const char *target = armed(material) ? "" : item->uid;
    IDP_ReplaceInGroup(IDP_EnsureProperties(&material.id), IDP_NewString(target, arm_key));
    WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, &material);
    return nullptr;
  }
  const IDProperty *prior = IDP_GetPropertyFromGroup_null(image->id.properties, history_key);
  Vector<Span<float>> before;
  Image *base = nullptr;
  if (prior) {
    if (const char *error = read_records(*prior, before)) {
      return error;
    }
    const IDProperty *source = IDP_GetPropertyFromGroup(prior, "base");
    ID *id = source && source->type == IDP_ID ? IDP_ID_get(source) : nullptr;
    if (!id || GS(id->name) != ID_IM || id == &image->id) {
      return "Missing recorded original";
    }
    base = id_cast<Image *>(id);
  }
  /* Keep the simultaneous original, result, scratch image and coverage field
   * bounded even when input tiles are float. Check before decoding their data. */
  const int64_t count = int64_t(stack.resolution) * stack.resolution *
                        BLI_listbase_count(&image->tiles);
  if (!count || count > remaining_pixels) {
    return "Recorded paint exceeds the 1 GiB pixel budget";
  }
  remaining_pixels -= count;
  if (verify) {
    return base ? rebuild_tiles(*base, *image, nullptr, stack.resolution, ink_type, before, {}) :
                  "Missing recorded history";
  }
  Main &main = *CTX_data_main(C);
  /* Filling a canvas that was also painted by hand starts a new history from its current pixels. */
  const bool restart = prior && region && kind == Draw &&
                       rebuild_tiles(*base, *image, nullptr, stack.resolution, ink_type, before, {}) ==
                           changed_canvas;
  if (restart) {
    prior = nullptr;
    before.clear();
  }
  Image *candidate = native_copy_canvas(main, *image);
  if (!candidate) {
    return "Check all packed source tiles before recording";
  }
  IDProperty *props = IDP_EnsureProperties(&candidate->id);
  IDProperty *history = IDP_GetPropertyFromGroup(props, history_key);
  if (!prior) {
    base = native_copy_canvas(main, *image);
    if (!base) {
      BKE_id_free(&main, candidate);
      return "Cannot preserve the original paint canvas";
    }
    if (restart) {
      IDP_FreeFromGroup(props, history);
      IDProperty *copied = IDP_EnsureProperties(&base->id);
      IDP_FreeFromGroup(copied, IDP_GetPropertyFromGroup(copied, history_key));
    }
    IDPropertyTemplate value{};
    history = IDP_New(IDP_GROUP, &value, history_key);
    IDP_AddToGroup(props, history);
    IDP_AddToGroup(history, IDP_NewInt(1, "version"));
    IDP_AddToGroup(history, IDP_NewInt(0, "count"));
    value.id = &base->id;
    IDP_AddToGroup(history, IDP_New(IDP_ID, &value, "base"));
    id_us_min(&base->id);
  }
  const auto stage = [&]() -> const char * {
    if (!clear.is_empty()) {
      if (const char *error = change_record(op, *history, clear, {}, true)) {
        return error;
      }
    }
    if (clear.is_empty() || !projection.is_empty()) {
      if (const char *error = change_record(op, *history, projection, colors, false, recipe)) {
        return error;
      }
    }
    Vector<Span<float>> after;
    if (const char *error = read_records(*history, after)) {
      return error;
    }
    if (const char *error = rebuild_tiles(
            *base, *image, candidate, stack.resolution, ink_type, before, after))
    {
      return error;
    }
    if (after.is_empty()) {
      /* Without records this is an ordinary canvas again, which can be painted by hand. */
      IDP_FreeFromGroup(props, history);
    }
    return nullptr;
  };
  if (const char *error = stage()) {
    BKE_id_free(&main, candidate);
    if (!prior) {
      BKE_id_free(&main, base);
    }
    return error;
  }

  const bool emptied = !IDP_GetPropertyFromGroup(props, history_key);
  pending.append({&material, item, image, candidate, prior ? nullptr : base, restart, emptied ? base : nullptr});
  return nullptr;
}

/* Capture all source colors before staging the destination. Overlap, later
 * changes to the source and removal of the clone image cannot affect replay. */
static const char *clone_uv(const ImagePaintSettings &settings,
                            Image &canvas,
                            const int size,
                            Vector<float4> &texels,
                            Vector<float3> &colors)
{
  Image *source = settings.clone;
  if (!source || !ELEM(source->source, IMA_SRC_FILE, IMA_SRC_GENERATED) ||
      canvas.source == IMA_SRC_TILED)
  {
    return "Select a single-tile clone image and canvas";
  }
  const float2 offset(settings.clone_offset);
  if (!std::isfinite(offset.x) || !std::isfinite(offset.y) || math::reduce_max(math::abs(offset)) > 1)
  {
    return "Choose a clone offset within one tile";
  }
  const int2 shift = int2(math::round(offset * size));
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  ImageUser user{};
  BKE_imageuser_default(&user);
  const ImBuf *from = BKE_image_pool_acquire_ibuf(source, &user, pool.get());
  const ImBuf *to = BKE_image_pool_acquire_ibuf(&canvas, &user, pool.get());
  if (!from || !to || from->x != size || from->y != size || from->channels != 4 ||
      !from->byte_data() || from->float_data() || to->float_data() ||
      from->colorspace_is_data() || to->colorspace_is_data() ||
      from->byte_buffer.colorspace != to->byte_buffer.colorspace)
  {
    return "Use matching byte color images at the canvas resolution for cloning";
  }
  for (const float4 texel : texels) {
    const int2 xy = int2(texel.x, texel.y) - shift;
    if (xy.x < 0 || xy.y < 0 || xy.x >= size || xy.y >= size) {
      continue;
    }
    const uchar *pixel = from->byte_data() + 4 * (xy.y * size + xy.x);
    if (!pixel[3]) {
      continue;
    }
    texels[colors.size()] = float4(texel.x, texel.y, texel.z, texel.w * (pixel[3] / 255.0f));
    colors.append(float3(pixel) / 255.0f);
  }
  texels.resize(colors.size());
  return colors.is_empty() ? "No clone source pixels under this stroke" : nullptr;
}

static const char *stamp_uv(bContext *C,
                            Material &material,
                            const Span<float4> dabs,
                            const bool clone,
                            Vector<float4> &texels,
                            Vector<float3> &colors)
{
  const auto &stack = material.native_paint;
  if (const char *error = bke::material_paint::validate(stack)) {
    return error;
  }
  Image *image = bke::material_paint::active_image(stack);
  const Brush *brush = BKE_paint_brush(&CTX_data_scene(C)->toolsettings->imapaint.paint);
  if (!image || !brush || (clone && brush->mtex.tex) ||
      (!clone && brush->image_brush_type != IMAGE_PAINT_BRUSH_TYPE_DRAW))
  {
    return "Select a paint canvas and a Draw brush without a color texture";
  }
  const RecordedPaintTip tip(*brush);
  const RecordedPaintTip pigment(*brush, true);
  if (brush->mtex.tex && (!pigment.valid() || !STREQ(image->colorspace_settings.name, "sRGB"))) {
    return "Use an sRGB byte canvas and a still color image with fixed View Plane mapping";
  }
  if (!tip.valid() && ((!clone && !pigment.valid()) || brush->mask_mtex.tex)) {
    return "Use a still image mask with View Plane mapping and fixed rotation and pressure";
  }
  const int size = stack.resolution;
  for (const ImageTile &tile : image->tiles) {
    const int number = image->source == IMA_SRC_TILED ? tile.tile_number : 1001;
    if (pigment.valid()) {
      ImageUser user{};
      BKE_imageuser_default(&user);
      user.tile = number;
      ImBuf *buf = BKE_image_acquire_ibuf(image, &user, nullptr);
      const bool valid = buf && buf->byte_data() && !buf->float_data();
      BKE_image_release_ibuf(image, buf, nullptr);
      if (!valid) {
        return "Use a byte color canvas for a color texture";
      }
    }
    const float2 origin((number - 1001) % 10, (number - 1001) / 10);
    Map<int, RecordedInk> coverage;
    for (const float4 &dab : dabs) {
      const float2 center = (float2(dab.x, dab.y) - origin) * size - 0.5f;
      const float radius = dab.z;
      const int2 first = math::max(int2(0), int2(math::ceil(center - radius)));
      const int2 last = math::min(int2(size - 1), int2(math::floor(center + radius)));
      for (int y = first.y; y <= last.y; y++) {
        for (int x = first.x; x <= last.x; x++) {
          const float2 delta = (float2(x, y) - center) / radius;
          const float d = math::length(delta);
          if (d >= 1) {
            continue;
          }
          const float intensity = tip.valid() ? tip.sample(delta) : 1.0f;
          if (!std::isfinite(intensity)) {
            return "Invalid brush mask intensity";
          }
          if (intensity <= 0 || !dab.w) {
            continue;
          }
          const float falloff = std::clamp((1 - d) * std::clamp(radius, 1.0f, 12.0f), 0.0f, 1.0f);
          float4 rgba(1);
          if (pigment.valid() && !pigment.color(delta, rgba)) {
            return "Invalid color texture";
          }
          if (rgba.w > 0) {
            coverage.lookup_or_add_default(y * size + x).add(
                rgba.xyz(), falloff * dab.w * std::min(intensity, 1.0f) * rgba.w);
          }
          if (coverage.size() + texels.size() > max_projected_pixels) {
            return "Split the textured stroke into smaller parts";
          }
        }
      }
    }
    for (const auto entry : coverage.items()) {
      texels.append(float4(entry.key % size, entry.key / size, number, entry.value.alpha));
      if (pigment.valid()) {
        colors.append(entry.value.rgb);
      }
    }
  }
  return texels.is_empty() ? "No brush mask coverage on the active canvas" : nullptr;
}

static const char *stage_gesture(bContext *C,
                                 wmOperator &op,
                                 Material &material,
                                 Object &object,
                                 Vector<PendingRecord> &pending)
{
  int64_t remaining_pixels = (1LL << 30) / 52;
  if (RNA_enum_get(op.ptr, "path_tool") && RNA_int_get(op.ptr, "region_face") < 0) {
    return "Choose the starting face of the surface path";
  }
  const int action = RNA_enum_get(op.ptr, "action");
  if (action == Repath && !RNA_enum_get(op.ptr, "path_tool")) {
    return "Choose a surface path tool";
  }
  if (ELEM(action, Draw, Repath) && RNA_int_get(op.ptr, "region_face") >= 0) {
    Vector<PaintRegion> regions;
    if (const char *error = native_region_resolve(C, op, object, max_projected_pixels, regions)) {
      return error;
    }
    for (const PaintRegion &region : regions) {
      if (const char *error = stage_record(
              C, op, *region.material, region.fill, remaining_pixels, pending, region.colors, region.clear, region.recipe))
      {
        return error;
      }
    }
    return nullptr;
  }
  const bool project = RNA_boolean_get(op.ptr, "project");
  const bool clone = RNA_boolean_get(op.ptr, "clone");
  if (RNA_enum_get(op.ptr, "action") != Draw ||
      (!project && !clone && !RNA_boolean_get(op.ptr, "mask_tip")))
  {
    return stage_record(C, op, material, {}, remaining_pixels, pending);
  }
  if (clone && RNA_boolean_get(op.ptr, "erase")) {
    return "Clone recording cannot erase";
  }
  if (RNA_collection_length(op.ptr, "stroke") > max_dabs) {
    return "Too many recorded dabs";
  }
  Vector<float4> dabs;
  RNA_BEGIN (op.ptr, sample, "stroke") {
    float2 point;
    RNA_float_get_array(&sample, "mouse", point);
    dabs.append(float4(point.x, point.y, RNA_float_get(&sample, "size"),
                       RNA_float_get(&sample, "pressure")));
  }
  RNA_END;
  for (const float4 &dab : dabs) {
    if (!std::isfinite(dab.x) || !std::isfinite(dab.y) || !std::isfinite(dab.z) ||
        !std::isfinite(dab.w) || dab.z <= 0 || dab.z > 8192 || dab.w < 0 || dab.w > 1 ||
        std::abs(dab.x) > (project ? 1e6f : 128.0f) ||
        std::abs(dab.y) > (project ? 1e6f : 128.0f))
    {
      return "Invalid recorded sample";
    }
  }
  if (!project) {
    Vector<float4> texels;
    Vector<float3> colors;
    if (const char *error = stamp_uv(C, material, dabs, clone, texels, colors)) {
      return error;
    }
    if (RNA_boolean_get(op.ptr, "erase")) {
      colors.clear();
    }
    if (clone) {
      auto &stack = material.native_paint;
      Image &canvas = *bke::material_paint::active_image(stack);
      if (const char *error = clone_uv(
              CTX_data_scene(C)->toolsettings->imapaint, canvas, stack.resolution, texels, colors))
      {
        return error;
      }
    }
    return stage_record(C, op, material, texels, remaining_pixels, pending, colors);
  }
  const Brush *brush = BKE_paint_brush(&CTX_data_scene(C)->toolsettings->imapaint.paint);
  if (!brush || clone != (brush->image_brush_type == IMAGE_PAINT_BRUSH_TYPE_CLONE)) {
    return "Select the matching Draw or Clone brush";
  }
  Map<Image *, Vector<float4>> coverage;
  Map<Image *, Vector<float3>> colors;
  if (const char *error = paint_proj_record(C, op.reports, object, dabs, coverage, colors)) {
    return error;
  }

  /* Multiple slots may refer to a single material. Different materials sharing
   * one canvas have no unambiguous owner for the new history. */
  Map<Image *, Material *> owners;
  for (int slot = 1; slot <= object.totcol; slot++) {
    Material *owner = BKE_object_material_get(&object, slot);
    if (!owner || !owner->native_paint.version) {
      continue;
    }
    Image *target = bke::material_paint::active_image(owner->native_paint);
    if (!target || !coverage.contains(target)) {
      continue;
    }
    if (owners.lookup_or_add(target, owner) != owner) {
      return "Use independent canvases for recorded materials";
    }
  }
  if (owners.size() != coverage.size()) {
    return "Select native canvases on every material touched by the stroke";
  }
  for (const auto entry : owners.items()) {
    Material &owner = *entry.value;
    if (!ID_IS_EDITABLE(&owner) || ID_IS_OVERRIDE_LIBRARY(&owner) ||
        (&owner != &material && !armed(owner)))
    {
      return "Enable recording on every material touched by the stroke";
    }
    Span<float3> sampled;
    if (!RNA_boolean_get(op.ptr, "erase") && colors.contains(entry.key)) {
      sampled = colors.lookup(entry.key);
    }
    if (const char *error = stage_record(
            C, op, owner, coverage.lookup(entry.key), remaining_pixels, pending, sampled))
    {
      return error;
    }
  }
  return nullptr;
}

/* Each placement creates a separate editable layer. Attach the packed planes only after
 * all maps are ready, so a failed allocation cannot partially stamp the material. */
static const char *material_mark(bContext *C, wmOperator &op, Material &material, Object &object)
{
  using namespace bke::material_paint;
  Main &main = *CTX_data_main(C);
  MaterialPaintData &stack = material.native_paint;
  if (RNA_enum_get(op.ptr, "action") != Draw || !stack.version || validate(stack)) {
    return "Choose a native material to add a stamp layer";
  }
  Set<int> numbers;
  for (const PaintStackItem &item : stack.items) {
    if (item.image && item.image->source == IMA_SRC_TILED) {
      for (const ImageTile &tile : item.image->tiles) {
        numbers.add(tile.tile_number);
      }
    }
  }
  if (int64_t(stack.resolution) * stack.resolution * std::max<int64_t>(1, numbers.size()) >
      (1LL << 30) / (5 * sizeof(float4))) {
    return "Material stamp exceeds the 1 GiB canvas budget";
  }
  Vector<PaintRegion> regions;
  if (const char *error = native_region_resolve(C, op, object, max_projected_pixels, regions)) {
    return error;
  }
  if (regions.size() != 1 || regions.first().material != &material || regions.first().samples.is_empty()) {
    return "Place a material stamp on this texture set";
  }
  const PaintRegion &region = regions.first();
  const bool clone = RNA_enum_get(op.ptr, "path_tool") == 7;
  const int size = stack.resolution;
  const char *roles[] = {"color", "roughness", "metallic", "height", "tangent_normal"};
  Image *images[5] = {};
  PaintStackItem *previous = stack.items.last();
  PaintStackItem *selected = nullptr;
  const auto create = [&]() -> const char * {
    const float clear[4] = {};
    for (int channel = 0; channel < 5; channel++) {
      Image *&image = images[channel];
      if (const char *error = create_canvas(main, stack, roles[channel], true, channel != 0, clear, image)) {
        return error;
      }
      image->alpha_mode = channel == 0 ? IMA_ALPHA_PREMUL : IMA_ALPHA_CHANNEL_PACKED;
      ImageUser user{};
      BKE_imageuser_default(&user);
      for (const ImageTile &tile : image->tiles) {
        user.tile = tile.tile_number;
        ImBuf *buf = BKE_image_acquire_ibuf(image, &user, nullptr);
        if (!buf || !buf->float_data() || buf->x != size || buf->y != size) {
          BKE_image_release_ibuf(image, buf, nullptr);
          return "Cannot allocate material stamp";
        }
        float4 *pixels = reinterpret_cast<float4 *>(buf->float_data_for_write());
        for (const int64_t i : region.samples.index_range()) {
          const float4 xy = region.fill[i];
          if (int(xy.z) != user.tile) {
            continue;
          }
          const MaterialSample &sample = region.samples[i];
          const float3 rgb = channel == 0 ? sample.color * sample.alpha :
                             channel == 1 ? float3(sample.roughness) :
                             channel == 2 ? float3(sample.metallic) :
                             channel == 3 ? float3(sample.height) : sample.normal;
          pixels[int(xy.y) * size + int(xy.x)] = float4(rgb, clone && channel ? sample.data_alpha[channel - 1] : sample.alpha);
        }
        BKE_image_release_ibuf(image, buf, nullptr);
      }
    }
    IDPropertyTemplate value{};
    value.array.type = IDP_DOUBLE;
    value.array.len = region.recipe.size();
    IDProperty *recipe = IDP_New(IDP_ARRAY, &value, clone ? "_gu_native_clone" : "_gu_native_stamp");
    memcpy(IDP_array_double_get(recipe), region.recipe.data(), region.recipe.as_span().size_in_bytes());
    IDP_AddToGroup(IDP_EnsureProperties(&images[0]->id), recipe);
    if (region.clone_source_uid) {
      IDP_AddToGroup(IDP_EnsureProperties(&images[0]->id),
                     IDP_NewString(region.clone_source_uid, "_gu_native_clone_source"));
    }
    PaintStackItem *layer = nullptr;
    if (const char *error = append(stack, PAINT_STACK_LAYER, clone ? "Aligned Clone" : "Material Stamp", nullptr, nullptr,
                                   nullptr, nullptr, nullptr, layer)) {
      return error;
    }
    layer->flags = PaintRGB;
    layer->opacity = RNA_float_get(op.ptr, "strength");
    for (int i = 0; i < 5; i++) {
      PaintStackItem *channel = nullptr, *target = nullptr;
      if (const char *error = append(stack, PAINT_STACK_CHANNEL, "", layer->uid, nullptr, roles[i],
                                     nullptr, nullptr, channel)) {
        return error;
      }
      if (const char *error = append(stack, PAINT_STACK_TARGET, roles[i], channel->uid, nullptr,
                                     nullptr, images[i], nullptr, target)) {
        return error;
      }
      if (!i) {
        selected = target;
      }
    }
    return nullptr;
  };
  if (const char *error = create()) {
    while (stack.items.last() != previous) {
      remove(stack, *stack.items.last());
    }
    for (Image *image : images) {
      if (image) {
        BKE_id_free(&main, image);
      }
    }
    return error;
  }
  for (Image *image : images) {
    id_us_min(&image->id);
  }
  STRNCPY_UTF8(stack.active_uid, selected->uid);
  BKE_texpaint_slot_refresh_cache(CTX_data_scene(C), &material, &object);
  ED_space_image_sync(&main, selected->image, true);
  if (const char *warning = refresh_live(material)) {
    BKE_report(op.reports, RPT_WARNING, warning);
  }
  DEG_relations_tag_update(&main);
  DEG_id_tag_update(&material.id, ID_RECALC_SHADING);
  WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, &material);
  return nullptr;
}

static const char *record(bContext *C, wmOperator &op, Material &material, Object &object)
{
  if (ELEM(RNA_enum_get(op.ptr, "path_tool"), 6, 7)) {
    return material_mark(C, op, material, object);
  }
  Main &main = *CTX_data_main(C);
  Vector<PendingRecord> pending;
  if (const char *error = stage_gesture(C, op, material, object, pending)) {
    for (const PendingRecord &change : pending) {
      BKE_id_free(&main, change.candidate);
      if (change.new_base) {
        BKE_id_free(&main, change.new_base);
      }
    }
    return error;
  }
  if (pending.is_empty()) {
    return nullptr; /* Toggling recording does not edit an image. */
  }

  /* One memfile undo step restores all canvas pointers and enabled flags. */
  for (const PendingRecord &change : pending) {
    change.item->image = change.candidate;
    id_us_min(&change.source->id);
    BKE_texpaint_slot_refresh_cache(CTX_data_scene(C), change.material, &object);
    if (change.material == &material) {
      ED_space_image_sync(&main, change.candidate, true);
    }
  }
  for (const PendingRecord &change : pending) {
    if (const char *warning = bke::material_paint::refresh_live(*change.material)) {
      BKE_report(op.reports, RPT_WARNING, warning);
    }
    /* Preserve initial artist canvases and other users of a previous version. */
    if ((!change.new_base || change.restarted) && !change.source->id.us) {
      BKE_id_delete(&main, change.source);
    }
    if (change.unused_base && !change.unused_base->id.us) {
      BKE_id_delete(&main, change.unused_base);
    }
    DEG_id_tag_update(&change.material->id, ID_RECALC_SHADING);
    WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, change.material);
  }
  DEG_relations_tag_update(&main);
  return nullptr;
}

static wmOperatorStatus record_exec(bContext *C, wmOperator *op)
{
  /* Verify a detached migration copy before it is assigned to any object. */
  if (RNA_enum_get(op->ptr, "action") == Verify) {
    const std::string name = RNA_string_get(op->ptr, "material");
    ID *id = BKE_libblock_find_name(CTX_data_main(C), ID_MA, name.c_str(), nullptr);
    if (!id) {
      BKE_report(op->reports, RPT_ERROR, "Missing local material to verify");
      return OPERATOR_CANCELLED;
    }
    Vector<PendingRecord> pending;
    int64_t budget = (1LL << 30) / 52;
    if (const char *error = stage_record(C, *op, *id_cast<Material *>(id), {}, budget, pending)) {
      BKE_report(op->reports, RPT_ERROR, error);
      return OPERATOR_CANCELLED;
    }
    return OPERATOR_FINISHED;
  }
  Object *object = CTX_data_active_object(C);
  Material *material = object ? BKE_object_material_get(object, object->actcol) : nullptr;
  if (!material || !ID_IS_EDITABLE(material) || ID_IS_OVERRIDE_LIBRARY(material)) {
    BKE_report(op->reports, RPT_ERROR, "Select a local paint material");
    return OPERATOR_CANCELLED;
  }
  if (bke::material_paint::set_locked(material->native_paint)) {
    BKE_report(op->reports, RPT_ERROR, bke::material_paint::set_locked_message);
    return OPERATOR_CANCELLED;
  }
  if (const char *error = record(C, *op, *material, *object)) {
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  return OPERATOR_FINISHED;
}

/* Operators can outlive a brush or its images. Compare session identities, never
 * dereference pointers captured at press time. The final sampling happens on release. */
struct CaptureInputs {
  struct Tip {
    uint32_t texture;
    uint32_t image;
    float rotation;
    int mapping;
    bool operator==(const Tip &) const = default;
  };

  uint32_t object;
  uint32_t brush;
  int type;
  Tip color;
  Tip mask;
  uint32_t clone;
  bool layer_clone;
  float2 offset;
  std::string target;

  bool operator==(const CaptureInputs &) const = default;

  static CaptureInputs get(bContext *C, const Material &material, const Brush &brush)
  {
    const auto tip = [](const MTex &slot) -> Tip {
      const Tex *tex = slot.tex;
      return {tex ? tex->id.session_uid : 0,
              tex && tex->ima ? tex->ima->id.session_uid : 0,
              slot.rot,
              slot.brush_map_mode};
    };
    const ImagePaintSettings &settings = CTX_data_scene(C)->toolsettings->imapaint;
    const bool clone = brush.image_brush_type == IMAGE_PAINT_BRUSH_TYPE_CLONE;
    return {CTX_data_active_object(C)->id.session_uid,
            brush.id.session_uid,
            brush.image_brush_type,
            tip(brush.mtex),
            tip(brush.mask_mtex),
            clone && settings.clone ? settings.clone->id.session_uid : 0,
            clone && bool(settings.flag & IMAGEPAINT_PROJECT_LAYER_CLONE),
            clone ? float2(settings.clone_offset) : float2(0),
            material.native_paint.active_uid};
  }
};

/* Keep all samples private to the modal operator. Escape, a file switch or a
 * changed target can discard the drag without writing to an image. */
struct Capture {
  CaptureInputs inputs;
  uint32_t material_uid;
  uint32_t image_uid;
  float radius;
  float spacing;
  float remaining = 0;
  bool pressure_size;
  bool pressure_alpha;
  float2 last;
  float last_pressure;
  int count = 0;
  bool project;
  bool line;
  bool anchored;
  bool edge_to_edge;
};

static Material *capture_material(bContext *C)
{
  const SpaceImage *space = CTX_wm_space_image(C);
  if (!space && !CTX_wm_view3d(C)) {
    return nullptr;
  }
  Object *object = CTX_data_active_object(C);
  Material *material = object ? BKE_object_material_get(object, object->actcol) : nullptr;
  if (!material || !armed(*material)) {
    return nullptr;
  }
  if (paint_channels_material(C)) {
    /* A record belongs to one canvas, so these strokes are painted without one. */
    return nullptr;
  }
  Image *image = bke::material_paint::active_image(material->native_paint);
  if (!image) {
    return nullptr;
  }
  if (space) {
    return space->mode == SI_MODE_PAINT && image == space->image ? material : nullptr;
  }
  return object->type == OB_MESH && (object->mode & OB_MODE_TEXTURE_PAINT) &&
                 CTX_data_scene(C)->toolsettings->imapaint.mode == IMAGEPAINT_MODE_MATERIAL ?
             material :
             nullptr;
}

static bool capture_poll(bContext *C)
{
  return capture_material(C) && CTX_wm_region(C) && CTX_wm_region(C)->regiontype == RGN_TYPE_WINDOW;
}

static void capture_cancel(bContext *C, wmOperator *op)
{
  MEM_delete(static_cast<Capture *>(op->customdata));
  op->customdata = nullptr;
  ED_workspace_status_text(C, nullptr);
}

static bool capture_point(bContext *C,
                          wmOperator &op,
                          const float2 point,
                          const float pressure,
                          const int size)
{
  Capture &capture = *static_cast<Capture *>(op.customdata);
  if (!capture.count) {
    capture.last = point;
    capture.last_pressure = pressure;
  }
  const float distance = math::distance(point, capture.last);
  if (capture.anchored) {
    if (!capture.count) {
      capture.count = 1;
      return true;
    }
    const float radius = capture.edge_to_edge ? distance * 0.5f : distance;
    if (radius > 0) {
      float2 center = capture.edge_to_edge ? (point + capture.last) * 0.5f : capture.last;
      float size_px = radius;
      if (!capture.project) {
        const View2D &view = CTX_wm_region(C)->v2d;
        float2 uv, edge;
        ui::view2d_region_to_view(&view, center.x, center.y, &uv.x, &uv.y);
        ui::view2d_region_to_view(&view, center.x + radius, center.y, &edge.x, &edge.y);
        center = uv;
        size_px = std::abs(edge.x - uv.x) * size;
      }
      PointerRNA dab;
      RNA_collection_add(op.ptr, "stroke", &dab);
      RNA_float_set_array(&dab, "mouse", center);
      RNA_float_set(&dab, "size", size_px);
      RNA_float_set(&dab, "pressure", capture.pressure_alpha ? capture.last_pressure : 1);
    }
    return true;
  }
  const View2D &view = CTX_wm_region(C)->v2d;
  while (capture.remaining <= distance) {
    if (++capture.count > max_dabs) {
      return false;
    }
    const float t = distance > 0 ? capture.remaining / distance : 0;
    const float2 pos = capture.last + t * (point - capture.last);
    const float weight = capture.last_pressure + t * (pressure - capture.last_pressure);
    const float radius = capture.radius * (capture.pressure_size ? weight : 1);
    float2 uv = pos;
    float size_px = radius;
    if (!capture.project) {
      float2 edge;
      ui::view2d_region_to_view(&view, pos.x, pos.y, &uv.x, &uv.y);
      ui::view2d_region_to_view(&view, pos.x + radius, pos.y, &edge.x, &edge.y);
      size_px = std::abs(edge.x - uv.x) * size;
    }
    capture.remaining += capture.spacing;
    if (radius <= 0 || !weight) {
      continue;
    }
    PointerRNA dab;
    RNA_collection_add(op.ptr, "stroke", &dab);
    RNA_float_set_array(&dab, "mouse", uv);
    RNA_float_set(&dab, "size", size_px);
    RNA_float_set(&dab, "pressure", capture.pressure_alpha ? weight : 1);
  }
  capture.remaining -= distance;
  capture.last = point;
  capture.last_pressure = pressure;
  return true;
}

static bool capture_sample(bContext *C, wmOperator &op, const wmEvent &event, const int size)
{
  Capture &capture = *static_cast<Capture *>(op.customdata);
  /* Pen release may report zero pressure. A line uses the initial pressure
   * across its full length regardless of intervening motion events. */
  const float pressure = capture.line && capture.count ? capture.last_pressure :
                                                         WM_event_tablet_data(&event, nullptr, nullptr);
  return capture_point(C, op, float2(event.mval[0], event.mval[1]), pressure, size);
}

static bool capture_curve(bContext *C, wmOperator &op, const PaintCurve &curve, const int size)
{
  constexpr int steps = PAINT_CURVE_NUM_SEGMENTS;
  for (int i = 1; i < curve.tot_points; i++) {
    const auto &a = curve.points[i - 1].bez;
    const auto &b = curve.points[i].bez;
    float samples[steps + 1][2];
    for (int axis = 0; axis < 2; axis++) {
      BKE_curve_forward_diff_bezier(a.vec[1][axis], a.vec[2][axis], b.vec[0][axis],
                                    b.vec[1][axis], &samples[0][axis], steps, sizeof(float[2]));
    }
    for (int j = i == 1 ? 0 : 1; j <= steps; j++) {
      const float2 point(samples[j]);
      if (!std::isfinite(point.x) || !std::isfinite(point.y) ||
          !capture_point(C, op, point, 1.0f, size))
      {
        return false;
      }
    }
  }
  return true;
}

static wmOperatorStatus capture_modal(bContext *C, wmOperator *op, const wmEvent *event)
{
  Capture &capture = *static_cast<Capture *>(op->customdata);
  Material *material = capture_material(C);
  if (ELEM(event->type, EVT_ESCKEY, RIGHTMOUSE, WINDEACTIVATE) || !material ||
      material->id.session_uid != capture.material_uid ||
      bool(CTX_wm_view3d(C)) != capture.project ||
      bke::material_paint::active_image(material->native_paint)->id.session_uid != capture.image_uid)
  {
    capture_cancel(C, op);
    return OPERATOR_CANCELLED;
  }
  const bool release = event->type == LEFTMOUSE && event->val == KM_RELEASE;
  const bool drag = !capture.line && !capture.anchored &&
                    ELEM(event->type, MOUSEMOVE, INBETWEEN_MOUSEMOVE);
  if ((release || drag) &&
      !capture_sample(C, *op, *event, material->native_paint.resolution))
  {
    BKE_report(op->reports, RPT_ERROR, "Recorded stroke too long");
    capture_cancel(C, op);
    return OPERATOR_CANCELLED;
  }
  if (release) {
    Paint *paint = BKE_paint_get_active_from_context(C);
    const Brush *brush = paint ? BKE_paint_brush(paint) : nullptr;
    if (!brush || CaptureInputs::get(C, *material, *brush) != capture.inputs) {
      BKE_report(op->reports, RPT_WARNING, "Paint target or brush source changed, stroke cancelled");
      capture_cancel(C, op);
      return OPERATOR_CANCELLED;
    }
    capture_cancel(C, op);
    return record_exec(C, op);
  }
  return OPERATOR_RUNNING_MODAL;
}

static wmOperatorStatus capture_invoke(bContext *C, wmOperator *op, const wmEvent *event)
{
  Material &material = *capture_material(C);
  Paint *paint = BKE_paint_get_active_from_context(C);
  const Brush *brush = paint ? BKE_paint_brush(paint) : nullptr;
  const bool path = brush && brush->stroke_method == BRUSH_STROKE_CURVE;
  if (path && !RNA_boolean_get(op->ptr, "curve")) {
    /* Keep clicks available for editing the curve. Only Draw Curve commits it. */
    return OPERATOR_PASS_THROUGH;
  }
  if (path && (!brush->paint_curve || brush->paint_curve->tot_points < 2)) {
    BKE_report(op->reports, RPT_ERROR, "Add at least two points to the paint curve");
    return OPERATOR_CANCELLED;
  }
  const bool clone = brush && brush->image_brush_type == IMAGE_PAINT_BRUSH_TYPE_CLONE;
  if (clone && CTX_wm_view3d(C) && (event->modifier & KM_CTRL)) {
    /* Keep Blender's 3D cursor placement gesture available while armed. */
    return OPERATOR_PASS_THROUGH;
  }
  if (!brush || (!clone && brush->image_brush_type != IMAGE_PAINT_BRUSH_TYPE_DRAW) ||
      !ELEM(brush->blend, IMB_BLEND_MIX, IMB_BLEND_ERASE_ALPHA) || (clone && brush->mtex.tex))
  {
    BKE_report(op->reports, RPT_ERROR, "Select a Draw brush or a Clone brush without a color texture");
    return OPERATOR_CANCELLED;
  }
  const bool anchored = brush->stroke_method == BRUSH_STROKE_ANCHORED;
  if (!anchored && !path &&
      !ELEM(brush->stroke_method, BRUSH_STROKE_SPACE, BRUSH_STROKE_DOTS, BRUSH_STROKE_LINE))
  {
    BKE_report(op->reports, RPT_ERROR, "Choose Space, Dots, Anchored, Curve or Line for recorded strokes");
    return OPERATOR_CANCELLED;
  }
  /* A fresh gesture must never inherit the previous operator's samples.
   * Otherwise an erase after drawing also erases along the old stroke. */
  RNA_collection_clear(op->ptr, "stroke");
  Capture *capture = MEM_new<Capture>(__func__);
  capture->inputs = CaptureInputs::get(C, material, *brush);
  capture->line = brush->stroke_method == BRUSH_STROKE_LINE;
  capture->anchored = anchored;
  capture->edge_to_edge = brush->flag & BRUSH_EDGE_TO_EDGE;
  op->customdata = capture;
  capture->project = CTX_wm_view3d(C) != nullptr;
  RNA_boolean_set(op->ptr, "project", capture->project);
  RNA_boolean_set(op->ptr, "clone", clone);
  RNA_boolean_set(op->ptr, "mask_tip", brush->mask_mtex.tex || brush->mtex.tex);
  capture->image_uid = bke::material_paint::active_image(material.native_paint)->id.session_uid;
  capture->material_uid = material.id.session_uid;
  capture->radius = BKE_brush_radius_get(paint, brush);
  capture->spacing = std::max(0.5f, 0.02f * capture->radius * brush->spacing);
  capture->pressure_size = BKE_brush_use_size_pressure(brush);
  capture->pressure_alpha = BKE_brush_use_alpha_pressure(brush);
  /* Records keep colors the way the canvas stores them. */
  float3 ink(BKE_brush_color_get(paint, brush));
  Image *canvas = bke::material_paint::active_image(material.native_paint);
  ImBuf *buffer = BKE_image_acquire_ibuf(canvas, nullptr, nullptr);
  if (buffer && !buffer->float_data() && STREQ(canvas->colorspace_settings.name, "sRGB")) {
    linearrgb_to_srgb_v3_v3(ink, ink);
  }
  BKE_image_release_ibuf(canvas, buffer, nullptr);
  RNA_float_set_array(op->ptr, "color", ink);
  RNA_float_set(op->ptr, "strength", BKE_brush_alpha_get(paint, brush));
  RNA_boolean_set(op->ptr, "erase", (event->modifier & KM_CTRL) || brush->blend == IMB_BLEND_ERASE_ALPHA);
  if (path) {
    const bool ok = capture_curve(C, *op, *brush->paint_curve, material.native_paint.resolution);
    capture_cancel(C, op);
    if (!ok) {
      BKE_report(op->reports, RPT_ERROR, "Invalid or oversized paint curve");
      return OPERATOR_CANCELLED;
    }
    return record_exec(C, op);
  }
  capture_sample(C, *op, *event, material.native_paint.resolution);
  ED_workspace_status_text(C,
                           anchored ? "Recording stamp | Release to apply | Esc to cancel" :
                           capture->line ? "Recording line | Release to apply | Esc to cancel" :
                                           "Recording dabs | Release to apply | Esc to cancel");
  WM_event_add_modal_handler(C, op);
  return OPERATOR_RUNNING_MODAL;
}

}  // namespace

void PAINT_OT_native_record(wmOperatorType *ot)
{
  static const EnumPropertyItem actions[] = {
      {Repath, "REPATH", 0, "Edit Path", "Replace coverage while preserving later strokes"},
      {Verify, "VERIFY", 0, "Verify", "Check every tile without altering the recorded canvas"},
      {Arm, "ARM", 0, "Record Strokes", "Toggle recording for this canvas"},
      {Draw, "DRAW", 0, "Record", "Commit resolved UV stamps on the active canvas"},
      {Toggle, "TOGGLE", 0, "Toggle", "Mute or enable a recorded stroke"},
      {Delete, "DELETE", 0, "Delete", "Remove a recorded stroke and keep the others"},
      {Edit, "EDIT", 0, "Edit", "Set recorded stroke strength and radius scale"},
      {0, nullptr, 0, nullptr, nullptr},
  };
  ot->name = "Edit Recorded Paint";
  ot->idname = "PAINT_OT_native_record";
  ot->exec = record_exec;
  ot->flag = OPTYPE_UNDO | OPTYPE_INTERNAL;
  native_region_properties(ot);
  RNA_def_enum(ot->srna, "action", actions, Draw, "Action", "Recorded stroke command");
  RNA_def_string(ot->srna, "material", nullptr, MAX_ID_NAME, "Material", "Local material to verify");
  RNA_def_string(ot->srna, "uid", nullptr, 64, "Target", "Identifier of the canvas to verify");
  PropertyRNA *stroke = RNA_def_collection_runtime(
      ot->srna, "stroke", RNA_OperatorStrokeElement, "Dabs",
      "UV in mouse, pixel radius in size and resolved pressure in pressure");
  RNA_def_property_flag(stroke, PROP_SKIP_SAVE);
  RNA_def_int(ot->srna, "index", 0, 0, max_records - 1, "Index", "Stroke index", 0, max_records - 1);
  RNA_def_float(ot->srna, "strength", 1, 0, 1, "Strength", "Stroke strength", 0, 1);
  RNA_def_float(ot->srna, "scale", 1, 0.001f, 16, "Scale", "Radius multiplier", 0.1f, 4);
  RNA_def_boolean(ot->srna, "clone", false, "Clone", "Snapshot offset source colors");
  RNA_def_boolean(ot->srna, "mask_tip", false, "Mask Tip", "Resolve UV dabs with the active image mask");
  RNA_def_boolean(ot->srna, "project", false, "Project", "Resolve screen dabs against visible faces");
  RNA_def_boolean(ot->srna, "erase", false, "Erase", "Remove coverage");
  static const float white[3] = {1, 1, 1};
  RNA_def_float_color(ot->srna, "color", 3, white, 0, 1, "Color", "Source image color", 0, 1);
  native_forget_options(ot);
}

void PAINT_OT_native_record_draw(wmOperatorType *ot)
{
  PAINT_OT_native_record(ot);
  PropertyRNA *curve = RNA_def_boolean(ot->srna, "curve", false, "Curve", "Resolve the current path");
  RNA_def_property_flag(curve, PROP_SKIP_SAVE | PROP_HIDDEN);
  ot->name = "Record Stroke";
  ot->idname = "PAINT_OT_native_record_draw";
  ot->invoke = capture_invoke;
  ot->poll = capture_poll;
  ot->cancel = capture_cancel;
  ot->modal = capture_modal;
  ot->flag |= OPTYPE_BLOCKING;
}

}  // namespace blender
