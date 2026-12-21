/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <memory>
#include <string>

#include "BLI_array.hh"
#include "BLI_math_matrix_types.hh"
#include "BLI_math_vector_types.hh"

namespace blender {
struct Depsgraph;
struct Object;

namespace bke {

/** A private snapshot. No pointers into the dependency graph survive entry. */
enum class GroomTool { Comb, Grab, Pin, Release, Relax, Part, Clump, Fluff, Flatten, Smooth };

struct GroomPreview {
  GroomTool tool = GroomTool::Comb;
  Array<bool> pinned;
  Array<float> grabbed;
  bool grabbing = false;
  bool guides_only = false;
  virtual bool affected(int curve) const = 0;
  enum class State { Live, Settling, Held };
  State state = State::Live;
  unsigned int object_uid;
  unsigned int data_uid;
  float4x4 object_to_world;
  float scene_frame;
  /** Editable rest guides in object space and their stable point correspondence. */
  Array<float3> source;
  Array<int> offsets;
  /** Current simulated guide positions in world space, in scene units. */
  Array<float3> positions;
  unsigned int surface_uid;
  std::string surface_uv_map;
  Array<float2> root_uvs;
  /** Enabled modifiers up to and including Strand, in evaluation order. */
  Array<int> modifier_uids;

  virtual ~GroomPreview() = default;
  /** Accumulate a weighted world-space brush displacement for a free guide point. */
  virtual void comb_point(int point, const float3 &delta, float weight, float radius) = 0;
  virtual void release_comb() = 0;
  virtual void finish_stroke() = 0;
  virtual bool history_step(bool redo) = 0;
  virtual void settle() = 0;
  virtual void reset_preview() = 0;
  /** Stage a rest pose without modifying the source. Return an error on an unsafe inverse. */
  virtual const char *style_positions(Depsgraph &graph,
                                      const Object &object,
                                      bool surface_deform,
                                      MutableSpan<float3> result) const = 0;
  /** Consume elapsed wall time and return the number of fixed intervals solved. */
  virtual int advance(double seconds) = 0;
};

}  // namespace bke

namespace physics_world {
std::unique_ptr<bke::GroomPreview> create_groom_preview(Depsgraph &graph,
                                                        Object &original,
                                                        const char *&r_error);
}
}  // namespace blender
