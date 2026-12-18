/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <optional>

#include "quad_remesh.hh"

namespace blender {
struct QuadRemeshModifierData;
struct wmOperator;

namespace ed::object::quad {

bool capture_input(bContext *C,
                   Object &object,
                   QuadRemeshModifierData &data,
                   Surface &surface,
                   std::string &error);
Options modifier_settings(const QuadRemeshModifierData &data);
Options modifier_options(wmOperator &op, const QuadRemeshModifierData &data, const Surface &input);
std::optional<Result> saved_preview(const QuadRemeshModifierData &data, const Surface &input);
void store_result(bContext *C,
                  wmOperator &op,
                  Object &source,
                  QuadRemeshModifierData &data,
                  const Surface &input,
                  const Options &options,
                  const Result &result);

}  // namespace ed::object::quad
}  // namespace blender
