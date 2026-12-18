/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <memory>

#include "quad_remesh.hh"

namespace blender {
struct wmEvent;

namespace ed::object::quad {

enum class Action { Pass, Handled, Changed, Retry, Keep, Cancel, Discard };

struct OverlayState;

class Overlay {
 private:
  std::unique_ptr<OverlayState> state_;

 public:
  Overlay(const Surface &surface, const Options &options, bool modifier);
  ~Overlay();

  void draw_view(const bContext *C,
                 const Object &object,
                 const Options &options,
                 const Result *preview) const;
  void draw_pixel(const bContext *C,
                  const Options &options,
                  const Result *preview,
                  bool busy,
                  bool stale,
                  const std::string &message) const;
  Action event(bContext *C,
               const Object &object,
               const wmEvent &event,
               Options &options,
               bool busy);
};

}  // namespace ed::object::quad
}  // namespace blender
