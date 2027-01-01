/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_string_ref.hh"
#include "DNA_material_types.h"

namespace blender::bke::material_paint::generator {

enum class Kind {
  None,
  Noise,
  Scratch,
  Skin,
  Pores,
  Veins,
  Ridges,
  Weave,
  Wood,
  Chips,
  Expose,
  Oxide,
  Seam,
  Highlight,
  Dust,
  Snow,
  Mud,
  Moss,
  Runoff,
  Streaks,
};

inline Kind kind(const PaintStackItem &item)
{
  if (item.kind == PAINT_STACK_EFFECT) {
    const StringRef role(item.role);
    if (role == "MASK.DUST") {
      return Kind::Dust;
    }
    if (role == "MASK.SNOW") {
      return Kind::Snow;
    }
    if (role == "MASK.STREAKS") {
      return Kind::Streaks;
    }
    if (role == "MASK.RUNOFF") {
      return Kind::Runoff;
    }
    if (role == "MASK.MUD") {
      return Kind::Mud;
    }
    if (role == "MASK.MOSS") {
      return Kind::Moss;
    }
    if (role == "MASK.CHIPS") {
      return Kind::Chips;
    }
    if (role == "MASK.EXPOSE") {
      return Kind::Expose;
    }
    if (role == "MASK.OXIDE") {
      return Kind::Oxide;
    }
    if (role == "MASK.SEAM") {
      return Kind::Seam;
    }
    if (role == "MASK.HIGHLIGHT") {
      return Kind::Highlight;
    }
    if (role == "MASK.NOISE") {
      return Kind::Noise;
    }
    if (role == "MASK.SCRATCH") {
      return Kind::Scratch;
    }
    if (role == "MASK.SKIN") {
      return Kind::Skin;
    }
    if (role == "MASK.PORES") {
      return Kind::Pores;
    }
    if (role == "MASK.VEINS") {
      return Kind::Veins;
    }
    if (role == "MASK.RIDGES") {
      return Kind::Ridges;
    }
    if (role == "MASK.WEAVE") {
      return Kind::Weave;
    }
    if (role == "MASK.WOOD") {
      return Kind::Wood;
    }
  }
  return Kind::None;
}

inline bool accumulation(const Kind kind)
{
  return kind == Kind::Dust || kind == Kind::Snow || kind == Kind::Runoff ||
         kind == Kind::Mud || kind == Kind::Moss;
}

inline bool needs_bounds(const Kind kind)
{
  return kind == Kind::Mud || kind == Kind::Moss;
}

inline bool needs_position(const Kind kind)
{
  return needs_bounds(kind) || kind == Kind::Runoff;
}

}  // namespace blender::bke::material_paint::generator
