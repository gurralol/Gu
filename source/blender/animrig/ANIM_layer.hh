/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once

#include "ANIM_action.hh"
#include "BKE_idprop.hh"

namespace blender::animrig::layers {

/* Bit zero was reserved for Enabled but legacy layers default to zero. */
constexpr int mute = 2;
constexpr int solo = 4;
constexpr int lock = 8;

inline bool audible(const Layer &layer, const bool soloing)
{
  return !(layer.layer_flags & mute) && (!soloing || (layer.layer_flags & solo)) &&
         layer.influence > 0;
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

inline int identifier(const Action &action, const Layer &layer)
{
  IDProperty *id = IDP_GetPropertyFromGroup_null(metadata(action, layer), "uid");
  return id && id->type == IDP_INT ? IDP_int_get(id) : 0;
}

}  // namespace blender::animrig::layers
