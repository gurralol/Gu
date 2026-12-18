/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup modifiers
 */

#include <climits>
#include <cmath>
#include <fmt/format.h>

#include "MEM_guardedalloc.h"

#include "BLI_offset_indices.hh"
#include "BLI_span.hh"
#include "BLI_string.hh"

#include "DNA_modifier_types.h"
#include "DNA_object_types.h"
#include "DNA_screen_types.h"
#include "DNA_userdef_types.h"

#include "BKE_mesh.h"
#include "BKE_mesh.hh"

#include "BLO_read_write.hh"
#include "BLT_translation.hh"

#include "MOD_modifiertypes.hh"
#include "MOD_quad_remesh.hh"
#include "MOD_ui_common.hh"

#include "RNA_access.hh"
#include "RNA_prototypes.hh"

#include "UI_interface_c.hh"
#include "UI_interface_layout.hh"
#include "UI_resources.hh"
#include "WM_types.hh"

namespace blender {

static void init_data(ModifierData *md)
{
  auto *data = reinterpret_cast<QuadRemeshModifierData *>(md);
  INIT_DEFAULT_STRUCT_AFTER(data, modifier);
}

static void required_data_mask(ModifierData *md, CustomData_MeshMasks *masks)
{
  /* Keep the .sculpt_face_set attribute through preceding modifiers on input capture. */
  const auto &data = *reinterpret_cast<const QuadRemeshModifierData *>(md);
  if (data.flag & MOD_QUAD_REMESH_FACE_SETS) {
    masks->pmask |= CD_MASK_PROP_INT32;
  }
}

static void clear_result(QuadRemeshModifierData &data)
{
  MEM_SAFE_DELETE(data.positions);
  MEM_SAFE_DELETE(data.faces);
  data.verts_num = 0;
  data.faces_num = 0;
}

static void free_data(ModifierData *md)
{
  auto &data = *reinterpret_cast<QuadRemeshModifierData *>(md);
  clear_result(data);
  MEM_SAFE_DELETE(data.guide_points);
  MEM_SAFE_DELETE(data.weights);
  data.guide_points_num = 0;
  data.weights_num = 0;
  data.capture = nullptr;
}

static void copy_data(const ModifierData *md, ModifierData *target, const int flag)
{
  BKE_modifier_copydata_generic(md, target, flag);
  auto &data = *reinterpret_cast<QuadRemeshModifierData *>(target);
  data.positions = MEM_dupalloc(data.positions);
  data.faces = MEM_dupalloc(data.faces);
  data.guide_points = MEM_dupalloc(data.guide_points);
  data.weights = MEM_dupalloc(data.weights);
  data.capture = nullptr;
}

static void blend_write(BlendWriter *writer, const ID * /*owner*/, const ModifierData *md)
{
  const auto &data = *reinterpret_cast<const QuadRemeshModifierData *>(md);
  writer->write_struct(&data, [](BlendStructWriter<QuadRemeshModifierData> &copy) {
    copy.shallow_data.capture = nullptr;
    copy.shallow_data.modifier.mode &= ~eModifierMode_DisableTemporary;
  });
  writer->write_struct_array(data.verts_num, data.positions);
  writer->write_struct_array(data.faces_num, data.faces);
  writer->write_struct_array(data.guide_points_num, data.guide_points);
  writer->write_struct_array(data.weights_num, data.weights);
}

static bool finite_position(const float co[3])
{
  return std::isfinite(co[0]) && std::isfinite(co[1]) && std::isfinite(co[2]);
}

/* The solver validates a new result before publishing it. Check the array contents once more
 * when loading a saved result, before they can be used to construct edges. */
static bool valid_result(const QuadRemeshModifierData &data)
{
  if (!data.positions || !data.faces || data.verts_num < 4 || data.faces_num < 1 ||
      data.faces_num > INT_MAX / 4)
  {
    return false;
  }
  for (const QuadRemeshVertex &vertex : Span(data.positions, data.verts_num)) {
    if (!finite_position(vertex.co)) {
      return false;
    }
  }
  for (const QuadRemeshFace &face : Span(data.faces, data.faces_num)) {
    for (int i = 0; i < 4; i++) {
      const int v = face.vertices[i];
      if (v < 0 || v >= data.verts_num) {
        return false;
      }
      for (int j = 0; j < i; j++) {
        if (v == face.vertices[j]) {
          return false;
        }
      }
    }
  }
  return true;
}

static void blend_read(BlendDataReader *reader, ModifierData *md)
{
  auto &data = *reinterpret_cast<QuadRemeshModifierData *>(md);
  /* Files saved before the quality control always used the full input. */
  if (data.quality < 1 || data.quality > 4) {
    data.quality = 4;
  }
  data.capture = nullptr;
  const bool had_result = data.verts_num || data.faces_num;
  BLO_read_array_and_validate_size(reader, &data.positions, &data.verts_num);
  BLO_read_array_and_validate_size(reader, &data.faces, &data.faces_num);
  BLO_read_array_and_validate_size(reader, &data.guide_points, &data.guide_points_num);
  BLO_read_array_and_validate_size(reader, &data.weights, &data.weights_num);
  if (had_result && !valid_result(data)) {
    clear_result(data);
    data.dirty = 1;
  }

  /* The control arrays describe the input. Their sizes are independent of the output. */
  for (const QuadRemeshGuidePoint &point : Span(data.guide_points, data.guide_points_num)) {
    if (point.stroke < 0 || !finite_position(point.co)) {
      MEM_SAFE_DELETE(data.guide_points);
      data.guide_points_num = 0;
      data.dirty = 1;
      break;
    }
  }
  for (const QuadRemeshWeight &weight : Span(data.weights, data.weights_num)) {
    if (!std::isfinite(weight.weight)) {
      MEM_SAFE_DELETE(data.weights);
      data.weights_num = 0;
      data.dirty = 1;
      break;
    }
  }
}

static Mesh *modify_mesh(ModifierData *md, const ModifierEvalContext *ctx, Mesh *mesh)
{
  const auto &data = *reinterpret_cast<const QuadRemeshModifierData *>(md);
  /* Only an explicit update or control edit requests the input at this point in the stack.
   * Never capture the previous result, a later modifier's output or texture coordinates. */
  if (data.capture && !(ctx->flag & MOD_APPLY_ORCO)) {
    data.capture->capture(data.capture->user_data, *mesh);
  }
  if ((ctx->object->mode & OB_MODE_SCULPT) && !(ctx->flag & MOD_APPLY_RENDER)) {
    return mesh;
  }
  if (!data.positions || !data.faces || data.faces_num == 0) {
    return mesh;
  }

  /* Settings and the source can change while an update is pending. The last successful
   * result stays independent of those changes and of downstream writes to this mesh. */
  Mesh *result = BKE_mesh_new_nomain(data.verts_num, 0, data.faces_num, 4 * data.faces_num);
  BKE_mesh_copy_parameters_for_eval(result, mesh);
  result->vert_positions_for_write().copy_from(Span(data.positions, data.verts_num).cast<float3>());
  offset_indices::fill_constant_group_size(4, 0, result->face_offsets_for_write());
  result->corner_verts_for_write().copy_from(Span(data.faces, data.faces_num).cast<int>());
  bke::mesh_calc_edges(*result, false, false);
  return result;
}

static void panel_draw(const bContext * /*C*/, Panel *panel)
{
  ui::Layout &layout = *panel->layout;
  PointerRNA ob_ptr;
  PointerRNA *ptr = modifier_panel_get_property_pointers(panel, &ob_ptr);

  layout.use_property_split_set(true);
  layout.prop(ptr, "target_faces", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  layout.prop(ptr, "quality", ui::ITEM_R_SLIDER, std::nullopt, ICON_NONE);
  layout.prop(ptr, "strict", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  layout.prop(ptr, "adaptivity", ui::ITEM_R_SLIDER, std::nullopt, ICON_NONE);
  layout.prop(ptr, "symmetry", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  layout.prop(ptr, "use_face_sets", UI_ITEM_NONE, std::nullopt, ICON_NONE);
  const char *strength = layout.width() < 15 * UI_UNIT_X ? IFACE_("Strength") :
                                                         IFACE_("Guide Strength");
  layout.prop(ptr, "guide_strength", ui::ITEM_R_SLIDER, strength, ICON_NONE);

  char face_count[BLI_STR_FORMAT_INT32_GROUPED_SIZE];
  BLI_str_format_int_grouped(face_count, RNA_int_get(ptr, "quad_count"));
  layout.label(fmt::format(fmt::runtime(RPT_("Face Count: {}")), face_count), ICON_NONE);

#ifdef WITH_OPENCLARE
  const auto &object = *static_cast<const Object *>(ob_ptr.data);
  const auto &data = *static_cast<const QuadRemeshModifierData *>(ptr->data);
  ui::Layout &actions = layout.column(false);
  actions.operator_context_set(wm::OpCallContext::InvokeDefault);
  actions.enabled_set(object.mode == OB_MODE_OBJECT);
  actions.op("OBJECT_OT_quad_remesh_update", IFACE_("Update"), ICON_NONE);
  actions.op("OBJECT_OT_quad_remesh_guides", IFACE_("Edit Guides & Density"), ICON_NONE);
  if (object.mode != OB_MODE_OBJECT) {
    layout.label(RPT_("Requires Object Mode"), ICON_INFO);
  }
  else if (data.dirty && data.faces_num) {
    layout.label(RPT_("Changes pending"), ICON_INFO);
  }
#else
  layout.label(RPT_("Updating requires openclare"), ICON_INFO);
#endif
  modifier_error_message_draw(layout, ptr);
}

static void panel_register(ARegionType *region_type)
{
  modifier_panel_register(region_type, eModifierType_QuadRemesh, panel_draw);
}

ModifierTypeInfo modifierType_QuadRemesh = {
    /*idname*/ "QuadRemesh",
    /*name*/ N_("Quad Remesh"),
    /*struct_name*/ "QuadRemeshModifierData",
    /*struct_size*/ sizeof(QuadRemeshModifierData),
    /*srna*/ &RNA_QuadRemeshModifier,
    /*type*/ ModifierTypeType::Constructive,
    /*flags*/ eModifierTypeFlag_AcceptsMesh,
    /*icon*/ ICON_MOD_REMESH,

    /*copy_data*/ copy_data,
    /*deform_verts*/ nullptr,
    /*deform_matrices*/ nullptr,
    /*deform_verts_EM*/ nullptr,
    /*deform_matrices_EM*/ nullptr,
    /*modify_mesh*/ modify_mesh,
    /*modify_geometry_set*/ nullptr,

    /*init_data*/ init_data,
    /*required_data_mask*/ required_data_mask,
    /*free_data*/ free_data,
    /*is_disabled*/ nullptr,
    /*update_depsgraph*/ nullptr,
    /*depends_on_time*/ nullptr,
    /*depends_on_normals*/ nullptr,
    /*foreach_ID_link*/ nullptr,
    /*foreach_tex_link*/ nullptr,
    /*free_runtime_data*/ nullptr,
    /*panel_register*/ panel_register,
    /*blend_write*/ blend_write,
    /*blend_read*/ blend_read,
    /*foreach_cache*/ nullptr,
    /*foreach_working_space_color*/ nullptr,
};

}  // namespace blender
