/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <memory>

#include "quad_remesh.hh"

namespace blender {
struct wmEvent;

namespace ed::object::quad {

enum class Action { Pass, Handled, Changed, Retry, Keep, Cancel, Discard, UndoGuide, Clear };
enum class Tool { Inspect, Guide, Density };

struct OverlayState;

class Overlay {
 private:
  std::unique_ptr<OverlayState> state_;

 public:
  Overlay(const Surface &surface, const Options &options);
  ~Overlay();

  bool set_controls(Tool tool, bool wire, int radius);
  void clear_density(Options &options);
  bool drawing() const;
  void draw_view(const bContext *C,
                 const Object &object,
                 const Options &options,
                 const Result *preview) const;
  void draw_cursor() const;
  Action event(bContext *C,
               const Object &object,
               const wmEvent &event,
               Options &options,
               bool over_panel);
};

}  // namespace ed::object::quad
}  // namespace blender
