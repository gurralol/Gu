/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include "MEM_guardedalloc.h"

#include "BLI_offset_indices.hh"

#include "BKE_collection.hh"
#include "BKE_context.hh"
#include "BKE_lib_id.hh"
#include "BKE_mesh.hh"
#include "BKE_modifier.hh"
#include "BKE_object.hh"
#include "BKE_report.hh"
#include "BKE_screen.hh"
#include "BKE_undo_system.hh"

#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_build.hh"

#include "DNA_modifier_types.h"
#include "DNA_object_types.h"
#include "DNA_screen_types.h"
#include "DNA_windowmanager_types.h"

#include "ED_screen.hh"
#include "ED_space_api.hh"
#include "ED_undo.hh"

#include "RNA_access.hh"
#include "RNA_define.hh"
#include "RNA_prototypes.hh"

#include "WM_api.hh"
#include "WM_types.hh"
#include "wm_event_types.hh"

#include "object_intern.hh"
#include "quad_modifier.hh"
#include "quad_preview.hh"

namespace blender::ed::object {

namespace quad {

static Options read_options(const wmOperator &op)
{
  Options options;
  options.target = RNA_int_get(op.ptr, "target_faces");
  options.strict = RNA_boolean_get(op.ptr, "strict");
  options.face_sets = RNA_boolean_get(op.ptr, "use_face_sets");
  options.symmetry = RNA_enum_get(op.ptr, "symmetry") - 1;
  options.adaptivity = RNA_float_get(op.ptr, "adaptivity");
  options.strength = RNA_float_get(op.ptr, "guide_strength");
  return options;
}

static bool poll(bContext *C)
{
  const Object *source = CTX_data_active_object(C);
  return source && source->type == OB_MESH && ELEM(source->mode, OB_MODE_OBJECT, OB_MODE_SCULPT);
}

static wmOperatorStatus keep(bContext *C, wmOperator *op, Object &source, const Result &result)
{
  Main *bmain = CTX_data_main(C);
  const int count = int(result.faces.size());
  Mesh *mesh = BKE_mesh_new_nomain(int(result.positions.size()), 0, count, 4 * count);
  mesh->vert_positions_for_write().copy_from(Span(result.positions));
  offset_indices::fill_constant_group_size(4, 0, mesh->face_offsets_for_write());
  mesh->corner_verts_for_write().cast<int4>().copy_from(Span(result.faces));
  bke::mesh_calc_edges(*mesh, false, false);

  /* A sculpt undo step restores brush data only. When the preceding step
   * is a stroke, first record the source scene so undo also unlinks the
   * new IDs. Group the two global snapshots into one artist action. */
  UndoStack *stack = ED_undo_stack_get();
  const bool record = stack && CTX_wm_manager(C)->op_undo_depth == 0;
  if (record) {
    ED_undo_group_begin(C);
    if (stack->step_active && stack->step_active->type == BKE_UNDOSYS_TYPE_SCULPT) {
      ED_undo_push(C, "Before Quad Copy");
    }
  }
  Object *copy = BKE_object_add_only_object(bmain, OB_MESH, "Quad Copy");
  Mesh *data = BKE_mesh_add(bmain, "Quad Copy");
  copy->data = &data->id;
  BKE_mesh_nomain_to_mesh(mesh, data, copy);
  BKE_object_apply_mat4(copy, source.object_to_world().ptr(), false, false);
  BKE_collection_object_add_from(bmain, CTX_data_scene(C), &source, copy);
  DEG_relations_tag_update(bmain);
  DEG_id_tag_update(&copy->id, ID_RECALC_TRANSFORM | ID_RECALC_GEOMETRY);
  WM_main_add_notifier(NC_SCENE | ND_OB_ACTIVE, CTX_data_scene(C));
  if (record) {
    ED_undo_push(C, op->type->name);
    ED_undo_group_end(C);
  }
  BKE_reportf(op->reports, RPT_INFO, "Created Quad Copy with %d quads", count);
  return OPERATOR_FINISHED;
}

static wmOperatorStatus exec(bContext *C, wmOperator *op)
{
  Object &source = *CTX_data_active_object(C);
  Surface surface;
  std::string error;
  if (!capture(C, source, surface, error)) {
    BKE_report(op->reports, RPT_ERROR, error.c_str());
    return OPERATOR_CANCELLED;
  }
  const Result result = solve(surface, read_options(*op));
  if (!result.error.empty()) {
    BKE_report(op->reports, RPT_ERROR, result.error.c_str());
    return OPERATOR_CANCELLED;
  }
  return keep(C, op, source, result);
}

static bool modifier_poll(bContext *C)
{
  const Object *source = CTX_data_active_object(C);
  const PointerRNA ptr = CTX_data_pointer_get_type(C, "modifier", RNA_Modifier);
  return source && source->type == OB_MESH && source->mode == OB_MODE_OBJECT &&
         (!ptr || ptr.owner_id == &source->id) &&
         edit_modifier_poll_generic(C, RNA_QuadRemeshModifier, 1 << OB_MESH, false, false);
}

static QuadRemeshModifierData *modifier_get(bContext *C, wmOperator *op)
{
  if (!edit_modifier_invoke_properties(C, op)) {
    return nullptr;
  }
  return reinterpret_cast<QuadRemeshModifierData *>(
      edit_modifier_property_get(op, CTX_data_active_object(C), eModifierType_QuadRemesh));
}

static wmOperatorStatus update_exec(bContext *C, wmOperator *op)
{
  Object &source = *CTX_data_active_object(C);
  QuadRemeshModifierData *data = modifier_get(C, op);
  if (!data) {
    return OPERATOR_CANCELLED;
  }
  Surface input;
  std::string error;
  if (!capture_input(C, source, *data, input, error)) {
    BKE_report(op->reports, RPT_ERROR, error.c_str());
    return OPERATOR_CANCELLED;
  }
  const Options options = modifier_options(*op, *data, input);
  const Result result = solve(input, options);
  if (!result.error.empty()) {
    BKE_report(op->reports, RPT_ERROR, result.error.c_str());
    return OPERATOR_CANCELLED;
  }
  store_result(C, *op, source, *data, input, options, result);
  return OPERATOR_FINISHED;
}

enum class Destination { Copy, Guides, Update };

struct Session {
  const unsigned int source_uid;
  const unsigned int mesh_uid;
  const int mode;
  const Destination destination;
  const int modifier_uid;
  const Options initial;
  ARegion *region;
  ARegionType *region_type;
  void *view_handle = nullptr;
  void *pixel_handle = nullptr;
  wmTimer *timer = nullptr;
  Preview preview;

  Session(Object &source,
          ARegion *region,
          Surface &&surface,
          Options options,
          Destination destination,
          const QuadRemeshModifierData *data)
      : source_uid(source.id.session_uid),
        mesh_uid(source.data->session_uid),
        mode(source.mode),
        destination(destination),
        modifier_uid(data ? data->modifier.persistent_uid : 0),
        initial(data ? modifier_settings(*data) : Options{}),
        region(region),
        region_type(region ? region->runtime->type : nullptr),
        preview(std::move(surface), std::move(options), data != nullptr)
  {
  }

  QuadRemeshModifierData *modifier(const Object &source) const
  {
    ModifierData *md = BKE_modifiers_findby_persistent_uid(&source, modifier_uid);
    if (!md || md->type != eModifierType_QuadRemesh) {
      return nullptr;
    }
    return reinterpret_cast<QuadRemeshModifierData *>(md);
  }

  bool settings_match(const QuadRemeshModifierData &data) const
  {
    const Options now = modifier_settings(data);
    return now.target == initial.target && now.strict == initial.strict &&
           now.adaptivity == initial.adaptivity && now.symmetry == initial.symmetry &&
           now.face_sets == initial.face_sets && now.strength == initial.strength;
  }

  bool current(const Object *source) const
  {
    return source && source->id.session_uid == source_uid && source->mode == mode &&
           source->data && source->data->session_uid == mesh_uid;
  }
};

static void draw_view(const bContext *C, ARegion *region, void *data)
{
  const Session &session = *static_cast<Session *>(data);
  const Object *source = CTX_data_active_object(C);
  if (region == session.region && session.current(source)) {
    const Preview &preview = session.preview;
    preview.overlay.draw_view(C, *source, preview.options, preview.visible());
  }
}

static void draw_pixel(const bContext *C, ARegion *region, void *data)
{
  const Session &session = *static_cast<Session *>(data);
  if (region == session.region && session.current(CTX_data_active_object(C))) {
    const Preview &preview = session.preview;
    preview.overlay.draw_pixel(C,
                               preview.options,
                               preview.visible(),
                               preview.job.running(),
                               preview.stale,
                               preview.message);
  }
}

static void close(bContext *C, wmOperator *op)
{
  auto *session = static_cast<Session *>(op->customdata);
  if (!session) {
    return;
  }
  session->preview.job.cancel();
  if (session->destination == Destination::Update) {
    ED_workspace_status_text(C, nullptr);
  }
  else {
    ED_region_draw_cb_exit(session->region_type, session->view_handle);
    ED_region_draw_cb_exit(session->region_type, session->pixel_handle);
  }
  if (session->destination == Destination::Guides) {
    ID *id = BKE_libblock_find_session_uid(CTX_data_main(C), ID_OB, session->source_uid);
    if (id) {
      if (auto *data = session->modifier(*id_cast<Object *>(id))) {
        data->modifier.mode &= ~eModifierMode_DisableTemporary;
        DEG_id_tag_update(id, ID_RECALC_GEOMETRY);
      }
    }
  }
  WM_event_timer_remove(CTX_wm_manager(C), CTX_wm_window(C), session->timer);
  MEM_delete(session);
  op->customdata = nullptr;
  if (ARegion *region = CTX_wm_region(C)) {
    ED_region_tag_redraw(region);
  }
}

template<Destination destination>
static wmOperatorStatus invoke(bContext *C, wmOperator *op, const wmEvent * /*event*/)
{
  ScrArea *area = CTX_wm_area(C);
  ARegion *region = CTX_wm_region(C);
  QuadRemeshModifierData *data = nullptr;
  if (destination != Destination::Copy) {
    data = modifier_get(C, op);
    if (!data) {
      return OPERATOR_CANCELLED;
    }
    if (destination == Destination::Guides && !CTX_wm_region_view3d(C)) {
      area = BKE_screen_find_big_area(CTX_wm_screen(C), SPACE_VIEW3D, 0);
      region = area ? BKE_area_find_region_active_win(area) : nullptr;
    }
  }
  if (destination != Destination::Update &&
      (!area || area->spacetype != SPACE_VIEW3D || !region || !region->regiondata))
  {
    BKE_report(op->reports, RPT_ERROR, "A 3D Viewport is required for preview");
    return OPERATOR_CANCELLED;
  }
  Object &source = *CTX_data_active_object(C);
  Surface surface;
  std::string error;
  const bool captured = data ? capture_input(C, source, *data, surface, error) :
                               capture(C, source, surface, error);
  if (!captured) {
    BKE_report(op->reports, RPT_ERROR, error.c_str());
    return OPERATOR_CANCELLED;
  }
  Options options = data ? modifier_options(*op, *data, surface) : read_options(*op);
  if (!data && !RNA_struct_property_is_set(op->ptr, "symmetry")) {
    const int symmetry = id_cast<Mesh *>(source.data)->symmetry & ME_SYMMETRY_XYZ;
    for (int axis = 0; axis < 3; axis++) {
      if (symmetry == (1 << axis)) {
        options.symmetry = axis;
      }
    }
  }
  auto *session = MEM_new<Session>(
      "Quad Remesh", source, region, std::move(surface), std::move(options), destination, data);
  op->customdata = session;
  if (destination == Destination::Update) {
    ED_workspace_status_text(C, "Updating Quad Remesh...   Esc to cancel");
  }
  else {
    if (data) {
      /* Show the input while painting, including when a much coarser cage is saved. */
      data->modifier.mode |= eModifierMode_DisableTemporary;
      DEG_id_tag_update(&source.id, ID_RECALC_GEOMETRY);
    }
    session->view_handle = ED_region_draw_cb_activate(
        session->region_type, draw_view, session, REGION_DRAW_POST_VIEW);
    session->pixel_handle = ED_region_draw_cb_activate(
        session->region_type, draw_pixel, session, REGION_DRAW_POST_PIXEL);
    ED_region_tag_redraw(region);
  }
  session->timer = WM_event_timer_add(CTX_wm_manager(C), CTX_wm_window(C), TIMER, 0.05);
  WM_event_add_modal_handler_ex(CTX_wm_window(C), area, region, op);
  session->preview.start();
  return OPERATOR_RUNNING_MODAL;
}

static wmOperatorStatus modal(bContext *C, wmOperator *op, const wmEvent *event)
{
  auto &session = *static_cast<Session *>(op->customdata);
  Object *source = CTX_data_active_object(C);
  const bool update = session.destination == Destination::Update;
  if (!session.current(source) ||
      (!update && (CTX_wm_region(C) != session.region || !CTX_wm_region_view3d(C))))
  {
    close(C, op);
    return OPERATOR_CANCELLED;
  }
  Preview &preview = session.preview;
  const bool tick = event->type == TIMER && event->customdata == session.timer;
  if (update) {
    if (event->type == EVT_ESCKEY && event->val == KM_PRESS) {
      preview.job.cancel();
      ED_workspace_status_text(C, "Cancelling Quad Remesh...");
    }
    if (!tick || !preview.update()) {
      return !tick && ISTIMER(event->type) ? OPERATOR_PASS_THROUGH : OPERATOR_RUNNING_MODAL;
    }
    if (!preview.can_keep()) {
      BKE_report(op->reports, RPT_WARNING, preview.message.c_str());
      close(C, op);
      return OPERATOR_CANCELLED;
    }
  }
  else if (tick) {
    if (preview.update()) {
      ED_region_tag_redraw(session.region);
    }
    return OPERATOR_RUNNING_MODAL;
  }
  const bool busy = preview.job.running();
  Action action = update ? Action::Keep :
                           preview.overlay.event(C, *source, *event, preview.options, busy);
  if (!update && event->val == KM_PRESS && !(event->flag & WM_EVENT_IS_REPEAT)) {
    if (event->type == EVT_ESCKEY) {
      action = busy ? Action::Cancel : Action::Discard;
    }
    else if (!busy && event->type == EVT_RKEY) {
      action = Action::Retry;
    }
    else if (ELEM(event->type, EVT_RETKEY, EVT_PADENTER) && preview.can_keep()) {
      action = Action::Keep;
    }
  }
  switch (action) {
    case Action::Keep:
    case Action::Retry: {
      if (busy || (action == Action::Keep && !preview.can_keep())) {
        break;
      }
      /* Other windows and scripts can edit the source during a solve. Check
       * the exact evaluated positions and topology before reusing a snapshot. */
      Surface current;
      std::string error;
      QuadRemeshModifierData *data = nullptr;
      if (session.destination != Destination::Copy) {
        data = session.modifier(*source);
        if (!data || !session.settings_match(*data)) {
          BKE_report(op->reports, RPT_WARNING, "Modifier changed. Start Quad Remesh again");
          close(C, op);
          return OPERATOR_CANCELLED;
        }
      }
      const bool captured = data ? capture_input(C, *source, *data, current, error) :
                                   capture(C, *source, current, error);
      if (!captured || !preview.matches(current)) {
        BKE_report(op->reports, RPT_WARNING, error.empty() ? "Input changed. Retry the remesh" :
                                                             error.c_str());
        close(C, op);
        return OPERATOR_CANCELLED;
      }
      if (action == Action::Keep) {
        wmOperatorStatus status = OPERATOR_FINISHED;
        if (data) {
          store_result(C, *op, *source, *data, preview.surface, preview.options, *preview.result);
        }
        else {
          status = keep(C, op, *source, *preview.result);
        }
        close(C, op);
        return status;
      }
      preview.start();
      break;
    }
    case Action::Changed:
      preview.changed();
      break;
    case Action::Cancel:
      preview.job.cancel();
      preview.message = "Cancelling...";
      break;
    case Action::Discard:
      close(C, op);
      return OPERATOR_CANCELLED;
    case Action::Pass:
      /* Allow viewport navigation and unrelated timers, but never pass a
       * sculpt stroke or an editing shortcut through the temporary overlay. */
      if (ELEM(event->type, MIDDLEMOUSE, WHEELUPMOUSE, WHEELDOWNMOUSE, MOUSEPAN, MOUSEZOOM) ||
          ISTIMER(event->type) || ISNDOF(event->type))
      {
        return OPERATOR_PASS_THROUGH;
      }
      return OPERATOR_RUNNING_MODAL;
    case Action::Handled:
      break;
  }
  ED_region_tag_redraw(session.region);
  return OPERATOR_RUNNING_MODAL;
}

}  // namespace quad

void OBJECT_OT_quad_copy(wmOperatorType *ot)
{
  static const EnumPropertyItem axes[] = {
      {0, "NONE", 0, "None", "Remesh the complete sculpt"},
      {1, "X", 0, "X", "Keep and reflect positive local X"},
      {2, "Y", 0, "Y", "Keep and reflect positive local Y"},
      {3, "Z", 0, "Z", "Keep and reflect positive local Z"},
      {0, nullptr, 0, nullptr, nullptr},
  };
  ot->name = "Quad Copy";
  ot->description = "Remesh the visible sculpt as a separate quad object";
  ot->idname = "OBJECT_OT_quad_copy";
  ot->poll = quad::poll;
  ot->exec = quad::exec;
  ot->invoke = quad::invoke<quad::Destination::Copy>;
  ot->modal = quad::modal;
  ot->cancel = quad::close;
  /* keep() groups the sculpt-to-scene undo transition explicitly. */

  RNA_def_int(ot->srna, "target_faces", 5000, 50, 1000000, "Quads", "Whole mesh target", 50, 50000);
  RNA_def_boolean(ot->srna, "strict", false, "Strict", "Reject copies above the target");
  RNA_def_boolean(ot->srna, "use_face_sets", false, "Face Sets", "Follow Face Set borders");
  RNA_def_enum(ot->srna, "symmetry", axes, 0, "Symmetry", "Mirror the positive local side");
  RNA_def_float(ot->srna, "adaptivity", 0.5f, 0, 1, "Adaptivity", "Favor detail on bends", 0, 1);
  RNA_def_float(ot->srna, "guide_strength", 0.75f, 0, 1, "Guide Strength", "Follow strokes", 0, 1);
}

void OBJECT_OT_quad_remesh_update(wmOperatorType *ot)
{
  ot->name = "Update Quad Remesh";
  ot->description = "Rebuild the saved quads from the mesh entering this modifier";
  ot->idname = "OBJECT_OT_quad_remesh_update";
  ot->poll = quad::modifier_poll;
  ot->exec = quad::update_exec;
  ot->invoke = quad::invoke<quad::Destination::Update>;
  ot->modal = quad::modal;
  ot->cancel = quad::close;
  ot->flag = OPTYPE_UNDO | OPTYPE_INTERNAL;
  edit_modifier_properties(ot);
}

void OBJECT_OT_quad_remesh_guides(wmOperatorType *ot)
{
  ot->name = "Edit Quad Remesh Guides and Density";
  ot->description = "Draw guides and paint density, then preview and update the modifier";
  ot->idname = "OBJECT_OT_quad_remesh_guides";
  ot->poll = quad::modifier_poll;
  ot->invoke = quad::invoke<quad::Destination::Guides>;
  ot->modal = quad::modal;
  ot->cancel = quad::close;
  ot->flag = OPTYPE_UNDO | OPTYPE_INTERNAL;
  edit_modifier_properties(ot);
}

}  // namespace blender::ed::object
