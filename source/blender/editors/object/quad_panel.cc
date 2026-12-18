/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include <algorithm>
#include <utility>

#include "MEM_guardedalloc.h"

#include "BLI_listbase.hh"
#include "BLI_string_utf8.hh"

#include "BKE_context.hh"
#include "BKE_screen.hh"

#include "BLT_translation.hh"

#include "DNA_screen_types.h"
#include "DNA_windowmanager_types.h"

#include "ED_screen.hh"

#include "RNA_access.hh"
#include "RNA_define.hh"

#include "UI_interface.hh"
#include "UI_interface_c.hh"
#include "UI_interface_layout.hh"
#include "UI_resources.hh"

#include "WM_api.hh"
#include "WM_types.hh"
#include "wm_event_types.hh"

#include "object_intern.hh"
#include "quad_panel.hh"
#include "quad_preview.hh"

namespace blender::ed::object {

namespace quad {

Options read_options(const wmOperator &op)
{
  Options options;
  options.target = RNA_int_get(op.ptr, "target_faces");
  options.quality = RNA_int_get(op.ptr, "quality");
  options.strict = RNA_boolean_get(op.ptr, "strict");
  options.face_sets = RNA_boolean_get(op.ptr, "use_face_sets");
  options.symmetry = RNA_enum_get(op.ptr, "symmetry") - 1;
  options.adaptivity = RNA_float_get(op.ptr, "adaptivity");
  options.strength = RNA_float_get(op.ptr, "guide_strength");
  return options;
}

void preview_properties(wmOperatorType *ot)
{
  static const EnumPropertyItem axes[] = {
      {0, "NONE", 0, "None", "Remesh the complete sculpt"},
      {1, "X", 0, "X", "Keep and reflect positive local X"},
      {2, "Y", 0, "Y", "Keep and reflect positive local Y"},
      {3, "Z", 0, "Z", "Keep and reflect positive local Z"},
      {0, nullptr, 0, nullptr, nullptr},
  };
  static const EnumPropertyItem tools[] = {
      {int(Tool::Inspect), "INSPECT", 0, "Inspect", "Inspect the wireframe"},
      {int(Tool::Guide), "GUIDE", 0, "Guide", "Draw guides (G). Hold Ctrl to erase"},
      {int(Tool::Density), "DENSITY", 0, "Density", "Paint (D). Ctrl reduces, Shift erases"},
      {0, nullptr, 0, nullptr, nullptr},
  };
  RNA_def_enum(ot->srna, "tool", tools, 0, "Tool", "Edit the surface controls");
  RNA_def_boolean(ot->srna, "wire", true, "Wireframe", "Show the quad preview (Tab)");
  RNA_def_int(ot->srna, "radius", 32, 6, 128, "Radius", "Density brush radius in pixels", 6, 128);
  RNA_def_int(ot->srna,
              "quality",
              4,
              1,
              4,
              "Quality",
              "Use 1 for a shorter loop search or 4 for the full search. Keep either result",
              1,
              4);
  RNA_def_int(
      ot->srna, "target_faces", 5000, 50, 1000000, "Target Quads", "Whole mesh target", 50, 50000);
  RNA_def_boolean(ot->srna, "strict", false, "Strict Limit", "Reject results above the target");
  RNA_def_boolean(ot->srna, "use_face_sets", false, "Face Sets", "Follow Face Set borders");
  RNA_def_enum(ot->srna, "symmetry", axes, 0, "Symmetry", "Mirror the positive local side");
  RNA_def_float(ot->srna, "adaptivity", 0.5f, 0, 1, "Adaptivity", "Favor detail on bends", 0, 1);
  RNA_def_float(ot->srna, "guide_strength", 0.75f, 0, 1, "Guide Strength", "Follow strokes", 0, 1);
}

GuidePanel::GuidePanel(wmOperator &op, Preview &preview, const bool modifier)
    : op(op), preview(preview), modifier(modifier)
{
  const Options &options = preview.options;
  RNA_int_set(op.ptr, "target_faces", options.target);
  RNA_int_set(op.ptr, "quality", options.quality);
  RNA_boolean_set(op.ptr, "strict", options.strict);
  RNA_boolean_set(op.ptr, "use_face_sets", options.face_sets);
  RNA_enum_set(op.ptr, "symmetry", options.symmetry + 1);
  RNA_float_set(op.ptr, "adaptivity", options.adaptivity);
  RNA_float_set(op.ptr, "guide_strength", options.strength);
}

void GuidePanel::close(bContext *C)
{
  if (initialized) {
    if (ScrArea *area = CTX_wm_area(C)) {
      if (ARegion *hud = BKE_area_find_region_type(area, RGN_TYPE_HUD)) {
        ui::UI_region_free_active_but_all(C, hud);
        ui::blocklist_free(C, hud);
        ED_region_tag_redraw(hud);
      }
    }
    ED_workspace_status_text(C, nullptr);
  }
}

void GuidePanel::redraw(bContext *C) const
{
  if (ARegion *hud = BKE_area_find_region_type(CTX_wm_area(C), RGN_TYPE_HUD)) {
    ED_region_tag_redraw(hud);
  }
}

static Action shortcut(PointerRNA *ptr, const wmEvent &event, const bool busy)
{
  if (event.type == EVT_ESCKEY) {
    return busy ? Action::Cancel : Action::Discard;
  }
  if (event.type == EVT_TABKEY) {
    RNA_boolean_set(ptr, "wire", !RNA_boolean_get(ptr, "wire"));
    return Action::Handled;
  }
  if (busy) {
    return Action::Pass;
  }
  const bool shift = event.modifier & KM_SHIFT;
  const Tool tool = Tool(RNA_enum_get(ptr, "tool"));
  switch (event.type) {
    case EVT_GKEY:
    case EVT_DKEY: {
      const Tool next = event.type == EVT_GKEY ? Tool::Guide : Tool::Density;
      RNA_enum_set(ptr, "tool", int(tool == next ? Tool::Inspect : next));
      break;
    }
    case EVT_RKEY:
      return Action::Retry;
    case EVT_RETKEY:
    case EVT_PADENTER:
      return Action::Keep;
    case EVT_BACKSPACEKEY:
      return shift ? Action::Clear : Action::UndoGuide;
    case EVT_FKEY:
      RNA_boolean_set(ptr, "use_face_sets", !RNA_boolean_get(ptr, "use_face_sets"));
      break;
    case EVT_AKEY:
      RNA_boolean_set(ptr, "strict", !RNA_boolean_get(ptr, "strict"));
      break;
    case EVT_XKEY:
    case EVT_YKEY:
    case EVT_ZKEY: {
      const int axis = event.type == EVT_XKEY ? 1 : event.type == EVT_YKEY ? 2 : 3;
      RNA_enum_set(ptr, "symmetry", RNA_enum_get(ptr, "symmetry") == axis ? 0 : axis);
      break;
    }
    case EVT_EQUALKEY:
    case EVT_PLUSKEY:
    case EVT_MINUSKEY: {
      const int target = RNA_int_get(ptr, "target_faces");
      const int step = shift ? 1 : std::max(1, target / 10);
      RNA_int_set(ptr, "target_faces", target + (event.type == EVT_MINUSKEY ? -step : step));
      break;
    }
    case EVT_LEFTBRACKETKEY:
    case EVT_RIGHTBRACKETKEY: {
      const int sign = event.type == EVT_RIGHTBRACKETKEY ? 1 : -1;
      if (tool == Tool::Density) {
        RNA_int_set(ptr, "radius", RNA_int_get(ptr, "radius") + sign * 4);
      }
      else {
        const float strength = RNA_float_get(ptr, "guide_strength");
        RNA_float_set(ptr, "guide_strength", strength + sign * 0.05f);
      }
      break;
    }
    default:
      return Action::Pass;
  }
  return Action::Handled;
}

Action GuidePanel::event(bContext *C, const Object &source, const wmEvent &event, const bool tick)
{
  ScrArea *area = CTX_wm_area(C);
  if (!initialized) {
    /* The modal handler now owns the correct viewport, even for an invocation
     * from Properties. The panel only polls true for this area and session. */
    initialized = true;
    ui::ED_area_type_hud_ensure(C, area);
    WorkspaceStatus status(C);
    status.item(IFACE_("Guide"), ICON_EVENT_G);
    status.item(IFACE_("Density"), ICON_EVENT_D);
    status.item(IFACE_("Wireframe"), ICON_EVENT_TAB);
    status.item(IFACE_("Retry"), ICON_EVENT_R);
    status.item(IFACE_("Confirm"), ICON_EVENT_RETURN);
    status.item(IFACE_("Cancel"), ICON_EVENT_ESC);
  }

  Action action = Action::Pass;
  if (tick && preview.update()) {
    action = Action::Handled;
  }
  const bool busy = preview.job.running();
  if (tick && pending != Action::Pass) {
    action = std::exchange(pending, Action::Pass);
    if (busy && action != Action::Cancel) {
      action = Action::Handled;
    }
  }
  else if (event.val == KM_PRESS && !(event.flag & WM_EVENT_IS_REPEAT) &&
           (!preview.overlay.drawing() || event.type == EVT_ESCKEY))
  {
    action = shortcut(op.ptr, event, busy);
  }

  /* Both native widgets and keyboard shortcuts edit the same RNA properties.
   * Keep the large stroke and weight buffers in place when a setting changes. */
  Settings &current = preview.options;
  const Settings settings = read_options(op);
  if (current != settings) {
    current = settings;
    preview.changed();
    redraw(C);
  }
  if (preview.overlay.set_controls(Tool(RNA_enum_get(op.ptr, "tool")),
                                   RNA_boolean_get(op.ptr, "wire"),
                                   RNA_int_get(op.ptr, "radius")))
  {
    ED_region_tag_redraw(CTX_wm_region(C));
    redraw(C);
  }
  if (action != Action::Pass || tick) {
    return action;
  }

  ARegion *hud = BKE_area_find_region_type(area, RGN_TYPE_HUD);
  over_hud = ISMOUSE(event.type) && hud && !(hud->flag & RGN_FLAG_HIDDEN) &&
             ED_region_contains_xy(hud, event.xy);
  if (over_hud && !preview.overlay.drawing()) {
    if (ISMOUSE_MOTION(event.type)) {
      preview.overlay.event(C, source, event, preview.options, true);
      ED_region_tag_redraw(CTX_wm_region(C));
    }
    return Action::Pass;
  }
  return busy ? Action::Pass : preview.overlay.event(C, source, event, preview.options, over_hud);
}

static bool panel_poll(const bContext *C, PanelType * /*pt*/)
{
  return active_guide_panel(C) != nullptr;
}

static void panel_header(const bContext *C, Panel *panel)
{
  if (const GuidePanel *editor = active_guide_panel(C)) {
    ui::panel_drawname_set(panel, editor->modifier ? IFACE_("Quad Remesh") : IFACE_("Quad Copy"));
  }
}

static void action_button(ui::Layout &layout, const char *label, Action action, const char *hint)
{
  /* UI callbacks can run after a redraw. Resolve the current operator and
   * defer completion to its handler instead of freeing the UI inside a click. */
  layout.button(label, ICON_NONE, [action](bContext &C) {
    if (GuidePanel *editor = active_guide_panel(&C)) {
      editor->pending = action;
    }
  }, hint);
}

static void panel_draw(const bContext *C, Panel *panel)
{
  GuidePanel *editor = active_guide_panel(C);
  if (!editor) {
    return;
  }
  const Preview &preview = editor->preview;
  const bool busy = preview.job.running();
  PointerRNA *ptr = editor->op.ptr;
  ui::Layout &layout = *panel->layout;
  layout.use_property_decorate_set(false);
  ui::Layout &controls = layout.column(false);
  controls.enabled_set(!busy);
  ui::Layout &tools = controls.row(true);
  tools.prop(ptr, "tool", ui::ITEM_R_EXPAND, std::nullopt, ICON_NONE);

  const Tool tool = Tool(RNA_enum_get(ptr, "tool"));
  const bool density = tool == Tool::Density;
  ui::Layout &settings = controls.column(false);
  settings.use_property_split_set(true);
  settings.prop(ptr, "target_faces", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  settings.prop(ptr, "quality", ui::ITEM_R_SLIDER, std::nullopt, ICON_NONE);
  settings.prop(ptr, "adaptivity", ui::ITEM_R_SLIDER, std::nullopt, ICON_NONE);
  settings.prop(ptr, "symmetry", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  if (density) {
    settings.prop(ptr, "radius", ui::ITEM_R_SLIDER, std::nullopt, ICON_NONE);
  }
  else {
    settings.prop(ptr, "guide_strength", ui::ITEM_R_SLIDER, IFACE_("Strength"), ICON_NONE);
  }
  ui::Layout &checks = controls.row(false);
  checks.prop(ptr, "strict", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  checks.prop(ptr, "use_face_sets", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  if (tool != Tool::Inspect) {
    ui::Layout &strokes = controls.row(true);
    const bool painted = density ? !preview.options.density.empty() :
                                   !preview.options.guides.empty();
    strokes.enabled_set(painted);
    if (!density) {
      action_button(
          strokes, IFACE_("Undo Guide"), Action::UndoGuide, TIP_("Remove the last guide"));
    }
    action_button(strokes,
                  density ? IFACE_("Clear Density") : IFACE_("Clear Guides"),
                  Action::Clear,
                  TIP_("Remove all strokes for this tool"));
  }

  layout.separator(0.5f);
  ui::Layout &status = layout.row(false);
  status.prop(ptr, "wire", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  if (busy) {
    status.label(IFACE_("Solving..."), ICON_TIME);
  }
  else if (preview.stale) {
    status.label(IFACE_("Outdated"), ICON_INFO);
  }
  else if (preview.result) {
    status.label(std::to_string(preview.result->faces.size()) + IFACE_(" quads"), ICON_NONE);
  }
  if (!preview.message.empty()) {
    layout.label_multiline(preview.message, ICON_INFO);
  }

  ui::Layout &buttons = layout.row(true);
  action_button(buttons,
                busy ? IFACE_("Cancel") : IFACE_("Discard"),
                busy ? Action::Cancel : Action::Discard,
                TIP_("Stop the solve or leave without saving"));
  ui::Layout &retry = buttons.row(true);
  retry.enabled_set(!busy);
  action_button(retry, IFACE_("Retry"), Action::Retry, TIP_("Solve with the current settings (R)"));
  ui::Layout &keep = buttons.row(true);
  keep.enabled_set(preview.can_keep());
  action_button(keep,
                editor->modifier ? IFACE_("Update") : IFACE_("Keep Copy"),
                Action::Keep,
                TIP_("Accept this preview without another solve (Enter)"));
}

}  // namespace quad

void quad_remesh_panel_register()
{
  SpaceType *space = BKE_spacetype_from_id(SPACE_VIEW3D);
  ARegionType *art = BKE_regiontype_from_id(space, RGN_TYPE_HUD);
  PanelType *pt = MEM_new_zeroed<PanelType>(__func__);
  STRNCPY_UTF8(pt->idname, "VIEW3D_PT_quad_remesh");
  STRNCPY_UTF8(pt->label, N_("Quad Remesh"));
  STRNCPY_UTF8(pt->translation_context, BLT_I18NCONTEXT_DEFAULT_BPYRNA);
  pt->space_type = SPACE_VIEW3D;
  pt->region_type = RGN_TYPE_HUD;
  pt->poll = quad::panel_poll;
  pt->draw_header = quad::panel_header;
  pt->draw = quad::panel_draw;
  BLI_addtail(&art->paneltypes, pt);
}

}  // namespace blender::ed::object
