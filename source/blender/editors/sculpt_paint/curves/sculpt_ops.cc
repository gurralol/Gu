/* SPDX-FileCopyrightText: 2023 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include <algorithm>
#include <cmath>

#include "BLI_kdtree_new.hh"
#include "BLI_listbase.hh"
#include "BLI_math_vector.hh"
#include "BLI_rand.hh"
#include "BLI_task.hh"
#include "BLI_time.hh"
#include "BLI_timer.hh"
#include "BLI_utildefines.hh"
#include "BLI_vector_set.hh"

#include "BKE_attribute.hh"
#include "BKE_brush.hh"
#include "BKE_bvh.hh"
#include "BKE_bvhutils.hh"
#include "BKE_callbacks.hh"
#include "BKE_colortools.hh"
#include "BKE_context.hh"
#include "BKE_curves.hh"
#include "BKE_geometry_set.hh"
#include "BKE_global.hh"
#include "BKE_groom_preview.hh"
#include "BKE_layer.hh"
#include "BKE_lib_id.hh"
#include "BKE_main.hh"
#include "BKE_mesh.hh"
#include "BKE_modifier.hh"
#include "BKE_node_legacy_types.hh"
#include "BKE_node_runtime.hh"
#include "BKE_object.hh"
#include "BKE_paint.hh"
#include "BKE_paint_types.hh"
#include "BKE_report.hh"
#include "BKE_scene.hh"
#include "BKE_screen.hh"

#include "BLT_translation.hh"

#include "WM_api.hh"
#include "WM_message.hh"
#include "WM_toolsystem.hh"

#include "ED_curves.hh"
#include "ED_curves_sculpt.hh"
#include "ED_object.hh"
#include "ED_paint.hh"
#include "ED_screen.hh"
#include "ED_space_api.hh"
#include "ED_view3d.hh"

#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_query.hh"
#include "DEG_physics_mesh.hh"

#include "GEO_reverse_uv_sampler.hh"

#include "DNA_brush_types.h"
#include "DNA_curves_types.h"
#include "DNA_mesh_types.h"
#include "DNA_modifier_types.h"
#include "DNA_pointcache_types.h"
#include "DNA_screen_types.h"
#include "DNA_windowmanager_types.h"

#include "RNA_access.hh"
#include "RNA_define.hh"
#include "RNA_enum_types.hh"

#include "../paint_intern.hh"
#include "sculpt_intern.hh"

#include "UI_interface.hh"
#include "UI_interface_layout.hh"
#include "UI_resources.hh"

#include "GPU_immediate.hh"
#include "GPU_immediate_util.hh"
#include "GPU_matrix.hh"
#include "GPU_state.hh"

namespace blender {

namespace ed::sculpt_paint {

/* -------------------------------------------------------------------- */
/** \name Poll Functions
 * \{ */

bool curves_sculpt_poll(bContext *C)
{
  const Object *ob = CTX_data_active_object(C);
  return ob && ob->mode & OB_MODE_SCULPT_CURVES;
}

bool curves_sculpt_poll_view3d(bContext *C)
{
  if (!curves_sculpt_poll(C)) {
    return false;
  }
  if (CTX_wm_region_view3d(C) == nullptr) {
    return false;
  }
  return true;
}

/** \} */

/* -------------------------------------------------------------------- */
/** \name Brush Stroke Operator
 * \{ */

float brush_radius_factor(const Brush &brush, const StrokeExtension &stroke_extension)
{
  if (BKE_brush_use_size_pressure(&brush)) {
    return BKE_curvemapping_evaluateF(brush.curve_size, 0, stroke_extension.pressure);
  }
  return 1.0f;
}

float brush_radius_get(const Paint &paint,
                       const Brush &brush,
                       const StrokeExtension &stroke_extension)
{
  return BKE_brush_radius_get(&paint, &brush) * brush_radius_factor(brush, stroke_extension);
}

float brush_strength_factor(const Brush &brush, const StrokeExtension &stroke_extension)
{
  if (BKE_brush_use_alpha_pressure(&brush)) {
    return BKE_curvemapping_evaluateF(brush.curve_strength, 0, stroke_extension.pressure);
  }
  return 1.0f;
}

float brush_strength_get(const Paint &paint,
                         const Brush &brush,
                         const StrokeExtension &stroke_extension)
{
  return BKE_brush_alpha_get(&paint, &brush) * brush_strength_factor(brush, stroke_extension);
}

static std::unique_ptr<CurvesSculptStrokeOperation> start_brush_operation(
    wmOperator &op,
    Scene &scene,
    Depsgraph &depsgraph,
    ARegion &region,
    View3D &v3d,
    const Object &object,
    const StrokeExtension &stroke_start)
{
  const auto mode = BrushStrokeMode(RNA_enum_get(op.ptr, "mode"));
  const auto brush_switch_mode = BrushSwitchMode(RNA_enum_get(op.ptr, "brush_toggle"));

  const CurvesSculpt &curves_sculpt = *scene.toolsettings->curves_sculpt;
  const Brush &brush = *BKE_paint_brush_for_read(&curves_sculpt.paint);
  const eBrushCurvesSculptType brush_type = eBrushCurvesSculptType(brush.curves_sculpt_brush_type);
  if (brush_switch_mode == BrushSwitchMode::Smooth) {
    if (brush_type == CURVES_SCULPT_BRUSH_TYPE_SELECTION_PAINT) {
      /* The selection brush uses the BrushSwitchMode::Smooth mode to indicate that the
       * current selection should be added to. It should not toggle to the smooth brush itself. */
    }
    else {
      return new_smooth_operation();
    }
  }

  switch (brush_type) {
    case CURVES_SCULPT_BRUSH_TYPE_COMB:
      return new_comb_operation();
    case CURVES_SCULPT_BRUSH_TYPE_DELETE:
      return new_delete_operation();
    case CURVES_SCULPT_BRUSH_TYPE_SNAKE_HOOK:
      return new_snake_hook_operation();
    case CURVES_SCULPT_BRUSH_TYPE_ADD:
      return new_add_operation();
    case CURVES_SCULPT_BRUSH_TYPE_GROW_SHRINK:
      return new_grow_shrink_operation(mode, scene);
    case CURVES_SCULPT_BRUSH_TYPE_SELECTION_PAINT:
      return new_selection_paint_operation(mode, brush_switch_mode, scene);
    case CURVES_SCULPT_BRUSH_TYPE_PINCH:
      return new_pinch_operation(mode, scene);
    case CURVES_SCULPT_BRUSH_TYPE_SMOOTH:
      return new_smooth_operation();
    case CURVES_SCULPT_BRUSH_TYPE_PUFF:
      return new_puff_operation();
    case CURVES_SCULPT_BRUSH_TYPE_DENSITY:
      return new_density_operation(mode, scene, depsgraph, region, v3d, object, stroke_start);
    case CURVES_SCULPT_BRUSH_TYPE_SLIDE:
      return new_slide_operation();
    case CURVES_SCULPT_BRUSH_TYPE_CUT:
      return new_cut_operation();
  }
  BLI_assert_unreachable();
  return {};
}

static void groom_end(Paint &paint);

static void groom_guides_only(Object &object, bke::GroomPreview &preview, const bool enable)
{
  if (preview.guides_only == enable) {
    return;
  }
  const ModifierData *strand = BKE_modifiers_findby_type(&object, eModifierType_Strand);
  if (strand && strand->next) {
    preview.guides_only = enable;
    DEG_id_tag_update(&object.id, ID_RECALC_GEOMETRY);
  }
}

struct SculptCurvesBrushStroke final : public PaintStroke {
  SculptCurvesBrushStroke(bContext *C, wmOperator *op, const wmEvent *event, const bool physical)
      : PaintStroke(C, op, event, PaintMode::SculptCurves), physical(physical)
  {
  }

  const bool physical;
  std::optional<float3> get_location(float2 mouse, bool force_original) override;
  bool test_start(wmOperator *op, float2 mouse) override;
  void redraw(bool final) override;
  bool test_cancel() override;
  void update_step(wmOperator *op, const StrokeStep &stroke_step) override;
  void done(bool is_cancel, bool stroke_started) override;

 private:
  std::unique_ptr<CurvesSculptStrokeOperation> operation_;
};

std::optional<float3> SculptCurvesBrushStroke::get_location(const float2 mouse,
                                                            bool /*force_original*/)
{
  return float3(mouse.x, mouse.y, 0.0f);
}

bool SculptCurvesBrushStroke::test_start(wmOperator * /*op*/, const float2 /*mouse*/)
{
  return true;
}

void SculptCurvesBrushStroke::update_step(wmOperator *op, const StrokeStep &stroke_step)
{
  if (physical && paint->runtime->physical_groom) {
    groom_guides_only(*object, *paint->runtime->physical_groom, true);
  }
  StrokeExtension stroke_extension;
  stroke_extension.mouse_position = stroke_step.mouse;
  stroke_extension.pressure = stroke_step.pressure;
  stroke_extension.reports = op->reports;

  if (!operation_) {
    stroke_extension.is_first = true;
    operation_ = physical ? new_physical_comb_operation() :
                            start_brush_operation(*op,
                                                  *this->vc.scene,
                                                  *this->vc.depsgraph,
                                                  *this->vc.region,
                                                  *this->vc.v3d,
                                                  *this->object,
                                                  stroke_extension);
  }
  else {
    stroke_extension.is_first = false;
  }

  if (operation_) {
    operation_->on_stroke_extended(*this, stroke_extension);
  }
}

void SculptCurvesBrushStroke::redraw(bool /*final*/) {}
bool SculptCurvesBrushStroke::test_cancel()
{
  return false;
}

void SculptCurvesBrushStroke::done(const bool /*is_cancel*/, bool /*stroke_started*/)
{
  if (physical && paint->runtime->physical_groom) {
    groom_guides_only(*object, *paint->runtime->physical_groom, false);
    paint->runtime->physical_groom->finish_stroke();
  }
}

static wmOperatorStatus sculpt_curves_stroke_invoke(bContext *C,
                                                    wmOperator *op,
                                                    const wmEvent *event)
{
  Scene *scene = CTX_data_scene(C);
  Paint *paint = BKE_paint_get_active_from_paintmode(scene, PaintMode::SculptCurves);
  const Object *ob = CTX_data_active_object(C);
  const Brush *brush = paint ? BKE_paint_brush_for_read(paint) : nullptr;
  if (brush == nullptr) {
    return OPERATOR_CANCELLED;
  }
  const bool physical = paint->runtime && ob && paint->runtime->physical_groom &&
                        paint->runtime->physical_groom->object_uid == ob->id.session_uid;
  if (physical &&
      (brush->curves_sculpt_brush_type != CURVES_SCULPT_BRUSH_TYPE_COMB ||
       BrushSwitchMode(RNA_enum_get(op->ptr, "brush_toggle")) == BrushSwitchMode::Smooth))
  {
    BKE_report(op->reports, RPT_WARNING, "Use Comb or exit Physical Groom to use other brushes");
    return OPERATOR_CANCELLED;
  }

  SculptCurvesBrushStroke *op_data = MEM_new<SculptCurvesBrushStroke>(
      __func__, C, op, event, physical);
  op->customdata = op_data;

  const wmOperatorStatus retval = op->type->modal(C, op, event);
  OPERATOR_RETVAL_CHECK(retval);

  if (retval == OPERATOR_CANCELLED) {
    return retval;
  }
  if (retval == OPERATOR_FINISHED) {
    if (op->customdata != nullptr) {
      op_data->finish(C);
      MEM_delete(op_data);
    }
    return OPERATOR_FINISHED;
  }

  WM_event_add_modal_handler(C, op);
  return OPERATOR_RUNNING_MODAL;
}

static wmOperatorStatus sculpt_curves_stroke_modal(bContext *C,
                                                   wmOperator *op,
                                                   const wmEvent *event)
{
  SculptCurvesBrushStroke *op_data = static_cast<SculptCurvesBrushStroke *>(op->customdata);
  /* The paint modal keymap translates Esc while the pen is down. Finish the
   * stroke before freeing its preview, without invoking ordinary sculpt undo. */
  if (op_data->physical &&
      (event->type == EVT_ESCKEY ||
       (event->type == EVT_MODAL_MAP && event->val == PAINT_STROKE_MODAL_CANCEL)))
  {
    op_data->cancel(C);
    groom_end(*op_data->paint);
    MEM_delete(op_data);
    op->customdata = nullptr;
    WM_event_add_notifier(C, NC_SCENE | ND_TOOLSETTINGS, nullptr);
    return OPERATOR_CANCELLED;
  }
  wmOperatorStatus retval = op_data->modal(C, op, event);
  if (ELEM(retval, OPERATOR_FINISHED, OPERATOR_CANCELLED)) {
    /* A preview stroke must not register an undo step for unchanged source data. */
    if (op_data->physical) {
      retval = OPERATOR_CANCELLED;
    }
    MEM_delete(op_data);
    op->customdata = nullptr;
  }
  return retval;
}

static void sculpt_curves_stroke_cancel(bContext *C, wmOperator *op)
{
  if (op->customdata != nullptr) {
    SculptCurvesBrushStroke *op_data = static_cast<SculptCurvesBrushStroke *>(op->customdata);
    op_data->cancel(C);
    MEM_delete(op_data);
  }
}

static void SCULPT_CURVES_OT_brush_stroke(wmOperatorType *ot)
{
  ot->name = "Stroke Curves Sculpt";
  ot->idname = "SCULPT_CURVES_OT_brush_stroke";
  ot->description = "Sculpt curves using a brush";

  ot->invoke = sculpt_curves_stroke_invoke;
  ot->modal = sculpt_curves_stroke_modal;
  ot->cancel = sculpt_curves_stroke_cancel;

  ot->flag = OPTYPE_REGISTER | OPTYPE_UNDO;

  paint_stroke_operator_properties(ot);
}

/** \} */

/* -------------------------------------------------------------------- */
/** \name Physical Groom
 * \{ */

/* Equal point counts alone do not rule out reordered guides. Follow the active geometry
 * connection, accepting only operations known to preserve point and curve indices. */
static bool groom_nodes_preserve_guides(const bNodeTree &tree,
                                        bool &r_deforms_surface,
                                        const bool require_inverse = false)
{
  tree.ensure_topology_cache();
  const bNode *node = tree.group_output_node();
  if (!node || tree.has_available_link_cycle()) {
    return false;
  }
  while (!node->input_sockets().is_empty()) {
    const bNodeSocket &input = node->input_socket(0);
    if (input.type != SOCK_GEOMETRY || input.logically_linked_sockets().size() != 1) {
      return false;
    }
    node = &input.logically_linked_sockets().first()->owner_node();
    if (node->is_group_input()) {
      return true;
    }
    switch (node->type_legacy) {
      case GEO_NODE_DEFORM_CURVES_ON_SURFACE:
        if (require_inverse && r_deforms_surface) {
          return false;
        }
        r_deforms_surface = true;
        break;
      case GEO_NODE_SET_POSITION:
      case GEO_NODE_TRANSFORM_GEOMETRY:
        if (require_inverse) {
          return false;
        }
        break;
      case GEO_NODE_SET_CURVE_RADIUS:
      case GEO_NODE_SET_CURVE_TILT:
      case GEO_NODE_SET_MATERIAL:
        break;
      default:
        return false;
    }
  }
  return false;
}

static bool groom_surface_valid(const Curves &guides, Depsgraph &graph, ReportList *reports)
{
  const Object *surface = guides.surface;
  const auto roots = guides.geometry.wrap().surface_uv_coords();
  if (!surface || surface->type != OB_MESH || !guides.surface_uv_map || !roots) {
    BKE_report(reports, RPT_ERROR, "Bind the guides to a mesh with a surface UV map");
    return false;
  }
  const Object *evaluated = DEG_get_evaluated(&graph, surface);
  const Mesh *original = id_cast<const Mesh *>(surface->data);
  const Mesh *deformed = evaluated ? BKE_object_get_evaluated_mesh(evaluated) : nullptr;
  if (!deformed || !deformed->attributes().contains("rest_position")) {
    BKE_report(reports, RPT_ERROR, "Enable the rest position attribute on the guide surface");
    return false;
  }
  for (const Mesh *mesh : {original, deformed}) {
    const auto uv_map = mesh->attributes().lookup<float2>(guides.surface_uv_map,
                                                          bke::AttrDomain::Corner);
    if (!uv_map || mesh->faces_num == 0) {
      BKE_reportf(reports, RPT_ERROR, "Missing surface UV map '%s'", guides.surface_uv_map);
      return false;
    }
    const VArraySpan<float2> uvs(*uv_map);
    const geometry::ReverseUVSampler sampler(uvs, mesh->corner_tris());
    for (const int i : roots->index_range()) {
      const float2 uv = (*roots)[i];
      if (!std::isfinite(uv.x) || !std::isfinite(uv.y) ||
          sampler.sample(uv).type != geometry::ReverseUVSampler::ResultType::Ok)
      {
        BKE_reportf(reports, RPT_ERROR, "Guide %d has an invalid or ambiguous surface UV", i + 1);
        return false;
      }
    }
  }
  return true;
}

static bool groom_validate(bContext *C, Object &ob, ReportList *reports)
{
  Main &bmain = *CTX_data_main(C);
  if (!BKE_id_is_editable(&bmain, &ob.id) || !curves::object_has_editable_curves(bmain, ob)) {
    BKE_report(reports, RPT_ERROR, "Physical Groom requires editable hair guides");
    return false;
  }
  const Curves &guides = *id_cast<const Curves *>(ob.data);
  const CurvesGeometry &curves = guides.geometry.wrap();
  if (curves.curves_num() == 0) {
    BKE_report(reports, RPT_ERROR, "Add hair guides before starting Physical Groom");
    return false;
  }
  const OffsetIndices points = curves.points_by_curve();
  const VArray<bool> cyclic = curves.cyclic();
  for (const int i : curves.curves_range()) {
    /* Strand holds the first two points at the root. */
    if (cyclic[i] || points[i].size() < 3) {
      BKE_reportf(reports, RPT_ERROR, "Guide %d must be open with at least three points", i + 1);
      return false;
    }
  }

  ModifierData *strand = BKE_modifiers_findby_type(&ob, eModifierType_Strand);
  if (!strand) {
    BKE_report(reports, RPT_ERROR, "Add Strand before starting Physical Groom");
    return false;
  }
  const Scene *scene = CTX_data_scene(C);
  if (!BKE_modifier_is_enabled(scene, strand, eModifierMode_Realtime)) {
    BKE_reportf(reports, RPT_ERROR, "Enable '%s' in the viewport", strand->name);
    return false;
  }

  bool before_strand = true;
  bool needs_surface = false;
  for (ModifierData &md : ob.modifiers) {
    if (&md == strand) {
      before_strand = false;
      continue;
    }
    if (!BKE_modifier_is_enabled(scene, &md, eModifierMode_Realtime)) {
      continue;
    }
    bool preserves_guides = BKE_modifier_is_same_topology(&md);
    bool deforms_surface = false;
    if (md.type == eModifierType_Nodes) {
      const auto &nodes = reinterpret_cast<const NodesModifierData &>(md);
      preserves_guides = nodes.node_group &&
                         groom_nodes_preserve_guides(*nodes.node_group, deforms_surface);
    }
    if (before_strand && !preserves_guides) {
      BKE_reportf(reports,
                  RPT_ERROR,
                  "Cannot verify guide order through '%s'. Move it after '%s' or disable it",
                  md.name,
                  strand->name);
      return false;
    }
    if (!before_strand && deforms_surface) {
      BKE_reportf(reports,
                  RPT_ERROR,
                  "Move surface deformation '%s' before '%s'",
                  md.name,
                  strand->name);
      return false;
    }
    needs_surface |= deforms_surface;
  }

  Depsgraph &graph = *CTX_data_ensure_evaluated_depsgraph(C);
  if (needs_surface && !groom_surface_valid(guides, graph, reports)) {
    return false;
  }
  /* Use the actual input to Strand. The final object can contain generated children. */
  const Object *evaluated = DEG_get_evaluated(&graph, &ob);
  const PhysicsGeometryInput *stage = evaluated ? DEG_physics_input(graph, *evaluated) : nullptr;
  const Curves *input = stage && stage->geometry ? stage->geometry->get_curves() : nullptr;
  if (!input || stage->cut_uid != strand->persistent_uid ||
      input->geometry.wrap().offsets() != curves.offsets())
  {
    BKE_reportf(reports,
                RPT_ERROR,
                "Cannot match the guides entering '%s' to editable curves",
                strand->name);
    return false;
  }
  return true;
}

/* Redraw from the private snapshot, without tagging geometry or advancing the scene. */
static void groom_draw(const bContext *C, ARegion * /*region*/, void *data)
{
  const Scene &scene = *CTX_data_scene(C);
  const Object *ob = CTX_data_active_object(C);
  const CurvesSculpt *settings = scene.toolsettings->curves_sculpt;
  if (!ob || ob->mode != OB_MODE_SCULPT_CURVES || !settings || !settings->paint.runtime) {
    return;
  }
  const auto *preview = settings->paint.runtime->physical_groom.get();
  if (!preview || preview != data || preview->object_uid != ob->id.session_uid ||
      preview->scene_frame != BKE_scene_frame_get(&scene))
  {
    return;
  }

  const OffsetIndices curves(preview->offsets.as_span());
  const GPUDepthTest depth = GPU_depth_test_get();
  GPU_depth_test(GPU_DEPTH_LESS_EQUAL);
  const uint pos = GPU_vertformat_attr_add(
      immVertexFormat(), "pos", gpu::VertAttrType::SFLOAT_32_32_32);
  immBindBuiltinProgram(GPU_SHADER_3D_UNIFORM_COLOR);
  for (const bool affected : {false, true}) {
    int segments = 0;
    for (const int c : curves.index_range()) {
      if (preview->affected(c) == affected) {
        segments += curves[c].size() - 1;
      }
    }
    if (!segments) {
      continue;
    }
    immUniformThemeColor(affected ? TH_ACTIVE : TH_SELECT);
    immBegin(GPU_PRIM_LINES, 2 * segments);
    for (const int curve : curves.index_range()) {
      if (preview->affected(curve) != affected) {
        continue;
      }
      for (const int i : curves[curve].drop_back(1)) {
        immVertex3fv(pos, preview->positions[i]);
        immVertex3fv(pos, preview->positions[i + 1]);
      }
    }
    immEnd();
  }
  GPU_point_size(4);
  immUniformColor3f(0.2f, 0.9f, 0.5f);
  immBegin(GPU_PRIM_POINTS, curves.size());
  for (const int c : curves.index_range()) {
    immVertex3fv(pos, preview->positions[curves[c].first()]);
  }
  immEnd();
  if (const int count = preview->pinned.as_span().count(true)) {
    GPU_point_size(7);
    immUniformColor3f(1, 0.2f, 0.5f);
    immBegin(GPU_PRIM_POINTS, count);
    for (const int i : preview->pinned.index_range()) {
      if (preview->pinned[i]) {
        immVertex3fv(pos, preview->positions[i]);
      }
    }
    immEnd();
  }
  GPU_point_size(1);
  immUnbindProgram();
  GPU_depth_test(depth);
}

struct GroomTimer {
  unsigned int scene_uid;
  double last_update;
  void *draw_handle;
};

static ARegionType *groom_region_type()
{
  const SpaceType *space = BKE_spacetype_from_id(SPACE_VIEW3D);
  return space ? BKE_regiontype_from_id(space, RGN_TYPE_WINDOW) : nullptr;
}

static void groom_timer_free(uintptr_t /*id*/, void *data)
{
  auto *timer = static_cast<GroomTimer *>(data);
  if (ARegionType *type = groom_region_type()) {
    ED_region_draw_cb_exit(type, timer->draw_handle);
  }
  MEM_delete(timer);
}

static constexpr double groom_interval = 1.0 / 60.0;

static Vector<int, 8> groom_input_modifiers(const Object &ob)
{
  Vector<int, 8> uids;
  for (const ModifierData &md : ob.modifiers) {
    if (md.mode & eModifierMode_Realtime) {
      uids.append(md.persistent_uid);
    }
    if (md.type == eModifierType_Strand) {
      break;
    }
  }
  return uids;
}

/* Selection remains editable. The stored point correspondence and world-space
 * binding become stale if the source geometry, transform or Strand is replaced. */
static bool groom_source_matches(const bke::GroomPreview &preview, const Object &ob)
{
  if (ob.id.session_uid != preview.object_uid || ob.type != OB_CURVES || !ob.data ||
      ob.data->session_uid != preview.data_uid || ob.object_to_world() != preview.object_to_world)
  {
    return false;
  }
  const Curves &guides = *id_cast<const Curves *>(ob.data);
  const CurvesGeometry &curves = guides.geometry.wrap();
  return (guides.surface ? guides.surface->id.session_uid : 0) == preview.surface_uid &&
         (guides.surface_uv_map ? guides.surface_uv_map : "") == preview.surface_uv_map &&
         curves.surface_uv_coords().value_or(Span<float2>()) == preview.root_uvs.as_span() &&
         groom_input_modifiers(ob).as_span() == preview.modifier_uids.as_span() &&
         curves.offsets() == preview.offsets.as_span() &&
         curves.positions() == preview.source.as_span();
}

static void groom_restore_children(bke::GroomPreview &preview)
{
  if (preview.guides_only) {
    for (Object &object : G_MAIN->objects) {
      if (object.id.session_uid == preview.object_uid) {
        groom_guides_only(object, preview, false);
        break;
      }
    }
  }
}

static double groom_tick(const uintptr_t id, void *data)
{
  auto &timer = *static_cast<GroomTimer *>(data);
  /* File loads, undo and deletion can replace IDs between callbacks. Never pin those IDs. */
  for (Scene &scene : G_MAIN->scenes) {
    if (scene.id.session_uid != timer.scene_uid) {
      continue;
    }
    CurvesSculpt *settings = scene.toolsettings->curves_sculpt;
    if (!settings || !settings->paint.runtime) {
      return -1;
    }
    auto &preview = settings->paint.runtime->physical_groom;
    if (!preview || uintptr_t(preview.get()) != id) {
      return -1;
    }
    wmWindowManager *wm = G_MAIN->wm.first();
    if (wm && !ED_screen_animation_playing(wm) && BKE_scene_frame_get(&scene) == preview->scene_frame) {
      for (wmWindow &win : wm->windows) {
        if (WM_window_get_active_scene(&win) != &scene) {
          continue;
        }
        ViewLayer *layer = WM_window_get_active_view_layer(&win);
        BKE_view_layer_synced_ensure(*G_MAIN, &scene, layer);
        const Object *ob = BKE_view_layer_active_object_get(layer);
        if (ob && ob->id.session_uid == preview->object_uid && ob->mode == OB_MODE_SCULPT_CURVES) {
          if (!groom_source_matches(*preview, *ob)) {
            break;
          }
          const auto state = preview->state;
          const double now = BLI_time_now_seconds();
          /* Do not compound slow redraws by running four dense solves per redraw. */
          const double elapsed = now - timer.last_update;
          if (preview->advance(preview->source.size() >= 1600 ? std::min(elapsed, 1.0 / 60) :
                                                               elapsed)) {
            WM_main_add_notifier(NC_SPACE | ND_SPACE_VIEW3D, nullptr);
          }
          if (state != preview->state) {
            WM_main_add_notifier(NC_SCENE | ND_TOOLSETTINGS, nullptr);
          }
          timer.last_update = now;
          return groom_interval;
        }
      }
    }
    groom_restore_children(*preview);
    preview.reset();
    WM_main_add_notifier(NC_SCENE | ND_TOOLSETTINGS, nullptr);
    break;
  }
  return -1;
}

static void groom_end(Paint &paint)
{
  auto &preview = paint.runtime->physical_groom;
  if (preview) {
    groom_restore_children(*preview);
    BLI_timer_unregister(uintptr_t(preview.get()));
    preview.reset();
  }
}

/* Undo can reuse both the old scene and object IDs. Drop transient state before
 * the undo system swaps datablocks, even when the preview is already held. */
static void groom_before_undo(Main *bmain, PointerRNA **, int, void *)
{
  for (Scene &scene : bmain->scenes) {
    CurvesSculpt *settings = scene.toolsettings->curves_sculpt;
    if (settings && settings->paint.runtime) {
      groom_end(settings->paint);
    }
  }
}

static bool groom_active(bContext *C)
{
  if (!curves_sculpt_poll(C)) {
    return false;
  }
  const auto *settings = CTX_data_scene(C)->toolsettings->curves_sculpt;
  return settings && settings->paint.runtime && settings->paint.runtime->physical_groom &&
         settings->paint.runtime->physical_groom->object_uid ==
             CTX_data_active_object(C)->id.session_uid;
}

static bke::GroomPreview *groom_checked_preview(bContext *C)
{
  Scene &scene = *CTX_data_scene(C);
  Paint &paint = scene.toolsettings->curves_sculpt->paint;
  auto &preview = paint.runtime->physical_groom;
  if (!preview || preview->scene_frame != BKE_scene_frame_get(&scene) ||
      !groom_source_matches(*preview, *CTX_data_active_object(C)))
  {
    groom_end(paint);
    WM_event_add_notifier(C, NC_SCENE | ND_TOOLSETTINGS, nullptr);
    return nullptr;
  }
  return preview.get();
}

static void SCULPT_CURVES_OT_physical_groom_settle(wmOperatorType *ot)
{
  ot->name = "Settle";
  ot->idname = "SCULPT_CURVES_OT_physical_groom_settle";
  ot->description =
      "Release the brush and simulate until the guides slow down or three simulated seconds pass";
  ot->poll = [](bContext *C) {
    return groom_active(C) &&
           CTX_data_scene(C)->toolsettings->curves_sculpt->paint.runtime->physical_groom->state !=
               bke::GroomPreview::State::Settling;
  };
  ot->exec = [](bContext *C, wmOperator *) {
    auto *preview = groom_checked_preview(C);
    if (!preview) {
      return OPERATOR_CANCELLED;
    }
    preview->settle();
    WM_event_add_notifier(C, NC_SCENE | ND_TOOLSETTINGS, nullptr);
    return OPERATOR_FINISHED;
  };
}

static void SCULPT_CURVES_OT_physical_groom_reset(wmOperatorType *ot)
{
  ot->name = "Reset Preview";
  ot->idname = "SCULPT_CURVES_OT_physical_groom_reset";
  ot->description = "Restore the guides to their pose when Physical Groom started";
  ot->poll = groom_active;
  ot->exec = [](bContext *C, wmOperator *) {
    auto *preview = groom_checked_preview(C);
    if (!preview) {
      return OPERATOR_CANCELLED;
    }
    preview->reset_preview();
    WM_event_add_notifier(C, NC_SCENE | ND_TOOLSETTINGS, nullptr);
    return OPERATOR_FINISHED;
  };
}

/* Store the first authored positions on the source Curves ID. The attribute follows
 * ordinary file saves, undo and data duplication without serializing a preview world. */
static constexpr char groom_base[] = ".groom_base_position";

static wmOperatorStatus groom_commit(bContext *C, wmOperator *op, const bool restore, const char *pin_mask = nullptr)
{
  bke::GroomPreview *preview = groom_checked_preview(C);
  if (!preview) {
    return OPERATOR_CANCELLED;
  }
  Object &ob = *CTX_data_active_object(C);
  Scene &scene = *CTX_data_scene(C);
  Curves &guides = *id_cast<Curves *>(ob.data);
  CurvesGeometry &curves = guides.geometry.wrap();
  PhysicsGroup *group = BKE_scene_physics_group_for_object(scene, ob);
  if (!group || !group->cache || !group->cache->active ||
      !BKE_scene_physics_group_is_enabled(scene, *group))
  {
    BKE_report(op->reports, RPT_ERROR, "Enable the Strand simulation group first");
    return OPERATOR_CANCELLED;
  }
  const PointCache &cache = *group->cache->active;
  if ((cache.flag & (PTCACHE_BAKED | PTCACHE_BAKING | PTCACHE_EXTERNAL)) ||
      cache.physics_rebake != PHYS_REBAKE_NONE)
  {
    BKE_report(
        op->reports,
        RPT_ERROR,
        "Protected cache. Choose an unbaked local cache or free the bake in Physics Properties");
    return OPERATOR_CANCELLED;
  }
  const int start = group->overrides & PHYS_GROUP_RANGE ? cache.startframe :
                                                          scene.physics_settings.frame_start;
  if (preview->scene_frame != start) {
    BKE_reportf(
        op->reports, RPT_ERROR, "Start Physical Groom at the simulation rest frame (%d)", start);
    return OPERATOR_CANCELLED;
  }
  if (ID_REAL_USERS(&guides.id) > 1) {
    BKE_report(
        op->reports, RPT_ERROR, "Make the hair data single-user before changing its rest shape");
    return OPERATOR_CANCELLED;
  }
  if (!groom_validate(C, ob, op->reports)) {
    return OPERATOR_CANCELLED;
  }

  if (pin_mask) {
    Array<float> mask(curves.points_num(), 0.0f);
    const auto selection = curves.attributes().lookup_or_default<float>(
        ".selection", bke::AttrDomain::Point, 1.0f);
    for (const int i : curves.points_range()) {
      mask[i] = preview->pinned[i] && selection.varray[i] > 0.0f ? 1.0f : 0.0f;
    }
    if (!mask.as_span().contains(1.0f) ||
        !curves.attributes_for_write().add<float>(
            pin_mask, bke::AttrDomain::Point, bke::AttributeInitVArray(VArray<float>::from_span(mask))))
    {
      BKE_report(op->reports, RPT_ERROR, "Pin selected guide points before creating a clip");
      return OPERATOR_CANCELLED;
    }
    DEG_id_tag_update(&guides.id, ID_RECALC_GEOMETRY);
    return OPERATOR_FINISHED;
  }

  /* Only the rigid per-root transform from Deform Curves on Surface is supported.
   * Equal positions alone cannot establish the inverse of an arbitrary node graph. */
  bool surface = false;
  for (const ModifierData &md : ob.modifiers) {
    if (md.type == eModifierType_Strand) {
      break;
    }
    if (!(md.mode & eModifierMode_Realtime)) {
      continue;
    }
    if (md.type != eModifierType_Nodes ||
        !reinterpret_cast<const NodesModifierData &>(md).node_group ||
        !groom_nodes_preserve_guides(
            *reinterpret_cast<const NodesModifierData &>(md).node_group, surface, true))
    {
      BKE_reportf(
          op->reports, RPT_ERROR, "Cannot verify the inverse of '%s' before Strand", md.name);
      return OPERATOR_CANCELLED;
    }
  }

  auto attributes = curves.attributes_for_write();
  const auto meta = attributes.lookup_meta_data(groom_base);
  if (meta && (meta->data_type != bke::AttrType::Float3 || meta->domain != bke::AttrDomain::Point))
  {
    BKE_report(op->reports, RPT_ERROR, "Incompatible groom base attribute");
    return OPERATOR_CANCELLED;
  }
  Array<float3> staged(curves.points_num());
  if (restore) {
    const auto base = attributes.lookup<float3>(groom_base);
    if (!base) {
      BKE_report(op->reports, RPT_ERROR, "No original groom has been saved");
      return OPERATOR_CANCELLED;
    }
    base.varray.materialize(staged);
    for (const float3 &position : staged) {
      if (!std::isfinite(math::length_squared(position))) {
        BKE_report(op->reports, RPT_ERROR, "Invalid position in the saved groom base");
        return OPERATOR_CANCELLED;
      }
    }
    /* Topology changes need a real correspondence map, not an index guess. */
    const OffsetIndices ranges = curves.points_by_curve();
    for (const int curve : curves.curves_range()) {
      const int i = ranges[curve].first();
      if (staged[i] != preview->source[i] || staged[i + 1] != preview->source[i + 1]) {
        BKE_report(op->reports, RPT_ERROR, "Guide roots no longer match the saved base");
        return OPERATOR_CANCELLED;
      }
    }
  }
  else {
    if (preview->state == bke::GroomPreview::State::Settling) {
      BKE_report(op->reports, RPT_ERROR, "Wait for the guides to settle before applying");
      return OPERATOR_CANCELLED;
    }
    if (const char *error = preview->style_positions(
            *CTX_data_depsgraph_pointer(C), ob, surface, staged))
    {
      BKE_report(op->reports, RPT_ERROR, error);
      return OPERATOR_CANCELLED;
    }
    if (!meta && !attributes.add<float3>(
                     groom_base,
                     bke::AttrDomain::Point,
                     bke::AttributeInitVArray(VArray<float3>::from_span(preview->source))))
    {
      BKE_report(op->reports, RPT_ERROR, "Cannot save the original groom");
      return OPERATOR_CANCELLED;
    }
  }

  curves.positions_for_write().copy_from(staged);
  curves.tag_positions_changed();
  groom_end(scene.toolsettings->curves_sculpt->paint);
  /* The solver rebuilds from changed rest positions at the start frame. Let that
   * path clear the active cache once. Never clear a stored bake from an editor. */
  for (PointCache &slot : group->cache->slots) {
    if (!(slot.flag & (PTCACHE_BAKED | PTCACHE_BAKING | PTCACHE_EXTERNAL))) {
      slot.flag |= PTCACHE_OUTDATED;
    }
  }
  BKE_scene_physics_source_changed(scene, *group);
  DEG_id_tag_update(&guides.id, ID_RECALC_GEOMETRY);
  WM_event_add_notifier(C, NC_GEOM | ND_DATA, &guides);
  WM_event_add_notifier(C, NC_SCENE | ND_TOOLSETTINGS, nullptr);
  return OPERATOR_FINISHED;
}

static void SCULPT_CURVES_OT_physical_groom_apply(wmOperatorType *ot)
{
  ot->name = "Apply Style";
  ot->idname = "SCULPT_CURVES_OT_physical_groom_apply";
  ot->description =
      "Save the last combed shape per guide without passive motion and keep the original base";
  ot->poll = groom_active;
  ot->exec = [](bContext *C, wmOperator *op) { return groom_commit(C, op, false); };
  ot->flag = OPTYPE_UNDO;
}

static void SCULPT_CURVES_OT_physical_groom_restore(wmOperatorType *ot)
{
  ot->name = "Restore Base";
  ot->idname = "SCULPT_CURVES_OT_physical_groom_restore";
  ot->description =
      "Replace the styled guides with the original groom saved before the first Apply Style";
  ot->poll = groom_active;
  ot->exec = [](bContext *C, wmOperator *op) { return groom_commit(C, op, true); };
  ot->flag = OPTYPE_UNDO;
}

static void SCULPT_CURVES_OT_groom_store_pins(wmOperatorType *ot)
{
  ot->name = "Store Groom Pins";
  ot->idname = "SCULPT_CURVES_OT_groom_store_pins";
  ot->poll = groom_active;
  ot->flag = OPTYPE_INTERNAL | OPTYPE_UNDO;
  ot->exec = [](bContext *C, wmOperator *op) {
    char name[64];
    RNA_string_get(op->ptr, "mask", name);
    return groom_commit(C, op, false, name);
  };
  RNA_def_string(ot->srna, "mask", ".groom_pin", 64, "Mask", "");
}

static void SCULPT_CURVES_OT_groom_tool(wmOperatorType *ot)
{
  static const EnumPropertyItem items[] = {
      {0, "COMB", 0, "Comb", "Sweep along visible guides"},
      {1, "GRAB", 0, "Grab", "Drag the original brush footprint"},
      {2, "PIN", 0, "Pin", "Brush over points to hold them in place"},
      {3, "RELEASE", 0, "Release", "Fade brushed pins away"},
      {4, "RELAX", 0, "Relax", "Ease local bends"},
      {5, "PART", 0, "Part", "Separate locks on either side of the stroke"},
      {6, "CLUMP", 0, "Clump", "Gather hair without changing permanent clump groups"},
      {7, "FLUFF", 0, "Fluff", "Fan locks away from the brush center"},
      {8, "FLATTEN", 0, "Flatten", "Press locks toward the brush plane"},
      {9, "SMOOTH", 0, "Smooth", "Smooth along each guide"},
      {0, nullptr, 0, nullptr, nullptr},
  };
  ot->name = "Groom Brush";
  ot->idname = "SCULPT_CURVES_OT_groom_tool";
  ot->poll = groom_active;
  ot->exec = [](bContext *C, wmOperator *op) {
    if (auto *preview = groom_checked_preview(C)) {
      preview->finish_stroke();
      preview->tool = bke::GroomTool(RNA_enum_get(op->ptr, "tool"));
      WM_event_add_notifier(C, NC_SCENE | ND_TOOLSETTINGS, nullptr);
      return OPERATOR_FINISHED;
    }
    return OPERATOR_CANCELLED;
  };
  RNA_def_enum(ot->srna, "tool", items, 0, "Brush", "");
}

static void SCULPT_CURVES_OT_physical_groom_history(wmOperatorType *ot)
{
  ot->name = "Groom Stroke History";
  ot->idname = "SCULPT_CURVES_OT_physical_groom_history";
  ot->description = "Undo or redo one stroke in the private preview";
  ot->poll = groom_active;
  ot->exec = [](bContext *C, wmOperator *op) {
    auto *preview = groom_checked_preview(C);
    if (preview && preview->history_step(RNA_boolean_get(op->ptr, "redo"))) {
      WM_event_add_notifier(C, NC_SCENE | ND_TOOLSETTINGS, nullptr);
    }
    return OPERATOR_FINISHED;
  };
  RNA_def_boolean(ot->srna, "redo", false, "Redo", "Restore the next stroke");
}

static void SCULPT_CURVES_OT_physical_groom_cancel(wmOperatorType *ot)
{
  ot->name = "Cancel";
  ot->idname = "SCULPT_CURVES_OT_physical_groom_cancel";
  ot->description = "Discard the preview and exit Physical Groom";
  ot->poll = groom_active;
  ot->exec = [](bContext *C, wmOperator *) {
    groom_end(CTX_data_scene(C)->toolsettings->curves_sculpt->paint);
    WM_event_add_notifier(C, NC_SCENE | ND_TOOLSETTINGS, nullptr);
    return OPERATOR_FINISHED;
  };
}

static wmOperatorStatus physical_groom_toggle_exec(bContext *C, wmOperator *op)
{
  Object &ob = *CTX_data_active_object(C);
  Scene &scene = *CTX_data_scene(C);
  Paint &paint = scene.toolsettings->curves_sculpt->paint;
  auto &preview = paint.runtime->physical_groom;
  if (preview && preview->object_uid == ob.id.session_uid) {
    groom_end(paint);
  }
  else {
    if (ED_screen_animation_playing(CTX_wm_manager(C))) {
      BKE_report(op->reports, RPT_ERROR, "Pause playback before starting Physical Groom");
      return OPERATOR_CANCELLED;
    }
    if (!groom_validate(C, ob, op->reports)) {
      return OPERATOR_CANCELLED;
    }
    const char *error = nullptr;
    auto session = physics_world::create_groom_preview(*CTX_data_depsgraph_pointer(C), ob, error);
    if (!session) {
      BKE_report(op->reports, RPT_ERROR, error);
      return OPERATOR_CANCELLED;
    }
    groom_end(paint);
    const Curves &guides = *id_cast<const Curves *>(ob.data);
    session->surface_uid = guides.surface ? guides.surface->id.session_uid : 0;
    session->surface_uv_map = guides.surface_uv_map ? guides.surface_uv_map : "";
    session->root_uvs = guides.geometry.wrap().surface_uv_coords().value_or(Span<float2>());
    session->modifier_uids = groom_input_modifiers(ob).as_span();
    preview = std::move(session);
    if (!G.background) {
      auto *timer = MEM_new<GroomTimer>(__func__);
      timer->scene_uid = scene.id.session_uid;
      timer->last_update = BLI_time_now_seconds();
      timer->draw_handle = ED_region_draw_cb_activate(
          groom_region_type(), groom_draw, preview.get(), REGION_DRAW_POST_VIEW);
      BLI_timer_register(
          uintptr_t(preview.get()), groom_tick, timer, groom_timer_free, groom_interval, false);
    }
  }
  WM_event_add_notifier(C, NC_SCENE | ND_TOOLSETTINGS, nullptr);
  return OPERATOR_FINISHED;
}

/** Headless tools have no viewport timer. Drive the same bounded clock explicitly. */
static wmOperatorStatus physical_groom_step_exec(bContext *C, wmOperator *op)
{
  auto *preview = groom_checked_preview(C);
  if (!preview) {
    return OPERATOR_CANCELLED;
  }
  if (RNA_struct_property_is_set(op->ptr, "comb_start")) {
    const Curves &guides = *id_cast<const Curves *>(CTX_data_active_object(C)->data);
    groom_guides_only(*CTX_data_active_object(C), *preview, true);
    CombSample from, to;
    RNA_float_get_array(op->ptr, "comb_start", from.center);
    RNA_float_get_array(op->ptr, "comb_end", to.center);
    from.radius = to.radius = RNA_float_get(op->ptr, "radius");
    from.strength = to.strength = RNA_float_get(op->ptr, "strength") *
                                  RNA_float_get(op->ptr, "pressure");
    physical_comb_sweep(
        *preview, guides.geometry.wrap(), from, to, nullptr, float3(0, 0, 1), [](const float3 &) {
          return true;
        });
  }
  if (RNA_boolean_get(op->ptr, "release")) {
    groom_guides_only(*CTX_data_active_object(C), *preview, false);
    preview->finish_stroke();
  }
  preview->advance(RNA_float_get(op->ptr, "seconds"));
  return OPERATOR_FINISHED;
}

static void SCULPT_CURVES_OT_physical_groom_step(wmOperatorType *ot)
{
  ot->name = "Step Physical Groom";
  ot->idname = "SCULPT_CURVES_OT_physical_groom_step";
  ot->description = "Advance the private guide preview without changing the scene frame";
  ot->poll = [](bContext *C) { return G.background && curves_sculpt_poll(C); };
  ot->exec = physical_groom_step_exec;
  ot->flag = OPTYPE_INTERNAL;
  RNA_def_float(ot->srna, "seconds", groom_interval, 0, 60, "Seconds", "Elapsed time", 0, 1);
  RNA_def_float_vector(
      ot->srna, "comb_start", 3, nullptr, -FLT_MAX, FLT_MAX, "Start", "World position", -1, 1);
  RNA_def_float_vector(
      ot->srna, "comb_end", 3, nullptr, -FLT_MAX, FLT_MAX, "End", "World position", -1, 1);
  RNA_def_float(ot->srna, "radius", 0.05, 0, FLT_MAX, "Radius", "World radius", 0, 1);
  RNA_def_float(ot->srna, "strength", 1, 0, 1, "Strength", "", 0, 1);
  RNA_def_float(ot->srna, "pressure", 1, 0, 1, "Pressure", "", 0, 1);
  RNA_def_boolean(ot->srna, "release", false, "Release", "Release Comb targets");
}

static void SCULPT_CURVES_OT_physical_groom_toggle(wmOperatorType *ot)
{
  ot->name = "Physical Groom";
  ot->idname = "SCULPT_CURVES_OT_physical_groom_toggle";
  ot->description = "Preview guide physics while the timeline is paused";
  ot->poll = curves_sculpt_poll;
  ot->exec = physical_groom_toggle_exec;
}

/** \} */

/* -------------------------------------------------------------------- */
/** \name Toggle Sculpt Mode
 * \{ */

static void curves_sculptmode_enter(bContext *C)
{
  Scene *scene = CTX_data_scene(C);
  wmMsgBus *mbus = CTX_wm_message_bus(C);

  Object *ob = CTX_data_active_object(C);
  BKE_paint_ensure(scene->toolsettings,
                   reinterpret_cast<Paint **>(&scene->toolsettings->curves_sculpt));
  CurvesSculpt *curves_sculpt = scene->toolsettings->curves_sculpt;
  groom_end(curves_sculpt->paint);

  ob->mode = OB_MODE_SCULPT_CURVES;

  Paint *paint = BKE_paint_get_active_from_paintmode(scene, PaintMode::SculptCurves);

  BKE_paint_brushes_ensure(CTX_data_main(C), paint);

  ED_paint_cursor_start(&curves_sculpt->paint, curves_sculpt_poll_view3d);
  paint_init_pivot(ob, scene, paint);

  /* Necessary to change the object mode on the evaluated object. */
  DEG_id_tag_update(&ob->id, ID_RECALC_SYNC_TO_EVAL);
  WM_msg_publish_rna_prop(mbus, &ob->id, ob, Object, mode);
  WM_event_add_notifier(C, NC_SCENE | ND_MODE, nullptr);
}

static void curves_sculptmode_exit(bContext *C)
{
  Object *ob = CTX_data_active_object(C);
  groom_end(CTX_data_scene(C)->toolsettings->curves_sculpt->paint);
  ob->mode = OB_MODE_OBJECT;
}

static wmOperatorStatus curves_sculptmode_toggle_exec(bContext *C, wmOperator *op)
{
  Object *ob = CTX_data_active_object(C);
  wmMsgBus *mbus = CTX_wm_message_bus(C);

  const bool is_mode_set = ob->mode == OB_MODE_SCULPT_CURVES;

  if (is_mode_set) {
    if (!object::mode_compat_set(C, ob, OB_MODE_SCULPT_CURVES, op->reports)) {
      return OPERATOR_CANCELLED;
    }
  }

  if (is_mode_set) {
    curves_sculptmode_exit(C);
  }
  else {
    curves_sculptmode_enter(C);
  }

  WM_toolsystem_update_from_context_view3d(C);

  /* Necessary to change the object mode on the evaluated object. */
  DEG_id_tag_update(&ob->id, ID_RECALC_SYNC_TO_EVAL);
  WM_msg_publish_rna_prop(mbus, &ob->id, ob, Object, mode);
  WM_event_add_notifier(C, NC_SCENE | ND_MODE, nullptr);
  return OPERATOR_FINISHED;
}

static void CURVES_OT_sculptmode_toggle(wmOperatorType *ot)
{
  ot->name = "Curve Sculpt Mode Toggle";
  ot->idname = "CURVES_OT_sculptmode_toggle";
  ot->description = "Enter/Exit sculpt mode for curves";

  ot->exec = curves_sculptmode_toggle_exec;
  ot->poll = curves::curves_poll;

  ot->flag = OPTYPE_UNDO | OPTYPE_REGISTER;
}

/** \} */

namespace select_random {

static wmOperatorStatus select_random_exec(bContext *C, wmOperator *op)
{
  VectorSet<Curves *> unique_curves = curves::get_unique_editable_curves(*C);

  const int seed = RNA_int_get(op->ptr, "seed");
  RandomNumberGenerator rng{uint32_t(seed)};

  const bool partial = RNA_boolean_get(op->ptr, "partial");
  const bool constant_per_curve = RNA_boolean_get(op->ptr, "constant_per_curve");
  const float probability = RNA_float_get(op->ptr, "probability");
  const float min_value = RNA_float_get(op->ptr, "min");
  const auto next_partial_random_value = [&]() {
    return rng.get_float() * (1.0f - min_value) + min_value;
  };
  const auto next_bool_random_value = [&]() { return rng.get_float() <= probability; };

  for (Curves *curves_id : unique_curves) {
    CurvesGeometry &curves = curves_id->geometry.wrap();
    const bool was_anything_selected = curves::has_anything_selected(curves);

    bke::SpanAttributeWriter<float> attribute = float_selection_ensure(*curves_id);
    MutableSpan<float> selection = attribute.span;
    if (!was_anything_selected) {
      selection.fill(1.0f);
    }
    const OffsetIndices points_by_curve = curves.points_by_curve();
    switch (bke::AttrDomain(curves_id->selection_domain)) {
      case bke::AttrDomain::Point: {
        if (partial) {
          if (constant_per_curve) {
            for (const int curve_i : curves.curves_range()) {
              const float random_value = next_partial_random_value();
              const IndexRange points = points_by_curve[curve_i];
              for (const int point_i : points) {
                selection[point_i] *= random_value;
              }
            }
          }
          else {
            for (const int point_i : selection.index_range()) {
              const float random_value = next_partial_random_value();
              selection[point_i] *= random_value;
            }
          }
        }
        else {
          if (constant_per_curve) {
            for (const int curve_i : curves.curves_range()) {
              const bool random_value = next_bool_random_value();
              const IndexRange points = points_by_curve[curve_i];
              if (!random_value) {
                selection.slice(points).fill(0.0f);
              }
            }
          }
          else {
            for (const int point_i : selection.index_range()) {
              const bool random_value = next_bool_random_value();
              if (!random_value) {
                selection[point_i] = 0.0f;
              }
            }
          }
        }
        break;
      }
      case bke::AttrDomain::Curve: {
        if (partial) {
          for (const int curve_i : curves.curves_range()) {
            const float random_value = next_partial_random_value();
            selection[curve_i] *= random_value;
          }
        }
        else {
          for (const int curve_i : curves.curves_range()) {
            const bool random_value = next_bool_random_value();
            if (!random_value) {
              selection[curve_i] = 0.0f;
            }
          }
        }
        break;
      }
      default:
        BLI_assert_unreachable();
        break;
    }

    attribute.finish();

    /* Use #ID_RECALC_GEOMETRY instead of #ID_RECALC_SELECT because it is handled as a generic
     * attribute for now. */
    DEG_id_tag_update(&curves_id->id, ID_RECALC_GEOMETRY);
    WM_event_add_notifier(C, NC_GEOM | ND_DATA, curves_id);
  }
  return OPERATOR_FINISHED;
}

static void select_random_ui(bContext * /*C*/, wmOperator *op)
{
  ui::Layout &layout = *op->layout;

  layout.prop(op->ptr, "seed", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  layout.prop(op->ptr, "constant_per_curve", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  layout.prop(op->ptr, "partial", UI_ITEM_NONE, std::nullopt, ICON_NONE);

  if (RNA_boolean_get(op->ptr, "partial")) {
    layout.prop(op->ptr, "min", ui::ITEM_R_SLIDER, IFACE_("Min"), ICON_NONE);
  }
  else {
    layout.prop(op->ptr, "probability", ui::ITEM_R_SLIDER, IFACE_("Probability"), ICON_NONE);
  }
}

}  // namespace select_random

static void SCULPT_CURVES_OT_select_random(wmOperatorType *ot)
{
  ot->name = "Select Random";
  ot->idname = __func__;
  ot->description = "Randomizes existing selection or create new random selection";

  ot->exec = select_random::select_random_exec;
  ot->poll = curves::editable_curves_poll;
  ot->ui = select_random::select_random_ui;

  ot->flag = OPTYPE_REGISTER | OPTYPE_UNDO;

  RNA_def_int(ot->srna,
              "seed",
              0,
              INT32_MIN,
              INT32_MAX,
              "Seed",
              "Source of randomness",
              INT32_MIN,
              INT32_MAX);
  RNA_def_boolean(
      ot->srna, "partial", false, "Partial", "Allow points or curves to be selected partially");
  RNA_def_float(ot->srna,
                "probability",
                0.5f,
                0.0f,
                1.0f,
                "Probability",
                "Chance of every point or curve being included in the selection",
                0.0f,
                1.0f);
  RNA_def_float(ot->srna,
                "min",
                0.0f,
                0.0f,
                1.0f,
                "Min",
                "Minimum value for the random selection",
                0.0f,
                1.0f);
  RNA_def_boolean(ot->srna,
                  "constant_per_curve",
                  true,
                  "Constant per Curve",
                  "The generated random number is the same for every control point of a curve");
}
namespace select_grow {

struct GrowOperatorDataPerCurve : NonCopyable, NonMovable {
  Curves *curves_id;
  IndexMaskMemory selected_points_memory;
  IndexMaskMemory unselected_points_memory;
  IndexMask selected_points;
  IndexMask unselected_points;
  Array<float> distances_to_selected;
  Array<float> distances_to_unselected;

  GArray<> original_selection;
  float pixel_to_distance_factor;
};

struct GrowOperatorData {
  int initial_mouse_x;
  Vector<std::unique_ptr<GrowOperatorDataPerCurve>> per_curve;
};

static void update_points_selection(const GrowOperatorDataPerCurve &data,
                                    const float distance,
                                    MutableSpan<float> points_selection)
{
  if (distance > 0.0f) {
    data.unselected_points.foreach_index(
        [&](const int point_i, const int index_pos) {
          const float distance_to_selected = data.distances_to_selected[index_pos];
          const float selection = distance_to_selected <= distance ? 1.0f : 0.0f;
          points_selection[point_i] = selection;
        },
        exec_mode::grain_size(256));
    data.selected_points.foreach_index(
        [&](const int point_i) { points_selection[point_i] = 1.0f; }, exec_mode::grain_size(512));
  }
  else {
    data.selected_points.foreach_index(
        [&](const int point_i, const int index_pos) {
          const float distance_to_unselected = data.distances_to_unselected[index_pos];
          const float selection = distance_to_unselected <= -distance ? 0.0f : 1.0f;
          points_selection[point_i] = selection;
        },
        exec_mode::grain_size(256));
    data.unselected_points.foreach_index(
        [&](const int point_i) { points_selection[point_i] = 0.0f; }, exec_mode::grain_size(512));
  }
}

static int select_grow_update(bContext *C, wmOperator *op, const float mouse_diff_x)
{
  GrowOperatorData &op_data = *static_cast<GrowOperatorData *>(op->customdata);

  for (std::unique_ptr<GrowOperatorDataPerCurve> &curve_op_data : op_data.per_curve) {
    Curves &curves_id = *curve_op_data->curves_id;
    CurvesGeometry &curves = curves_id.geometry.wrap();
    const float distance = curve_op_data->pixel_to_distance_factor * mouse_diff_x;

    bke::SpanAttributeWriter<float> selection = float_selection_ensure(curves_id);
    const OffsetIndices points_by_curve = curves.points_by_curve();

    /* Grow or shrink selection based on precomputed distances. */
    switch (selection.domain) {
      case bke::AttrDomain::Point: {
        update_points_selection(*curve_op_data, distance, selection.span);
        break;
      }
      case bke::AttrDomain::Curve: {
        Array<float> new_points_selection(curves.points_num());
        update_points_selection(*curve_op_data, distance, new_points_selection);
        /* Propagate grown point selection to the curve selection. */
        MutableSpan<float> curves_selection = selection.span;
        for (const int curve_i : curves.curves_range()) {
          const IndexRange points = points_by_curve[curve_i];
          const Span<float> points_selection = new_points_selection.as_span().slice(points);
          const float max_selection = *std::max_element(points_selection.begin(),
                                                        points_selection.end());
          curves_selection[curve_i] = max_selection;
        }
        break;
      }
      default:
        BLI_assert_unreachable();
    }

    selection.finish();

    /* Use #ID_RECALC_GEOMETRY instead of #ID_RECALC_SELECT because it is handled as a generic
     * attribute for now. */
    DEG_id_tag_update(&curves_id.id, ID_RECALC_GEOMETRY);
    WM_event_add_notifier(C, NC_GEOM | ND_DATA, &curves_id);
  }

  return OPERATOR_FINISHED;
}

static void select_grow_invoke_per_curve(const Curves &curves_id,
                                         const Object &curves_ob,
                                         const ARegion &region,
                                         const View3D &v3d,
                                         const RegionView3D &rv3d,
                                         GrowOperatorDataPerCurve &curve_op_data)
{
  const CurvesGeometry &curves = curves_id.geometry.wrap();
  const Span<float3> positions = curves.positions();

  if (const bke::GAttributeReader original_selection = curves.attributes().lookup(".selection")) {
    curve_op_data.original_selection = GArray<>(original_selection.varray.type(),
                                                original_selection.varray.size());
    original_selection.varray.materialize(curve_op_data.original_selection.data());
  }

  /* Find indices of selected and unselected points. */
  curve_op_data.selected_points = curves::retrieve_selected_points(
      curves_id, curve_op_data.selected_points_memory);
  curve_op_data.unselected_points = curve_op_data.selected_points.complement(
      curves.points_range(), curve_op_data.unselected_points_memory);

  threading::parallel_invoke(
      1024 < curve_op_data.selected_points.size() + curve_op_data.unselected_points.size(),
      [&]() {
        /* For each unselected point, compute the distance to the closest selected point. */
        KDTreeNew<float3> kdtree(positions, curve_op_data.selected_points);
        curve_op_data.distances_to_selected.reinitialize(curve_op_data.unselected_points.size());
        curve_op_data.unselected_points.foreach_index(
            [&](const int point, const int pos) {
              float distance_sq = FLT_MAX;
              kdtree.find_nearest(positions[point], &distance_sq);
              curve_op_data.distances_to_selected[pos] = std::sqrt(distance_sq);
            },
            exec_mode::grain_size(256));
      },
      [&]() {
        /* For each selected point, compute the distance to the closest unselected point. */
        KDTreeNew<float3> kdtree(positions, curve_op_data.unselected_points);
        curve_op_data.distances_to_unselected.reinitialize(curve_op_data.selected_points.size());
        curve_op_data.selected_points.foreach_index(
            [&](const int point, const int pos) {
              float distance_sq = FLT_MAX;
              kdtree.find_nearest(positions[point], &distance_sq);
              curve_op_data.distances_to_unselected[pos] = std::sqrt(distance_sq);
            },
            exec_mode::grain_size(256));
      });

  const float4x4 &curves_to_world_mat = curves_ob.object_to_world();
  float4x4 world_to_curves_mat = math::invert(curves_to_world_mat);

  const float4x4 projection = ED_view3d_ob_project_mat_get(&rv3d, &curves_ob);

  /* Compute how mouse movements in screen space are converted into grow/shrink distances in
   * object space. */
  curve_op_data.pixel_to_distance_factor = threading::parallel_reduce(
      curve_op_data.selected_points.index_range(),
      256,
      FLT_MAX,
      [&](const IndexRange range, float pixel_to_distance_factor) {
        for (const int i : range) {
          const int point_i = curve_op_data.selected_points[i];
          const float3 &pos_cu = positions[point_i];

          const float2 pos_re = ED_view3d_project_float_v2_m4(&region, pos_cu, projection);
          if (pos_re.x < 0 || pos_re.y < 0 || pos_re.x > region.winx || pos_re.y > region.winy) {
            continue;
          }
          /* Compute how far this point moves in curve space when it moves one unit in screen
           * space. */
          const float2 pos_offset_re = pos_re + float2(1, 0);
          float3 pos_offset_wo;
          ED_view3d_win_to_3d(&v3d,
                              &region,
                              math::transform_point(curves_to_world_mat, pos_cu),
                              pos_offset_re,
                              pos_offset_wo);
          const float3 pos_offset_cu = math::transform_point(world_to_curves_mat, pos_offset_wo);
          const float dist_cu = math::distance(pos_cu, pos_offset_cu);
          const float dist_re = math::distance(pos_re, pos_offset_re);
          const float factor = dist_cu / dist_re;
          math::min_inplace(pixel_to_distance_factor, factor);
        }
        return pixel_to_distance_factor;
      },
      [](const float a, const float b) { return std::min(a, b); });
}

static wmOperatorStatus select_grow_invoke(bContext *C, wmOperator *op, const wmEvent *event)
{
  Object *active_ob = CTX_data_active_object(C);
  ARegion *region = CTX_wm_region(C);
  View3D *v3d = CTX_wm_view3d(C);
  RegionView3D *rv3d = CTX_wm_region_view3d(C);

  GrowOperatorData *op_data = MEM_new<GrowOperatorData>(__func__);
  op->customdata = op_data;

  op_data->initial_mouse_x = event->xy[0];

  Curves &curves_id = *id_cast<Curves *>(active_ob->data);
  auto curve_op_data = std::make_unique<GrowOperatorDataPerCurve>();
  curve_op_data->curves_id = &curves_id;
  select_grow_invoke_per_curve(curves_id, *active_ob, *region, *v3d, *rv3d, *curve_op_data);
  op_data->per_curve.append(std::move(curve_op_data));

  WM_event_add_modal_handler(C, op);
  return OPERATOR_RUNNING_MODAL;
}

static wmOperatorStatus select_grow_modal(bContext *C, wmOperator *op, const wmEvent *event)
{
  GrowOperatorData &op_data = *static_cast<GrowOperatorData *>(op->customdata);
  const int mouse_x = event->xy[0];
  const int mouse_diff_x = mouse_x - op_data.initial_mouse_x;
  switch (event->type) {
    case MOUSEMOVE: {
      select_grow_update(C, op, mouse_diff_x);
      break;
    }
    case LEFTMOUSE: {
      MEM_delete(&op_data);
      return OPERATOR_FINISHED;
    }
    case EVT_ESCKEY:
    case RIGHTMOUSE: {
      /* Undo operator by resetting the selection to the original value. */
      for (std::unique_ptr<GrowOperatorDataPerCurve> &curve_op_data : op_data.per_curve) {
        Curves &curves_id = *curve_op_data->curves_id;
        CurvesGeometry &curves = curves_id.geometry.wrap();
        bke::MutableAttributeAccessor attributes = curves.attributes_for_write();

        attributes.remove(".selection");
        if (!curve_op_data->original_selection.is_empty()) {
          attributes.add(
              ".selection",
              bke::AttrDomain(curves_id.selection_domain),
              bke::cpp_type_to_attribute_type(curve_op_data->original_selection.type()),
              bke::AttributeInitVArray(GVArray::from_span(curve_op_data->original_selection)));
        }

        /* Use #ID_RECALC_GEOMETRY instead of #ID_RECALC_SELECT because it is handled as a generic
         * attribute for now. */
        DEG_id_tag_update(&curves_id.id, ID_RECALC_GEOMETRY);
        WM_event_add_notifier(C, NC_GEOM | ND_DATA, &curves_id);
      }
      MEM_delete(&op_data);
      return OPERATOR_CANCELLED;
    }
    default: {
      break;
    }
  }
  return OPERATOR_RUNNING_MODAL;
}

}  // namespace select_grow

static void SCULPT_CURVES_OT_select_grow(wmOperatorType *ot)
{
  ot->name = "Select Grow";
  ot->idname = __func__;
  ot->description = "Select curves which are close to curves that are selected already";

  ot->invoke = select_grow::select_grow_invoke;
  ot->modal = select_grow::select_grow_modal;
  ot->poll = curves::editable_curves_poll;

  ot->flag = OPTYPE_REGISTER | OPTYPE_UNDO;

  PropertyRNA *prop;
  prop = RNA_def_float(ot->srna,
                       "distance",
                       0.1f,
                       -FLT_MAX,
                       FLT_MAX,
                       "Distance",
                       "By how much to grow the selection",
                       -10.0f,
                       10.0f);
  RNA_def_property_subtype(prop, PROP_DISTANCE);
}

namespace min_distance_edit {

static bool min_distance_edit_poll(bContext *C)
{
  if (!curves::curves_with_surface_poll(C)) {
    return false;
  }
  Scene *scene = CTX_data_scene(C);
  const Brush *brush = BKE_paint_brush_for_read(&scene->toolsettings->curves_sculpt->paint);
  if (brush == nullptr) {
    return false;
  }
  if (brush->curves_sculpt_brush_type != CURVES_SCULPT_BRUSH_TYPE_DENSITY) {
    return false;
  }
  return true;
}

struct MinDistanceEditData {
  /** Brush whose minimum distance is modified. */
  Brush *brush;
  float4x4 curves_to_world_mat;

  /** Where the preview is drawn. */
  float3 pos_cu;
  float3 normal_cu;

  int2 initial_mouse;
  float initial_minimum_distance;

  /** The operator uses a new cursor, but the existing cursors should be restored afterwards. */
  ListBaseT<wmPaintCursor> orig_paintcursors;
  void *cursor;

  /** Store the viewport region in case the operator was called from the header. */
  ARegion *region;
  RegionView3D *rv3d;
};

static int calculate_points_per_side(bContext *C, MinDistanceEditData &op_data)
{
  Paint *paint = BKE_paint_get_active_from_context(C);
  ARegion *region = op_data.region;

  const float min_distance = op_data.brush->curves_sculpt_settings->minimum_distance;
  const float brush_radius = BKE_brush_radius_get(paint, op_data.brush);

  float3 tangent_x_cu = math::cross(op_data.normal_cu, float3{0, 0, 1});
  if (math::is_zero(tangent_x_cu)) {
    tangent_x_cu = math::cross(op_data.normal_cu, float3{0, 1, 0});
  }
  tangent_x_cu = math::normalize(tangent_x_cu);
  const float3 tangent_y_cu = math::normalize(math::cross(op_data.normal_cu, tangent_x_cu));

  /* Sample a few points to get a good estimate of how large the grid has to be. */
  Vector<float3> points_wo;
  points_wo.append(op_data.pos_cu + min_distance * tangent_x_cu);
  points_wo.append(op_data.pos_cu + min_distance * tangent_y_cu);
  points_wo.append(op_data.pos_cu - min_distance * tangent_x_cu);
  points_wo.append(op_data.pos_cu - min_distance * tangent_y_cu);

  Vector<float2> points_re;
  for (const float3 &pos_wo : points_wo) {
    float2 pos_re;
    ED_view3d_project_v2(region, pos_wo, pos_re);
    points_re.append(pos_re);
  }

  float2 origin_re;
  ED_view3d_project_v2(region, op_data.pos_cu, origin_re);

  int needed_points = 0;
  for (const float2 &pos_re : points_re) {
    const float distance = math::length(pos_re - origin_re);
    const int needed_points_iter = (brush_radius * 2.0f) / distance;

    needed_points = std::max(needed_points_iter, needed_points);
  }

  /* Limit to a hard-coded number since it only adds noise at some point. */
  return std::min(300, needed_points);
}

static void min_distance_edit_draw(bContext *C,
                                   const int2 & /*xy*/,
                                   const float2 & /*tilt*/,
                                   void *customdata)
{
  Paint *paint = BKE_paint_get_active_from_context(C);
  MinDistanceEditData &op_data = *static_cast<MinDistanceEditData *>(customdata);

  const float min_distance = op_data.brush->curves_sculpt_settings->minimum_distance;

  float3 tangent_x_cu = math::cross(op_data.normal_cu, float3{0, 0, 1});
  if (math::is_zero(tangent_x_cu)) {
    tangent_x_cu = math::cross(op_data.normal_cu, float3{0, 1, 0});
  }
  tangent_x_cu = math::normalize(tangent_x_cu);
  const float3 tangent_y_cu = math::normalize(math::cross(op_data.normal_cu, tangent_x_cu));

  const int points_per_side = calculate_points_per_side(C, op_data);
  const int points_per_axis_num = 2 * points_per_side + 1;

  Vector<float3> points_wo;
  for (const int x_i : IndexRange(points_per_axis_num)) {
    for (const int y_i : IndexRange(points_per_axis_num)) {
      const float x_iter = min_distance * (x_i - (points_per_axis_num - 1) / 2.0f);
      const float y_iter = min_distance * (y_i - (points_per_axis_num - 1) / 2.0f);

      const float3 point_pos_cu = op_data.pos_cu + op_data.normal_cu * 0.0001f +
                                  x_iter * tangent_x_cu + y_iter * tangent_y_cu;
      const float3 point_pos_wo = math::transform_point(op_data.curves_to_world_mat, point_pos_cu);
      points_wo.append(point_pos_wo);
    }
  }

  float4 circle_col = float4(op_data.brush->add_col);
  float circle_alpha = op_data.brush->cursor_overlay_alpha * 0.01f;
  float brush_radius_re = BKE_brush_radius_get(paint, op_data.brush);

  /* Draw the grid. */
  GPU_matrix_push();
  GPU_matrix_push_projection();
  GPU_blend(GPU_BLEND_ALPHA);

  ARegion *region = op_data.region;
  RegionView3D *rv3d = op_data.rv3d;
  wmWindow *win = CTX_wm_window(C);

  /* It does the same as: `view3d_operator_needs_gpu(C);`. */
  wmViewport(&region->winrct);
  GPU_matrix_projection_set(rv3d->winmat);
  GPU_matrix_set(rv3d->viewmat);

  GPUVertFormat *format3d = immVertexFormat();

  const uint pos3d = GPU_vertformat_attr_add(format3d, "pos", gpu::VertAttrType::SFLOAT_32_32_32);
  const uint col3d = GPU_vertformat_attr_add(
      format3d, "color", gpu::VertAttrType::SFLOAT_32_32_32_32);
  const uint siz3d = GPU_vertformat_attr_add(format3d, "size", gpu::VertAttrType::SFLOAT_32);

  immBindBuiltinProgram(GPU_SHADER_3D_POINT_VARYING_SIZE_VARYING_COLOR);
  GPU_program_point_size(true);
  immBegin(GPU_PRIM_POINTS, points_wo.size());

  float3 brush_origin_wo = math::transform_point(op_data.curves_to_world_mat, op_data.pos_cu);
  float2 brush_origin_re;
  ED_view3d_project_v2(region, brush_origin_wo, brush_origin_re);

  /* Smooth alpha transition until the brush edge. */
  const int alpha_border_re = 20;
  const float dist_to_inner_border_re = brush_radius_re - alpha_border_re;

  for (const float3 &pos_wo : points_wo) {
    float2 pos_re;
    ED_view3d_project_v2(region, pos_wo, pos_re);

    const float dist_to_point_re = math::distance(pos_re, brush_origin_re);
    const float alpha = clamp_f(
        1.0f - ((dist_to_point_re - dist_to_inner_border_re) / alpha_border_re), 0.0f, 1.0f);

    immAttr1f(siz3d, 3.0f);
    immAttr4f(col3d, 0.9f, 0.9f, 0.9f, alpha);
    immVertex3fv(pos3d, pos_wo);
  }
  immEnd();
  immUnbindProgram();

  /* Reset the drawing settings. */
  GPU_point_size(1.0f);
  GPU_matrix_pop_projection();
  GPU_matrix_pop();

  int4 scissor;
  GPU_scissor_get(scissor);
  wmWindowViewport(win);
  GPU_scissor(scissor[0], scissor[1], scissor[2], scissor[3]);

  /* Draw the brush circle. */
  GPU_matrix_translate_2f(float(op_data.initial_mouse.x), float(op_data.initial_mouse.y));

  GPUVertFormat *format = immVertexFormat();
  uint pos2d = GPU_vertformat_attr_add(format, "pos", gpu::VertAttrType::SFLOAT_32_32);

  immBindBuiltinProgram(GPU_SHADER_3D_UNIFORM_COLOR);

  immUniformColor3fvAlpha(circle_col, circle_alpha);
  imm_draw_circle_wire_2d(pos2d, 0.0f, 0.0f, brush_radius_re, 80);

  immUnbindProgram();
  GPU_blend(GPU_BLEND_NONE);
}

static wmOperatorStatus min_distance_edit_invoke(bContext *C, wmOperator *op, const wmEvent *event)
{
  Depsgraph *depsgraph = CTX_data_depsgraph_pointer(C);
  ARegion *region = CTX_wm_region(C);
  View3D *v3d = CTX_wm_view3d(C);
  Scene *scene = CTX_data_scene(C);

  Object &curves_ob_orig = *CTX_data_active_object(C);
  Curves &curves_id_orig = *id_cast<Curves *>(curves_ob_orig.data);
  Object &surface_ob_orig = *curves_id_orig.surface;
  Object *surface_ob_eval = DEG_get_evaluated(depsgraph, &surface_ob_orig);
  if (surface_ob_eval == nullptr) {
    return OPERATOR_CANCELLED;
  }
  Mesh *surface_me_eval = BKE_object_get_evaluated_mesh(surface_ob_eval);
  if (surface_me_eval == nullptr) {
    return OPERATOR_CANCELLED;
  }

  const bke::bvh::Tree &surface_bvh_eval = surface_me_eval->bvh_tris();

  const int2 mouse_pos_int_re{event->mval};
  const float2 mouse_pos_re{mouse_pos_int_re};

  float3 ray_start_wo, ray_end_wo;
  ED_view3d_win_to_segment_clipped(
      depsgraph, region, v3d, mouse_pos_re, ray_start_wo, ray_end_wo, true);

  const CurvesSurfaceTransforms transforms{curves_ob_orig, &surface_ob_orig};

  const float3 ray_start_su = math::transform_point(transforms.world_to_surface, ray_start_wo);
  const float3 ray_end_su = math::transform_point(transforms.world_to_surface, ray_end_wo);
  const float3 ray_direction_su = math::normalize(ray_end_su - ray_start_su);

  const bke::bvh::Ray ray(ray_start_su, ray_direction_su);
  const std::optional<bke::bvh::RayHit> ray_hit = surface_bvh_eval.ray_intersect(ray);
  if (!ray_hit) {
    WM_global_report(RPT_ERROR, "Cursor must be over the surface mesh");
    return OPERATOR_CANCELLED;
  }

  const float3 hit_pos_su = ray_hit->position(ray);
  const float3 hit_normal_su = math::normalize(ray_hit->normal);

  const float3 hit_pos_cu = math::transform_point(transforms.surface_to_curves, hit_pos_su);
  const float3 hit_normal_cu = math::normalize(
      math::transform_direction(transforms.surface_to_curves_normal, hit_normal_su));

  MinDistanceEditData *op_data = MEM_new<MinDistanceEditData>(__func__);
  op_data->curves_to_world_mat = transforms.curves_to_world;
  op_data->normal_cu = hit_normal_cu;
  op_data->pos_cu = hit_pos_cu;
  op_data->initial_mouse = event->xy;
  op_data->brush = BKE_paint_brush(&scene->toolsettings->curves_sculpt->paint);
  op_data->initial_minimum_distance = op_data->brush->curves_sculpt_settings->minimum_distance;

  if (op_data->initial_minimum_distance <= 0.0f) {
    op_data->initial_minimum_distance = 0.01f;
  }

  op->customdata = op_data;

  /* Temporarily disable other paint cursors. */
  wmWindowManager *wm = CTX_wm_manager(C);
  op_data->orig_paintcursors = wm->runtime->paintcursors;
  wm->runtime->paintcursors.clear_no_delete();

  /* Add minimum distance paint cursor. */
  op_data->cursor = WM_paint_cursor_activate(
      SPACE_TYPE_ANY, RGN_TYPE_ANY, op->type->poll, min_distance_edit_draw, op_data);

  op_data->region = CTX_wm_region(C);
  op_data->rv3d = CTX_wm_region_view3d(C);

  WM_event_add_modal_handler(C, op);
  ED_region_tag_redraw(region);
  return OPERATOR_RUNNING_MODAL;
}

static wmOperatorStatus min_distance_edit_modal(bContext *C, wmOperator *op, const wmEvent *event)
{
  ARegion *region = CTX_wm_region(C);
  MinDistanceEditData &op_data = *static_cast<MinDistanceEditData *>(op->customdata);

  auto finish = [&]() {
    wmWindowManager *wm = CTX_wm_manager(C);

    /* Remove cursor. */
    WM_paint_cursor_end(static_cast<wmPaintCursor *>(op_data.cursor));
    /* Restore original paint cursors. */
    wm->runtime->paintcursors = op_data.orig_paintcursors;

    ED_region_tag_redraw(region);
    MEM_delete(&op_data);
  };

  switch (event->type) {
    case MOUSEMOVE: {
      const int2 mouse_pos_int_re{event->xy};
      const float2 mouse_pos_re{mouse_pos_int_re};

      const float mouse_diff_x = mouse_pos_int_re.x - op_data.initial_mouse.x;
      const float factor = powf(2, mouse_diff_x / UI_UNIT_X / 10.0f);
      op_data.brush->curves_sculpt_settings->minimum_distance = op_data.initial_minimum_distance *
                                                                factor;

      ED_region_tag_redraw(region);
      WM_main_add_notifier(NC_SCENE | ND_TOOLSETTINGS, nullptr);
      break;
    }
    case LEFTMOUSE: {
      if (event->val == KM_PRESS) {
        BKE_brush_tag_unsaved_changes(op_data.brush);
        finish();
        return OPERATOR_FINISHED;
      }
      break;
    }
    case RIGHTMOUSE:
    case EVT_ESCKEY: {
      op_data.brush->curves_sculpt_settings->minimum_distance = op_data.initial_minimum_distance;
      finish();
      WM_main_add_notifier(NC_SCENE | ND_TOOLSETTINGS, nullptr);
      return OPERATOR_CANCELLED;
    }
    default: {
      break;
    }
  }

  return OPERATOR_RUNNING_MODAL;
}

}  // namespace min_distance_edit

static void SCULPT_CURVES_OT_min_distance_edit(wmOperatorType *ot)
{
  ot->name = "Edit Minimum Distance";
  ot->idname = __func__;
  ot->description = "Change the minimum distance used by the density brush";

  ot->poll = min_distance_edit::min_distance_edit_poll;
  ot->invoke = min_distance_edit::min_distance_edit_invoke;
  ot->modal = min_distance_edit::min_distance_edit_modal;

  ot->flag = OPTYPE_REGISTER | OPTYPE_UNDO | OPTYPE_DEPENDS_ON_CURSOR;
}

}  // namespace ed::sculpt_paint

/* -------------------------------------------------------------------- */
/** \name Registration
 * \{ */

void ED_operatortypes_sculpt_curves()
{
  using namespace blender::ed::sculpt_paint;
  WM_operatortype_append(SCULPT_CURVES_OT_brush_stroke);
  static bCallbackFuncStore undo = {nullptr, nullptr, groom_before_undo, nullptr, false};
  static bCallbackFuncStore redo = {nullptr, nullptr, groom_before_undo, nullptr, false};
  BKE_callback_add(&undo, BKE_CB_EVT_UNDO_PRE);
  BKE_callback_add(&redo, BKE_CB_EVT_REDO_PRE);
  WM_operatortype_append(SCULPT_CURVES_OT_physical_groom_toggle);
  WM_operatortype_append(SCULPT_CURVES_OT_physical_groom_settle);
  WM_operatortype_append(SCULPT_CURVES_OT_physical_groom_reset);
  WM_operatortype_append(SCULPT_CURVES_OT_physical_groom_apply);
  WM_operatortype_append(SCULPT_CURVES_OT_physical_groom_restore);
  WM_operatortype_append(SCULPT_CURVES_OT_groom_store_pins);
  WM_operatortype_append(SCULPT_CURVES_OT_groom_tool);
  WM_operatortype_append(SCULPT_CURVES_OT_physical_groom_history);
  WM_operatortype_append(SCULPT_CURVES_OT_physical_groom_cancel);
  WM_operatortype_append(SCULPT_CURVES_OT_physical_groom_step);
  WM_operatortype_append(CURVES_OT_sculptmode_toggle);
  WM_operatortype_append(SCULPT_CURVES_OT_select_random);
  WM_operatortype_append(SCULPT_CURVES_OT_select_grow);
  WM_operatortype_append(SCULPT_CURVES_OT_min_distance_edit);
}

/** \} */

}  // namespace blender
