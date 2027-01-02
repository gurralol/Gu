/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once

#include <cmath>
#include <cstdlib>
#include "BLI_string.hh"
#include "BLI_listbase.hh"

#include "ANIM_action.hh"
#include "BKE_idprop.hh"
#include "RNA_access.hh"

namespace blender::animrig::layers {

/* Bit zero was reserved for Enabled but legacy layers default to zero. */
constexpr int mute = 2;
constexpr int solo = 4;
constexpr int lock = 8;

inline bool audible(const Layer &layer, const bool soloing)
{
  return !(layer.layer_flags & mute) && (!soloing || (layer.layer_flags & solo));
}

inline bool has_solo(const Action &action)
{
  for (const Layer *layer : action.layers()) {
    if (layer->layer_flags & solo) {
      return true;
    }
  }
  return false;
}

/* Existing Actions acquire metadata only on opting into the stack. The layer name
 * indexes a private ID-property group which follows renames and Action copies. */
inline IDProperty *metadata(const Action &action, const Layer &layer)
{
  IDProperty *layers = IDP_GetPropertyFromGroup_null(action.id.properties, "_gu_layers");
  return layers && layers->type == IDP_GROUP ?
             IDP_GetPropertyTypeFromGroup(layers, layer.name, IDP_GROUP) : nullptr;
}

inline double number(const IDProperty *meta, const char *key, double fallback)
{
  const auto *prop = IDP_GetPropertyFromGroup_null(meta, key);
  return prop ? IDP_coerce_to_double_or_zero(prop) : fallback;
}

/* Control keys are Action-time samples stored outside the animated ID's channels. */
inline float local_time(const IDProperty *meta, const float action_time)
{
  const double start = number(meta, "start", 0);
  const double end = number(meta, "end", 0);
  const double time = (action_time - number(meta, "offset", 0)) * number(meta, "speed", 1);
  if (end <= start || (time >= start && time <= end)) {
    return time;
  }
  const double span = end - start;
  const double offset = std::fmod(time - start, span);
  return start + (offset < 0 ? span + offset : offset);
}

inline float weight(const IDProperty *meta, const Layer &layer, float time)
{
  const auto *keys = IDP_GetPropertyFromGroup_null(meta, "weights");
  if (!keys || keys->type != IDP_GROUP || !keys->len) {
    return layer.influence;
  }
  float left = -INFINITY, right = INFINITY;
  float a = layer.influence, b = a;
  for (const IDProperty &key : keys->data.group) {
    const float t = std::strtof(key.name, nullptr);
    const float v = std::clamp(IDP_coerce_to_float_or_zero(&key), 0.0f, 1.0f);
    if (t <= time && t > left) {
      left = t;
      a = v;
    }
    if (t > time && t < right) {
      right = t;
      b = v;
    }
  }
  if (!std::isfinite(left)) {
    return b;
  }
  return !std::isfinite(right) ? a : std::lerp(a, b, (time - left) / (right - left));
}

inline float mask(const IDProperty *meta, PointerRNA ptr, PropertyRNA *prop)
{
  float factor = 1;
  if (const auto *bones = IDP_GetPropertyFromGroup_null(meta, "bones")) {
    if (bones->type != IDP_GROUP || !STREQ(RNA_struct_identifier(ptr.type), "PoseBone")) {
      return 0;
    }
    const auto *id = IDP_GetPropertyFromGroup_null(RNA_struct_idprops(&ptr, false), "_gu_mask_id");
    if (!id || id->type != IDP_STRING) {
      return 0;
    }
    factor *= number(bones, IDP_string_get(id), 0);
  }
  if (const auto *props = IDP_GetPropertyFromGroup_null(meta, "properties")) {
    if (props->type != IDP_GROUP) {
      return 0;
    }
    factor *= number(props, RNA_property_identifier(prop), 0);
  }
  return std::clamp(factor, 0.0f, 1.0f);
}

inline float neutral(PathResolvedRNA path, int index)
{
  auto *ptr = &path.ptr;
  PropertyRNA *prop = path.prop;
  const bool array = RNA_property_array_check(prop);
  switch (RNA_property_type(prop)) {
    case PROP_FLOAT:
      return array ? RNA_property_float_get_default_index(ptr, prop, index) :
                     RNA_property_float_get_default(ptr, prop);
    case PROP_BOOLEAN:
      return array ? RNA_property_boolean_get_default_index(ptr, prop, index) :
                     RNA_property_boolean_get_default(ptr, prop);
    case PROP_INT:
      return array ? RNA_property_int_get_default_index(ptr, prop, index) :
                     RNA_property_int_get_default(ptr, prop);
    case PROP_ENUM:
      return RNA_property_enum_get_default(ptr, prop);
    default:
      return 0;
  }
}

/**
 * Mix complete rotations as local transforms. Shared by playback and key insertion, so that a key
 * is solved for exactly what playback shows.
 *
 * \param lower: receives the result. Euler output stays compatible with its incoming value.
 * \param rest: the layer's reference rotation, only used when adding.
 * \param euler_order: rotation order of Euler values, zero for quaternions.
 */
void mix_rotation(Layer::MixMode mode,
                  float lower[4],
                  const float upper[4],
                  const float rest[4],
                  int euler_order,
                  float weight);

/** Euler order (1-6) of the struct owning a rotation property. */
int euler_order(PointerRNA &ptr);

/** Convert Euler angles (non-zero order) or a quaternion to a normalized quaternion. */
void rotation_to_quat(float r_quat[4], const float values[4], int euler_order);

inline Channelbag *bag_for_slot(Layer &layer, Action &action, slot_handle_t slot)
{
  if (layer.strips().is_empty()) {
    return nullptr;
  }
  return layer.strip(0)->data<StripKeyframeData>(action).channelbag_for_slot(slot);
}

inline int identifier(const Action &action, const Layer &layer)
{
  IDProperty *id = IDP_GetPropertyFromGroup_null(metadata(action, layer), "uid");
  return id && id->type == IDP_INT ? IDP_int_get(id) : 0;
}

}  // namespace blender::animrig::layers
