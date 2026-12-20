/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <memory>

#include "BLI_array.hh"
#include "BLI_math_vector_types.hh"

namespace blender {
struct Depsgraph;
struct Object;

namespace bke {

/** A private snapshot. No pointers into the dependency graph survive entry. */
struct GroomPreview {
  unsigned int object_uid;
  float scene_frame;
  /** Editable rest guides in object space and their stable point correspondence. */
  Array<float3> source;
  Array<int> offsets;
  /** Current simulated guide positions in world space, in scene units. */
  Array<float3> positions;

  virtual ~GroomPreview() = default;
  /** Accumulate a weighted world-space brush displacement for a free guide point. */
  virtual void comb_point(int point, const float3 &delta, float weight, float radius) = 0;
  virtual void release_comb() = 0;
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
