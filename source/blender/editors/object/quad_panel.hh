/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "quad_overlay.hh"

namespace blender {
struct wmOperator;
struct wmOperatorType;

namespace ed::object::quad {
struct Preview;

/** Temporary operator properties back the native HUD. Only Keep writes to the modifier. */
struct GuidePanel {
  wmOperator &op;
  Preview &preview;
  const bool modifier;
  Action pending = Action::Pass;
  bool initialized = false;
  bool over_hud = false;

  GuidePanel(wmOperator &op, Preview &preview, bool modifier);
  void close(bContext *C);
  void redraw(bContext *C) const;
  Action event(bContext *C, const Object &source, const wmEvent &event, bool tick);
};
GuidePanel *active_guide_panel(const bContext *C);
void preview_properties(wmOperatorType *ot);
Options read_options(const wmOperator &op);

}  // namespace ed::object::quad
}  // namespace blender
