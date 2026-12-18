/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

namespace blender {

struct Mesh;

/* Only installed on an evaluated modifier for one explicit, synchronous input evaluation. */
struct QuadRemeshCapture {
  void *user_data;
  void (*capture)(void *user_data, const Mesh &input);
};

}  // namespace blender
