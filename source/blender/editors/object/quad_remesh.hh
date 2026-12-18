/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <atomic>
#include <stop_token>
#include <string>
#include <vector>

#include "BLI_math_vector_types.hh"

namespace blender {
struct bContext;
struct Object;

namespace ed::object::quad {

/* Captured on the main thread. The solver never borrows geometry from the sculpt session. */
struct Surface {
  std::vector<float3> positions;
  std::vector<int3> triangles;
  std::vector<int> groups;
};

struct Settings {
  int target = 5000;
  int quality = 4;
  bool strict = false;
  int symmetry = -1; /* No symmetry, or local axis 0, 1, 2. */
  float adaptivity = 0.5f;
  bool face_sets = false;
  float strength = 0.75f;

  bool operator==(const Settings &) const = default;
};

struct Options : Settings {
  std::vector<std::vector<float3>> guides;
  std::vector<float> density; /* Multipliers, empty for an unpainted sculpt. */
};

struct Result {
  std::vector<float3> positions;
  std::vector<int4> faces;
  std::string error;
};

bool capture(bContext *C, Object &object, Surface &surface, std::string &error);
std::string validate_input(const Surface &surface, const std::atomic_bool &cancel);
std::string validate_output(const Surface &surface,
                            const Options &options,
                            const Result &result,
                            const std::atomic_bool &cancel);
std::string fit_guides(const Options &options, Result &result, const std::atomic_bool &cancel);
Result solve(const Surface &surface, const Options &options, std::stop_token stop = {});

}  // namespace ed::object::quad
}  // namespace blender
